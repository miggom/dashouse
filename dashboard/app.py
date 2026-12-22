from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
import subprocess
import socket
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

app = Flask(__name__)
CORS(app)

DISPLAY_NAMES_FILE = '/app/data/display_names.json'
CONTAINER_URLS_FILE = '/app/data/container_urls.json'

def load_display_names():
    try:
        with open(DISPLAY_NAMES_FILE, 'r') as f:
            return json.load(f)
    except:
        return {}

def save_display_names(names):
    os.makedirs(os.path.dirname(DISPLAY_NAMES_FILE), exist_ok=True)
    with open(DISPLAY_NAMES_FILE, 'w') as f:
        json.dump(names, f, indent=2)

def load_container_urls():
    try:
        with open(CONTAINER_URLS_FILE, 'r') as f:
            return json.load(f)
    except:
        return {}

def save_container_urls(urls):
    os.makedirs(os.path.dirname(CONTAINER_URLS_FILE), exist_ok=True)
    with open(CONTAINER_URLS_FILE, 'w') as f:
        json.dump(urls, f, indent=2)

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static')

@app.route('/')
def index():
    resp = send_from_directory(STATIC_DIR, 'index.html')
    resp.headers['Cache-Control'] = 'no-cache'
    return resp

CONFIG_FILE = '/app/data/config.json'
HEALTH_HOST = os.environ.get('HEALTH_HOST', '192.168.1.150')
_cfg_lock = threading.Lock()
DEFAULT_CONFIG = {'tags': [], 'categories': [], 'containerTags': {}, 'defaultContainers': [],
                  'unreachable': {'containers': [], 'stacks': []}}


def load_config():
    try:
        with open(CONFIG_FILE, 'r') as f:
            data = json.load(f)
    except Exception:
        data = {}
    cfg = dict(DEFAULT_CONFIG)
    cfg.update({k: v for k, v in data.items() if k in DEFAULT_CONFIG})
    return cfg


def save_config(cfg):
    os.makedirs(os.path.dirname(CONFIG_FILE), exist_ok=True)
    tmp = CONFIG_FILE + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(cfg, f, indent=2)
    os.replace(tmp, CONFIG_FILE)


def _clean_config(data):
    """Validate and normalise a config document sent by the UI."""
    if not isinstance(data, dict):
        raise ValueError('config must be an object')
    tags = []
    seen = set()
    for t in data.get('tags') or []:
        key = str((t or {}).get('key', '')).strip()[:64]
        if not key or key in seen:
            continue
        seen.add(key)
        values = [str(v).strip()[:64] for v in (t.get('values') or []) if str(v).strip()]
        tags.append({'key': key, 'values': values})
    cats = []
    for c in data.get('categories') or []:
        c = c or {}
        name = str(c.get('name', '')).strip()[:64]
        cid = str(c.get('id', '')).strip()[:64]
        if not name or not cid or cid == 'default':
            continue
        cats.append({
            'id': cid,
            'name': name,
            'color': str(c.get('color', '#6366f1'))[:16],
            'containers': sorted({str(x) for x in (c.get('containers') or [])}),
            'stacks': sorted({str(x) for x in (c.get('stacks') or [])}),
        })
    ctags = {}
    for name, kv in (data.get('containerTags') or {}).items():
        if isinstance(kv, dict):
            clean = {str(k)[:64]: str(v)[:128] for k, v in kv.items() if str(k).strip()}
            if clean:
                ctags[str(name)] = clean
    pinned = sorted({str(x) for x in (data.get('defaultContainers') or [])})
    un = data.get('unreachable') or {}
    if not isinstance(un, dict):
        un = {}
    unreachable = {
        'containers': sorted({str(x) for x in (un.get('containers') or [])}),
        'stacks': sorted({str(x) for x in (un.get('stacks') or [])}),
    }
    return {'tags': tags, 'categories': cats, 'containerTags': ctags, 'defaultContainers': pinned,
            'unreachable': unreachable}


@app.route('/api/config', methods=['GET', 'PUT'])
def config_api():
    if request.method == 'GET':
        return jsonify(load_config())
    try:
        cfg = _clean_config(request.get_json(silent=True))
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    with _cfg_lock:
        save_config(cfg)
    return jsonify(cfg)


def _parse_depends(label):
    # compose label: "db:service_healthy:false,redis:service_started:true"
    out = []
    for item in (label or '').split(','):
        svc = item.split(':', 1)[0].strip()
        if svc:
            out.append(svc)
    return out


def _inspect_all(ids):
    if not ids:
        return {}
    try:
        raw = subprocess.check_output(['docker', 'inspect'] + ids, stderr=subprocess.DEVNULL, timeout=10)
        info = {}
        for d in json.loads(raw):
            labels = (d.get('Config') or {}).get('Labels') or {}
            nets = list(((d.get('NetworkSettings') or {}).get('Networks') or {}).keys())
            mode = (d.get('HostConfig') or {}).get('NetworkMode') or ''
            if mode in ('host', 'none') and not nets:
                nets = [mode]
            info[d.get('Id', '')[:12]] = {
                'stack': labels.get('com.docker.compose.project', ''),
                'service': labels.get('com.docker.compose.service', ''),
                'depends_on': _parse_depends(labels.get('com.docker.compose.depends_on', '')),
                'networks': nets,
            }
        return info
    except Exception:
        return {}


@app.route('/api/containers')
def get_containers():
    """All containers (running + stopped) with compose stack and network info."""
    fmt = '{{.Names}}\t{{.Ports}}\t{{.State}}\t{{.Status}}\t{{.Image}}\t{{.ID}}'
    try:
        output = subprocess.check_output(['docker', 'ps', '-a', '--no-trunc', '--format', fmt], stderr=subprocess.DEVNULL, timeout=5)
        containers = []
        for line in output.decode('utf-8').strip().split('\n'):
            if not line:
                continue
            name, ports, state, status, image, cid = (line.split('\t') + [''] * 6)[:6]
            if not name:
                continue
            containers.append({'name': name, 'ports': ports, 'state': state, 'status': status,
                               'image': image, 'id': cid[:12]})
        extra = _inspect_all([c['id'] for c in containers])
        for c in containers:
            c.update(extra.get(c['id'], {'stack': '', 'service': '', 'depends_on': [], 'networks': []}))
        return jsonify(containers)
    except Exception:
        return jsonify([])


@app.route('/api/health/<name>')
def health_check(name):
    try:
        # Get host ports from container inspection
        inspect = subprocess.check_output(
            ['docker', 'inspect', '-f', '{{range $p, $c := .NetworkSettings.Ports}}{{range $c}}{{(index . "HostPort")}} {{end}}{{end}}', name],
            stderr=subprocess.DEVNULL, timeout=5
        )
        ports_str = inspect.decode('utf-8').strip()
        
        if not ports_str:
            return jsonify({'reachable': False, 'status': 'no-ports'})

        reachable = False
        for port in ports_str.split():
            port = port.strip()
            if not port:
                continue
            try:
                port_num = int(port)
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.settimeout(2)
                result = sock.connect_ex((HEALTH_HOST, port_num))
                sock.close()
                if result == 0:
                    reachable = True
                    break
            except:
                continue

        return jsonify({'reachable': reachable, 'status': 'healthy' if reachable else 'unreachable'})
    except Exception as e:
        return jsonify({'reachable': False, 'status': 'error', 'error': str(e)})

def _port_open(host, port, timeout=1.5):
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except Exception:
        return False


def _host_ports(ports_str):
    """Published TCP host ports reachable from the LAN (skip 127.0.0.1-only bindings)."""
    out = []
    for part in (ports_str or '').split(','):
        part = part.strip()
        if '->' not in part or not part.endswith('/tcp'):
            continue
        left = part.split('->', 1)[0]
        ip, _, port = left.rpartition(':')
        ip = ip.strip('[]')
        if ip in ('127.0.0.1', '::1') or not port.isdigit():
            continue
        if port not in out:
            out.append(port)
    return out


def _url_target(url):
    try:
        u = urlparse(url if '://' in url else 'http://' + url)
        if not u.hostname:
            return None
        return u.hostname, u.port or (443 if u.scheme == 'https' else 80)
    except Exception:
        return None


@app.route('/api/health-all')
def health_all():
    """Reachability of every running container, checked in parallel.
    A custom URL is checked first; otherwise the published host ports on HEALTH_HOST."""
    try:
        out = subprocess.check_output(['docker', 'ps', '--format', '{{.Names}}\t{{.Ports}}'],
                                      stderr=subprocess.DEVNULL, timeout=5).decode()
    except Exception:
        return jsonify({})
    urls = load_container_urls()
    jobs = {}
    for line in out.strip().split('\n'):
        if '\t' not in line:
            continue
        name, ports = line.split('\t', 1)
        targets = []
        if urls.get(name):
            t = _url_target(urls[name])
            if t:
                targets.append(t)
        targets += [(HEALTH_HOST, p) for p in _host_ports(ports)]
        jobs[name] = targets

    def check(item):
        name, targets = item
        if not targets:
            return name, {'reachable': False, 'status': 'no-ports'}
        for host, port in targets:
            if _port_open(host, port):
                return name, {'reachable': True, 'status': 'healthy', 'target': '%s:%s' % (host, port)}
        return name, {'reachable': False, 'status': 'unreachable'}

    with ThreadPoolExecutor(max_workers=32) as ex:
        result = dict(ex.map(check, jobs.items()))
    return jsonify(result)


@app.route('/api/display-names', methods=['GET', 'PUT'])
def display_names():
    if request.method == 'GET':
        return jsonify(load_display_names())
    elif request.method == 'PUT':
        data = request.get_json()
        if not data or 'container' not in data:
            return jsonify({'error': 'Missing container field'}), 400
        names = load_display_names()
        container = data['container']
        if data.get('display_name'):
            names[container] = data['display_name']
        else:
            names.pop(container, None)
        save_display_names(names)
        return jsonify({'ok': True})

@app.route('/api/display-names/<name>', methods=['DELETE'])
def delete_display_name(name):
    names = load_display_names()
    names.pop(name, None)
    save_display_names(names)
    return jsonify({'ok': True})

@app.route('/api/container-urls', methods=['GET', 'PUT'])
def container_urls():
    if request.method == 'GET':
        return jsonify(load_container_urls())
    elif request.method == 'PUT':
        data = request.get_json()
        if not data or 'container' not in data:
            return jsonify({'error': 'Missing container field'}), 400
        urls = load_container_urls()
        container = data['container']
        if data.get('url'):
            urls[container] = data['url']
        else:
            urls.pop(container, None)
        save_container_urls(urls)
        return jsonify({'ok': True})

@app.route('/api/container-urls/<name>', methods=['DELETE'])
def delete_container_url(name):
    urls = load_container_urls()
    urls.pop(name, None)
    save_container_urls(urls)
    return jsonify({'ok': True})

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=3000)

from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
import subprocess
import socket
import json
import os
import threading
import time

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

@app.route('/api/containers')
def get_containers():
    """All containers (running + stopped). Extra fields are additive; name/ports kept."""
    fmt = '{{.Names}}\t{{.Ports}}\t{{.State}}\t{{.Status}}\t{{.Image}}\t{{.ID}}'
    try:
        output = subprocess.check_output(['docker', 'ps', '-a', '--format', fmt], stderr=subprocess.DEVNULL, timeout=5)
        containers = []
        for line in output.decode('utf-8').strip().split('\n'):
            if not line:
                continue
            parts = (line.split('\t') + [''] * 6)[:6]
            name, ports, state, status, image, cid = parts
            if not name:
                continue
            containers.append({'name': name, 'ports': ports, 'state': state, 'status': status, 'image': image, 'id': cid[:12]})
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
                result = sock.connect_ex(('192.168.1.150', port_num))
                sock.close()
                if result == 0:
                    reachable = True
                    break
            except:
                continue

        return jsonify({'reachable': reachable, 'status': 'healthy' if reachable else 'unreachable'})
    except Exception as e:
        return jsonify({'reachable': False, 'status': 'error', 'error': str(e)})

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

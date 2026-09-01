from flask import Flask, jsonify, render_template_string, request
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

HTML_TEMPLATE = """
<!DOCTYPE html>
<html>
<head>
    <title>DASHOUSE Dashboard</title>
    <style>
        * { box-sizing: border-box; margin: 0; padding: 0; }
        body { font-family: 'Segoe UI', Arial, sans-serif; background: #0a0a1a; color: #e0e0e0; min-height: 100vh; }
        .header { display: flex; justify-content: space-between; align-items: center; padding: 20px 30px; border-bottom: 1px solid #1a1a3a; }
        h1 { font-size: 24px; color: #fff; }
        .refresh-btn { background: #2a2a4a; color: #ccc; border: 1px solid #3a3a5a; padding: 8px 16px; border-radius: 6px; cursor: pointer; font-size: 13px; }
        .refresh-btn:hover { background: #3a3a5a; }
        .stats { padding: 0 30px; margin: 15px 0; font-size: 13px; color: #888; }
        .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 16px; padding: 0 30px 30px; }
        .box { padding: 18px 16px; border-radius: 10px; cursor: pointer; transition: transform 0.15s, box-shadow 0.15s; text-align: center; position: relative; min-height: 90px; display: flex; flex-direction: column; justify-content: center; }
        .box:hover { transform: translateY(-2px); box-shadow: 0 4px 20px rgba(0,0,0,0.3); }
        .box.healthy { background: #1a6b3a; border: 1px solid #2ecc71; }
        .box.unhealthy { background: #6b1a1a; border: 1px solid #e74c3c; }
        .box.unknown { background: #2a2a3a; border: 1px solid #3a3a5a; }
        .name { font-weight: 600; font-size: 17px; margin-bottom: 4px; color: #fff; }
        .orig-name { font-size: 11px; color: #888; margin-bottom: 6px; }
        .port { font-size: 12px; opacity: 0.7; word-break: break-all; }
        .status-dot { width: 8px; height: 8px; border-radius: 50%; display: inline-block; margin-right: 6px; }
        .status-text { font-size: 11px; margin-top: 8px; text-transform: uppercase; letter-spacing: 0.5px; }
        .box.healthy .status-dot { background: #2ecc71; }
        .box.unhealthy .status-dot { background: #e74c3c; }
        .box.unknown .status-dot { background: #888; }
        .edit-btn { position: absolute; top: 8px; right: 8px; background: rgba(255,255,255,0.1); border: none; color: #ccc; width: 26px; height: 26px; border-radius: 5px; cursor: pointer; font-size: 13px; opacity: 0; transition: opacity 0.2s; }
        .box:hover .edit-btn { opacity: 1; }
        .edit-btn:hover { background: rgba(255,255,255,0.25); }
        .edit-overlay { display: none; position: fixed; top: 0; left: 0; right: 0; bottom: 0; background: rgba(0,0,0,0.7); z-index: 100; justify-content: center; align-items: center; }
        .edit-overlay.active { display: flex; }
        .edit-dialog { background: #1a1a2e; border: 1px solid #3a3a5a; border-radius: 12px; padding: 24px; width: 380px; max-width: 90vw; }
        .edit-dialog h3 { margin-bottom: 12px; color: #fff; }
        .edit-dialog label { display: block; font-size: 12px; color: #888; margin-bottom: 4px; }
        .edit-dialog input { width: 100%; padding: 10px; background: #0a0a1a; border: 1px solid #3a3a5a; border-radius: 6px; color: #fff; font-size: 14px; margin-bottom: 12px; }
        .edit-dialog input:focus { outline: none; border-color: #5a5a8a; }
        .edit-actions { display: flex; gap: 8px; justify-content: flex-end; }
        .btn { padding: 8px 16px; border-radius: 6px; cursor: pointer; font-size: 13px; border: none; }
        .btn-save { background: #2ecc71; color: #000; }
        .btn-cancel { background: #3a3a5a; color: #ccc; }
        .btn-reset { background: #6b1a1a; color: #e74c3c; border: 1px solid #e74c3c; }
    </style>
</head>
<body>
    <div class="header">
        <h1>⚙️ DASHOUSE</h1>
        <button class="refresh-btn" onclick="loadContainers()">Refresh</button>
    </div>
    <div class="stats" id="stats"></div>
    <div class="grid" id="grid"></div>
    <div class="edit-overlay" id="editOverlay" onclick="if(event.target===this)closeEdit()">
        <div class="edit-dialog">
            <h3>Edit Service</h3>
            <div style="font-size:12px;color:#888;margin-bottom:10px;">Container: <span id="editContainerName" style="color:#ccc;"></span></div>
            <label>Display Name</label>
            <input id="editInput" placeholder="Enter display name...">
            <label>URL / Address</label>
            <input id="editUrlInput" placeholder="e.g. http://192.168.1.150:8080">
            <div class="edit-actions">
                <button class="btn btn-reset" onclick="resetName()">Reset</button>
                <button class="btn btn-cancel" onclick="closeEdit()">Cancel</button>
                <button class="btn btn-save" onclick="saveName()">Save</button>
            </div>
        </div>
    </div>
    <script>
        let displayNames = {};
        let containerUrls = {};
        let currentEditContainer = null;

        async function loadContainers() {
            const [containersRes, namesRes, urlsRes] = await Promise.all([
                fetch('/api/containers'),
                fetch('/api/display-names'),
                fetch('/api/container-urls')
            ]);
            const containers = await containersRes.json();
            displayNames = await namesRes.json();
            containerUrls = await urlsRes.json();

            const grid = document.getElementById('grid');
            grid.innerHTML = '';

            let healthy = 0, unhealthy = 0, unknown = 0;
            containers.forEach(c => {
                const displayName = displayNames[c.name] || c.name;
                const customUrl = containerUrls[c.name] || '';
                const portsDisplay = c.ports.replace(/\s+/g, ' ') || 'no ports';
                
                // Build click target URL: custom URL > auto-detected port > none
                let clickUrl = customUrl;
                if (!clickUrl) {
                    const match = c.ports.match(/0\.0\.0\.0:(\d+)->/);
                    if (match) clickUrl = 'http://192.168.1.150:' + match[1];
                }
                
                const urlDisplay = customUrl || (clickUrl || 'no address');
                
                const box = document.createElement('div');
                box.className = 'box unknown';
                box.id = 'box-' + c.name;
                box.innerHTML = `
                    <button class="edit-btn" onclick="event.stopPropagation();openEdit('${c.name.replace(/'/g, "\\'")}')" title="Edit service">✎</button>
                    <div class="name">${escapeHtml(displayName)}</div>
                    ${displayName !== c.name ? `<div class="orig-name">${escapeHtml(c.name)}</div>` : ''}
                    <div class="port">${escapeHtml(urlDisplay)}</div>
                    <div class="status-text"><span class="status-dot"></span>checking...</div>
                `;
                if (clickUrl) {
                    box.style.cursor = 'pointer';
                    box.onclick = (e) => {
                        if (e.target.classList.contains('edit-btn')) return;
                        window.open(clickUrl, '_blank');
                    };
                } else {
                    box.style.cursor = 'default';
                }
                grid.appendChild(box);
            });

            containers.forEach(c => checkHealth(c.name));
        }

        function escapeHtml(s) {
            const d = document.createElement('div');
            d.textContent = s;
            return d.innerHTML;
        }

        async function checkHealth(name) {
            try {
                const res = await fetch('/api/health/' + encodeURIComponent(name));
                const data = await res.json();
                const box = document.getElementById('box-' + name);
                if (!box) return;
                box.className = 'box ' + (data.reachable ? 'healthy' : 'unhealthy');
                const statusEl = box.querySelector('.status-text');
                if (statusEl) {
                    statusEl.innerHTML = '<span class="status-dot"></span>' + (data.reachable ? 'reachable' : (data.status || 'unreachable'));
                }
            } catch(e) {
                console.error('Health check failed for ' + name, e);
            }
        }

        function openEdit(name) {
            currentEditContainer = name;
            document.getElementById('editContainerName').textContent = name;
            document.getElementById('editInput').value = displayNames[name] || '';
            document.getElementById('editUrlInput').value = containerUrls[name] || '';
            document.getElementById('editOverlay').classList.add('active');
            setTimeout(() => document.getElementById('editInput').focus(), 100);
        }

        function closeEdit() {
            document.getElementById('editOverlay').classList.remove('active');
            currentEditContainer = null;
        }

        async function saveName() {
            const newName = document.getElementById('editInput').value.trim();
            const newUrl = document.getElementById('editUrlInput').value.trim();
            if (!currentEditContainer) return;
            await Promise.all([
                fetch('/api/display-names', {
                    method: 'PUT',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({container: currentEditContainer, display_name: newName || null})
                }),
                fetch('/api/container-urls', {
                    method: 'PUT',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({container: currentEditContainer, url: newUrl || null})
                })
            ]);
            closeEdit();
            loadContainers();
        }

        async function resetName() {
            if (!currentEditContainer) return;
            await Promise.all([
                fetch('/api/display-names/' + encodeURIComponent(currentEditContainer), {method: 'DELETE'}),
                fetch('/api/container-urls/' + encodeURIComponent(currentEditContainer), {method: 'DELETE'})
            ]);
            closeEdit();
            loadContainers();
        }

        loadContainers();
        setInterval(loadContainers, 30000);
    </script>
</body>
</html>
"""

@app.route('/')
def index():
    return render_template_string(HTML_TEMPLATE)

@app.route('/api/containers')
def get_containers():
    try:
        output = subprocess.check_output(['docker', 'ps', '--format', '{{.Names}}\t{{.Ports}}'], stderr=subprocess.DEVNULL, timeout=5)
        lines = output.decode('utf-8').strip().split('\n')
        containers = []
        for line in lines:
            if line and '\t' in line:
                name, ports = line.split('\t', 1)
                containers.append({'name': name, 'ports': ports})
        return jsonify(containers)
    except Exception as e:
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

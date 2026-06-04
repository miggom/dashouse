const express = require('express');
const { execSync } = require('child_process');
const path = require('path');
const app = express();
const PORT = process.env.PORT || 3000;

// Serve static files
app.use(express.static('public'));

// API endpoint to get containers
app.get('/api/containers', (req, res) => {
  try {
    // Get running containers with ports
    const output = execSync('docker ps --format "table {{.Names}}\\t{{.Ports}}"', { encoding: 'utf8' });
    const lines = output.trim().split('\n').slice(1); // Skip header
    
    const containers = lines.map(line => {
      const [name, ports] = line.split('\t');
      return { name, ports: ports || '' };
    }).filter(c => c.name);
    
    res.json(containers);
  } catch (err) {
    res.status(500).json({ error: err.message });
  }
});

// API endpoint to check health of a container
app.get('/api/health/:name', async (req, res) => {
  const { name } = req.params;
  try {
    // Get container ports
    const portsOutput = execSync(`docker inspect -f '{{range .NetworkSettings.Ports}}{{.HostPort}}{{end}}' ${name}`, { encoding: 'utf8' }).trim();
    
    if (!portsOutput) {
      return res.json({ status: 'unknown', reachable: false });
    }
    
    const ports = portsOutput.split('\n').filter(p => p);
    let reachable = false;
    
    for (const port of ports) {
      const portNum = parseInt(port, 10);
      if (isNaN(portNum)) continue;
      
      // Try to connect to localhost:port
      try {
        const http = require('http');
        const controller = new AbortController();
        const timeoutId = setTimeout(() => controller.abort(), 2000);
        
        const response = await http.get({
          hostname: '127.0.0.1',
          port: portNum,
          path: '/',
          signal: controller.signal,
          timeout: 2000
        }, (statusCode) => {
          clearTimeout(timeoutId);
          reachable = statusCode < 500;
        });
        
        if (reachable) break;
      } catch (e) {
        // Try next port
      }
    }
    
    res.json({ status: reachable ? 'healthy' : 'unreachable', reachable });
  } catch (err) {
    res.json({ status: 'error', reachable: false, error: err.message });
  }
});

app.listen(PORT, () => {
  console.log(`Dashboard server running on port ${PORT}`);
});
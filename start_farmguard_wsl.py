"""Windows launcher for the existing FarmGuardAI WSL installation."""
import json
import os
import socket
import subprocess
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
URL = 'http://127.0.0.1:5000'
WSL = ['wsl.exe', '-d', 'Ubuntu-24.04', '--']

def ready():
    try:
        with urllib.request.urlopen(URL + '/api/ready', timeout=4) as response:
            data = json.load(response)
        if not isinstance(data.get('models'), dict):
            return None
        return data
    except (OSError, ValueError):
        return None

def healthy(data):
    return bool(data and data.get('status') == 'ok' and data.get('database') == data.get('frontend') == 'ready' and all(data['models'].get(k) == 'ready' for k in ('stage1', 'vision')))

def busy():
    with socket.socket() as sock:
        sock.settimeout(1)
        return sock.connect_ex(('127.0.0.1', 5000)) == 0

def run(args, **kwargs):
    return subprocess.run(args, cwd=ROOT, check=True, **kwargs)

def main():
    print('FarmGuardAI startup', flush=True)
    if healthy(ready()):
        print('Existing server is ready. Opening browser; no duplicate started.')
        webbrowser.open(URL)
        return
    if busy():
        raise RuntimeError('Port 5000 is occupied or an existing server is not ready. Inspect /api/ready; no process was killed.')
    mode = run(WSL + ['wslinfo', '--networking-mode'], capture_output=True, text=True).stdout.strip()
    if mode != 'mirrored':
        raise RuntimeError('Expected WSL mirrored networking, found: ' + mode)
    run(WSL + ['bash', '-c', 'test -x ~/.farmguard-ai-venv/bin/python && test -f backend/unified_local.py && ~/.farmguard-ai-venv/bin/python -c \'from pymongo import MongoClient; MongoClient("mongodb://127.0.0.1:27017",serverSelectionTimeoutMS=5000).admin.command("ping")\''])
    if not (ROOT / 'frontend' / 'dist' / 'index.html').is_file():
        print('Building missing frontend...', flush=True)
        subprocess.run(['cmd.exe', '/d', '/c', 'npm', 'run', 'build'], cwd=ROOT/'frontend', env=dict(os.environ, VITE_API_URL='/api'), check=True)
    if not (ROOT / 'frontend' / 'dist' / 'index.html').is_file():
        raise RuntimeError('Frontend build missing.')
    if busy():
        raise RuntimeError('Port 5000 became occupied. No process was killed.')
    print('Starting Linux backend in separate window...', flush=True)
    process = subprocess.Popen(WSL + ['bash', '-c', 'cd backend && exec ~/.farmguard-ai-venv/bin/python -u unified_local.py'], cwd=ROOT, creationflags=subprocess.CREATE_NEW_CONSOLE)
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError('Backend exited. Check the server console.')
        data = ready()
        if healthy(data):
            print('SYSTEM READY:', json.dumps(data), flush=True)
            webbrowser.open(URL)
            return
        time.sleep(2)
    raise RuntimeError('Readiness timed out. Inspect the server window; no process was killed.')

if __name__ == '__main__':
    try:
        main()
    except (Exception, KeyboardInterrupt) as exc:
        print('STARTUP NOT READY:', exc, flush=True)
        raise SystemExit(1)

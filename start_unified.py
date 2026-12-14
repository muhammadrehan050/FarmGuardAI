"""Build once per launch; supervise local Waitress process with bounded retries."""
import os, sys, subprocess, time, socket, urllib.request, json, webbrowser
from pathlib import Path
from logging.handlers import RotatingFileHandler
import logging
ROOT = Path(__file__).resolve().parent
LOG = ROOT / 'logs'; LOG.mkdir(exist_ok=True)
logging.basicConfig(level=logging.INFO, handlers=[RotatingFileHandler(LOG/'supervisor.log',maxBytes=2_000_000,backupCount=3),logging.StreamHandler()], format='%(asctime)s %(message)s')
log = logging.getLogger('farmguard')

def port_busy():
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(('127.0.0.1',5000)) == 0

def health():
    try:
        with urllib.request.urlopen('http://127.0.0.1:5000/api/live',timeout=2) as r:
            return json.load(r).get('status') == 'ok'
    except Exception:
        return False

def stop(p):
    if p.poll() is None:
        p.terminate()
        try: p.wait(timeout=10)
        except subprocess.TimeoutExpired: p.kill(); p.wait()

def main():
    if port_busy():
        sys.exit('Port 5000 already in use. Stop the old FarmGuard backend first. No process was killed.')
    import waitress
    from pymongo import MongoClient
    uri = os.environ.get('FG_LOCAL_MONGO_URI','mongodb://127.0.0.1:27017/farmguard')
    with MongoClient(uri, serverSelectionTimeoutMS=5000) as client:
        client.admin.command('ping')
    env = dict(os.environ, VITE_API_URL='/api', PYTHONUNBUFFERED='1')
    log.info('Building React frontend with same-origin /api ...')
    subprocess.run(['cmd.exe','/d','/c','npm','run','build'] if os.name=='nt' else ['npm','run','build'], cwd=ROOT/'frontend',env=env,check=True)
    if not (ROOT/'frontend'/'dist'/'index.html').is_file():
        sys.exit('Build did not produce index.html.')
    opened=False
    for attempt in range(1,6):
        log.info('Starting server (attempt %s/5)',attempt)
        if port_busy(): sys.exit('Port 5000 in use; refusing to start another process.')
        with (LOG/'server.log').open('a',encoding='utf-8') as output:
            p=subprocess.Popen([sys.executable,'unified_local.py'],cwd=ROOT/'backend',env=env,stdout=output,stderr=subprocess.STDOUT)
            try:
                deadline=time.monotonic()+120
                while p.poll() is None and time.monotonic()<deadline and not health(): time.sleep(2)
                if p.poll() is None and health():
                    log.info('Server live: http://127.0.0.1:5000/ ; details: /api/ready')
                    if not opened:
                        webbrowser.open('http://127.0.0.1:5000/'); opened=True
                    failures=0
                    while p.poll() is None:
                        time.sleep(10)
                        failures=0 if health() else failures+1
                        if failures>=6:
                            log.warning('Repeated liveness failure; restarting server.'); break
                else: log.warning('Startup failed; inspect logs/server.log')
            except KeyboardInterrupt:
                log.info('Stopped by user'); return
            finally: stop(p)
        time.sleep(min(30,attempt*5))
    sys.exit('Restart limit reached. Inspect logs/server.log and logs/supervisor.log.')

if __name__=='__main__': main()

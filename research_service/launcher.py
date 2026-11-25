"""Local-development plugin launcher; independent of the caller working directory."""
import json
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.request import build_opener, ProxyHandler
from urllib.error import HTTPError
from .instance_identity import effective_database, instance_identity
from .native_dependencies import upstream_snapshot

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM_SNAPSHOT = upstream_snapshot(ROOT)


def healthy(base='http://127.0.0.1:8765'):
    try:
        with build_opener(ProxyHandler({})).open(base + '/health', timeout=1) as response:
            data = json.load(response)
            expected = hashlib.sha256(b''.join(p.read_bytes() for p in sorted((ROOT / 'research_service').glob('*.py')))).hexdigest()
            return data.get('status') == 'ok' and data.get('upstream_commit') == UPSTREAM_SNAPSHOT['upstream_commit'] and data.get('build_hash') == expected and data.get('instance_id') == instance_identity(ROOT, effective_database(ROOT))
    except Exception:
        return False


def refuse_occupied_service():
    try:
        with build_opener(ProxyHandler({})).open('http://127.0.0.1:8765/health', timeout=1):
            reachable = True
    except HTTPError:
        reachable = True  # Even 404 proves another HTTP service owns this port.
    except Exception:
        reachable = False
    if reachable:
        raise RuntimeError('A different/stale service is listening on 8765. Finish or cancel active tasks and restart that service explicitly; no process was killed.')


def ensure_service():
    if 'RESEARCH_SERVICE_URL' in os.environ:
        from .mcp_server import service_base
        base = service_base()
        if not healthy(base):
            raise RuntimeError('Explicit research service is unavailable or has a different build/database identity; no service was started.')
        return
    if healthy():
        return
    refuse_occupied_service()
    state = ROOT / 'state'
    state.mkdir(exist_ok=True)
    with open(state / 'startup.lock', 'a+b') as lock:
        lock.seek(0); lock.write(b'0'); lock.flush(); lock.seek(0)
        if os.name == 'nt':
            import msvcrt
            deadline = time.monotonic() + 35
            while True:
                try:
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if time.monotonic() > deadline:
                        raise RuntimeError('Local service startup lock timed out') from None
                    time.sleep(.2)
        if healthy():
            return
        refuse_occupied_service()
        with open(state / 'service.log', 'ab') as log:
            flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
            process = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'research_service.app:app', '--host', '127.0.0.1', '--port', '8765'], cwd=ROOT, stdout=log, stderr=log, stdin=subprocess.DEVNULL, creationflags=flags, env={**os.environ, 'RESEARCH_DB': str(effective_database(ROOT))})
        for _ in range(100):
            if healthy():
                return
            if process.poll() is not None:
                raise RuntimeError('Local service failed to start; inspect state/service.log')
            time.sleep(.2)
        raise RuntimeError('Local service did not become ready')


if __name__ == '__main__':
    if sys.argv[1:] == ['--check-dependencies']:
        from .native_dependencies import dependency_status
        print(json.dumps(dependency_status(), ensure_ascii=False))
        raise SystemExit(0)
    ensure_service()
    from .mcp_server import mcp
    mcp.run(transport='stdio')

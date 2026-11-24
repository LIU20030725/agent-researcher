"""Offline diagnostic: reproduce import while a daemon reads stdin."""
import asyncio
import faulthandler
from pathlib import Path
import sys
import threading

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from offline_transport_guard import deny_external_network
faulthandler.dump_traceback_later(10, repeat=False)
from research_service.native_worker import execute
class NoModel:
    def __init__(self, **kwargs):
        pass
    async def __aenter__(self):
        raise RuntimeError('reached client boundary; no dispatch')
    async def __aexit__(self, *args):
        pass
threading.Thread(target=sys.stdin.readline, daemon=True).start()
async def main():
    await execute({'model': 'offline', 'plan': {'query': 'offline', 'outline': ['offline'], 'sources': ['web']}}, print, client_factory=NoModel)
try:
    with deny_external_network([]):
        asyncio.run(main())
except Exception as exc:
    print(type(exc).__name__, str(exc), flush=True)
finally:
    faulthandler.cancel_dump_traceback_later()

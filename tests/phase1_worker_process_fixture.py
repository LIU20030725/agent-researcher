"""Zero-model real-process entry fixture for native_worker.main only."""
import asyncio,json,sys,faulthandler
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from offline_transport_guard import deny_external_network
from research_service import native_worker as worker
network=[]
async def fixture(request,event):
    request['mode']=request.get('mode') or request['plan']['query']
    event('fixture_entered')
    if request['mode']=='import':
        faulthandler.dump_traceback_later(5,file=sys.stderr)
        sys.path.insert(0,str(ROOT/'upstream'))
        from gpt_researcher import GPTResearcher
        faulthandler.cancel_dump_traceback_later()
        event('fixture_imported',module=GPTResearcher.__module__)
    if request['mode'] in ('cancel','early_cancel'):await asyncio.Event().wait()
    else:await asyncio.sleep(.1)
    event('report',markdown='# Zero-model fixture')
worker.execute=fixture
with deny_external_network(network),patch('asyncio.create_subprocess_exec',side_effect=AssertionError('fixture child process forbidden')):
    asyncio.run(worker.main())

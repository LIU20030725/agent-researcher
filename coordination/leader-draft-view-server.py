"""Serve a clearly labelled offline task fixture with the actual app, read-only.

No production DB changes. One fresh isolated DB per invocation, no task execution,
and a bounded server lifetime. Use only test-owned output from an actual worker.
"""
import argparse
import asyncio
import json
import os
import socket
import uuid
from pathlib import Path

parser=argparse.ArgumentParser()
parser.add_argument('fixture')
parser.add_argument('--seconds',type=int,default=180)
args=parser.parse_args()
ROOT=Path(__file__).resolve().parents[1]
fixture=Path(args.fixture).resolve()
if not fixture.is_relative_to(ROOT/'reports') or fixture.stat().st_size>4_000_000:
    raise SystemExit('Expected bounded report fixture within this checkout.')
task=json.loads(fixture.read_text(encoding='utf-8-sig'))
if not isinstance(task,dict) or '离线模拟' not in task.get('brief',{}).get('query','') or task.get('status') in ('queued','running'):
    raise SystemExit('Expected clearly labelled stopped offline task record.')
if not task.get('stage_draft') or task['stage_draft'].get('complete_report') is not False:
    raise SystemExit('Expected actual incomplete worker stage draft.')
work=ROOT/'work'/('leader-draft-view-'+uuid.uuid4().hex[:10]);work.mkdir(parents=True)
os.environ['RESEARCH_DB']=str(work/'isolated.sqlite3')
os.environ.pop('RESEARCH_MODEL_CONFIG',None)
from research_service.app import app,store
task.pop('_storage_version',None)
store.save(task)
from fastapi.responses import JSONResponse
@app.middleware('http')
async def read_only(request,call_next):
    if request.method not in ('GET','HEAD'):
        return JSONResponse({'error':'Offline fixture viewer is read-only'},status_code=405)
    return await call_next(request)
# The app serves only stored records; refuse any accidental outbound connection.
original_connect=socket.socket.connect
def loopback_connect(sock,address):
    if isinstance(address,tuple) and address[0] not in ('127.0.0.1','::1','localhost'):
        raise RuntimeError('Offline fixture viewer denies outbound networking')
    return original_connect(sock,address)
socket.socket.connect=loopback_connect
import uvicorn
server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=8766,log_level='warning'))
async def main():
    async def stop():
        await asyncio.sleep(max(30,min(args.seconds,600)))
        server.should_exit=True
    print(json.dumps({'fixture':str(fixture),'database':str(work/'isolated.sqlite3'),'task_id':task['task_id'],'url':'http://127.0.0.1:8766/?task_id='+task['task_id'],'read_only':True,'lifetime_seconds':max(30,min(args.seconds,600))}),flush=True)
    timer=asyncio.create_task(stop())
    try:await server.serve()
    finally:timer.cancel()
asyncio.run(main())

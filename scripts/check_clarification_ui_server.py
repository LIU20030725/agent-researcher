import os,sys,json,asyncio,tempfile,socket
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
work=Path(tempfile.mkdtemp(prefix='coding-ui-',dir='work'));os.environ['RESEARCH_DB']=str(work/'isolated.sqlite3')
from research_service.app import app,service,store
from fastapi.responses import JSONResponse
import uvicorn
calls=[]
async def fake_run(task_id,**kwargs):
 calls.append(task_id);task=store.get(task_id);task['status']='completed';store.save(task)
service.run=fake_run
raw='Offline research; open-source only'
d=service.clarifications.create(dict(raw_request=raw,origin='codex_host',brief=dict(query='fixture UI',sources=['arxiv'],hard_conditions=['Offline'],max_source_calls=0,outline=['Initial outline']),questions=[dict(id='scope',text='Which stage must be offline?',reason='Changes retrieval scope')],assumptions=[dict(id='metadata',text='Metadata only')]))
@app.get('/fixture-status')
async def status():return dict(dispatch=calls,tasks=store.list_tasks())
@app.post('/fixture-stop')
async def stop():server.should_exit=True;return dict(ok=True)
sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
@app.middleware('http')
async def fixture_origin(request,call_next):
 if request.headers.get('origin')==f'http://127.0.0.1:{port}':
  request.scope['headers']=[(k,b'http://127.0.0.1:8765' if k==b'origin' else v) for k,v in request.scope['headers']]
 return await call_next(request)
server=uvicorn.Server(uvicorn.Config(app,log_level='error'))
async def main():
 print(json.dumps(dict(port=port,draft_id=d['draft_id'],condition_id=d['conditions'][0]['id'])),flush=True)
 async def timeout():await asyncio.sleep(120);server.should_exit=True
 stopper=asyncio.create_task(timeout())
 try:await server.serve(sockets=[sock])
 finally:stopper.cancel();store.db.close()
asyncio.run(main())

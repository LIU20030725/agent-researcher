import asyncio,json,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import httpx
from research_service.native_dispatch import DispatchGate
from research_service.native_api import NativeAPI
from research_service.native_research import NativeResearch,NativePlan,NativeStart,NativeConflict
from research_service.storage import Store
async def verify():
 with tempfile.TemporaryDirectory() as directory:
  control=Path(directory)/'control.json';control.write_text(json.dumps({'seq':0,'paused':False}))
  events=[];started=asyncio.Event();release=asyncio.Event();calls=[]
  async def handler(request):
   calls.append(request);started.set()
   if len(calls)==1: await release.wait()
   return httpx.Response(200,json={'choices':[{'message':{'content':'saved result'},'finish_reason':'stop'}]})
  async with DispatchGate(control,lambda name,**fields:events.append((name,fields))) as gate:
   async with NativeAPI({'base_url':'https://fixture.invalid','model':'fixture','max_output_tokens':1024},'private',lambda *a,**k:None,transport=httpx.MockTransport(handler)) as client:
    client.dispatch_gate=gate
    first=asyncio.create_task(client.complete('fixture','one'));await started.wait()
    second=asyncio.create_task(client.complete('fixture','two'))
    control.write_text(json.dumps({'seq':1,'paused':True}));gate.refresh();release.set();await first
    await asyncio.sleep(.1);assert len(calls)==1 and not second.done() and gate.inflight['model']==0
    source_calls=[]
    source=asyncio.create_task(gate.run('source',lambda:_record(source_calls)))
    await asyncio.sleep(.05);assert not source_calls
    control.write_text(json.dumps({'seq':2,'paused':False}));await asyncio.wait_for(second,1);await source
    assert len(calls)==2 and source_calls==[True]
  assert any(n=='paused' and f['inflight_operations']['model']==1 for n,f in events)
  from types import SimpleNamespace
  from research_service.native_codex import NativeCodex
  from research_service.native_patents import NativeOPS, OPSConfig
  control.write_text(json.dumps({'seq':3,'paused':False}))
  async with DispatchGate(control,lambda *a,**k:None) as gate:
   rpc_calls=[];handshake=asyncio.Event();codex=NativeCodex();codex.directory=SimpleNamespace(name=directory);codex.dispatch_gate=gate
   async def rpc(method,params):
    rpc_calls.append(method)
    if method=='config/read':return {'config':{}}
    if method=='thread/start':return {'thread':{'id':'thread'}}
    if method=='mcpServerStatus/list':
     control.write_text(json.dumps({'seq':4,'paused':True}));handshake.set();return {'data':[]}
    if method=='turn/start':return {'turn':{'id':'turn'}}
    return {}
   messages=iter([{'method':'item/completed','params':{'item':{'type':'agentMessage','text':'{"text":"saved"}'}}},{'method':'turn/completed','params':{'turn':{'id':'turn','status':'completed'}}}])
   async def receive():return next(messages)
   codex.rpc=rpc;codex.receive=receive
   pending=asyncio.create_task(codex.complete('fixture','question'));await handshake.wait();await asyncio.sleep(.05)
   assert 'turn/start' not in rpc_calls
   control.write_text(json.dumps({'seq':5,'paused':False}));assert await pending=='saved'
   http_calls=[]
   def http_handler(request):http_calls.append(request);return httpx.Response(200,content=b'<root/>')
   ops=NativeOPS(OPSConfig(True,True,True,'fixture','private'),transport=httpx.MockTransport(http_handler))
   async def before(**fields):await gate.wait()
   ops.request_event=before
   control.write_text(json.dumps({'seq':6,'paused':True}))
   pending=asyncio.create_task(ops._request('GET','/3.2/rest-services/published-data/search/biblio',operation='search'))
   await asyncio.sleep(.05);assert not http_calls
   control.write_text(json.dumps({'seq':7,'paused':False}));await pending;assert len(http_calls)==1
  store=Store(str(Path(directory)/'tasks.sqlite3'));spawned=asyncio.Event();envs=[]
  class Input:
   def write(self,data):pass
   async def drain(self):pass
   def close(self):pass
  class Output:
   async def readline(self): await asyncio.Future()
  class Process:
   returncode=0;stdin=Input();stdout=Output()
   async def wait(self): return 0
  async def spawn(*a,**kwargs): envs.append(kwargs['env']);spawned.set();return Process()
  try:
   native=NativeResearch(store,spawn=spawn)
   plan=native.create_plan(NativePlan(query='fixture',outline=['Overview'],sources=['web']))
   task=await native.start(plan['plan_id'],NativeStart(expected_hash=plan['plan_hash'],idempotency_key='a'*32,model='fixture',provider='codex',confirmed=True))
   paused=native.pause(task['task_id']);assert paused['status']=='pausing'
   await spawned.wait();assert native.get(task['task_id'])['status']=='pausing'
   assert json.loads(Path(envs[0]['RESEARCH_NATIVE_CONTROL_FILE']).read_text())['paused'] is True
   resumed=native.resume(task['task_id']);assert resumed['task_id']==task['task_id'] and resumed['control_seq']==2
   await native.cancel(task['task_id']);assert native.get(task['task_id'])['status']=='cancelled'
   stale=native.get(task['task_id']);stale['status']='paused';native.save(stale);native.recover();assert native.get(task['task_id'])['status']=='interrupted'
   try:native.resume(task['task_id'])
   except NativeConflict:pass
   else:raise AssertionError('restart replay allowed')
  finally: store.db.close()
async def _record(target):target.append(True)
if __name__=='__main__':asyncio.run(verify());print('PASS pause lock/inflight/source gate, queued race, same task resume, cancellation and restart interruption; no network')


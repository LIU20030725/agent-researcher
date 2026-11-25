"""Optional bounded local-only soak; DOES NOT launch services. Execute only after root switches UI."""
import asyncio,json,sys,uuid
from datetime import datetime
from pathlib import Path
import httpx
ROOT=Path(__file__).resolve().parents[1];BASE='http://127.0.0.1:8775';LOG=ROOT/'work/audit050-dynamic-soak-fixed.jsonl'
async def main():
 deadline=datetime.fromisoformat(sys.argv[1]) if len(sys.argv)>1 else datetime.now().replace(hour=4,minute=0,second=0,microsecond=0)
 assert datetime.now()<deadline and (deadline-datetime.now()).total_seconds()<4*3600
 manifest=json.loads((ROOT/'work/audit050-dynamic-manifest.json').read_text(encoding='utf-8'))
 async with httpx.AsyncClient(base_url=BASE,trust_env=False,timeout=20,follow_redirects=False) as c:
  async def call(method,path,body=None):
   assert path.startswith(('/api/native/','/audit050/'))
   r=await c.request(method,path,json=body);r.raise_for_status();return r.json()
  async def identity():
   i=await call('GET','/audit050/identity');assert i['marker']=='audit050-dynamic-synthetic-only' and Path(i['database']).resolve()==(ROOT/'work/audit050-dynamic.sqlite3').resolve() and i['real_dispatch_enabled'] is False;return i
  def log(row):
   with LOG.open('a',encoding='utf-8') as f:f.write(json.dumps({'time':datetime.now().isoformat(),'fixture':True,**row},ensure_ascii=False)+'\n')
  await identity()
  item=await call('POST','/api/native/nodes',{'title':'隔离验收050 有界控制竞态','parent_id':manifest['root_id'],'base_task_id':manifest['saved_tasks'][0],'plan':{'query':'隔离验收050 有界控制竞态','outline':['合成控制验证']}})
  node=item['node']['node_id'];draft=item['draft'];active=set();launches={};last=None
  async def launch(d):
   body={'expected_version':d['version'],'expected_hash':d['plan_hash'],'idempotency_key':uuid.uuid4().hex,'model':'audit050-fixture','provider':'codex','confirmed':True}
   t=await call('POST','/api/native/drafts/'+d['draft_id']+'/start',body);same=await call('POST','/api/native/drafts/'+d['draft_id']+'/start',body);assert same['task_id']==t['task_id'];active.add(t['task_id']);launches[t['task_id']]=(d['draft_id'],body);return t['task_id']
  async def get(t):return await call('GET','/api/native/tasks/'+t)
  async def pause(t):
   await call('POST','/api/native/tasks/'+t+'/pause',{})
   for _ in range(40):
    v=await get(t)
    if v['status']=='paused':return v
    await asyncio.sleep(.2)
   raise AssertionError('pause acknowledgment missing')
  async def cancel(t):
   rows=await asyncio.gather(call('POST','/api/native/tasks/'+t+'/cancel',{}),call('POST','/api/native/tasks/'+t+'/cancel',{}));assert all(v['status']=='cancelled' for v in rows)
   i=await identity();assert t not in i['workers'];active.discard(t)
   d,body=launches[t];same=await call('POST','/api/native/drafts/'+d+'/start',body);assert same['task_id']==t and same['status']=='cancelled'
   log({'cancelled':t,'plan_hash':same['plan_hash'],'model_calls':same['model_calls'],'source_calls':same['source_calls'],'worker_processes':i['worker_processes'],'same_key_after_cancel':True})
  run_success=False;rounds_completed=0
  try:
   for index in range(12):
    if datetime.now()>=deadline:break
    if last:
     item=await call('POST','/api/native/nodes/'+node+'/drafts',{'base_task_id':last});draft=item['draft']
    t=await launch(draft);v=await pause(t);counts=(v['model_calls'],v['source_calls'])
    await asyncio.sleep(1);v=await get(t);assert counts==(v['model_calls'],v['source_calls'])
    await call('POST','/api/native/tasks/'+t+'/resume',{});await pause(t);await cancel(t);last=t
    log({'round':index+1,'task':t,'same_key_once':True,'pause_stable':True,'double_cancel_clean':True})
    rounds_completed=index+1
   if datetime.now()<deadline:
    item=await call('POST','/api/native/nodes/'+node+'/drafts',{'base_task_id':last});t=await launch(item['draft']);v=await pause(t);counts=(v['model_calls'],v['source_calls']);log({'long_pause_task':t})
    # Monitor a real paused worker; bounded to 240 checks / at most 4 hours.
    for check in range(240):
     if datetime.now()>=deadline:break
     i=await identity();assert t in i['workers'] and any(p['returncode'] is None for p in i['worker_processes']);v=await get(t);assert v['status']=='paused' and counts==(v['model_calls'],v['source_calls']);log({'pause_check':check,'task':t,'counts':counts})
     await asyncio.sleep(min(60,max(0,(deadline-datetime.now()).total_seconds())))
    await cancel(t)
   run_success=rounds_completed==12
  except BaseException as error:
   log({'run_error':type(error).__name__,'message':str(error)[:500],'rounds_completed':rounds_completed})
   raise
  finally:
   cleaned=False;i=None
   try:
    for t in list(active):await cancel(t)
    i=await identity();assert not i['workers'] and all(p['returncode'] is not None for p in i['worker_processes']);cleaned=True
   except BaseException as error:
    log({'cleanup_error':type(error).__name__,'message':str(error)[:500]})
    raise
   finally:
    log({'run_success':run_success,'cleaned':cleaned,'rounds_completed':rounds_completed,'workers':i['workers'] if i else None,'processes':i['worker_processes'] if i else None})
if __name__=='__main__':asyncio.run(main())

import sys,os,json,asyncio,tempfile,logging
from pathlib import Path
from unittest.mock import patch
sys.path[:0]=[str(Path.cwd()),str(Path.cwd()/'tests')];logging.disable(logging.CRITICAL)
import httpx
from offline_transport_guard import deny_external_network
from research_service.service import ResearchService
from research_service.storage import Store
from research_service.models import ResearchBrief
from research_service.x import X
from research_service.bilibili import SourceError
checks=[];attempts=[]
env={'X_ENABLED':'1','TWITTER_AUTH_TOKEN':'SYNTHETIC_ONLY_TOKEN','TWITTER_CT0':'SYNTHETIC_ONLY_CSRF','X_HELPER_PYTHON':sys.executable}
async def scenario(cap=4,fail_at=None,failure=401,full=False,revision=None):
 with tempfile.TemporaryDirectory(dir='work') as tmp:
  st=Store(str(Path(tmp)/'db'));svc=ResearchService(st);task=st.create(ResearchBrief(query='fixture',sources=['x'],max_source_calls=cap,max_results=1).model_dump());seen=[];pure=[]
  if revision is not None:task['revision_call_limit']=revision;st.save(task)
  def handler(req):
   stored=st.get(task['task_id']);assert stored['calls_reserved']==len(seen)+1 and stored['source_runs'][-1]['status']=='running';seen.append(req.url.path)
   if len(seen)==fail_at:
    if failure=='cancel':raise asyncio.CancelledError()
    if failure=='timeout':raise httpx.ReadTimeout('synthetic secret')
    return httpx.Response(failure,text=env['TWITTER_AUTH_TOKEN'])
   if len(seen)<=2:assert 'cookie' not in req.headers;return httpx.Response(200,text='fixture')
   assert 'cursor' not in json.loads(req.url.params['variables'])
   raw={'rest_id':'123','legacy':{'created_at':'Sat Nov 21 12:00:00 +0000 2026'}}
   return httpx.Response(200,json={'data':{'entries':[{'tweet_results':{'result':raw}},{'cursorType':'Bottom','value':'NEXT_UNUSED'}]}})
  async def helper(self,action,**kw):
   pure.append(action)
   if action=='home':return {'script_url':'https://abs.twimg.com/responsive-web/client-web/ondemand.s.fixture.js'}
   if action=='sign':return {'path':'/i/api/graphql/fixed/'+kw['operation'],'transaction':'fixture','features':{},'bearer':'fixture'}
   return [{'id':'123','text':'offline post body','author':{'screenName':'fixture'},'createdAt':'Sat Nov 21 12:00:00 +0000 2026'} for _ in kw['items']]
  adapter=X(env['TWITTER_AUTH_TOKEN'],env['TWITTER_CT0'],helper_python=sys.executable,transport=httpx.MockTransport(handler));error=None
  with patch.dict(os.environ,env),patch('research_service.service.X.from_env',return_value=adapter),patch.object(X,'_pure',helper),patch('asyncio.create_subprocess_exec',side_effect=AssertionError('no helper/CLI process in transport fixture')):
   try:
    if full:await svc.run(task['task_id']);task=st.get(task['task_id'])
    else:await svc.specialized(task,'x')
   except (SourceError,asyncio.CancelledError) as e:error=getattr(e,'status','cancelled')
  assert st.get(task['task_id'])['calls_reserved']==len(seen)
  assert all(v not in json.dumps(task) for v in [env['TWITTER_AUTH_TOKEN'],env['TWITTER_CT0']])
  st.db.close();st=Store(str(Path(tmp)/'db'));assert st.get(task['task_id'])['calls_reserved']==len(seen);st.db.close()
  return task,seen,error
async def main():
 t,seen,e=await scenario(full=True);assert len(seen)==4 and [r['operation'] for r in t['source_runs']]==['prepare_home','prepare_script','search','fetch'];assert t['documents'][0]['description']=='offline post body' and t['evidence'];assert t['source_runs'][2]['has_next_cursor'] and t['source_runs'][2]['pagination']=='not_followed';assert not t.get('model_run');checks.append('actual service run: home/script/search/detail each reserved before HTTP, source/evidence persisted, no cursor follow, no model')
 for cap in [0,1,2]:
  t,seen,e=await scenario(cap);assert not seen and e=='quota_exhausted'
 t,seen,e=await scenario(3);assert len(seen)==3 and len(t['documents'])==1 and e=='quota_exhausted';checks.append('minimum three remaining calls before setup; three-call budget retains search and refuses detail')
 t,seen,e=await scenario(6,revision=3);assert len(seen)==3 and e=='quota_exhausted';checks.append('revision ceiling cannot borrow unused calls')
 for index in [1,2,3,4]:
  t,seen,e=await scenario(fail_at=index);assert len(seen)==index and e=='auth_required';assert t['source_runs'][-1]['status']=='auth_required'
 checks.append('401 at every stage stops at one request per reservation, no auth fallback or query refresh')
 for failure,status in [('cancel','unknown'),('timeout','timeout'),(429,'rate_limited'),(404,'endpoint_changed'),(302,'unavailable')]:
  t,seen,e=await scenario(fail_at=3,failure=failure);assert len(seen)==3 and t['source_runs'][-1]['status']==status
 checks.append('cancel/timeout/rate limit/endpoint change/redirect retain reservations across reopen; no retry')
with deny_external_network(attempts):
 asyncio.run(main())
 with tempfile.TemporaryDirectory(dir='work') as tmp:
  st=Store(str(Path(tmp)/'db'));svc=ResearchService(st)
  with patch.dict(os.environ,{'X_ENABLED':'0'}),patch('research_service.service.X.from_env',side_effect=AssertionError('credential read')):
   assert svc.x_status()['status']=='unconfigured';t=st.create(ResearchBrief(query='fixture',sources=['x'],max_source_calls=4).model_dump());asyncio.run(svc.run(t['task_id']));assert st.get(t['task_id'])['calls_reserved']==0
  checks.append('disabled default rejects before credential factory/helper/HTTP and reports zero requests')
  for update in [{'TWITTER_AUTH_TOKEN':''},{'TWITTER_CT0':''},{'X_HELPER_PYTHON':'missing-helper.exe'}]:
   with patch.dict(os.environ,{**env,**update}):assert svc.x_status()['status']=='unconfigured'
  with patch.dict(os.environ,env),patch('asyncio.create_subprocess_exec',side_effect=AssertionError('helper execution')):
   status=svc.x_status();assert status['status']=='unverified' and status['experimental'] and status['default_enabled'] is False;assert 'SYNTHETIC' not in json.dumps(status)
  checks.append('status is configuration-only, explicit credentials and existing helper required; no secrets exposed')
  st.db.close()
assert not attempts
Path('work/coding-x-integration.json').write_text(json.dumps(dict(checks=checks,count=len(checks),network_attempts=attempts,real_source_calls=0,real_model_calls=0,credentials='synthetic environment values only'),indent=2),encoding='utf-8');print(len(checks),'X integration groups passed')

"""Frozen service/API/stdio integration, real SQLite and worker, mocked upstream HTTP only."""
import asyncio,hashlib,html,io,json,os,socket,sqlite3,subprocess,sys,time,traceback,uuid,zipfile
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];SNAP=ROOT/'tests/clarification-057-snapshot';RUN=ROOT/'tests/clarification-057-run';RUN.mkdir(exist_ok=True)
def log(event,**kw):
 with (RUN/'events.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(dict(event=event,**kw))+'\n')
def guard():
 connect=socket.socket.connect;resolve=socket.getaddrinfo
 def c(sock,addr):
  if isinstance(addr,tuple) and addr[0] in ('127.0.0.1','::1'):return connect(sock,addr)
  log('blocked_external');raise RuntimeError('external denied')
 def r(host,*args,**kw):
  if host in ('127.0.0.1','localhost','::1',None):return resolve(host,*args,**kw)
  log('blocked_external');raise RuntimeError('external DNS denied')
 socket.socket.connect=c;socket.getaddrinfo=r

def child(mode,port):
 for k in list(os.environ):
  if any(x in k for x in ['API_KEY','ACCESS_TOKEN','PROXY','MODEL_CONFIG','LOCAL_ROOTS']):os.environ.pop(k,None)
 os.environ['RESEARCH_DB']=str(RUN/('disabled.sqlite' if mode=='disabled' else 'service.sqlite'));sys.path.insert(0,str(SNAP));guard()
 os.environ.pop('X_ENABLED',None);os.environ.pop('TWITTER_AUTH_TOKEN',None);os.environ.pop('TWITTER_CT0',None);os.environ.pop('X_HELPER_PYTHON',None)
 if mode=='server':os.environ.update(X_ENABLED='1',TWITTER_AUTH_TOKEN='SYNTHETIC_AUTH',TWITTER_CT0='SYNTHETIC_CT0',X_HELPER_PYTHON=sys.executable)
 if mode=='stdio':
  from research_service import mcp_server as m
  m.BASE='http://127.0.0.1:'+port;m.mcp.run();return
 import httpx,uvicorn
 from research_service import app as appmod
 from research_service.x import X
 if mode=='disabled':
  def forbidden_factory():log('forbidden_credential_factory');raise AssertionError('disabled must not inspect credentials')
  X.from_env=staticmethod(forbidden_factory)
  from research_service.models import ResearchBrief
  async def probe():
   assert appmod.service.x_status()['status']=='unconfigured'
   t=appmod.service.create(ResearchBrief(query='disabled X',sources=['x'],max_source_calls=4,generate_report=False));await appmod.service.workers[t['task_id']]
   t=appmod.store.get(t['task_id']);assert t['calls_reserved']==0 and t['source_runs'][0]['status']=='unconfigured'
   (RUN/'disabled.json').write_text(json.dumps(t),encoding='utf-8')
  asyncio.run(probe());return
 original=X.from_env;counter=0
 def factory():
  nonlocal counter
  adapter=original();counter+=1;instance=counter
  async def handler(req):
   with sqlite3.connect(RUN/'service.sqlite') as db:rows=[json.loads(x[0]) for x in db.execute('select data from tasks')]
   active=[t for t in rows if t['status']=='running' and any(r.get('status')=='running' for r in t['source_runs'])];assert len(active)==1
   t=active[0];r=t['source_runs'][-1];assert r['provider_requests']==1 and r['status']=='running';assert t['calls_reserved']==sum(x.get('provider_requests',0) or 0 for x in t['source_runs'])
   query=r['query'];log('mock_GET',instance=instance,task_id=t['task_id'],operation=r['operation'],calls_reserved=t['calls_reserved'],query=query,url=str(req.url),method=req.method,backend=r['backend_version'],reservation_persisted=True)
   if query.startswith('fail401-') and r['operation']==query.split('-')[1].split()[0]:return httpx.Response(401)
   if 'hang' in query:await asyncio.Event().wait()
   if 'timeout' in query:raise httpx.ReadTimeout('synthetic timeout')
   if 'blocked' in query:return httpx.Response(403,text='blocked')
   if r['operation'] in ('prepare_home','prepare_script'):return httpx.Response(200,text='synthetic preparation')
   params=json.loads(req.url.params['variables']);assert 'cursor' not in params
   raw=dict(rest_id='123456',legacy=dict(full_text='Synthetic retained X post body',created_at='Mon Jan 01 00:00:00 +0000 2024'))
   return httpx.Response(200,json={'data':{'entries':[{'tweet_results':{'result':raw}},{'cursorType':'Bottom','value':'DO_NOT_FOLLOW'}]}})
  async def pure(action,**payload):
   log('pure_stub',instance=instance,action=action)
   if action=='home':return {'script_url':'https://abs.twimg.com/responsive-web/client-web/ondemand.s.synthetic.js'}
   if action=='sign':return dict(path='/i/api/graphql/synthetic/'+payload['operation'],bearer='SYNTHETIC_BEARER',transaction='synthetic',features={})
   if action=='parse':return [dict(id=r['rest_id'],text=r['legacy']['full_text'],author={'screenName':'synthetic'},createdAt=r['legacy']['created_at']) for r in payload['items']]
   raise AssertionError(action)
  adapter._transport=httpx.MockTransport(handler);adapter._pure=pure
  return adapter
 # Only inject transport into real adapter; all service run/invoke/storage paths unchanged.
 X.from_env=staticmethod(factory)
 async def forbidden(*a,**kw):log('forbidden_model');raise AssertionError('model not permitted')
 import research_service.service as service
 service.synthesize=forbidden
 uvicorn.run(appmod.app,host='127.0.0.1',port=int(port),log_level='error')

checks=[];obs={};base=''
def request(path,data=None):
 from urllib.request import Request,build_opener,ProxyHandler
 with build_opener(ProxyHandler({})).open(Request(base+path,data=None if data is None else json.dumps(data).encode(),headers={'Content-Type':'application/json'}),timeout=10) as r:return json.load(r)
def events():return [json.loads(x) for x in (RUN/'events.jsonl').read_text().splitlines()] if (RUN/'events.jsonl').exists() else []
def done(id):
 for _ in range(200):
  t=request('/api/research/'+id)
  if t['status'] not in ('running','queued'):return t
  time.sleep(.025)
 raise AssertionError('worker timeout')
def create(query='normal',budget=4,backend=None):
 payload=dict(query=query,sources=['x'],max_source_calls=budget,max_results=1,generate_report=False,hard_conditions=['Video content proves claim'],source_queries={'x':query+' source'})
 return request('/api/research',payload)
def check(name,fn):
 try:fn();checks.append(dict(name=name,status='pass'))
 except Exception as e:checks.append(dict(name=name,status='fail',error=str(e),traceback=traceback.format_exc()))
def api_cases():
 global success
 before=len(events());status=request('/api/sources')['x'];assert len(events())==before and status['default_enabled']==False and status['status']=='unverified'
 success=done(create()['task_id']);assert success['calls_reserved']==4 and len(success['documents'])==1
 d=success['documents'][0];assert d['read_depth']=='post_text' and d['media_status']=='not_read' and d['description']=='Synthetic retained X post body'
 assert all(r['status']=='success' for r in success['source_runs']);assert all(c['status']=='unknown' for row in success['assessments'] for c in row['conditions'])
 rows=[e for e in events() if e.get('task_id')==success['task_id']];assert len(rows)==4 and len({r['instance'] for r in rows})==1;assert all(e['reservation_persisted'] for e in rows)
 obs['success']=success
 check('budgets0to2 send zero requests budget3 retains search refuses detail no cursor follow',budgets)
 check('disabled default before credential factory helper HTTP',official)
 check('401 at each of four stages plus timeout403cancel retain reservations no retry',failures)
 check('revision cannot borrow old unused budget and preserves backend/history',revision)

def budgets():
 for n in (0,1,2,3):
  t=done(create('budget'+str(n),n)['task_id']);ev=[e for e in events() if e.get('task_id')==t['task_id']];used=3 if n==3 else 0
  assert t['calls_reserved']==used and len(ev)==used and len(t['documents'])==(1 if n==3 else 0)
  assert any(r['status']=='quota_exhausted' for r in t['source_runs'])
  if n==3:assert t['source_runs'][2]['has_next_cursor'] and t['source_runs'][2]['pagination']=='not_followed'
def official():
 t=json.loads((RUN/'disabled.json').read_text(encoding='utf-8'));assert t['calls_reserved']==0 and t['source_runs'][0]['status']=='unconfigured';assert not any(e['event']=='forbidden_credential_factory' for e in events())
def failures():
 for stage,n in [('prepare_home',1),('prepare_script',2),('search',3),('fetch',4)]:
  t=done(create('fail401-'+stage)['task_id']);assert t['calls_reserved']==n and t['source_runs'][-1]['status']=='auth_required'
 for q in ('timeout','blocked'):
  t=done(create(q)['task_id']);assert t['calls_reserved']==1 and t['source_runs'][0]['status']!='success'
 t=create('hang');id=t['task_id']
 for _ in range(100):
  if any(e.get('task_id')==id for e in events()):break
  time.sleep(.02)
 request('/api/research/'+id+'/cancel',{});t=done(id);assert t['calls_reserved']==1 and t['source_runs'][0]['status']=='unknown'
 obs['cancelled']=t

def revision():
 t=done(create('revision',8)['task_id']);assert t['calls_reserved']==4
 t=request('/api/research/'+t['task_id']+'/revise',dict(hard_conditions=['second'],supplemental_queries={'x':'revision second'},additional_source_calls=2));t=done(t['task_id'])
 assert t['calls_reserved']==4 and t['revision_call_limit']==6 and any(r['status']=='quota_exhausted' for r in t['source_runs'])
 assert len([e for e in events() if e.get('task_id')==t['task_id']])==4
 obs['revision']=dict(calls_reserved=t['calls_reserved'],revision_call_limit=t['revision_call_limit'],max_source_calls=t['brief']['max_source_calls'])

async def stdio(port):
 from mcp import ClientSession,StdioServerParameters
 from mcp.client.stdio import stdio_client
 params=StdioServerParameters(command=sys.executable,args=[str(Path(__file__).resolve()),'stdio',str(port)],cwd=str(SNAP),env={**os.environ,'PYTHONUTF8':'1'})
 with (RUN/'stdio.stderr').open('w') as err:
  async with stdio_client(params,errlog=err) as (r,w):
   async with ClientSession(r,w) as s:
    await s.initialize();ts=await s.list_tools();assert any(t.name=='create_research' for t in ts.tools)
    result=await s.call_tool('create_research',dict(query='stdio X',sources=['x'],max_source_calls=4,max_results=1,generate_report=False));assert not result.isError
    t=json.loads(next(c.text for c in result.content if c.type=='text'));t=await asyncio.to_thread(done,t['task_id']);assert t['calls_reserved']==4 and t['documents'][0]['read_depth']=='post_text';obs['stdio_task']=t['task_id']

if __name__=='__main__':
 if len(sys.argv)>1:child(sys.argv[1],sys.argv[2]);sys.exit()
 with zipfile.ZipFile(io.BytesIO(subprocess.check_output(['git','archive','--format=zip','1a1fafa','research_service'],cwd=ROOT))) as z:z.extractall(SNAP)
 for name in ['service.sqlite','disabled.sqlite','events.jsonl']:
  p=RUN/name
  if p.exists():p.unlink()
 sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1];sock.close();assert port not in (8765,8766);base='http://127.0.0.1:'+str(port)
 subprocess.run([sys.executable,str(Path(__file__).resolve()),'disabled','0'],check=True,cwd=ROOT)
 err=(RUN/'server.stderr').open('w');proc=subprocess.Popen([sys.executable,str(Path(__file__).resolve()),'server',str(port)],stdout=err,stderr=err)
 try:
  for _ in range(200):
   try:obs['health']=request('/health');break
   except Exception:
    if proc.poll() is not None:raise AssertionError((RUN/'server.stderr').read_text())
    time.sleep(.05)
  check('actual API service worker four stages reservations post text unknown',api_cases)
  check('actual MCP subprocess stdio to same HTTP API runs explicit X source',lambda:asyncio.run(stdio(port)))
 finally:proc.terminate();proc.wait(timeout=15);err.close()
 def reopened():
  with sqlite3.connect(RUN/'service.sqlite') as db:
   rows=[json.loads(x[0]) for x in db.execute('select data from tasks')];quotas=list(db.execute('select * from quota'))
  for t in rows:assert t['calls_reserved']==len([e for e in events() if e.get('task_id')==t['task_id']])
  assert not quotas;assert not [e for e in events() if e['event'] in ('blocked_external','forbidden_model','forbidden_credential_factory')]
  instances={}
  for e in events():
   if e['event']=='mock_GET':instances.setdefault(e['instance'],set()).add(e['task_id'])
  assert all(len(v)==1 for v in instances.values());obs['reopened_tasks']=len(rows);obs['events']=events()
 check('after server shutdown reopen counts same no official quota no cross-task adapter cache no external/model',reopened)
 d=dict(iteration=57,freeze='1a1fafa',checks=checks,observations=obs,hashes={str(p.relative_to(SNAP)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (SNAP/'research_service').glob('*.py')},limits=['Actual Uvicorn lifespan/API/service workers/SQLite and actual subprocess MCP. HTTP and pure-helper responses mocked; no real helper subprocess/live/model.','Loopback-only socket/DNS guard; no production8765/8766 or database access.','No UI, host-installed plugin, actual pure-helper subprocess or real X authorization validation; synthetic credentials and pure helper responses only.'])
 s=json.dumps(d,ensure_ascii=False,indent=2);(ROOT/'reports/testing-057-evidence.json').write_text(s,encoding='utf-8');(ROOT/'reports/testing-057.html').write_text('<!doctype html><meta charset="utf-8"><h1>057 X 默认禁用与集成独立离线验收</h1><p>固定1a1fafa。复现 python tests/testing_x_integration_057.py。预期/实际：各组名称列明边界，结果与持久化请求证据如下。实际服务与MCP，来源HTTP仅模拟。</p><pre>'+html.escape(s)+'</pre>',encoding='utf-8');(ROOT/'coordination/testing-status.json').write_text(s,encoding='utf-8');sys.stdout.reconfigure(encoding='utf-8');print(json.dumps(checks,ensure_ascii=False,indent=2))

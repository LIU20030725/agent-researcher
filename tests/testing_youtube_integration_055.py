"""Frozen service/API/stdio integration, real SQLite and worker, mocked upstream HTTP only."""
import asyncio,hashlib,html,io,json,os,socket,sqlite3,subprocess,sys,time,traceback,uuid,zipfile
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];SNAP=ROOT/'tests/clarification-055-snapshot';RUN=ROOT/'tests/clarification-055-run';RUN.mkdir(exist_ok=True)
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
 os.environ['RESEARCH_DB']=str(RUN/'service.sqlite');sys.path.insert(0,str(SNAP));guard()
 if mode=='stdio':
  from research_service import mcp_server as m
  m.BASE='http://127.0.0.1:'+port;m.mcp.run();return
 import httpx,uvicorn
 from research_service import app as appmod
 from research_service.youtube_public import YouTubePublic
 samples=next(json.loads(x)['sample'] for x in (ROOT/'reports/youtube-keyless-audit-002-search.jsonl').read_text(encoding='utf-8').splitlines() if json.loads(x).get('stage')=='site_video_results')
 metadata=next(json.loads(x)['fields'] for x in (ROOT/'reports/youtube-keyless-audit-002-oembed.jsonl').read_text(encoding='utf-8').splitlines() if json.loads(x).get('stage')=='metadata')
 original=YouTubePublic.from_env;counter=0
 def factory():
  nonlocal counter
  adapter=original();counter+=1;instance=counter
  async def handler(req):
   with sqlite3.connect(RUN/'service.sqlite') as db:rows=[json.loads(x[0]) for x in db.execute('select data from tasks')]
   active=[t for t in rows if t['status']=='running' and any(r.get('status')=='running' for r in t['source_runs'])];assert len(active)==1
   t=active[0];r=t['source_runs'][-1];assert r['provider_requests']==1 and r['status']=='running';assert t['calls_reserved']==sum(x.get('provider_requests',0) or 0 for x in t['source_runs'])
   query=r['query'];log('mock_GET',instance=instance,task_id=t['task_id'],operation=r['operation'],calls_reserved=t['calls_reserved'],query=query,url=str(req.url),method=req.method,backend=r['backend_version'],reservation_persisted=True)
   if 'hang' in query:await asyncio.Event().wait()
   if 'timeout' in query:raise httpx.ReadTimeout('synthetic timeout')
   if 'blocked' in query:return httpx.Response(403,text='blocked')
   if req.url.path=='/results':return httpx.Response(200,text='<script>var ytInitialData = '+json.dumps({'contents':{'results':[{'videoRenderer':samples[0]}]}})+';</script>')
   return httpx.Response(200,json=metadata)
  adapter._transport=httpx.MockTransport(handler)
  return adapter
 # Only inject transport into real adapter; all service run/invoke/storage paths unchanged.
 YouTubePublic.from_env=staticmethod(factory)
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
def create(query='normal',budget=2,backend='public'):
 payload=dict(query=query,sources=['youtube'],max_source_calls=budget,max_results=1,generate_report=False,hard_conditions=['Video content proves claim'],source_queries={'youtube':query+' source'})
 if backend is not None:payload['youtube_backend']=backend
 return request('/api/research',payload)
def check(name,fn):
 try:fn();checks.append(dict(name=name,status='pass'))
 except Exception as e:checks.append(dict(name=name,status='fail',error=str(e),traceback=traceback.format_exc()))
def api_cases():
 global success
 before=len(events());status=request('/api/sources')['youtube'];assert len(events())==before and status['default_backend']=='official' and status['backends']['public']['status']=='unverified'
 success=done(create()['task_id']);assert success['calls_reserved']==2 and len(success['documents'])==1
 d=success['documents'][0];assert d['read_depth']=='metadata' and d['subtitle_status']=='not_requested' and d['description']==''
 assert all(r['status']=='success' for r in success['source_runs']);assert all(c['status']=='unknown' for row in success['assessments'] for c in row['conditions'])
 rows=[e for e in events() if e.get('task_id')==success['task_id']];assert len(rows)==2 and rows[0]['instance']==rows[1]['instance'];assert all(e['reservation_persisted'] for e in rows)
 obs['success']=success
 check('zero budget persists zero outbound and one budget retains metadata refuses detail',budgets)
 check('official default no fallback and invalid API backend422',official)
 check('timeout block and cancellation retain reservation and never retry',failures)
 check('revision cannot borrow old unused budget and preserves backend/history',revision)

def budgets():
 for n in (0,1):
  t=done(create('budget'+str(n),n)['task_id']);ev=[e for e in events() if e.get('task_id')==t['task_id']];assert t['calls_reserved']==n and len(ev)==n;assert len(t['documents'])==n;assert any(r['status']=='quota_exhausted' for r in t['source_runs'])
  assert t['brief']['youtube_backend']=='public'
def official():
 from urllib.error import HTTPError
 t=done(create('official',2,None)['task_id']);assert t['brief']['youtube_backend']=='official' and t['calls_reserved']==0;assert any(r['status']=='unconfigured' for r in t['source_runs']);assert not [e for e in events() if e.get('task_id')==t['task_id']]
 try:create(backend='automatic');raise AssertionError('invalid accepted')
 except HTTPError as e:assert e.code==422

def failures():
 for q in ('timeout','blocked'):
  t=done(create(q)['task_id']);assert t['calls_reserved']==1 and len([e for e in events() if e.get('task_id')==t['task_id']])==1;assert t['source_runs'][0]['status']!='success'
 t=create('hang');id=t['task_id']
 for _ in range(100):
  if any(e.get('task_id')==id for e in events()):break
  time.sleep(.02)
 t=request('/api/research/'+id+'/cancel',{});t=done(id);assert t['calls_reserved']==1 and t['source_runs'][0]['status']=='unknown'
 obs['cancelled']=t

def revision():
 t=done(create('revision',6)['task_id']);assert t['calls_reserved']==2
 t=request('/api/research/'+t['task_id']+'/revise',dict(hard_conditions=['second'],supplemental_queries={'youtube':'revision second'},additional_source_calls=1));t=done(t['task_id'])
 assert t['calls_reserved']==3 and t['brief']['youtube_backend']=='public' and t['revision_call_limit']==3
 assert len([e for e in events() if e.get('task_id')==t['task_id']])==3
 assert sum(r.get('provider_requests',0) or 0 for r in t['revisions'][0]['source_runs'])==2 and t['revisions'][0]['brief']['youtube_backend']=='public'
 obs['revision']=dict(calls_reserved=t['calls_reserved'],revision_call_limit=t['revision_call_limit'],max_source_calls=t['brief']['max_source_calls'])

async def stdio(port):
 from mcp import ClientSession,StdioServerParameters
 from mcp.client.stdio import stdio_client
 params=StdioServerParameters(command=sys.executable,args=[str(Path(__file__).resolve()),'stdio',str(port)],cwd=str(SNAP),env={**os.environ,'PYTHONUTF8':'1'})
 with (RUN/'stdio.stderr').open('w') as err:
  async with stdio_client(params,errlog=err) as (r,w):
   async with ClientSession(r,w) as s:
    await s.initialize();ts=await s.list_tools();schema=next(t.inputSchema for t in ts.tools if t.name=='create_research');assert schema['properties']['youtube_backend']['default']=='official'
    result=await s.call_tool('create_research',dict(query='stdio public',sources=['youtube'],youtube_backend='public',max_source_calls=2,max_results=1,generate_report=False));assert not result.isError
    t=json.loads(next(c.text for c in result.content if c.type=='text'));t=await asyncio.to_thread(done,t['task_id']);assert t['calls_reserved']==2 and t['brief']['youtube_backend']=='public';obs['stdio_task']=t['task_id']
    result=await s.call_tool('create_research',dict(query='stdio official',sources=['youtube'],max_source_calls=2));assert not result.isError;t=json.loads(next(c.text for c in result.content if c.type=='text'));t=await asyncio.to_thread(done,t['task_id']);assert t['calls_reserved']==0 and t['brief']['youtube_backend']=='official'

if __name__=='__main__':
 if len(sys.argv)>1:child(sys.argv[1],sys.argv[2]);sys.exit()
 with zipfile.ZipFile(io.BytesIO(subprocess.check_output(['git','archive','--format=zip','5cc203d','research_service'],cwd=ROOT))) as z:z.extractall(SNAP)
 for name in ['service.sqlite','events.jsonl']:
  p=RUN/name
  if p.exists():p.unlink()
 sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1];sock.close();assert port not in (8765,8766);base='http://127.0.0.1:'+str(port)
 err=(RUN/'server.stderr').open('w');proc=subprocess.Popen([sys.executable,str(Path(__file__).resolve()),'server',str(port)],stdout=err,stderr=err)
 try:
  for _ in range(200):
   try:obs['health']=request('/health');break
   except Exception:
    if proc.poll() is not None:raise AssertionError((RUN/'server.stderr').read_text())
    time.sleep(.05)
  check('actual API service worker search detail persisted reservations metadata unknown',api_cases)
  check('actual MCP subprocess stdio to same HTTP API preserves public and official defaults',lambda:asyncio.run(stdio(port)))
 finally:proc.terminate();proc.wait(timeout=15);err.close()
 def reopened():
  with sqlite3.connect(RUN/'service.sqlite') as db:
   rows=[json.loads(x[0]) for x in db.execute('select data from tasks')];quotas=list(db.execute('select * from quota'))
  for t in rows:assert t['calls_reserved']==len([e for e in events() if e.get('task_id')==t['task_id']])
  assert not quotas;assert not [e for e in events() if e['event'] in ('blocked_external','forbidden_model')]
  instances={}
  for e in events():
   if e['event']=='mock_GET':instances.setdefault(e['instance'],set()).add(e['task_id'])
  assert all(len(v)==1 for v in instances.values());obs['reopened_tasks']=len(rows);obs['events']=events()
 check('after server shutdown reopen counts same no official quota no cross-task adapter cache no external/model',reopened)
 d=dict(iteration=55,freeze='5cc203d',checks=checks,observations=obs,hashes={str(p.relative_to(SNAP)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (SNAP/'research_service').glob('*.py')},limits=['Actual Uvicorn lifespan/API/service workers/SQLite and actual subprocess MCP. Only public adapter transport replaced; saved002 metadata fields in synthetic search wrapper, no live source/model.','Loopback-only socket/DNS guard; no production8765/8766 or database access.','No UI or host-installed plugin validation in this batch; no semantic video content claim.'])
 s=json.dumps(d,ensure_ascii=False,indent=2);(ROOT/'reports/testing-055-evidence.json').write_text(s,encoding='utf-8');(ROOT/'reports/testing-055.html').write_text('<!doctype html><meta charset="utf-8"><h1>055 YouTube public 集成独立离线验收</h1><p>固定5cc203d。复现 python tests/testing_youtube_integration_055.py。预期/实际：各组名称列明边界，结果与持久化请求证据如下。实际服务与MCP，来源HTTP仅模拟。</p><pre>'+html.escape(s)+'</pre>',encoding='utf-8');(ROOT/'coordination/testing-status.json').write_text(s,encoding='utf-8');sys.stdout.reconfigure(encoding='utf-8');print(json.dumps(checks,ensure_ascii=False,indent=2))

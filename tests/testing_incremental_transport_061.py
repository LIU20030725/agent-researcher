"""Frozen service/API/stdio integration, real SQLite and worker, mocked upstream HTTP only."""
import asyncio,hashlib,html,io,json,os,socket,sqlite3,subprocess,sys,time,traceback,uuid,zipfile
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];SNAP=ROOT/'tests/clarification-061-snapshot';RUN=ROOT/'tests/clarification-061-run';RUN.mkdir(exist_ok=True)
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
 async def handler(req):
  with sqlite3.connect(RUN/'service.sqlite') as db:rows=[json.loads(r[0]) for r in db.execute('select data from tasks')]
  t=next(t for t in rows if t['status']=='running');r=t['source_runs'][-1];assert r['status']=='running';log('mock_GET',url=str(req.url),task_id=t['task_id'],revision=t['revision_id'],calls_reserved=t['calls_reserved'])
  return httpx.Response(200,text='<html><head><title>Offline fixture</title></head><body><p>Retained body '+str(req.url)+'</p></body></html>',headers={'Content-Type':'text/html'})
 async def single(url,**kw):
  async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:r=await c.get(url)
  return r.status_code,dict(r.headers),r.content
 appmod.service.web._single=single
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
  if t['status'] not in ('queued','running'):return t
  time.sleep(.02)
 raise AssertionError('timeout')
def check(name,fn):
 try:fn();checks.append(dict(name=name,status='pass'))
 except Exception as e:checks.append(dict(name=name,status='fail',error=str(e),traceback=traceback.format_exc()))
async def stdio(port):
 from mcp import ClientSession,StdioServerParameters
 from mcp.client.stdio import stdio_client
 params=StdioServerParameters(command=sys.executable,args=[str(Path(__file__).resolve()),'stdio',str(port)],cwd=str(SNAP),env={**os.environ,'PYTHONUTF8':'1'})
 with (RUN/'stdio.stderr').open('w') as err:
  async with stdio_client(params,errlog=err) as (r,w):
   async with ClientSession(r,w) as s:
    await s.initialize();ts=await s.list_tools()
    for name in ['revise_research','resume_research']:assert 'additional_source_urls' in next(t.inputSchema for t in ts.tools if t.name==name)['properties']
    async def call(name,args):
     result=await s.call_tool(name,args);assert not result.isError,result;return json.loads(next(c.text for c in result.content if c.type=='text'))
    t=await call('create_research',dict(query='MCP URLs',sources=['web'],source_urls=['https://example.com/A'],max_source_calls=1,generate_report=False));t=await asyncio.to_thread(done,t['task_id']);oldreport=t['report']
    t=await call('revise_research',dict(task_id=t['task_id'],hard_conditions=[],additional_source_urls=['https://example.com/B','https://example.com/C'],additional_source_calls=1));t=await asyncio.to_thread(done,t['task_id']);assert [e['status'] for e in t['url_ingestion']]==['success','pending'] and t['report']==oldreport
    t=await call('resume_research',dict(task_id=t['task_id'],additional_source_calls=1));t=await asyncio.to_thread(done,t['task_id']);assert t['calls_reserved']==3 and all(e['status']=='success' for e in t['url_ingestion'])
    assert [e['url'] for e in events() if e.get('task_id')==t['task_id']]==['https://example.com/A','https://example.com/B','https://example.com/C'];obs['stdio']=t
def legacy():
 seeds=json.loads((RUN/'legacy.json').read_text(encoding='utf-8'))
 for item in seeds:
  d=item['draft'];id=d['draft_id'];current=request('/api/clarifications/'+id);assert current['brief_hash']==d['brief_hash'] and current['brief']==d['brief']
  hist=request('/api/clarifications/'+id+'?version=1');assert hist['brief']==d['brief'] and hist['brief_hash']==d['brief_hash']
  if item.get('launch'):
   t=request('/api/research/'+item['launch']['task_id']);assert t['calls_reserved']==0 and t['brief']==d['brief'];assert current['launch_state']=='materialized'
  else:
   req=dict(expected_version=d['version'],brief_hash=d['brief_hash'],idempotency_key='legacy-'+id,basis='clear_original_request',evidence=dict(channel='host_attested',reference='synthetic',user_text=d['raw_request']))
   first=request('/api/clarifications/'+id+'/start',req);second=request('/api/clarifications/'+id+'/start',req);assert first['task_id']==second['task_id'] and first['new_dispatch_claim'] and not second['new_dispatch_claim']
   t=done(first['task_id']);assert t['brief']==d['brief'] and t['calls_reserved']==0 and t['clarification']['brief_hash']==d['brief_hash']
  assert 'patents_backend' not in t['brief'] and ('youtube_backend' in t['brief'])==(item['freeze']=='5cc203d')
 with sqlite3.connect(RUN/'service.sqlite') as db:
  for item in seeds:
   raw=db.execute('select data from clarification_versions where id=? and version=1',(item['draft']['draft_id'],)).fetchone()[0];assert raw==item['immutable_bytes']

 obs['legacy_briefs']='Both old frozen ready/prepared versions preserve exact briefs/hash/immutable bytes'

if __name__=='__main__':
 if len(sys.argv)>1:child(sys.argv[1],sys.argv[2]);sys.exit()
 with zipfile.ZipFile(io.BytesIO(subprocess.check_output(['git','archive','--format=zip','60b96c1','research_service'],cwd=ROOT))) as z:z.extractall(SNAP)
 with zipfile.ZipFile(io.BytesIO(subprocess.check_output(['git','-C','upstream','archive','--format=zip','ddd4db36208d9c8e49f3b2436efda97baecb5433','frontend','gpt_researcher/scraper/utils.py'],cwd=ROOT))) as z:z.extractall(SNAP/'upstream')
 for name in ['service.sqlite','events.jsonl']:
  p=RUN/name
  if p.exists():p.unlink()
 subprocess.run([sys.executable,str(ROOT/'tests/testing_legacy_briefs_061.py')],check=True,cwd=ROOT)
 sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1];sock.close();assert port not in (8765,8766);base='http://127.0.0.1:'+str(port)
 err=(RUN/'server.stderr').open('w');proc=subprocess.Popen([sys.executable,str(Path(__file__).resolve()),'server',str(port)],stdout=err,stderr=err)
 try:
  for _ in range(200):
   try:obs['health']=request('/health');break
   except Exception:
    if proc.poll() is not None:raise AssertionError((RUN/'server.stderr').read_text())
    time.sleep(.05)
  check('actual old48185c8 and5cc203d signed ready start prepared recovery immutable bytes',legacy)
  check('actual MCP stdio revise B and C budget1 then resume only C',lambda:asyncio.run(stdio(port)))
  ui=done(request('/api/research',dict(query='UI URL fixture',sources=['web'],source_urls=['https://example.com/ui-A'],max_source_calls=1,generate_report=False))['task_id'])
  p=subprocess.run(['node',str(ROOT/'tests/testing_incremental_ui_061.cjs'),base,ui['task_id']],cwd=ROOT,capture_output=True,text=True,encoding='utf-8',timeout=100)
  obs['browser_exit']=p.returncode;obs['browser_stderr']=p.stderr
  if (ROOT/'reports/testing-061-ui.json').exists():
   b=json.loads((ROOT/'reports/testing-061-ui.json').read_text(encoding='utf-8'));checks.extend(b['checks']);obs['browser']=b
  else:checks.append(dict(name='browser completion',status='fail',error=p.stderr))
  final=done(ui['task_id']);obs['ui_server_final']=dict(url_ingestion=final.get('url_ingestion'),calls_reserved=final['calls_reserved'],report_unchanged=final['report']==ui['report']);assert final['report']==ui['report']
  obs['events']=events();assert not any(e['event'] in ('blocked_external','forbidden_model') for e in events())
 finally:proc.terminate();proc.wait(timeout=15);err.close()
 d=dict(iteration=61,freeze='60b96c1',checks=checks,observations=obs,limits=['Actual isolated Uvicorn API SQLite service and stdio MCP; only Web _single responds through MockTransport.','Actual original pinned HTML/scripts and frozen extension. Browser POST strict exact-origin proxy maps Origin solely for isolated random-port app origin check.','No live/model/mainservice. Backend060 excerpt dedup P2 remains open regardless of these checks.'])
 s=json.dumps(d,ensure_ascii=False,indent=2);(ROOT/'reports/testing-061-evidence.json').write_text(s,encoding='utf-8');(ROOT/'reports/testing-061.html').write_text('<!doctype html><meta charset="utf-8"><h1>061 增量URL MCP UI旧草稿独立检查</h1><p>固定60b96c1。复现 python tests/testing_incremental_transport_061.py。后端060的excerpt去重P2保留。</p><pre>'+html.escape(s)+'</pre>',encoding='utf-8');(ROOT/'coordination/testing-status.json').write_text(s,encoding='utf-8');sys.stdout.reconfigure(encoding='utf-8');print(json.dumps(checks,ensure_ascii=False,indent=2))

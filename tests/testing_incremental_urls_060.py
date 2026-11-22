"""Minimal fixed snapshot reproduction: selected URL additions via revision/resume."""
import asyncio,hashlib,html,io,json,os,sqlite3,subprocess,sys,zipfile
from pathlib import Path
import httpx
from offline_transport_guard import deny_external_network
ROOT=Path(__file__).resolve().parents[1];SNAP=ROOT/'tests/clarification-060-snapshot';SNAP.mkdir(exist_ok=True)
with zipfile.ZipFile(io.BytesIO(subprocess.check_output(['git','archive','--format=zip','60b96c1','research_service'],cwd=ROOT))) as z:z.extractall(SNAP)
p=SNAP/'upstream/gpt_researcher/scraper/utils.py';p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(subprocess.check_output(['git','-C','upstream','show','ddd4db36208d9c8e49f3b2436efda97baecb5433:gpt_researcher/scraper/utils.py'],cwd=ROOT))
for k in list(os.environ):
 if any(x in k for x in ['API_KEY','ACCESS_TOKEN','PROXY','MODEL_CONFIG','LOCAL_ROOTS']):os.environ.pop(k,None)
db=SNAP/'isolated.sqlite'
if db.exists():db.unlink()
os.environ['RESEARCH_DB']=str(db);sys.path.insert(0,str(SNAP))
from research_service import app as m
from research_service.models import Revision,Resume
A='https://example.com/old-a';B='https://example.com/new-b';calls=[];obs={};attempts=[];checks=[];modes={};entered=asyncio.Event()
async def upstream(req):
 global entered
 with sqlite3.connect(db) as c:tasks=[json.loads(x[0]) for x in c.execute('select data from tasks')]
 t=next(t for t in tasks if t['status']=='running');assert t['source_runs'][-1]['status']=='running'
 if t.get('url_ingestion_revision')==t['revision_id']:
  run=t['source_runs'][-1];entry=next(e for e in t['url_ingestion'] if e['url']==str(req.url));assert run['requested_url']==str(req.url) and entry['attempts'][-1]['status']=='running'
 calls.append(dict(url=str(req.url),task_id=t['task_id'],revision=t['revision_id'],calls_reserved=t['calls_reserved'],operation=t['source_runs'][-1]['operation'],query=t['source_runs'][-1]['query']))
 mode=modes.get(str(req.url),'ok')
 if mode=='hang':entered.set();await asyncio.Event().wait()
 if mode=='fail':return httpx.Response(503)
 if mode=='long':return httpx.Response(200,text='X'*31000,headers={'Content-Type':'text/plain'})
 return httpx.Response(200,text='<html><head><title>Fixture '+req.url.path+'</title></head><body><p>Saved synthetic text at '+str(req.url)+'</p></body></html>',headers={'Content-Type':'text/html; charset=utf-8'})
async def single(url,**kw):
 async with httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as c:r=await c.get(url)
 return r.status_code,dict(r.headers),r.content
m.service.web._single=single
async def forbidden(*a,**k):raise AssertionError('model not authorized')
import research_service.service as service_module
service_module.synthesize=forbidden

import copy,traceback
from research_service.storage import Store
from research_service.service import ResearchService
async def check(name,fn):
 try:await fn();checks.append(dict(name=name,status='pass'))
 except Exception as e:checks.append(dict(name=name,status='fail',severity='P2',error=str(e),traceback=traceback.format_exc()))
async def main():
 async with m.app.router.lifespan_context(m.app),httpx.AsyncClient(transport=httpx.ASGITransport(app=m.app),base_url='http://testserver') as c:
  async def post(path,data,status=(200,202)):
   r=await c.post(path,json=data);assert r.status_code in status,(r.status_code,r.text);return r.json()
  async def settle(t):
   worker=m.service.workers.get(t['task_id'])
   if worker:await worker
   return (await c.get('/api/research/'+t['task_id'])).json()
  async def create(url=A,budget=1,domains=[]):return await settle(await post('/api/research',dict(query='URL fixture',sources=['web'],source_urls=[url],query_domains=domains,max_source_calls=budget,generate_report=False,hard_conditions=[])))
  async def add(t,urls,budget):return await settle(await post('/api/research/'+t['task_id']+'/revise',dict(hard_conditions=[],additional_source_urls=urls,additional_source_calls=budget)))
  async def resume(t,budget):return await settle(await post('/api/research/'+t['task_id']+'/resume',dict(mode='sources',additional_source_calls=budget)))
  def reopen():
   assert not m.service.workers
   m.store.db.close();m.store=Store(str(db));m.service=ResearchService(m.store);m.service.web._single=single;m.store.recover()
  async def basic():
   t=await create();old=copy.deepcopy(t);n=len(calls);t=await add(t,[B],1)
   assert [v['url'] for v in calls[n:]]==[B] and {d['url'] for d in t['documents']}=={A,B}
   assert t['report']==old['report'] and t['revisions'][0]['report']==old['report'] and t['revisions'][0]['documents']==old['documents'] and t['revisions'][0]['evidence']==old['evidence']
   assert t['url_ingestion'][0]['status']=='success';assert t['calls_reserved']==2;reopen();assert m.store.get(t['task_id'])==t
   obs['basic']=dict(task_id=t['task_id'],urls=[d['url'] for d in t['documents']],report_preserved=True,old_snapshot_exact=True)
  await check('A to B only fetchB preserve original report document evidence history reopen exact',basic)
  async def duplicates():
   t=await create();n=len(calls);t=await add(t,[A,A,B,B+'?v=1',B+'?v=2'],3)
   assert [v['url'] for v in calls[n:]]==[B,B+'?v=1',B+'?v=2'];assert len(t['revision_delta']['ignored_source_urls'])==2
   n=len(calls);t=await add(t,[A,B],1);assert len(calls)==n
  await check('successful and intra-list duplicates no charge distinct query strings retained',duplicates)
  async def budget():
   t=await create(budget=8);n=len(calls);t=await add(t,[B,B+'?second'],0);assert len(calls)==n and all(e['status']=='pending' for e in t['url_ingestion']);reopen()
   t=await resume(t,1);assert len(calls)==n+1 and [e['status'] for e in t['url_ingestion']]==['success','pending'];assert t['calls_reserved']==2
   saved=copy.deepcopy(t['url_ingestion'][0]);reopen();t=await resume(t,1);assert calls[-1]['url']==B+'?second' and t['url_ingestion'][0]==saved;assert t['calls_reserved']==3
   obs['budget_queue']=t['url_ingestion']
  await check('zero one budgets no borrowing old8 pending list persists resume skips successful',budget)
  async def failures():
   t=await create();modes[B]='fail';t=await add(t,[B,B+'?ok'],2);assert [e['status'] for e in t['url_ingestion']]==['failed','success'];assert t['calls_reserved']==3
   success=copy.deepcopy(t['url_ingestion'][1]);reopen();modes[B]='ok';n=len(calls);t=await resume(t,1);assert [v['url'] for v in calls[n:]]==[B] and t['url_ingestion'][1]==success and t['calls_reserved']==4
   assert len(t['url_ingestion'][0]['attempts'])==2 and 'error' not in t['url_ingestion'][0]
   obs['failure_queue']=t['url_ingestion']
  await check('perURL failure continues otherURL reopen explicit retry failed only preserves attempts',failures)
  async def cancel():
   t=await create();modes[B+'?hang']='hang';entered.clear()
   t=await post('/api/research/'+t['task_id']+'/revise',dict(hard_conditions=[],additional_source_urls=[B,B+'?hang',B+'?tail'],additional_source_calls=3));await asyncio.wait_for(entered.wait(),5)
   t=await post('/api/research/'+t['task_id']+'/cancel',{});assert [e['status'] for e in t['url_ingestion']]==['success','unknown','pending'];reopen();modes[B+'?hang']='ok';n=len(calls);t=await resume(t,2)
   assert [v['url'] for v in calls[n:]]==[B+'?hang',B+'?tail'];assert t['calls_reserved']==5 and all(e['status']=='success' for e in t['url_ingestion'])
   obs['cancel_queue']=t['url_ingestion']
  await check('actual cancellation unknown plus pending resume no reread successful no refund',cancel)
  async def legacy():
   for outcome in ('zero','fail','unknown'):
    modes[A]='fail' if outcome=='fail' else 'ok'
    if outcome=='unknown':
     modes[A]='hang';entered.clear();t=await post('/api/research',dict(query='legacy unknown',sources=['web'],source_urls=[A],max_source_calls=1,generate_report=False));await asyncio.wait_for(entered.wait(),5);t=await post('/api/research/'+t['task_id']+'/cancel',{})
    else:t=await create(budget=0 if outcome=='zero' else 1)
    previous=t['calls_reserved'];modes[A]='ok';n=len(calls);t=await add(t,[A],1);assert [x['url'] for x in calls[n:]]==[A] and t['calls_reserved']==previous+1
    assert t['url_ingestion'][0]['status']=='success' and t['url_ingestion'][0]['origin']=='legacy_selected_unconfirmed'
  await check('legacy selected but unread zero failed unknown A actual authorized reread keeps prior spend',legacy)
  async def rejection():
   t=await create(domains=['example.com']);before=m.store.get(t['task_id']);n=len(calls)
   for urls in [['http://127.0.0.1/a'],['file:///a'],['https://other.example/new']]:await post('/api/research/'+t['task_id']+'/revise',dict(hard_conditions=[],additional_source_urls=urls,additional_source_calls=1),status=(409,))
   await post('/api/research/'+t['task_id']+'/revise',dict(hard_conditions=[],source_urls=[B]),status=(422,))
   await post('/api/research/'+t['task_id']+'/revise',dict(hard_conditions=[],supplemental_queries={'web':'new search'},additional_source_calls=1),status=(409,))
   await post('/api/research/'+t['task_id']+'/resume',dict(mode='assessment',model_call_limit=1,additional_source_urls=[B]),status=(422,))
   assert m.store.get(t['task_id'])==before and len(calls)==n
  await check('invalid domain local URL unknownfield ambiguous web query assessment conflict reject before mutation',rejection)
  async def crash_state():
   t=await create();t=await add(t,[B],0);t['status']='running';t['url_ingestion'][0]['status']='running';t['url_ingestion'][0]['attempts']=[dict(status='running',source_revision=t['revision_id'])];m.store.save(t)
   n=len(calls);reopen();t=m.store.get(t['task_id']);assert t['url_ingestion'][0]['status']=='unknown' and t['url_ingestion'][0]['attempts'][0]['status']=='unknown' and len(calls)==n
   obs['restart']='Synthetic persisted in-flight state only, actual Store recover; not real process kill.'
  await check('Store recovery converts persisted running URL and attempt to unknown without dispatch',crash_state)
  async def excerpt():
   modes[A]='long';t=await create();assert t['documents'][0]['read_depth']=='text_excerpt' and t['source_runs'][0]['status']=='success';modes[A]='ok';n=len(calls);t=await add(t,[A],1)
   obs['successful_excerpt_duplicate']=dict(new_requests=calls[n:],origin=t.get('url_ingestion',[{}])[0].get('origin'),old_success_depth='text_excerpt')
   assert len(calls)==n,'Previously successful text_excerpt A was reclassified unconfirmed and fetched again'
  await check('legacy successfully fetched truncated text_excerpt A must deduplicate',excerpt)
with deny_external_network(attempts):asyncio.run(main())
result=dict(iteration=60,freeze='60b96c1',checks=checks,observations=obs,calls=calls,network_attempts=attempts,model_calls=0,limits=['Actual ASGI/API/service/SQLite and Web parser; only _single network replaced by MockTransport. No external/main DB/model.','Synthetic restart state uses real Store recovery, not process kill.','MCP UI legacy signed drafts tracked separately before final verdict.'])
s=json.dumps(result,ensure_ascii=False,indent=2);(ROOT/'reports/testing-060-evidence.json').write_text(s,encoding='utf-8');(ROOT/'reports/testing-060.html').write_text('<!doctype html><meta charset="utf-8"><h1>060 增量URL独立复测</h1><p>固定60b96c1，复现 python tests/testing_incremental_urls_060.py。分组预期/实际如下，失败不以作者测试覆盖。</p><pre>'+html.escape(s)+'</pre>',encoding='utf-8');(ROOT/'coordination/testing-status.json').write_text(s,encoding='utf-8');sys.stdout.reconfigure(encoding='utf-8');print(json.dumps(checks,ensure_ascii=False,indent=2))

"""Minimal fixed snapshot reproduction: selected URL additions via revision/resume."""
import asyncio,hashlib,html,io,json,os,sqlite3,subprocess,sys,zipfile
from pathlib import Path
import httpx
from offline_transport_guard import deny_external_network
ROOT=Path(__file__).resolve().parents[1];SNAP=ROOT/'tests/clarification-063-snapshot';SNAP.mkdir(exist_ok=True)
with zipfile.ZipFile(io.BytesIO(subprocess.check_output(['git','archive','--format=zip','ca63646','research_service'],cwd=ROOT))) as z:z.extractall(SNAP)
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
  async def settle(t):
   w=m.service.workers.get(t['task_id'])
   if w:await w
   return m.store.get(t['task_id'])
  async def create(budget=1):
   r=await c.post('/api/research',json=dict(query='dedup fixture',sources=['web'],source_urls=[A],max_source_calls=budget,generate_report=False));assert r.status_code==202;return await settle(r.json())
  async def add(t):
   r=await c.post('/api/research/'+t['task_id']+'/revise',json=dict(hard_conditions=[],additional_source_urls=[A],additional_source_calls=1));assert r.status_code==200;return await settle(r.json())
  async def valid():
   for mode,depth in [('ok','page_text'),('long','text_excerpt')]:
    modes[A]=mode;t=await create();assert t['documents'][0]['read_depth']==depth;assert t['documents'][0]['raw']['response_sha256'];original=t['report'];n=len(calls);t=await add(t)
    assert len(calls)==n and t['calls_reserved']==1 and t['report']==original and t['revision_delta']['ignored_source_urls']
   (SNAP/'ui-task.json').write_text(json.dumps(t,ensure_ascii=False),encoding='utf-8')
  await check('successful real page_text and30000char excerpt deduplicate zero new HTTP report unchanged',valid)
  async def unread():
   modes[A]='ok'
   for kind in ('unread','metadata'):
    t=await create(0)
    if kind=='metadata':
     t['documents']=[dict(document_id='synthetic-search',platform='web',url=A,requested_url=A,title='metadata only',description='search snippet',read_depth='metadata',raw={})];m.store.save(t)
    n=len(calls);t=await add(t);assert len(calls)==n+1 and t['calls_reserved']==1 and t['url_ingestion'][0]['status']=='success'
  await check('legacy unread and metadata remain explicitly readable',unread)
  async def malformed(kind):
   modes[A]='ok';t=await create();d=t['documents'][0]
   if kind=='no_body':d['description']='';d['content']=''
   if kind=='no_hash':d['raw'].pop('response_sha256',None)
   m.store.save(t);n=len(calls);t=await add(t)
   obs[kind]=dict(new_requests=len(calls)-n,ignored=t['revision_delta']['ignored_source_urls'],calls_reserved=t['calls_reserved'])
   assert len(calls)==n+1,'Malformed persisted '+kind+' record suppresses explicit read as saved_successful_body_read'
   assert t['calls_reserved']==2 and t['revisions'][0]['source_runs'][0]['provider_requests']==1 and t['url_ingestion'][0]['attempts'][0]['status']=='success'
  await check('abnormal historical page_text with no body must not be classified successful',lambda:malformed('no_body'))
  await check('abnormal historical page_text missing response hash must not claim verified success',lambda:malformed('no_hash'))
with deny_external_network(attempts):asyncio.run(main())
d=dict(iteration=62,freeze='ca63646',checks=checks,observations=obs,network_attempts=attempts,model_calls=0,limits=['Targeted regression only. Real Web parsing for valid page_text/excerpt. Malformed history deliberately seeded in isolated Store; not asserted reachable via normal public API.','No live/model/main service. No unrelated sources or UI rerun;062 warning result remains separately scoped.'])
s=json.dumps(d,ensure_ascii=False,indent=2);(ROOT/'reports/testing-063-evidence.json').write_text(s,encoding='utf-8');(ROOT/'reports/testing-063.html').write_text('<!doctype html><meta charset="utf-8"><h1>063 成功正文去重定向回归</h1><p>固定ca63646，复现 python tests/testing_url_dedup_063.py。正常excerpt修复与异常历史记录边界分开报告。</p><pre>'+html.escape(s)+'</pre>',encoding='utf-8');(ROOT/'coordination/testing-status.json').write_text(s,encoding='utf-8');sys.stdout.reconfigure(encoding='utf-8');print(json.dumps(checks,ensure_ascii=False,indent=2))

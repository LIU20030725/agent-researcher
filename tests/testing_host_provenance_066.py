"""Minimal fixed snapshot reproduction: selected URL additions via revision/resume."""
import asyncio,hashlib,html,io,json,os,sqlite3,subprocess,sys,zipfile
from pathlib import Path
import httpx
from offline_transport_guard import deny_external_network
ROOT=Path(__file__).resolve().parents[1];SNAP=ROOT/'tests/clarification-066-snapshot';SNAP.mkdir(exist_ok=True)
with zipfile.ZipFile(io.BytesIO(subprocess.check_output(['git','archive','--format=zip','f4dbcbb','research_service'],cwd=ROOT))) as z:z.extractall(SNAP)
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
 return httpx.Response(200,text='<html><head><title>BODY_ONLY Fixture '+req.url.path+'</title></head><body><p>Saved synthetic text at '+str(req.url)+'</p></body></html>',headers={'Content-Type':'text/html; charset=utf-8'})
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

from host_provenance_fixtures_066 import brief,candidate,run,changed,A,B,C
from research_service.gptr import safe_source_payload
from research_service.assessment import build_assessment_messages
from research_service.host_discovery import export_provenance,markdown_provenance
async def main():
 async with m.app.router.lifespan_context(m.app),httpx.AsyncClient(transport=httpx.ASGITransport(app=m.app),base_url='http://testserver') as c:
  async def post(path,data,status=(200,202)):
   r=await c.post(path,json=data);assert r.status_code in status,(r.status_code,r.text);return r.json()
  async def settle(t):
   w=m.service.workers.get(t['task_id'])
   if w:await w
   return m.store.get(t['task_id'])
  async def create(b=None):return await settle(await post('/api/research',b or brief()))
  def rows():return list(m.store.db.execute('select * from tasks order by id'))
  async def reject(b):
   before=rows();n=len(calls);await post('/api/research',b,(422,));assert rows()==before and len(calls)==n
  async def hd01():
   for path in [[],['host_discovery'],['host_discovery','runs',0],['host_discovery','runs',0,'results',0],['host_discovery','accounting']]:
    b=brief();node=b
    for k in path:node=node[k]
    node['unknown_field']='SYNTHETIC_SECRET';await reject(b)
   for field in ['headers','token','cookies','free']:
    b=brief();b['host_discovery']['accounting'][field]=True;await reject(b)
  await check('HD01 top Brief and nested extras rejected API before writes',hd01)
  async def hd02():
   for n in [9,10]:
    b=brief([A],0);b['host_discovery']['runs'][0]=run('r0',[candidate('c'+str(i),A,i==0,i+1) for i in range(n)]);await create(b)
   b=brief([A],0);b['host_discovery']['runs'][0]=run('r0',[candidate('c'+str(i),A,i==0,i+1) for i in range(11)]);await reject(b)
   for n in [999,1000]:b=changed(['host_discovery','runs',0,'results',0,'snippet'],'s'*n);b['max_source_calls']=0;await create(b)
   await reject(changed(['host_discovery','runs',0,'results',0,'snippet'],'s'*1001))
   for path,value in [(['host_discovery','schema_version'],True),(['host_discovery','accounting','host_tool_calls_observed'],True),(['host_discovery','runs',0,'results',0,'rank'],True),(['host_discovery','runs',0,'results',0,'selected'],1),(['host_discovery','runs',0,'returned_count'],99),(['host_discovery','runs',0,'observed_at'],'2026-11-22'),(['host_discovery','runs',0,'results',1,'result_id'],'c0')]:await reject(changed(path,value))
   b=brief([A],0);b['host_discovery']['runs'].append(run('r1',[candidate('other',A)]));b['host_discovery']['accounting']['host_tool_calls_observed']=2;await create(b)
   bad=copy.deepcopy(b);bad['host_discovery']['runs'][1]['results'][0]['result_id']='c0';await reject(bad)
   bad=copy.deepcopy(b);bad['host_discovery']['runs'][1]['run_id']='r0';await reject(bad)
   b['host_discovery']['runs'].append(run('r2',[candidate('third',A)]));b['host_discovery']['accounting']['host_tool_calls_observed']=3;await reject(b)
  await check('HD02 frozen limits10 candidates2 runs1000snippet strict counts IDs and ranks',hd02)
  async def hd03():
   for path,value in [(['source_urls'],[C]),(['source_urls'],[]),(['host_discovery','runs',0,'results',0,'selected'],False),(['host_discovery','runs',0,'results',0,'url'],'http://127.0.0.1/a'),(['host_discovery','runs',0,'results',0,'url'],A+'?token=secret'),(['query_domains'],['other.example'])]:await reject(changed(path,value))
   b=brief([A],0);b['host_discovery']['runs'][0]['results'][0]['url']='https://EXAMPLE.com/A';await create(b)
   await reject(changed(['source_urls'],[A+'?x=1',B]))
  await check('HD03 selected whitelist equality URL safety domain case normalization query distinction',hd03)
  async def hd04():
   b=brief([A,A],2);n=len(calls);t=await create(b);assert len(calls)==n+1 and set(t['documents'][0]['discovery_result_ids'])=={'c0','c1'} and 'unselected' not in t['documents'][0]['discovery_result_ids'];obs['many_to_one']=t['host_discovery_reads']
  await check('HD04 duplicate selected URL one request preserves both candidate IDs',hd04)
  async def hd05():
   b=brief([A],0);h=b['host_discovery'];h['trust']='receipt_available';r=h['runs'][0];r.update(reference_kind='tool_call',call_reference='FAKE_DECLARED_RECEIPT',receipt_hash='a'*64);h['accounting'].update(non_token_fee_status='verified_no_incremental',fee_basis_reference='FAKE_FEE_BASIS');t=await create(b);v=export_provenance(t);assert 'not authenticated' in v['scope'] and 'not billing verification' in v['scope'] and t['calls_reserved']==0;assert v['accounting']['underlying_provider_requests'] is None
   await reject(changed(['host_discovery','trust'],'receipt_available'));obs['trust_declaration']=v
  await check('HD05 fake receipt and knownfee remain declarations no authentication no requests',hd05)
  async def hd06():
   n=len(calls);t=await create();assert [x['url'] for x in calls[n:]]==[A,B];assert t['calls_reserved']==2 and all(e['status']=='success' for e in t['host_discovery_reads'])
   for d in t['documents']:assert d['discovery_result_ids'] and d['plugin_source_revision']==1 and d['discovery_trust']=='client_declared_not_authenticated'
   obs['success']=t
  await check('HD06 actual API worker selected fetch only persistent reservation candidate document mapping',hd06)
  async def hd07():
   modes[B]='fail';t=await create();modes[B]='ok';assert [e['status'] for e in t['host_discovery_reads']]==['success','failed'];assert len(t['documents'])==1 and t['calls_reserved']==2 and t['host_discovery_reads'][1]['discovery_result_ids']==['c1'];obs['failed']=t
  await check('HD07 failure candidate retained no snippet body or retry successful A remains',hd07)
  async def hd08():
   for n in [0,1]:
    before=len(calls);t=await create(brief(budget=n));assert len(calls)==before+n and t['calls_reserved']==n;assert sum(e['status']=='pending' for e in t['host_discovery_reads'])==2-n;assert t['brief']['host_discovery']['accounting']==brief()['host_discovery']['accounting']
   obs['short_budget']=t
  await check('HD08 budget0and1 pending candidates separate host count and null provider requests',hd08)
  async def hd09():
   modes[B]='hang';entered.clear();t=await post('/api/research',brief());await asyncio.wait_for(entered.wait(),5);t=await post('/api/research/'+t['task_id']+'/cancel',{});modes[B]='ok';assert [e['status'] for e in t['host_discovery_reads']]==['success','unknown'] and t['calls_reserved']==2;n=len(calls)
   reopened=Store(str(db));assert reopened.get(t['task_id'])==t;reopened.db.close();await c.get('/api/research/'+t['task_id']);assert len(calls)==n;obs['cancelled']=t
  await check('HD09 actual cancellation preserves success unknown association budget and read-only reopen',hd09)
  async def hd10():
   t=obs['success'];p=safe_source_payload(t);messages=build_assessment_messages(p['brief'],p['documents'],p['evidence']);forbidden_tokens=['HOST_SNIPPET_ONLY','HOST_TITLE_ONLY','evil.invalid','synthetic.tool']
   for value in [t['evidence'],p,messages]:
    text=json.dumps(value);assert all(x not in text for x in forbidden_tokens)
   assert 'BODY_ONLY' in json.dumps(t['evidence']) and not any(e['document_id'].endswith('c1') for e in obs['failed']['evidence'])
  await check('HD10 snippets titles tool metadata absent evidence safe model payload assessment messages',hd10)
  async def hd11():
   b=brief([A],0);raw='Research explicit selected URLs offline.';d=await post('/api/clarifications',dict(raw_request=raw,origin='codex_host',brief=dict(b,hard_conditions=[])),(201,));old=copy.deepcopy(d);newbrief=copy.deepcopy(d['brief']);newbrief['host_discovery']['runs'][0]['query']='changed discovery plan'
   d=await post('/api/clarifications/'+d['draft_id']+'/update',dict(expected_version=1,brief=newbrief));assert d['brief_hash']!=old['brief_hash']
   def start(card,key):return dict(expected_version=card['version'],brief_hash=card['brief_hash'],idempotency_key=key,basis='explicit_current_card',evidence=dict(channel='host_attested',reference='synthetic',user_text='Explicit test approval'))
   n=len(calls);await post('/api/clarifications/'+d['draft_id']+'/start',start(old,'old'),(409,));first=await post('/api/clarifications/'+d['draft_id']+'/start',start(d,'current'));second=await post('/api/clarifications/'+d['draft_id']+'/start',start(d,'current'));assert first['task_id']==second['task_id'];await settle(first);assert len(calls)==n
   hist=(await c.get('/api/clarifications/'+d['draft_id']+'?version=1')).json();assert hist['brief_hash']==old['brief_hash'] and hist['brief']==old['brief']
   # Independent cards prove all nested plan fields participate in digest.
   mutations=[(['runs',0,'results',0,'snippet'],'changed'),(['runs',0,'tool_name'],'different.tool'),(['accounting','underlying_provider_requests'],7)]
   for path,value in mutations:
    card=await post('/api/clarifications',dict(raw_request=raw,origin='codex_host',brief=dict(b,hard_conditions=[])),(201,));updated=copy.deepcopy(card['brief']);node=updated['host_discovery']
    for key in path[:-1]:node=node[key]
    node[path[-1]]=value;changedcard=await post('/api/clarifications/'+card['draft_id']+'/update',dict(expected_version=1,brief=updated));assert changedcard['brief_hash']!=card['brief_hash']
   obs['signature']=dict(old=old['brief_hash'],new=d['brief_hash'])
  await check('HD11 nested discovery changes new hash old confirmation rejected current start idempotent',hd11)
  async def hd13():
   t=obs['success'];saved=m.store.get(t['task_id']);n=len(calls)
   for endpoint,body in [('revise',dict(hard_conditions=[],host_discovery=brief()['host_discovery'],additional_source_urls=[C],additional_source_calls=1)),('resume',dict(mode='sources',additional_source_calls=1,host_discovery=brief()['host_discovery'])),('resume',dict(mode='assessment',model_call_limit=1,host_discovery=brief()['host_discovery']))]:await post('/api/research/'+t['task_id']+'/'+endpoint,body,(422,))
   assert m.store.get(t['task_id'])==saved and len(calls)==n
  await check('HD13 incremental host records and assessment conflict explicitly422 no mutation',hd13)
  async def hd14():
   for host in [False,True]:
    b=brief([A],1)
    if not host:b.pop('host_discovery');b.pop('discovery_mode')
    t=await create(b);old=copy.deepcopy(t);n=len(calls);t=await settle(await post('/api/research/'+t['task_id']+'/revise',dict(hard_conditions=[],additional_source_urls=[B],additional_source_calls=1)));assert [x['url'] for x in calls[n:]]==[B] and t['report']==old['report'];doc=next(d for d in t['documents'] if d['url']==B);assert not doc.get('discovery_result_ids')
    if host:assert t['revisions'][0]['brief']['host_discovery']==old['brief']['host_discovery'] and t['revisions'][0]['host_discovery_reads']==old['host_discovery_reads']
   obs['history_task']=t
  await check('HD14 ordinary append works plain and host task preserves old chain no false B attribution',hd14)
  async def hd17():
   b=brief([A],0);b['host_discovery']['runs'][0]['query']='host ``` break `````` <script>bad</script>';t=await create(b);r=await c.get('/api/research/'+t['task_id']+'/export?format=markdown');text=r.text;assert 'HOST_SNIPPET_ONLY' not in text and 'HOST_TITLE_ONLY' not in text;part=text.split('## Host discovery provenance')[1];lines=part.splitlines();opener=next(x for x in lines if x.endswith('json') and x.startswith('`'));assert len(opener[:-4])==7 and lines[-1]=='`'*7
   export=(await c.get('/api/research/'+t['task_id']+'/export')).json();assert export['brief']['host_discovery']==t['brief']['host_discovery'];assert export['host_discovery_reads']==t['host_discovery_reads'];obs['markdown']=text
  await check('HD17 safe fence longer than injected backticks JSON full metadata Markdown omits snippets',hd17)
  async def hd18():
   t=obs['history_task'];before=rows();n=len(calls);reopened=Store(str(db));a=reopened.get(t['task_id']);b=reopened.get(t['task_id']);a['brief']['host_discovery']['runs'][0]['query']='caller mutation';assert reopened.get(t['task_id'])==b;reopened.db.close()
   for path in ['/api/research/'+t['task_id'],'/api/research/'+t['task_id']+'/export','/api/research/'+t['task_id']+'/export?format=markdown']:await c.get(path)
   assert rows()==before and len(calls)==n
  await check('HD18 Store reopen caller-copy and GET export preserve history rows zero requests',hd18)
with deny_external_network(attempts):asyncio.run(main())
(SNAP/'ui-task.json').write_text(json.dumps(obs.get('history_task',obs.get('success')),ensure_ascii=False),encoding='utf-8');(SNAP/'failed-task.json').write_text(json.dumps(obs.get('failed'),ensure_ascii=False),encoding='utf-8')
d=dict(iteration=66,freeze='f4dbcbb',plan='reports/testing-host-discovery-plan-065.html',checks=checks,observations=obs,calls=calls,network_attempts=attempts,model_calls=0,limits=['15 of18 planned groups in this core batch; HD12 old-schema,HD15 MCP,HD16 UI separate transport batch.','Actual ASGI service Web parser Store; only _single MockTransport. No real host discovery, fee validation, model, live source or main DB.'])
s=json.dumps(d,ensure_ascii=False,indent=2);(ROOT/'reports/testing-066-evidence.json').write_text(s,encoding='utf-8');(ROOT/'reports/testing-066.html').write_text('<!doctype html><meta charset="utf-8"><h1>066 宿主来源链核心独立验收</h1><p>固定f4dbcbb。复现 python tests/testing_host_provenance_066.py。065计划核心15组，另3组待协议/UI。</p><pre>'+html.escape(s)+'</pre>',encoding='utf-8');(ROOT/'coordination/testing-status.json').write_text(s,encoding='utf-8');sys.stdout.reconfigure(encoding='utf-8');print(json.dumps(checks,ensure_ascii=False,indent=2))

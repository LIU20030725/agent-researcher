from pathlib import Path
import os,sys,subprocess,io,zipfile,json,copy,asyncio,traceback
ROOT=Path(__file__).resolve().parents[1];SNAP=ROOT/'tests/clarification-072-snapshot';SNAP.mkdir(exist_ok=True)
with zipfile.ZipFile(io.BytesIO(subprocess.check_output(['git','archive','--format=zip','fa0be38','research_service'],cwd=ROOT))) as z:z.extractall(SNAP)
for k in list(os.environ):
 if any(x in k for x in ['API_KEY','ACCESS_TOKEN','PROXY','MODEL_CONFIG','LOCAL_ROOTS']):os.environ.pop(k,None)
os.environ['RESEARCH_DB']=str(SNAP/('isolated-'+__import__('uuid').uuid4().hex+'.sqlite'));sys.path.insert(0,str(SNAP))
from offline_transport_guard import deny_external_network
from research_service import app as m
import httpx
checks=[];fixtures={}
async def main():
 async with m.app.router.lifespan_context(m.app),httpx.AsyncClient(transport=httpx.ASGITransport(app=m.app),base_url='http://testserver') as c:
  async def req(path,data,status=200):
   r=await c.post(path,json=data);assert r.status_code==status,(path,r.status_code,r.text);return r.json()
  brief={'query':'Independent next UI offline test','sources':['web'],'source_urls':['https://example.com/fixture'],'max_source_calls':0,'generate_report':False,'hard_conditions':['offline'],'exclusions':[]}
  d=await req('/api/clarifications',{'raw_request':'Independent offline research','origin':'manual','brief':brief},201);fixtures['ready_draft']=copy.deepcopy(d)
  changed=copy.deepcopy(d['brief']);changed['purpose']='changed purpose';updated=await req('/api/clarifications/'+d['draft_id']+'/update',{'expected_version':d['version'],'brief':changed});assert updated['brief_hash']!=d['brief_hash'];await req('/api/clarifications/'+d['draft_id']+'/update',{'expected_version':1,'brief':changed},409)
  evidence={'channel':'direct_ui','reference':'testing072','user_text':'Start this saved card explicitly'}
  stale={'expected_version':d['version'],'brief_hash':d['brief_hash'],'idempotency_key':'independent-stale-072','basis':'explicit_current_card','evidence':evidence};await req('/api/clarifications/'+d['draft_id']+'/start',stale,409)
  payload={**stale,'expected_version':updated['version'],'brief_hash':updated['brief_hash'],'idempotency_key':'independent-current-072'}
  t=await req('/api/clarifications/'+d['draft_id']+'/start',payload,202);again=await req('/api/clarifications/'+d['draft_id']+'/start',payload,202);assert t['task_id']==again['task_id'];w=m.service.workers.get(t['task_id']);
  if w:await w
  t=m.store.get(t['task_id']);assert t['calls_reserved']==0;fixtures['task']=t;fixtures['draft_history']=d;fixtures['updated_draft']=updated
  checks.append({'name':'version/hash conflict and exact saved-card idempotent launch','status':'pass','task_id':t['task_id'],'source_calls':0})
  original=copy.deepcopy(t);t=await req('/api/research/'+t['task_id']+'/revise',{'hard_conditions':['offline'],'additional_source_urls':['https://example.com/new'],'additional_source_calls':0});assert t['calls_reserved']==0 and any(x['status']=='pending' for x in t['url_ingestion']);assert t['revisions'][0]['brief']==original['brief'];await req('/api/research/'+t['task_id']+'/resume',{'mode':'sources','supplemental_queries':{},'additional_source_calls':0},422)
  checks.append({'name':'zero-budget additions save pending queue and preserve snapshot; empty resume rejected','status':'pass'})
  r=await c.get('/api/research/'+t['task_id']+'/export?format=json');assert r.status_code==200;assert r.json()['task_id']==t['task_id'];checks.append({'name':'actual isolated JSON export retains task identity','status':'pass'})
with deny_external_network([]):asyncio.run(main())
(ROOT/'reports/testing-072-backend.json').write_text(json.dumps({'freeze':'fa0be38 backend snapshot','checks':checks,'fixtures':fixtures,'scope':'Real ASGI/service/SQLite; zero source budget and model off under network deny; no server process or main DB'},ensure_ascii=False,indent=2),encoding='utf-8');print(len(checks),'backend groups passed')


from pathlib import Path
import os,sys,subprocess,io,zipfile,json,copy,asyncio,traceback
ROOT=Path(__file__).resolve().parents[1];SNAP=ROOT/'tests/clarification-073-snapshot';SNAP.mkdir(exist_ok=True)
with zipfile.ZipFile(io.BytesIO(subprocess.check_output(['git','archive','--format=zip','fa0be38','research_service'],cwd=ROOT))) as z:z.extractall(SNAP)
for k in list(os.environ):
 if any(x in k for x in ['API_KEY','ACCESS_TOKEN','PROXY','MODEL_CONFIG','LOCAL_ROOTS']):os.environ.pop(k,None)
os.environ['RESEARCH_DB']=str(SNAP/('isolated-'+__import__('uuid').uuid4().hex+'.sqlite'));sys.path.insert(0,str(SNAP))
from offline_transport_guard import deny_external_network
from research_service import app as m
import httpx

from research_service import service as sm
parser=SNAP/'upstream/gpt_researcher/scraper/utils.py';parser.parent.mkdir(parents=True,exist_ok=True);parser.write_bytes(subprocess.check_output(['git','-C','upstream','show','ddd4db36208d9c8e49f3b2436efda97baecb5433:gpt_researcher/scraper/utils.py'],cwd=ROOT))
checks=[];calls=[];model_calls=[];attempts=[];fixtures={};hang=asyncio.Event();model_mode='success'
async def single(url,**kw):
 calls.append(str(url));return 200,{'content-type':'text/html'},('<html><title>Synthetic offline source</title><body>offline evidence '+str(url)+'</body></html>').encode()
m.service.web._single=single
sm.model_config=lambda:({'max_model_calls':2,'max_total_input_bytes':100000,'max_output_tokens':128},{})
async def simulated(task,config,**kwargs):
 model_calls.append({'task_id':task['task_id'],'revision':task['revision_id'],'limit':config[0]['max_model_calls']})
 if model_mode=='hang':hang.set();await asyncio.Event().wait()
 document=task['documents'][0];evidence=next(e for e in task['evidence'] if e['document_id']==document['document_id'])
 return {'ok':True,'report':'# SYNTHETIC MODEL REPORT\n\nNot a real model result.','model_ledger':[{'status':'success','simulated':True}],'assessment_run':{'status':'completed','result':{'validation_status':'fixture_only','assessments':[{'document_id':document['document_id'],'conditions':[{'condition_id':'c000','condition':'offline','status':'supported','reason':'SIMULATED_RESULT','evidence_ids':[evidence['evidence_id']]}]}]}}}
sm.synthesize=simulated
async def main():
 global model_mode
 async with m.app.router.lifespan_context(m.app),httpx.AsyncClient(transport=httpx.ASGITransport(app=m.app),base_url='http://testserver') as c:
  async def post(path,data,status=200):
   r=await c.post(path,json=data);assert r.status_code==status,(r.status_code,r.text);return r.json()
  async def settle(t):
   w=m.service.workers.get(t['task_id'])
   if w:await w
   return m.store.get(t['task_id'])
  a='https://example.com/a';b='https://example.com/b'
  brief={'query':'offline synthetic UI scenario','sources':['web'],'source_urls':[a],'max_source_calls':1,'generate_report':True,'hard_conditions':['offline']}
  t=await settle(await post('/api/research',brief,202));assert t['calls_reserved']==1 and calls==[a] and len(model_calls)==1;assert t['model_run']['status']=='success';assert t['assessment_run']['result']['assessments'][0]['conditions'][0]['status']=='supported';assert t['assessments'][0]['conditions'][0]['status']=='unknown';fixtures['assessment_overlay_task']=copy.deepcopy(t)
  checks.append({'name':'simulated source/model success persists separate unknown baseline and supported model cells','status':'pass','real_model_calls':0,'simulated_model_calls':1})
  t=await post('/api/research/'+t['task_id']+'/revise',{'hard_conditions':['offline'],'additional_source_urls':[b],'additional_source_calls':0});assert calls==[a] and len(model_calls)==1;assert t['report']==fixtures['assessment_overlay_task']['report'];assert t['url_ingestion'][0]['status']=='pending'
  t=await settle(await post('/api/research/'+t['task_id']+'/resume',{'mode':'sources','additional_source_calls':1}));assert calls==[a,b],calls;assert len(model_calls)==1;assert t['calls_reserved']-t['revision_delta']['start_calls_reserved']==1;fixtures['after_sources_resume']=copy.deepcopy(t)
  checks.append({'name':'zero-budget URL queue then explicit one-call recovery fetches only new URL, no model restart','status':'pass'})
  # Explicit current stored partial fixture permits report retry, same policy as interrupted source tasks.
  t['status']='partial';m.store.save(t);before=list(calls);model_mode='hang'
  started=await post('/api/research/'+t['task_id']+'/resume',{'mode':'report','model_call_limit':1});await asyncio.wait_for(hang.wait(),3);running=(await c.get('/api/research/'+t['task_id'])).json();assert running['status']=='running';assert model_calls[-1]['limit']==1;cancelled=await post('/api/research/'+t['task_id']+'/cancel',{});assert cancelled['status']=='cancelled';assert cancelled['model_run']['status']=='unknown';assert calls==before;assert len(model_calls)==2
  fixtures['cancelled_model']=cancelled;again=(await c.get('/api/research/'+t['task_id'])).json();assert again['status']=='cancelled' and len(model_calls)==2
  checks.append({'name':'explicit report-only mock starts with new bound limit; cancellation preserves unknown without source or auto retry','status':'pass'})
with deny_external_network(attempts):asyncio.run(main())
assert attempts==[]
(ROOT/'reports/testing-073-backend.json').write_text(json.dumps({'freeze':'fa0be38 backend snapshot','checks':checks,'fixtures':fixtures,'source_transport_calls':calls,'simulated_models':model_calls,'unmocked_attempts':attempts,'scope':'Real isolated ASGI/service/SQLite and public-web parser; source transport + model_config/synthesize are synthetic. No live model/provider or semantic validation; no new HTTP server.'},ensure_ascii=False,indent=2),encoding='utf-8');print(len(checks),'mock integration groups passed')



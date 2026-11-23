"""Narrow success/failure/cancel metadata lineage regression, isolated SQLite only."""
import asyncio,copy,hashlib,html,json,sys,tempfile,traceback
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from research_service import codex_bridge as b
from research_service.storage import Store
from research_service.evidence import materialize
from research_service.models import ResearchBrief
from research_service.service import ResearchService
from offline_transport_guard import deny_external_network
checks=[];network=[]
async def run(store,mode):
 s=SimpleNamespace(store=store,workers={});t=store.create(ResearchBrief(query='metadata fixture',sources=['web'],max_source_calls=0).model_dump())
 t.update(status='partial',report='历史报告',documents=[dict(document_id='d1',title='合成',description='合成正文',url='https://example.com/fixture',platform='web',read_depth='full_text')]);materialize(t)
 old={'retrieval_coverage':{'old':1},'model_run':{'status':'success','old':2},'stage_draft':{'old':3},'assessment_prior_revision':1,'assessment_run':{'result':{'old':4}},'assessments':[{'old':5}],'source_selection':{'historical_report_relationship':{'old':6}}}
 t.update(copy.deepcopy(old));store.save(t);entered=asyncio.Event()
 class Fake:
  async def __aenter__(self):return self
  async def __aexit__(self,*a):pass
  async def rpc(self,method,params):return {'account':{'type':'chatgpt'}} if method=='account/read' else {'data':[{'id':'mock'}]}
  async def synthesize(self,model,payload):
   entered.set()
   if mode=='failure':raise b.CodexError('codex_quota_exhausted')
   if mode=='cancel':await asyncio.Event().wait()
   eid=payload['evidence'][0]['evidence_id'];return {'report':'新报告 ['+eid+']','evidence_ids':[eid]}
 await b.start_report(s,t['task_id'],'mock',1,1,Fake)
 if mode=='cancel':await entered.wait();await ResearchService.cancel(s,t['task_id'])
 elif mode=='metadata_failure':
  with patch.object(b,'filter_payload',side_effect=ValueError('synthetic metadata failure')):await s.workers[t['task_id']]
 else:await s.workers[t['task_id']]
 n=store.get(t['task_id']);prior=n['revisions'][0]
 for key,value in old.items():assert prior[key]==value,(key,'history changed')
 assert prior['report']=='历史报告' and n['calls_reserved']==0 and n['codex_run']['turns_reserved']==1
 if mode=='success':
  for key in ['retrieval_coverage','model_run','stage_draft','assessment_prior_revision']:assert key not in n,key
  assert 'historical_report_relationship' not in n['source_selection'] and n['assessments']==[]
  assert n['assessment_run']['status']=='not_performed' and n['assessment_run']['result'] is None and n['assessment_run']['revision_id']==2
  assert set(n['codex_run']['evidence_ids'])<=set(n['codex_run']['supplied_evidence_ids']) and n['codex_run']['revision_id']==2
  assert 'not proof' in n['codex_run']['evidence_accounting'] and n['report'].startswith('新报告')
 else:
  for key,value in old.items():assert n[key]==value,(key,'failure changed old metadata')
  assert n['report']=='历史报告'
 return 'prior revision untouched; success metadata reset only' if mode=='success' else 'old report and associated metadata retained'
with tempfile.TemporaryDirectory(prefix='codex-lineage-') as tmp,deny_external_network(network),patch.object(b,'ISOLATED_THREAD_CONFIG',{}):
 store=Store(str(Path(tmp)/'isolated.sqlite'))
 for mode in ['success','failure','cancel','metadata_failure']:
  try:detail=asyncio.run(run(store,mode));checks.append({'name':mode,'status':'pass','detail':detail})
  except Exception as e:checks.append({'name':mode,'status':'fail','error':repr(e),'traceback':traceback.format_exc()})
 store.db.close()
result={'scope':'Narrow metadata lineage through actual temp SQLite worker with fake inference','checks':checks,'passed':sum(c['status']=='pass' for c in checks),'failed':sum(c['status']=='fail' for c in checks),'source_hash':hashlib.sha256((ROOT/'research_service/codex_bridge.py').read_bytes()).hexdigest(),'real_model_calls':0,'network_attempts':network}
for ext,value in [('json',json.dumps(result,ensure_ascii=False,indent=2)),('html','<!doctype html><meta charset="utf-8"><h1>Codex metadata lineage</h1><pre>'+html.escape(json.dumps(result,ensure_ascii=False,indent=2))+'</pre>')]:
 (ROOT/f'reports/testing-codex-metadata-009.{ext}').write_text(value,encoding='utf8')
print(json.dumps({'passed':result['passed'],'failed':result['failed']}));sys.exit(bool(result['failed']))

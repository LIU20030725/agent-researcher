"""Author checks: fake Codex and fake web, temporary SQLite, zero live dispatch."""
import asyncio,json,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from research_service.codex_research import CodexResearchRequest,start_research
from research_service.storage import Store
from research_service.service import ResearchService
from research_service.codex_bridge import CodexError

async def main():
 with tempfile.TemporaryDirectory() as folder:
  service=ResearchService(Store(Path(folder)/'isolated.sqlite'))
  class Web:
   async def search(self,*a,**k):return [{'document_id':'doc','platform':'web','url':'https://example.org/a','title':'material','read_depth':'metadata'}]
   async def fetch(self,*a,**k):return {'document_id':'doc','platform':'web','url':'https://example.org/a','title':'material','description':'saved relevant data','read_depth':'page_text'}
  service.web=Web();events=[]
  class Fake:
   async def __aenter__(self):return self
   async def __aexit__(self,*a):pass
   async def rpc(self,m,p):return {'account':{'type':'chatgpt'}} if m=='account/read' else {'data':[{'id':'mock'}]}
   async def structured(self,model,prompt,schema):
    t=service.store.list_tasks()[0];full=service.store.get(t['task_id']);assert full['codex_research']['turns'][-1]['status']=='reserved'
    events.append('structured')
    if 'objective' in schema['properties']:return {'objective':'answer','queries':[{'platform':'web','question':'question','query':'short query','max_results':1}]}
    return {'documents':[{'document_id':'doc','relevance':'relevant','reason':'context'}],'gaps':[],'supplemental_queries':[]}
   async def synthesize(self,model,payload):
    events.append('report');assert payload['adaptive_structure'];eid=payload['evidence'][0]['evidence_id']
    return {'report':'## Answer\nResult ['+eid+']','evidence_ids':[eid]}
  request=CodexResearchRequest(brief={'query':'question','sources':['web'],'max_source_calls':3,'max_results':1},model='mock',idempotency_key='a'*32,max_turns=3)
  t=await start_research(service,request,Fake);await service.workers[t['task_id']]
  done=service.store.get(t['task_id']);assert done['status']=='completed' and done['calls_reserved']==2 and done['codex_research']['turns_reserved']==3
  assert (await start_research(service,request,Fake))['task_id']==t['task_id'] and len(events)==3
  try:await start_research(service,request.model_copy(update={'model':'different'}),Fake)
  except CodexError as exc:assert str(exc)=='idempotency_conflict'
  else:raise AssertionError('idempotency conflict missing')
  zero=request.model_copy(update={'idempotency_key':'b'*32,'brief':request.brief.model_copy(update={'max_source_calls':0})})
  z=await start_research(service,zero,Fake);assert z['calls_reserved']==0 and z['codex_research']['turns_reserved']==0 and len(events)==3
  queued=await start_research(service,request.model_copy(update={'idempotency_key':'c'*32}),Fake)
  cancelled=await service.cancel(queued['task_id']);assert cancelled['codex_research']['status']=='cancelled' and len(events)==3
  result={'author_checks':['3-stage fake full chain','durable turn reservation','source budget2of3','same idempotency no replay','conflict rejected','zero budget zero dispatch','queued cancel no dispatch'],'passed':7,'real_source_calls':0,'model_calls':0}
  service.store.db.close()
  (ROOT/'reports/codex-research-024-author.json').write_text(json.dumps(result,indent=2),encoding='utf8');print(json.dumps(result))
asyncio.run(main())

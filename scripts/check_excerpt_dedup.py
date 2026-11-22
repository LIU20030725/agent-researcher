import sys,asyncio,tempfile,json,copy
from pathlib import Path
sys.path[:0]=[str(Path.cwd()),str(Path.cwd()/'tests')]
from offline_transport_guard import deny_external_network
from research_service.service import ResearchService
from research_service.storage import Store
from research_service.models import ResearchBrief,Revision
from research_service.web import MAX_TEXT
attempts=[];checks=[]
async def main():
 with tempfile.TemporaryDirectory(dir='work') as tmp:
  st=Store(str(Path(tmp)/'db'));svc=ResearchService(st);calls=[];url='https://example.com/long'
  async def single(u,**kw):calls.append(u);return 200,{'content-type':'text/plain'},b'X'*(MAX_TEXT+1)
  svc.web._single=single
  async def settle(t):
   if t['task_id'] in svc.workers:await svc.workers[t['task_id']]
   return st.get(t['task_id'])
  t=st.create(ResearchBrief(query='fixture',sources=['web'],source_urls=[url],max_source_calls=1).model_dump());await svc.run(t['task_id']);t=st.get(t['task_id']);assert t['documents'][0]['read_depth']=='text_excerpt' and t['documents'][0]['content_truncated'];old=copy.deepcopy(t);n=len(calls)
  t=await settle(svc.revise(t['task_id'],Revision(hard_conditions=[],additional_source_urls=[url],additional_source_calls=1)));assert len(calls)==n and t['calls_reserved']==1 and t['documents']==old['documents'] and t['report']==old['report'];assert t['revision_delta']['ignored_source_urls'][0]['reason'].startswith('saved_successful_body_read');checks.append('real bounded Web.fetch creates text_excerpt; explicit append deduplicates without HTTP or reservation, doc/report retained')
  for depth in ['snippet','metadata',None]:
   t=st.create(ResearchBrief(query='fixture',sources=['web'],source_urls=[url],max_source_calls=1).model_dump());t.update(status='partial',calls_reserved=1);t['documents']=[] if depth is None else [dict(old['documents'][0],read_depth=depth)];st.save(t);n=len(calls);t=await settle(svc.revise(t['task_id'],Revision(hard_conditions=[],additional_source_urls=[url],additional_source_calls=1)));assert len(calls)==n+1 and t['calls_reserved']==2 and t['url_ingestion'][0]['status']=='success';checks.append('explicit '+str(depth)+' prior record remains eligible; not falsely treated as successful body read')
  for kind in ['no_body','no_hash','invalid_hash']:
   t=st.create(ResearchBrief(query='fixture',sources=['web'],source_urls=[url],max_source_calls=1).model_dump());t.update(status='partial',calls_reserved=1,report='UNCHANGED ORIGINAL');doc=copy.deepcopy(old['documents'][0]);doc['read_depth']='page_text'
   if kind=='no_body':doc['content']='';doc['description']=' '
   elif kind=='no_hash':doc['raw'].pop('response_sha256')
   else:doc['raw']['response_sha256']='not-a-sha256'
   t['documents']=[doc];st.save(t);before=copy.deepcopy(t);n=len(calls)
   t=await settle(svc.revise(t['task_id'],Revision(hard_conditions=[],additional_source_urls=[url],additional_source_calls=1)))
   assert len(calls)==n+1 and t['calls_reserved']==2 and t['report']=='UNCHANGED ORIGINAL' and t['revisions'][0]['documents']==before['documents'];assert t['url_ingestion'][0]['prior_read_status']=='unconfirmed'
   checks.append('synthetic historical '+kind+' allows explicit read with new budget; original record/report preserved in history, no automatic repair')
  st.db.close()
with deny_external_network(attempts):asyncio.run(main())
assert not attempts
Path('work/coding-excerpt-dedup.json').write_text(json.dumps({'checks':checks,'count':len(checks),'network_attempts':attempts,'real_source_calls':0,'model_calls':0},indent=2),encoding='utf-8');print(len(checks),'excerpt dedup groups passed')

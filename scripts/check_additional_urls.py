import os,sys,json,asyncio,tempfile,copy,logging,hashlib
from pathlib import Path
from unittest.mock import patch
sys.path[:0]=[str(Path.cwd()),str(Path.cwd()/'tests')];logging.disable(logging.CRITICAL)
import httpx
from offline_transport_guard import deny_external_network
from research_service.models import ResearchBrief,Revision,Resume
from research_service.storage import Store
from research_service.service import ResearchService
from research_service.bilibili import SourceError
from research_service import mcp_server
from pydantic import ValidationError
checks=[];attempts=[];calls=[]
A='https://example.com/a';B='https://example.com/b';C='https://example.com/c';D='https://example.com/d'
async def main():
 with tempfile.TemporaryDirectory(dir='work') as tmp:
  st=Store(str(Path(tmp)/'db'));svc=ResearchService(st);fail=set();hang=set();entered=asyncio.Event()
  async def handler(req):
   running=next(json.loads(row[0]) for row in st.db.execute("select data from tasks where json_extract(data,'$.status')='running'"));url=str(req.url);assert running['source_runs'][-1]['status']=='running';assert running['source_runs'][-1]['requested_url']==url;calls.append(url)
   if url in hang:entered.set();await asyncio.Event().wait()
   if url in fail:return httpx.Response(503)
   return httpx.Response(200,text='<html><title>fixture</title><body><p>Evidence '+url+'</p></body></html>',headers={'content-type':'text/html'})
  async def single(url,**kw):
   async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:r=await c.get(url)
   return r.status_code,dict(r.headers),r.content
  svc.web._single=single
  async def forbidden(*a,**kw):raise AssertionError('search/model forbidden')
  svc.web.search=forbidden;svc.tavily.search=forbidden;svc.tavily.preflight=forbidden
  async def settle(t):
   worker=svc.workers.get(t['task_id'])
   if worker:await worker
   return st.get(t['task_id'])
  def seed():
   t=st.create(ResearchBrief(query='fixture',sources=['web'],source_urls=[A],query_domains=['example.com'],max_source_calls=10).model_dump());t.update(status='partial',calls_reserved=1,report='OLD REPORT BYTES',documents=[dict(document_id='web:old',platform='web',original_id=A,url=A,title='Old A',description='old source',read_depth='page_text',raw={'response_sha256':hashlib.sha256(b'old source').hexdigest()})]);from research_service.evidence import materialize;materialize(t);st.save(t);return t
  t=seed();old=copy.deepcopy(t);t=await settle(svc.revise(t['task_id'],Revision(hard_conditions=[],additional_source_urls=[B],additional_source_calls=1)));assert calls==[B] and t['calls_reserved']==2 and t['report']==old['report'];assert t['documents'][0]==old['documents'][0];assert t['revisions'][0]['documents']==old['documents'] and t['revisions'][0]['report']==old['report'];checks.append('A plus B requests only B; actual public parser, per-URL persisted reservation; A/doc/history/report retained')
  n=len(calls);t=await settle(svc.revise(t['task_id'],Revision(hard_conditions=[],additional_source_urls=[A,B,B+'#fragment'],additional_source_calls=1)));assert len(calls)==n and len(t['revision_delta']['ignored_source_urls'])==3
  t=await settle(svc.revise(t['task_id'],Revision(hard_conditions=[],additional_source_urls=[B+'?v=1',B+'?v=2'],additional_source_calls=1)));assert calls[-1]==B+'?v=1' and t['url_ingestion'][-1]['status']=='pending';t=await settle(svc.resume(t['task_id'],Resume(additional_source_calls=1)));assert calls[-1]==B+'?v=2' and calls.count(B+'?v=1')==1;checks.append('normalized exact duplicates ignored without requests; query differences retained; resume only unfinished')
  t=seed();n=len(calls);t=svc.revise(t['task_id'],Revision(hard_conditions=[],additional_source_urls=[B,C],additional_source_calls=0));assert len(calls)==n and t['calls_reserved']==1 and [e['status'] for e in t['url_ingestion']]==['pending','pending'];t=await settle(svc.resume(t['task_id'],Resume(additional_source_calls=1)));assert len(calls)==n+1 and t['url_ingestion'][1]['status']=='pending';checks.append('zero budget saves pending list; one call cannot borrow nine old unused calls')
  # Fail one item, continue the next; explicit recovery retries failed only.
  t=seed();fail.add(B);n=len(calls);t=await settle(svc.revise(t['task_id'],Revision(hard_conditions=[],additional_source_urls=[B,C],additional_source_calls=2)));assert calls[n:]==[B,C] and [e['status'] for e in t['url_ingestion']]==['failed','success'];assert t['report']=='OLD REPORT BYTES';fail.clear();t=await settle(svc.resume(t['task_id'],Resume(additional_source_calls=1)));assert calls[n:]==[B,C,B] and len(t['url_ingestion'][0]['attempts'])==2 and 'error' not in t['url_ingestion'][0];checks.append('per-URL failure durable, later URL succeeds; explicit retry excludes success and retains old attempt/report')
  t=seed();hang.add(C);n=len(calls);q=svc.revise(t['task_id'],Revision(hard_conditions=[],additional_source_urls=[B,C,D],additional_source_calls=3));await asyncio.wait_for(entered.wait(),5);await svc.cancel(q['task_id']);t=st.get(q['task_id']);assert calls[n:]==[B,C] and [e['status'] for e in t['url_ingestion']]==['success','unknown','pending'];hang.clear();st.db.close();st=Store(str(Path(tmp)/'db'));svc=ResearchService(st);svc.web._single=single;svc.web.search=forbidden; t=await settle(svc.resume(t['task_id'],Resume(additional_source_calls=2)));assert calls[n:]==[B,C,C,D] and t['calls_reserved']==5 and t['report']=='OLD REPORT BYTES';checks.append('cancel and DB reopen retains success/unknown/pending and spent calls; explicit resume never repeats B')
  n=len(calls);before=copy.deepcopy(t)
  for url in ['http://127.0.0.1/private','https://other.com/page','javascript:bad']:
   try:svc.revise(t['task_id'],Revision(hard_conditions=[],additional_source_urls=[url],additional_source_calls=1));raise AssertionError('accepted unsafe URL')
   except ValueError:pass
  try:svc.revise(t['task_id'],Revision(hard_conditions=[],supplemental_queries={'web':'new keywords'},additional_source_calls=1));raise AssertionError('ambiguous search')
  except ValueError:pass
  assert st.get(t['task_id'])==before and len(calls)==n;checks.append('unsafe/domain URL and ambiguous selected-URL keyword search rejected before mutation/request')
  t=seed();t=await settle(svc.revise(t['task_id'],Revision(hard_conditions=[],exclusions=['fixture'],additional_source_urls=[B],additional_source_calls=1)));assert any(x['document_id']!= 'web:old' for x in t['documents']);assert t['source_selection']['excluded'];checks.append('new raw evidence retained but literal exclusions still applied to candidate selection')
  t=seed();t['documents']=[];st.save(t);n=len(calls);t=await settle(svc.revise(t['task_id'],Revision(hard_conditions=[],additional_source_urls=[A],additional_source_calls=1)));assert calls[n:]==[A] and t['calls_reserved']==2 and t['url_ingestion'][0]['origin']=='legacy_selected_unconfirmed';checks.append('explicit old selected unread A enters actionable queue and fetches with new budget; historical reservation retained')
  t['status']='running';t['url_ingestion']=[{'url':B,'status':'running','attempts':[{'run_index':0,'revision_id':t['revision_id'],'status':'running'}]}];t['source_runs']=[{'platform':'web','operation':'fetch','requested_url':B,'status':'running'}];st.save(t);n=len(calls);st.recover();recovered=st.get(t['task_id']);assert recovered['status']=='waiting_for_input' and recovered['url_ingestion'][0]['status']=='unknown' and recovered['url_ingestion'][0]['attempts'][0]['status']=='unknown' and len(calls)==n;checks.append('actual Store recovery marks in-flight URL and attempt unknown, no automatic dispatch')
  st.db.close()
with deny_external_network(attempts):
 asyncio.run(main())
 for model,body in [(Revision,dict(hard_conditions=[],source_urls=[B])),(Resume,dict(mode='sources',source_urls=[B],additional_source_calls=1)),(Resume,dict(mode='assessment',model_call_limit=1,additional_source_urls=[B])),(Resume,dict(mode='report',model_call_limit=1,additional_source_urls=[B]))]:
  try:model.model_validate(body);raise AssertionError('accepted conflicting/unknown field')
  except ValidationError:pass
 with patch.object(mcp_server,'request',side_effect=lambda p,d:d):assert mcp_server.revise_research('a'*32,[],additional_source_urls=[B])['additional_source_urls']==[B];assert mcp_server.resume_research('a'*32,additional_source_urls=[B])['additional_source_urls']==[B]
 checks.append('strict revision/resume schema rejects wrong source_urls and model-stage URL conflicts; MCP forwards explicit field')
assert not attempts
Path('work/coding-additional-urls.json').write_text(json.dumps({'checks':checks,'count':len(checks),'network_attempts':attempts,'source_calls':'MockTransport only','model_calls':0},indent=2),encoding='utf-8');print(len(checks),'incremental URL contract groups passed')

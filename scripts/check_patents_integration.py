import sys,json,tempfile,asyncio,os,hashlib
from pathlib import Path
from unittest.mock import patch
sys.path[:0]=[str(Path.cwd()),str(Path.cwd()/'tests')]
import httpx
from offline_transport_guard import deny_external_network
from research_service.service import ResearchService
from research_service.storage import Store
from research_service.models import ResearchBrief
from research_service.patents_public import PublicPatents,PublicPatentConfig
from research_service.bilibili import SourceError
from research_service.clarification import DraftBrief
from research_service import mcp_server
checks=[];attempts=[]
search=Path('reports/patent-public-audit-003-search-body.txt').read_bytes();detail=Path('reports/patent-public-audit-004-detail.html.txt').read_bytes()
async def scenario(cap=2,failure=None,enabled=True,backend='public',revision_limit=None):
 with tempfile.TemporaryDirectory(dir='work') as tmp:
  st=Store(str(Path(tmp)/'db'));svc=ResearchService(st);task=st.create(ResearchBrief(query='machine learning',sources=['patents'],patents_backend=backend,max_results=1,max_source_calls=cap).model_dump());seen=[]
  if revision_limit is not None:task['revision_call_limit']=revision_limit;st.save(task)
  def handler(req):
   snap=st.get(task['task_id']);assert snap['calls_reserved']==len(seen)+1 and snap['source_runs'][-1]['status']=='running';seen.append(req.url.path)
   if failure=='timeout':raise httpx.ReadTimeout('fixture')
   if failure=='cancel':raise asyncio.CancelledError()
   if failure=='redirect':return httpx.Response(302,headers={'location':'http://127.0.0.1/private'})
   if failure=='blocked':return httpx.Response(403)
   return httpx.Response(200,content=search if req.url.path=='/xhr/query' else detail)
  adapter=PublicPatents(PublicPatentConfig(enabled=enabled),transport=httpx.MockTransport(handler));error=None
  with patch('research_service.service.PublicPatents.from_env',return_value=adapter):
   svc.patents=type('Absent',(),{'configuration_status':lambda self:{'status':'unconfigured'}})()
   try:await svc.specialized(task,'patents')
   except (SourceError,asyncio.CancelledError) as exc:error=getattr(exc,'status','cancelled')
  assert st.get(task['task_id'])['calls_reserved']==len(seen)
  st.db.close();st=Store(str(Path(tmp)/'db'));assert st.get(task['task_id'])['calls_reserved']==len(seen);st.db.close()
  return task,seen,error
async def main():
 t,seen,e=await scenario();assert seen==['/xhr/query','/patent/US12438891B1/en'] and e is None;d=t['documents'][0];assert d['abstract'] and len(d['claims'])==18 and d['read_depth']=='claims';assert all(r['quota_reservation'] is None and r['backend_version']=='google-patents-public-v1' for r in t['source_runs']);checks.append('saved real search/detail parses abstract and 18 numbered claims through service; two persistent reservations before mocked GETs, no account check')
 for cap in [0,1]:
  t,seen,e=await scenario(cap);assert len(seen)==cap and e=='quota_exhausted';assert len(t['documents'])==cap
 checks.append('zero budget zero requests; one reservation retains snippet, refuses detail')
 t,seen,e=await scenario(3,revision_limit=1);assert len(seen)==1 and e=='quota_exhausted';checks.append('revision ceiling enforced separately')
 for failure,status in [('timeout','network_error'),('cancel','unknown'),('redirect','blocked'),('blocked','blocked')]:
  t,seen,e=await scenario(failure=failure);assert len(seen)==1 and t['source_runs'][0]['status']==status
 checks.append('timeout/cancel/redirect/block retains reservation, no retry or fallback; reopened DB retains count')
 t,seen,e=await scenario(enabled=False);assert not seen and t['calls_reserved']==0 and e=='unconfigured';checks.append('explicit server enable required before reservation or dispatch')
 t,seen,e=await scenario(backend='serpapi');assert not seen and e=='unconfigured';checks.append('default SerpApi route never silently falls back')
 # Existing SerpApi per-operation preflight and durable provider quota remain intact.
 with tempfile.TemporaryDirectory(dir='work') as tmp:
  st=Store(str(Path(tmp)/'db'));svc=ResearchService(st);t=st.create(ResearchBrief(query='x',sources=['patents'],max_results=1,max_source_calls=4).model_dump());events=[]
  class Official:
   def configuration_status(self):return {'status':'unverified'}
   async def preflight(self,operation):events.append('check');assert st.get(t['task_id'])['calls_reserved']==len(events);return {'permit':'fixture'}
   async def search(self,q,n,permit):events.append('search');assert st.get(t['task_id'])['calls_reserved']==len(events);return [dict(original_id='US12345B1')]
   async def fetch(self,id,q,permit):events.append('fetch');assert st.get(t['task_id'])['calls_reserved']==len(events);return dict(original_id=id)
  svc.patents=Official();await svc.specialized(t,'patents');assert events==['check','search','check','fetch'];assert [r['operation'] for r in t['source_runs']]==['account_check','search','account_check','fetch'];st.db.close()
 checks.append('original SerpApi account-check/search/account-check/detail sequence and separate provider quota preserved')
with deny_external_network(attempts):
 asyncio.run(main())
 assert ResearchBrief(query='x').patents_backend=='serpapi';assert DraftBrief(query='x',patents_backend='public').model_dump()['patents_backend']=='public'
 with patch.object(mcp_server,'request',side_effect=lambda path,data:data):assert mcp_server.create_research('x',patents_backend='public')['patents_backend']=='public'
 checks.append('API/draft/MCP explicit backend retained; default remains SerpApi')
 with tempfile.TemporaryDirectory(dir='work') as tmp:
  st=Store(str(Path(tmp)/'db'));svc=ResearchService(st)
  with patch.dict(os.environ,{'PATENTS_PUBLIC_ENABLED':'1','PATENTS_PUBLIC_PROXY':''}):assert svc.patents_status()['backends']['public']['status']=='unverified'
  with patch.dict(os.environ,{'PATENTS_PUBLIC_ENABLED':'0','PATENTS_PUBLIC_PROXY':''}):assert svc.patents_status()['backends']['public']['status']=='unconfigured'
  with patch.dict(os.environ,{'PATENTS_PUBLIC_ENABLED':'1','PATENTS_PUBLIC_PROXY':'bad://secret'}):assert svc.patents_status()['backends']['public']['status']=='unconfigured';assert 'secret' not in json.dumps(svc.patents_status())
  st.db.close()
 checks.append('configuration status only; disabled/invalid proxy isolated, no secrets or requests')
assert not attempts
assert Path('reports/patent-public-audit-003-search-body.txt').read_bytes()==search and Path('reports/patent-public-audit-004-detail.html.txt').read_bytes()==detail
Path('work/coding-patents-integration.json').write_text(json.dumps(dict(checks=checks,count=len(checks),network_attempts=attempts,real_source_calls=0,real_model_calls=0,fixtures_sha256=[hashlib.sha256(x).hexdigest() for x in [search,detail]]),indent=2),encoding='utf-8');print(len(checks),'public patents integration groups passed')

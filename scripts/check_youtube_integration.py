import sys,json,tempfile,asyncio,os
from pathlib import Path
from unittest.mock import patch
sys.path[:0]=[str(Path.cwd()),str(Path.cwd()/'tests')]
import httpx
from offline_transport_guard import deny_external_network
from research_service.service import ResearchService
from research_service.storage import Store
from research_service.models import ResearchBrief
from research_service.youtube_public import YouTubePublic
from research_service.bilibili import SourceError
from research_service.clarification import DraftBrief
from research_service import mcp_server
checks=[];attempts=[]
async def scenario(cap=2, failure=None, backend='public',revision_limit=None):
 with tempfile.TemporaryDirectory(dir='work') as tmp:
  st=Store(str(Path(tmp)/'db'));svc=ResearchService(st);task=st.create(ResearchBrief(query='fixture',sources=['youtube'],youtube_backend=backend,max_results=1,max_source_calls=cap).model_dump());seen=[];instances=[]
  if revision_limit is not None:task['revision_call_limit']=revision_limit;st.save(task)
  def handler(req):
   snap=st.get(task['task_id']);assert snap['calls_reserved']==len(seen)+1 and snap['source_runs'][-1]['status']=='running';seen.append(req.url.path)
   if failure=='timeout':raise httpx.ReadTimeout('fixture')
   if failure=='cancel':raise asyncio.CancelledError()
   if failure=='blocked':return httpx.Response(403)
   if req.url.path=='/results':return httpx.Response(200,text='var ytInitialData = '+json.dumps({'contents':{'videoRenderer':{'videoId':'abcdefghijk','title':{'simpleText':'fixture title'}}}}))
   assert req.url.path=='/oembed';return httpx.Response(200,json={'type':'video','provider_name':'YouTube','title':'detail title'})
  def factory():
   a=YouTubePublic(transport=httpx.MockTransport(handler));instances.append(a);return a
  error=None
  with patch('research_service.service.YouTubePublic.from_env',side_effect=factory),patch.dict(os.environ,{'YOUTUBE_API_KEY':'','YOUTUBE_FREE_ONLY':''}):
   svc.youtube=type('Absent',(),{'require_configured':lambda self:(_ for _ in ()).throw(SourceError('unconfigured','fixture'))})()
   try:await svc.specialized(task,'youtube')
   except (SourceError,asyncio.CancelledError) as exc:error=getattr(exc,'status','cancelled')
  stored=st.get(task['task_id']);assert stored['calls_reserved']==len(seen)
  st.db.close();st=Store(str(Path(tmp)/'db'));assert st.get(task['task_id'])['calls_reserved']==len(seen);st.db.close()
  return task,seen,error,instances
async def main():
 t,seen,e,a=await scenario();assert seen==['/results','/oembed'] and e is None and len(a)==1 and t['documents'][0]['title']=='detail title';assert t['documents'][0]['published_at'] is None and t['documents'][0]['duration_seconds'] is None;assert all(r['quota_reservation'] is None and r['backend_version']=='youtube-public-html-oembed-v1' for r in t['source_runs']);checks.append('search/detail same isolated adapter; persisted reservation before each actual mocked GET; metadata only; reopen preserves count')
 for cap,expected in [(0,0),(1,1)]:
  t,seen,e,a=await scenario(cap);assert len(seen)==expected and e=='quota_exhausted';assert len(t['documents'])==expected
 checks.append('zero budget zero requests; one call keeps search metadata, refuses detail')
 t,seen,e,a=await scenario(3,revision_limit=1);assert len(seen)==1 and e=='quota_exhausted';checks.append('revision ceiling cannot borrow prior unused budget')
 for failure,status in [('timeout','timeout'),('cancel','unknown'),('blocked','blocked')]:
  t,seen,e,a=await scenario(failure=failure);assert len(seen)==1 and t['source_runs'][0]['status']==status
 checks.append('timeout/cancel/block retains one reservation; no retry or fallback')
 t,seen,e,a=await scenario(backend='official');assert not seen and not a and e=='unconfigured';checks.append('official remains default; unconfigured API never falls back to public')
 _,_,_,a=await scenario();_,_,_,b=await scenario();assert a[0] is not b[0];checks.append('separate task execution caches; no hidden cross-task search cache reuse')
with deny_external_network(attempts):
 asyncio.run(main())
 for bad in [123,True,[],{}]:
  try:YouTubePublic(proxy_url=bad);raise AssertionError('accepted bad proxy')
  except SourceError as e:assert e.status=='unconfigured'
 checks.append('non-string proxy is sanitized configuration failure, zero request')
 assert ResearchBrief(query='x').youtube_backend=='official';assert DraftBrief(query='x',youtube_backend='public').model_dump()['youtube_backend']=='public'
 with patch.object(mcp_server,'request',side_effect=lambda path,data:data):assert mcp_server.create_research('x',youtube_backend='public')['youtube_backend']=='public'
 checks.append('API and draft schema plus MCP forward explicit backend; legacy default official')
 with tempfile.TemporaryDirectory(dir='work') as tmp:
  st=Store(str(Path(tmp)/'db'));svc=ResearchService(st)
  with patch.dict(os.environ,{'YOUTUBE_PUBLIC_PROXY':''}):assert svc.youtube_status()['backends']['public']['status']=='unverified'
  with patch.dict(os.environ,{'YOUTUBE_PUBLIC_PROXY':'bad://secret'}):assert svc.youtube_status()['backends']['public']['status']=='unconfigured';assert 'secret' not in json.dumps(svc.youtube_status())
  st.db.close()
 checks.append('status config-only, invalid proxy isolated and no secrets exposed')
assert not attempts
Path('work/coding-youtube-integration.json').write_text(json.dumps(dict(checks=checks,count=len(checks),network_attempts=attempts,real_source_calls=0,real_model_calls=0),indent=2),encoding='utf-8');print(len(checks),'YouTube integration groups passed')

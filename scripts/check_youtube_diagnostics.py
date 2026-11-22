import sys,json,asyncio,hashlib,tempfile,logging
from pathlib import Path
from unittest.mock import patch
sys.path[:0]=[str(Path.cwd()),str(Path.cwd()/'tests')];logging.disable(logging.CRITICAL)
import httpx
from offline_transport_guard import deny_external_network
from research_service.youtube_public import YouTubePublic,safe_diagnostics,MAX_BYTES,BACKEND_VERSION
from research_service.bilibili import SourceError
from research_service.service import ResearchService
from research_service.storage import Store
from research_service.models import ResearchBrief
checks=[];attempts=[];secret='SYNTHETIC_VISITOR_COOKIE_QUERY_SECRET'
async def request(body=b'',status=200,stream=None,network_failure=False):
 calls=[]
 def handler(req):
  calls.append(str(req.url))
  if network_failure:raise httpx.ConnectError(secret)
  return httpx.Response(status,content=None if stream else body,stream=stream,headers={'content-type':'text/html; visitor='+secret,'set-cookie':secret,'x-visitor':secret})
 a=YouTubePublic(transport=httpx.MockTransport(handler));err=None;result=None
 try:result=await a.search_page('fixture',20)
 except (SourceError,asyncio.CancelledError) as e:err=e
 assert len(calls)==1
 diag=a._last_diagnostics;assert secret not in json.dumps(diag)
 if err is not None:assert err.diagnostics==diag
 return a,err,result
class Broken(httpx.AsyncByteStream):
 def __init__(self,cancel=False):self.cancel=cancel
 async def __aiter__(self):
  yield b'x'*65536
  if self.cancel:raise asyncio.CancelledError()
  raise httpx.ReadTimeout(secret)
async def main():
 raw=Path('reports/youtube-public-diagnostic-001-response.txt').read_bytes();assert len(raw)==1453651
 a,e,r=await request(raw);d=a._last_diagnostics;assert e is None and len(r['documents'])==17 and d['body_bytes_read']==len(raw) and d['body_sha256']==hashlib.sha256(raw).hexdigest() and d['body_complete'] and d['has_initial_data_assignment'];checks.append('saved1453651-byte response parses same17 metadata via one mocked request; exact body hash/count and complete markers; original file unchanged')
 for raw,expected in [(('<html><title>'+secret+'</title>missing data</html>').encode(),'unavailable'),(('<form action="https://consent.youtube.com">'+secret+'</form>').encode(),'challenge_required'),(b'var ytInitialData = invalid','unavailable')]:
  a,e,r=await request(raw);assert e.status==expected and e.diagnostics['body_complete'] and e.diagnostics['body_sha256']==hashlib.sha256(raw).hexdigest();assert e.diagnostics['content_type']=='text/html';assert secret not in str(e)
 checks.append('missing initialData/consent/malformed JSON keep safe complete-body diagnostics; no page/title/header/visitor content exported')
 a,e,r=await request(b'secret',403);assert e.status=='blocked' and e.diagnostics['http_status']==403 and e.diagnostics['body_bytes_read']==0 and not e.diagnostics['body_complete'];checks.append('non200 does not add body read; HTTP status retained, body incomplete')
 for cancel in [False,True]:
  a,e,r=await request(stream=Broken(cancel));d=e.diagnostics;assert d['body_bytes_read']==65536 and d['body_sha256']==hashlib.sha256(b'x'*65536).hexdigest() and not d['body_complete']
 checks.append('midstream timeout/cancel retain exact consumed-prefix count/hash, incomplete; no second request')
 a,e,r=await request(network_failure=True);assert e.status=='network_error' and e.diagnostics['http_status'] is None and e.diagnostics['body_sha256'] is None and e.diagnostics['body_bytes_read']==0;checks.append('no-response network error stays unknown, no invented response/hash')
 a,e,r=await request(b'x'*(MAX_BYTES+1));assert e.status=='unavailable' and e.diagnostics['body_bytes_read']==MAX_BYTES+1 and not e.diagnostics['body_complete'];checks.append('original2MB cap still fails oversized body; no retry or changed timeout')
 with tempfile.TemporaryDirectory(dir='work') as tmp:
  st=Store(str(Path(tmp)/'db'));svc=ResearchService(st);t=st.create(ResearchBrief(query='fixture',sources=['youtube'],youtube_backend='public',max_source_calls=2,max_results=1).model_dump());calls=[]
  def handler(req):
   snap=st.get(t['task_id']);assert snap['calls_reserved']==1 and snap['source_runs'][-1]['status']=='running';calls.append(req);return httpx.Response(200,text='<html>'+secret+'</html>',headers={'content-type':'text/html; token='+secret,'set-cookie':secret})
  a=YouTubePublic(transport=httpx.MockTransport(handler))
  with patch('research_service.service.YouTubePublic.from_env',return_value=a):await svc.run(t['task_id'])
  saved=st.get(t['task_id']);assert len(calls)==1 and saved['calls_reserved']==1 and saved['status']=='partial' and saved['source_runs'][0]['diagnostics']['body_complete'];assert secret not in json.dumps(saved)
  st.db.close();st=Store(str(Path(tmp)/'db'));assert st.get(t['task_id'])==saved;st.db.close()
 checks.append('actual service worker preserves failure diagnostics after reserved single GET and DB reopen; no retry/oEmbed, no synthetic secrets')
 # Detail parse errors must carry the latest response, not the search response.
 seen=[]
 def detail_handler(req):
  seen.append(req.url.path)
  if req.url.path=='/results':return httpx.Response(200,text='var ytInitialData = '+json.dumps({'contents':{'videoRenderer':{'videoId':'abcdefghijk','title':{'simpleText':'fixture'}}}}),headers={'content-type':'text/html'})
  return httpx.Response(200,content=b'invalid json',headers={'content-type':'application/json; visitor='+secret})
 a=YouTubePublic(transport=httpx.MockTransport(detail_handler));await a.search('fixture',1)
 try:await a.fetch('abcdefghijk','fixture');raise AssertionError('accepted malformed detail')
 except SourceError as exc:assert exc.diagnostics['body_sha256']==hashlib.sha256(b'invalid json').hexdigest() and exc.diagnostics['content_type']=='application/json' and exc.diagnostics['body_bytes_read']==12
 assert seen==['/results','/oembed'];checks.append('explicit oEmbed parse failure records latest detail response only; no stale search diagnostics or extra request')
 hostile={'http_status':True,'content_type':'text/'+secret,'body_bytes_read':True,'body_sha256':secret,'body_complete':True,'has_consent_marker':False,'headers':{'Cookie':secret},'body':secret,'title':secret,'query_token':secret}
 assert safe_diagnostics(hostile)=={'body_complete':True,'has_consent_marker':False};checks.append('strict primitive whitelist drops arbitrary fields, malformed hashes/MIME, bool-as-int and secret strings')
with deny_external_network(attempts):asyncio.run(main())
assert not attempts
Path('work/coding-youtube-diagnostics.json').write_text(json.dumps({'checks':checks,'count':len(checks),'network_attempts':attempts,'real_source_calls':0,'real_model_calls':0},indent=2),encoding='utf-8');print(len(checks),'YouTube diagnostics groups passed')

"""Independent frozen diagnostics only: real adapter + service.invoke/run + isolated SQLite."""
import asyncio,copy,hashlib,html,io,json,subprocess,sys,zipfile,os,traceback
from pathlib import Path
from unittest.mock import patch
import httpx
from offline_transport_guard import deny_external_network
ROOT=Path(__file__).resolve().parents[1];SNAP=ROOT/'tests/clarification-064-snapshot';SNAP.mkdir(exist_ok=True)
with zipfile.ZipFile(io.BytesIO(subprocess.check_output(['git','archive','--format=zip','2887a78','research_service'],cwd=ROOT))) as z:z.extractall(SNAP)
sys.path.insert(0,str(SNAP))
for k in list(os.environ):
 if any(x in k for x in ['API_KEY','ACCESS_TOKEN','PROXY','MODEL_CONFIG','LOCAL_ROOTS']):os.environ.pop(k,None)
from research_service.youtube_public import YouTubePublic,safe_diagnostics,MAX_BYTES,BACKEND_VERSION
from research_service.service import ResearchService
from research_service.storage import Store
from research_service.models import ResearchBrief
from research_service.bilibili import SourceError
samples=next(json.loads(x)['sample'] for x in (ROOT/'reports/youtube-keyless-audit-002-search.jsonl').read_text(encoding='utf-8').splitlines() if json.loads(x).get('stage')=='site_video_results')
metadata=next(json.loads(x)['fields'] for x in (ROOT/'reports/youtube-keyless-audit-002-oembed.jsonl').read_text(encoding='utf-8').splitlines() if json.loads(x).get('stage')=='metadata')
SEARCH=('<script>var ytInitialData = '+json.dumps({'contents':{'results':[{'videoRenderer':samples[0]}]}})+';</script>').encode()
checks=[];obs={};attempts=[];serial=0
ALLOWED={'http_status','content_type','body_bytes_read','body_sha256','body_complete','has_initial_data_assignment','has_video_renderer','has_consent_marker','has_captcha_marker'}
async def check(name,fn):
 try:await fn();checks.append(dict(name=name,status='pass'))
 except Exception as e:checks.append(dict(name=name,status='fail',error=str(e),traceback=traceback.format_exc()))
async def scenario(handler,cancel_event=None):
 global serial
 serial+=1;db=SNAP/f'case-{serial}.sqlite'
 if db.exists():db.unlink()
 store=Store(str(db));service=ResearchService(store);task=store.create(ResearchBrief(query='offline diagnostics',sources=['youtube'],youtube_backend='public',max_results=1,max_source_calls=2,generate_report=False).model_dump());requests=[]
 async def send(req):
  persisted=Store(str(db));t=persisted.get(task['task_id']);persisted.db.close();assert t['source_runs'][-1]['status']=='running' and t['calls_reserved']==len(requests)+1
  requests.append(dict(method=req.method,path=req.url.path));r=handler(req);return await r if hasattr(r,'__await__') else r
 adapter=YouTubePublic(transport=httpx.MockTransport(send))
 with patch.object(YouTubePublic,'from_env',return_value=adapter):
  worker=asyncio.create_task(service.run(task['task_id']))
  if cancel_event is not None:await asyncio.wait_for(cancel_event.wait(),5);worker.cancel()
  try:await worker
  except asyncio.CancelledError:pass
 t=store.get(task['task_id']);store.db.close();reopened=Store(str(db));assert reopened.get(t['task_id'])==t;reopened.db.close()
 assert t['calls_reserved']==len(requests);assert all(r.get('retries',0)==0 for r in t['source_runs'])
 for r in t['source_runs']:
  if 'diagnostics' in r:assert set(r['diagnostics'])<=ALLOWED
 assert 'SECRET_SENTINEL' not in json.dumps(t)
 return t,requests
async def main():
 async def whitelist():
  value=dict(http_status=200,content_type='application/json',body_bytes_read=MAX_BYTES+65536,body_sha256='a'*64,body_complete=False,has_initial_data_assignment=True,has_video_renderer=False,has_consent_marker=False,has_captcha_marker=False,headers={'authorization':'SECRET_SENTINEL'},url='https://secret.invalid',body='SECRET_SENTINEL',other={'a':[1]})
  clean=safe_diagnostics(value);assert set(clean)==ALLOWED and clean is not value and 'SECRET_SENTINEL' not in json.dumps(clean)
  for field,vals in {'http_status':[True,99,600,'200'], 'content_type':['secret/type','text/html; SECRET_SENTINEL'], 'body_bytes_read':[True,-1,MAX_BYTES+65537,1.0], 'body_sha256':['A'*64,'g'*64,'a'*63], 'body_complete':[1,'true',None]}.items():
   for v in vals:assert field not in safe_diagnostics({field:v}),(field,v)
  assert safe_diagnostics(['secret'])=={};assert len(json.dumps(clean))<600
  obs['whitelist']=clean
 await check('strict primitive whitelist enums bounds bool types no headers URLs page text nested extras',whitelist)
 async def status_errors():
  for code in (302,401,403,429,500):
   t,r=await scenario(lambda req,code=code:httpx.Response(code,content=b'SECRET_SENTINEL',headers={'Content-Type':'private/SECRET_SENTINEL','Set-Cookie':'SECRET_SENTINEL','Location':'https://consent.youtube.com/?token=SECRET_SENTINEL'}));assert len(r)==1
   d=t['source_runs'][0]['diagnostics'];assert d['http_status']==code and d['content_type']=='other' and d['body_bytes_read']==0 and d['body_sha256']==hashlib.sha256(b'').hexdigest() and not d['body_complete'];assert not d['has_consent_marker']
  obs['http_error_last']=t['source_runs'][0]
 await check('non200 and redirect persist status without reading secret response body no follow retry',status_errors)
 async def parse_failures():
  for content in (b'<html>SECRET_SENTINEL</html>',b'<script>ytInitialData = {broken SECRET_SENTINEL</script>',b'<form action="https://consent.youtube.com/SECRET_SENTINEL">captcha</form>'):
   t,r=await scenario(lambda req:httpx.Response(200,content=content,headers={'Content-Type':'TEXT/HTML; charset=utf-8; SECRET_SENTINEL'}));d=t['source_runs'][0]['diagnostics'];assert len(r)==1 and d['body_complete'] and d['body_bytes_read']==len(content) and d['body_sha256']==hashlib.sha256(content).hexdigest() and d['content_type']=='text/html'
   assert d['has_initial_data_assignment']==(b'ytInitialData' in content)
  obs['challenge']=t['source_runs'][0]
 await check('HTML schema failure challenge complete body hash size markers stored no raw page leakage',parse_failures)
 async def oembed():
  bad=b'{"type":"not_video","token":"SECRET_SENTINEL"}'
  t,r=await scenario(lambda req:httpx.Response(200,content=SEARCH if req.url.path=='/results' else bad,headers={'Content-Type':'application/json'}));assert len(r)==2 and r[1]['path']=='/oembed';d=t['source_runs'][1]['diagnostics'];assert d['body_sha256']==hashlib.sha256(bad).hexdigest() and not d['has_initial_data_assignment'];assert t['source_runs'][0]['status']=='success'
  obs['oembed']=t['source_runs'][1]
 await check('search success then invalid oEmbed fresh diagnostics no stale search fields two requests only',oembed)
 class Stream(httpx.AsyncByteStream):
  def __init__(self,mode,event=None):self.mode=mode;self.event=event;self.yielded=[]
  async def __aiter__(self):
   if self.mode=='over':
    for i in range(33):
     chunk=b'A'*65536 if i<30 else b'A'*(MAX_BYTES-30*65536)+b'captcha SECRET_SENTINEL'+b'Z'*(65536-(MAX_BYTES-30*65536)-len(b'captcha SECRET_SENTINEL')) if i==30 else b'UNEXPECTED_NEXT'
     self.yielded.append(chunk);yield chunk
   else:
    chunk=b'ytInitialData = SECRET_SENTINEL'+b'A'*(65536-len(b'ytInitialData = SECRET_SENTINEL'));self.yielded.append(chunk);yield chunk
    if self.mode=='timeout':raise httpx.ReadTimeout('SECRET_SENTINEL')
    self.event.set();await asyncio.Event().wait()
 async def overflow():
  stream=Stream('over');t,r=await scenario(lambda req:httpx.Response(200,stream=stream,headers={'Content-Type':'text/html'}));d=t['source_runs'][0]['diagnostics'];assert len(r)==1 and not d['body_complete'] and d['body_bytes_read']>MAX_BYTES and d['body_bytes_read']<=MAX_BYTES+65536
  assert d['body_sha256']==hashlib.sha256(b''.join(stream.yielded)).hexdigest();assert len(stream.yielded)==31 and not d['has_captcha_marker'];obs['oversize']=dict(diagnostics=d,chunks_yielded=len(stream.yielded),meaning='Hash counts consumed bytes including rejected overflow chunk; markers inspect only retainedMAX_BYTES prefix, false does not prove absence.')
 await check('size cap stops before extra chunk bounded retained prefix hash consumed overflow bytes marker caveat',overflow)
 async def interrupted():
  for mode in ('timeout','cancel'):
   event=asyncio.Event();stream=Stream(mode,event);t,r=await scenario(lambda req:httpx.Response(200,stream=stream,headers={'Content-Type':'text/html'}),event if mode=='cancel' else None);d=t['source_runs'][0]['diagnostics'];assert len(r)==1 and not d['body_complete'] and d['body_bytes_read']==65536 and d['body_sha256']==hashlib.sha256(b''.join(stream.yielded)).hexdigest();assert t['source_runs'][0]['status']==('timeout' if mode=='timeout' else 'unknown');obs[mode]=t['source_runs'][0]
 await check('partial stream timeout cancellation diagnostics survive Store reopen one reserved request',interrupted)
 async def service_filter():
  global serial
  serial+=1;db=SNAP/f'injected-{serial}.sqlite'
  if db.exists():db.unlink()
  store=Store(str(db));service=ResearchService(store);t=store.create(ResearchBrief(query='fixture',sources=['youtube'],max_source_calls=1).model_dump())
  async def fail():
   e=SourceError('unavailable','safe message');e.diagnostics={'http_status':200,'body_bytes_read':1,'body_sha256':'a'*64,'headers':{'token':'SECRET_SENTINEL'},'body':'SECRET_SENTINEL','has_captcha_marker':'SECRET_SENTINEL'};raise e
  try:await service.invoke(t,'search',fail,platform='youtube',backend_version=BACKEND_VERSION)
  except SourceError:pass
  row=store.get(t['task_id']);assert set(row['source_runs'][0]['diagnostics'])<=ALLOWED and 'SECRET_SENTINEL' not in json.dumps(row);store.db.close()
 await check('service applies whitelist again before persistent write even malicious adapter diagnostics',service_filter)
 async def positive():
  t,r=await scenario(lambda req:httpx.Response(200,content=SEARCH if req.url.path=='/results' else json.dumps(metadata).encode(),headers={'Content-Type':'application/json'}));assert len(r)==2 and all(x['status']=='success' for x in t['source_runs']) and t['documents'][0]['read_depth']=='metadata';assert all(not x.get('diagnostics') for x in t['source_runs']);obs['positive_requests']=r
 await check('saved002 positive metadata still exactly search and detail no added diagnostic HTTP',positive)
with deny_external_network(attempts):asyncio.run(main())
d=dict(iteration=64,freeze='2887a78',checks=checks,observations=obs,network_attempts=attempts,model_calls=0,limits=['Diagnostics observability only; does not repair or revalidate root060 live failure. No live external source or model call.','Actual adapter HTTP through MockTransport and real ResearchService/Store; saved002 fields wrapped in synthetic search HTML.','HTTP non200 bodies intentionally unread: empty hash means zero bytes consumed, not hash of server page; false markers are not proof of absence.','Oversize digest covers consumed chunk bytes while marker scan covers retained prefix only.'])
s=json.dumps(d,ensure_ascii=False,indent=2);(ROOT/'reports/testing-064-evidence.json').write_text(s,encoding='utf-8');(ROOT/'reports/testing-064.html').write_text('<!doctype html><meta charset="utf-8"><h1>064 YouTube诊断白名单与落库独立测试</h1><p>固定2887a78，复现 python tests/testing_youtube_diagnostics_064.py。仅离线诊断，不是root060 live问题修复证据。</p><pre>'+html.escape(s)+'</pre>',encoding='utf-8');(ROOT/'coordination/testing-status.json').write_text(s,encoding='utf-8');sys.stdout.reconfigure(encoding='utf-8');print(json.dumps(checks,ensure_ascii=False,indent=2))

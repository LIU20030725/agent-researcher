"""Independent offline contract tests, frozen optional YouTubePublic module only."""
import asyncio,copy,hashlib,html,io,json,os,subprocess,sys,uuid,zipfile
from pathlib import Path
from unittest.mock import patch
import httpx
from offline_transport_guard import deny_external_network
ROOT=Path(__file__).resolve().parents[1];SNAP=ROOT/'tests/clarification-052-youtube-snapshot';SNAP.mkdir(exist_ok=True)
files=['research_service/__init__.py','research_service/youtube_public.py','research_service/bilibili.py','research_service/storage.py']
with zipfile.ZipFile(io.BytesIO(subprocess.check_output(['git','archive','--format=zip','be3052c',*files],cwd=ROOT))) as z:z.extractall(SNAP)
hashes={n:hashlib.sha256((SNAP/n).read_bytes()).hexdigest() for n in files};sys.path.insert(0,str(SNAP))
from research_service.youtube_public import YouTubePublic,parse_search,MAX_BYTES,SEARCH_URL,OEMBED_URL
from research_service.bilibili import SourceError
samples=next(json.loads(x)['sample'] for x in (ROOT/'reports/youtube-keyless-audit-002-search.jsonl').read_text(encoding='utf-8').splitlines() if json.loads(x).get('stage')=='site_video_results')
metadata=next(json.loads(x)['fields'] for x in (ROOT/'reports/youtube-keyless-audit-002-oembed.jsonl').read_text(encoding='utf-8').splitlines() if json.loads(x).get('stage')=='metadata')
ID=samples[0]['videoId'];checks=[];obs={};attempts=[]
def page(items):return '<script>var ytInitialData = '+json.dumps({'contents':{'results':[{'videoRenderer':r} for r in items]}},ensure_ascii=False)+';</script>'
def client(handler,**kw):
    calls=[]
    async def send(r):
        calls.append(dict(method=r.method,url=str(r.url),cookie=r.headers.get('cookie'),authorization=r.headers.get('authorization')))
        result=handler(r)
        if hasattr(result,'__await__'):result=await result
        return result
    return YouTubePublic(transport=httpx.MockTransport(send),**kw),calls
async def error(fn,code):
    try:await fn();raise AssertionError('expected '+code)
    except SourceError as e:assert e.status==code,(e.status,code);assert 'SYNTHETIC_PRIVATE' not in e.message;return e.message
async def check(name,fn):
    try:await fn();checks.append(dict(name=name,status='pass'))
    except Exception as e:
        import traceback
        checks.append(dict(name=name,status='fail',error=str(e),traceback=traceback.format_exc()))
async def main():
    async def real_fields():
        def handler(r):return httpx.Response(200,text=page(samples),headers={'Set-Cookie':'session=SYNTHETIC_PRIVATE'}) if r.url.path=='/results' else httpx.Response(200,json=metadata)
        a,c=client(handler);r=await a.search_page('GPT Researcher',3);assert r['status']=='success' and r['http_requests']==1 and r['next_cursor'] is None and len(c)==1
        d=r['documents'][0];assert d['original_id']==ID and d['title']==samples[0]['title']['runs'][0]['text'] and d['author']==samples[0]['ownerText']['runs'][0]['text'];assert d['raw']['search']['lengthText']=='12:12' and d['raw']['search']['publishedTimeText']=='2y ago'
        f=await a.fetch(ID,'GPT Researcher');assert len(c)==2 and f['raw']['oembed']==metadata;assert f['read_depth']=='metadata' and f['subtitle_status']=='not_requested' and f['media_status']=='not_read' and f['published_at'] is None and f['duration_seconds'] is None and f['description']=='';assert not any(x['cookie'] or x['authorization'] for x in c);assert all(x['method']=='GET' for x in c)
        expected=hashlib.sha256(json.dumps(f['raw'],ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest();assert f['field_sha256']==expected;obs['recorded002_contract']=dict(video_id=ID,raw=f['raw'],field_sha256=expected,calls=c,fixture_note='Actual002 retained fields inside synthetic HTML/contents; not complete captured HTML and not module live traffic')
    await check('002 recorded metadata field contract one search one oEmbed GET no cookies or invented media/date',real_fields)
    async def validation():
        a,c=client(lambda r:httpx.Response(200,text=page(samples)))
        for q,limit in [('',5),(' ',5),('q',True),('q',0),('q',21),('q'*501,5),(None,5)]:await error(lambda q=q,limit=limit:a.search_page(q,limit),'failed')
        for vid in ['https://youtube.com/watch?v='+ID,'../'+ID,'a'*10,'a'*12,None]:await error(lambda vid=vid:a.fetch(vid),'failed')
        await error(lambda:a.fetch(ID),'unconfigured');assert c==[]
        r=await a.search_page('q'*500,20);assert len(c)==1 and r['documents']
    await check('query limit bool and video-ID boundaries invalid operations zero GET',validation)
    async def query_cache():
        a,c=client(lambda r:httpx.Response(200,text=page(samples)) if r.url.path=='/results' else httpx.Response(200,json=metadata))
        await a.search('A');n=len(c);await error(lambda:a.fetch(ID,'B'),'failed');assert len(c)==n
        await a.search('B');n=len(c);await error(lambda:a.fetch(ID,'A'),'failed');assert len(c)==n
        d=await a.fetch(ID);assert d['query']=='B' and len(c)==n+1
        other,cc=client(lambda r:httpx.Response(200,json=metadata));await error(lambda:other.fetch(ID),'unconfigured');assert not cc
        obs['cross_query']='Same ID searched underB overwrites priorA provenance; A fetch rejected, empty query inherits latestB. No cross-instance registration.'
    await check('same-instance registration and cross-query overwrite empty-query inheritance no implicit refetch',query_cache)
    async def eviction():
        def handler(r):
            if r.url.path=='/oembed':return httpx.Response(200,json=metadata)
            batch=int(r.url.params['search_query']);return httpx.Response(200,text=page([{'videoId':f'{i:011d}','title':{'simpleText':str(i)}} for i in range(batch*20,batch*20+20)]))
        a,c=client(handler)
        for batch in range(6):assert len(await a.search(str(batch),20))==20
        assert len(a._known)==100;n=len(c);await error(lambda:a.fetch('00000000000'),'unconfigured');assert len(c)==n
        assert (await a.fetch('00000000119','5'))['query']=='5';assert len(c)==n+1
        obs['cache_limit']=dict(search_gets=6,registered=100,oldest_rejected_without_GET=True,policy='bounded insertion-order dictionary; no persistence/recovery registration')
    await check('cache100 boundary evicted ID zero GET retained latest ID one GET no fallback',eviction)
    async def parse_cases():
        cases=[('<form action="https://consent.youtube.com/save"></form>','challenge_required'),('<div id="captcha">SYNTHETIC_PRIVATE</div>','challenge_required'),('no initial JSON','unavailable'),('var ytInitialData = broken','unavailable'),('var ytInitialData = []','unavailable'),('var ytInitialData = {"contents":null}','unavailable')]
        for text,status in cases:
            a,c=client(lambda r,t=text:httpx.Response(200,text=t));await error(lambda:a.search('q'),status);assert len(c)==1
        a,c=client(lambda r:httpx.Response(200,text=page([])));r=await a.search_page('q');assert r['status']=='empty' and r['documents']==[] and len(c)==1
        a,c=client(lambda r:httpx.Response(200,text=page([{'videoId':'bad'}])));assert (await a.search_page('q'))['status']=='empty';assert len(c)==1
        obs['classification_note']='No valid videoRenderer after validation yields empty, including invalid-ID-only contents; invalid caller IDs are failed before HTTP. Missing/malformed page is unavailable.'
    await check('challenge unavailable verified empty and invalid renderer-ID classification separated',parse_cases)
    async def http_errors():
        for status,code,headers in [(301,'blocked',{'Location':'https://example.com/fallback'}),(302,'challenge_required',{'Location':'https://consent.youtube.com/'}),(303,'challenge_required',{'Location':'https://accounts.google.com/'}),(401,'auth_required',{}),(403,'blocked',{}),(404,'not_found',{}),(429,'rate_limited',{}),(500,'unavailable',{})]:
            a,c=client(lambda r,s=status,h=headers:httpx.Response(s,text='SYNTHETIC_PRIVATE',headers=h));await error(lambda:a.search('q'),code);assert len(c)==1 and c[0]['url'].startswith(SEARCH_URL)
    await check('HTTP statuses and redirects classified one GET never followed retried or paid-fallback',http_errors)
    async def byte_limits():
        base=page([]).encode();exact=base+b' '*(MAX_BYTES-len(base))
        a,c=client(lambda r:httpx.Response(200,content=exact));assert (await a.search_page('q'))['status']=='empty' and len(c)==1
        a,c=client(lambda r:httpx.Response(200,content=exact+b'X'));await error(lambda:a.search('q'),'unavailable');assert len(c)==1
    await check('stream response exact2MB accepted 2MBplus1 rejected without second GET',byte_limits)
    async def transport_errors():
        for exception,code in [(httpx.ReadTimeout('SYNTHETIC_PRIVATE'),'timeout'),(httpx.ConnectError('SYNTHETIC_PRIVATE'),'network_error')]:
            def fail(r,e=exception):raise e
            a,c=client(fail);await error(lambda:a.search('q'),code);assert len(c)==1
    await check('timeout and transport failure one attempt diagnostics do not leak response text',transport_errors)
    async def cancel():
        entered=asyncio.Event()
        async def pending(r):entered.set();await asyncio.Future()
        a,c=client(pending);task=asyncio.create_task(a.search('q'));await entered.wait();task.cancel()
        try:await task;raise AssertionError('cancel swallowed')
        except asyncio.CancelledError:pass
        assert len(c)==1 and a._known=={}
    await check('cancellation propagates one in-flight GET no cache registration retry',cancel)
    async def bad_oembed():
        for payload in ['{bad','[]','{"type":"photo","provider_name":"YouTube","title":"x"}','{"type":"video","provider_name":"Other","title":"x"}']:
            a,c=client(lambda r,t=payload:httpx.Response(200,text=page(samples)) if r.url.path=='/results' else httpx.Response(200,text=t));await a.search('q');await error(lambda:a.fetch(ID,'q'),'unavailable');assert len(c)==2
    await check('malformed oEmbed never upgrades metadata or retries',bad_oembed)
    async def duplicate_and_copy():
        a,c=client(lambda r:httpx.Response(200,text=page([samples[0],samples[0],{'videoId':'invalid'},samples[1]])) if r.url.path=='/results' else httpx.Response(200,json={**metadata,'thumbnail_url':'javascript:evil'}))
        docs=await a.search('q',2);assert len(docs)==2 and [x['original_id'] for x in docs]==[ID,samples[1]['videoId']];docs[0]['url']='http://evil.invalid';docs[0]['query']='tamper';d=await a.fetch(ID,'q');assert c[-1]['url'].startswith(OEMBED_URL) and 'evil.invalid' not in c[-1]['url'];assert d['thumbnail_url'] is None;d['raw']['search']['title']='tamper';assert (await a.fetch(ID,'q'))['raw']['search']['title']!='tamper'
    await check('dedup limit defensive cache copies and unsafe thumbnail reference never navigated',duplicate_and_copy)
    async def proxy_configuration():
        for value in ['socks5://127.0.0.1:9','http://user:SYNTHETIC_PRIVATE@localhost:9','http://localhost:9/path','http://localhost:9/?q=x','http://localhost:bad']:
            try:YouTubePublic(proxy_url=value);raise AssertionError('bad proxy accepted')
            except SourceError as e:assert e.status=='unconfigured' and 'SYNTHETIC_PRIVATE' not in e.message
        with patch.dict(os.environ,{'HTTP_PROXY':'http://ambient.invalid:1','HTTPS_PROXY':'http://ambient.invalid:2','YOUTUBE_PUBLIC_PROXY':'http://127.0.0.1:9999'}):
            assert YouTubePublic()._proxy_url is None and YouTubePublic.from_env()._proxy_url=='http://127.0.0.1:9999'
        real=httpx.AsyncClient;captured=[]
        def factory(**kw):
            captured.append(dict(proxy=kw.get('proxy'),trust_env=kw.get('trust_env'),follow_redirects=kw.get('follow_redirects'),timeout=kw.get('timeout'),cookies_supplied='cookies' in kw));kw['proxy']=None;kw['transport']=httpx.MockTransport(lambda r:httpx.Response(200,text=page([])));return real(**kw)
        with patch('httpx.AsyncClient',factory):await YouTubePublic(proxy_url='http://127.0.0.1:9999').search('q')
        assert captured==[dict(proxy='http://127.0.0.1:9999',trust_env=False,follow_redirects=False,timeout=8,cookies_supplied=False)];obs['proxy_constructor_contract']=captured
    await check('explicit proxy only ambient env disabled invalid proxy rejected client settings recorded',proxy_configuration)
    async def nonstring_proxy():
        try:YouTubePublic(proxy_url=123);raise AssertionError('non-string proxy accepted')
        except SourceError as e:assert e.status=='unconfigured'
    await check('direct Python non-string proxy returns structured unconfigured error',nonstring_proxy)
    async def internal_endpoint():
        a,c=client(lambda r:httpx.Response(200,text=''))
        await error(lambda:a._request('https://example.invalid',{}),'failed');assert not c
    await check('nonallowlisted endpoint rejected before GET',internal_endpoint)
    unchanged=all(hashlib.sha256((SNAP/n).read_bytes()).hexdigest()==v for n,v in hashes.items());assert unchanged and attempts==[]
    data=dict(role='testing',iteration=52,snapshot_commit='be3052c',hashes=hashes,snapshot_unchanged=unchanged,checks=checks,observations=obs,network_attempts=attempts,live_requests=0,model_calls=0,open_issues=[dict(severity='P3',status='open',trigger='Direct Python YouTubePublic(proxy_url=123)',actual='AttributeError instead of structured SourceError unconfigured; no request',scope='Non-string direct constructor only; from_env values are strings, no demonstrated configured-route failure')] if any(x['status']=='fail' for x in checks) else [],limits=['Module-only frozen archive plus same-commit SourceError/clock dependencies; current coding files not imported or edited','Actual httpx streaming/MockTransport exercised under socket/DNS deny guard. Explicit proxy branch records real constructor arguments then test factory substitutes mock transport; no real proxy CONNECT test','002 video/oEmbed fields reused inside synthetic search HTML, not complete captured response; earlier live probe is not this module live acceptance','Same ID across queries stores latest search provenance; cache100 is instance-local insertion-order, no persistence or automatic refetch','No shared service ledger reservation, UI/MCP integration, real challenge handling completeness, subtitles/video/content reading or live module release acceptance'])
    s=json.dumps(data,ensure_ascii=False,indent=2);(ROOT/'reports/testing-052-evidence.json').write_text(s,encoding='utf-8');(ROOT/'reports/testing-052.html').write_text('<!doctype html><meta charset="utf-8"><h1>052 YouTubePublic模块独立离线验收</h1><p>复现：.venv/Scripts/python.exe tests/testing_youtube_public_052.py。固定be3052c模块归档；真实httpx流式代码+MockTransport，socket/DNS拒绝探针。002只供已记录字段夹具，绝不计为本模块live。每组结果与剩余边界如下。</p><pre>'+html.escape(s)+'</pre>',encoding='utf-8');(ROOT/'coordination/testing-status.json').write_text(s,encoding='utf-8');sys.stdout.reconfigure(encoding='utf-8');print(json.dumps(dict(checks=checks,network_attempts=attempts),ensure_ascii=False,indent=2))
if __name__=='__main__':
    with deny_external_network(attempts):asyncio.run(main())

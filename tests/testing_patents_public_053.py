"""Optional PublicPatents frozen module, offline independently retained fixtures."""
import asyncio,copy,hashlib,html,io,json,os,subprocess,sys,zipfile
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs
import httpx
from bs4 import BeautifulSoup
from offline_transport_guard import deny_external_network
ROOT=Path(__file__).resolve().parents[1];SNAP=ROOT/'tests/clarification-053-patent-snapshot';SNAP.mkdir(exist_ok=True)
files=['research_service/__init__.py','research_service/patents_public.py','research_service/patents.py','research_service/bilibili.py','research_service/storage.py']
with zipfile.ZipFile(io.BytesIO(subprocess.check_output(['git','archive','--format=zip','b20cd4d',*files],cwd=ROOT))) as z:z.extractall(SNAP)
hashes={n:hashlib.sha256((SNAP/n).read_bytes()).hexdigest() for n in files};sys.path.insert(0,str(SNAP))
import research_service.patents_public as m
from research_service.bilibili import SourceError
SEARCH=(ROOT/'reports/patent-public-audit-003-search-body.txt').read_bytes();DETAIL=(ROOT/'reports/patent-public-audit-004-detail.html.txt').read_bytes();ID='US12438891B1';checks=[];obs={};attempts=[]
def client(handler,config=None):
    calls=[]
    async def send(r):
        calls.append(dict(method=r.method,url=str(r.url),cookie=r.headers.get('cookie'),authorization=r.headers.get('authorization'),accept_encoding=r.headers.get('accept-encoding')));v=handler(r);return await v if hasattr(v,'__await__') else v
    return m.PublicPatents(config or m.PublicPatentConfig(enabled=True),transport=httpx.MockTransport(send)),calls
async def error(fn,code):
    try:await fn();raise AssertionError('expected '+code)
    except SourceError as e:assert e.status==code,(code,e.status);assert 'SYNTHETIC_PRIVATE' not in e.message
async def check(name,fn):
    try:await fn();checks.append(dict(name=name,status='pass'))
    except Exception as e:
        import traceback
        checks.append(dict(name=name,status='fail',error=str(e),traceback=traceback.format_exc()))
async def main():
    async def actual_fixtures():
        a,c=client(lambda r:httpx.Response(200,content=SEARCH if r.url.path=='/xhr/query' else DETAIL,headers={'Set-Cookie':'session=SYNTHETIC_PRIVATE'}));docs=await a.search('machine learning anomaly',5);assert len(docs)==5 and len(c)==1
        assert parse_qs(parse_qs(c[0]['url'].split('?',1)[1])['url'][0])=={'q':['machine learning anomaly'],'num':['5']}
        assert all(not d.get('claims') and not d.get('abstract') for d in docs)
        doc=await a.fetch(ID,'different explicit query');assert len(c)==2 and len(doc['claims'])==18 and len(doc['claim_locations'])==18
        ex=doc['raw']['extraction'];assert (ex['claim_nodes'],ex['all_div_claim_nodes'],ex['claim_text_nodes'])==(18,21,58);assert not ex['issues']
        soup=BeautifulSoup(DETAIL,'lxml');nodes=soup.select('section[itemprop="claims"] div.claim[id][num]')
        for i,(text,loc,node) in enumerate(zip(doc['claims'],doc['claim_locations'],nodes)):
            assert text==' '.join(node.get_text(' ',strip=True).split());assert loc==dict(index=i+1,field=f'claims[{i}]',source_id=node['id'],source_number=int(node['num']))
        assert doc['query']=='different explicit query';assert doc['abstract'] not in doc['claims'];assert all(x['method']=='GET' and x['accept_encoding']=='identity' and not x['cookie'] and not x['authorization'] for x in c)
        obs['real_fixture_contract']=dict(detail_sha256=hashlib.sha256(DETAIL).hexdigest(),search_sha256=hashlib.sha256(SEARCH).hexdigest(),server_search_rows=10,client_documents=5,numbered_claims=18,wrapper_nodes=21,text_nodes=58,locations=doc['claim_locations'],read_depth=doc['read_depth'],query_binding='Explicit fetch accepts independently supplied valid ID/query; no search-cache binding promised. Returned doc retains fetch query.',calls=c)
    await check('actual003/004 fixtures client limit5 despite10rows exact18 numbered claims not21wrappers58text',actual_fixtures)
    async def identifiers():
        a,c=client(lambda r:httpx.Response(200,content=b''))
        for v in [None,123,'https://evil.invalid/patent/'+ID+'/en','https://patents.google.com/patent/'+ID+'/en?x=1',ID.lower(),'../'+ID,'https://patents.google.com/patent/'+ID+'/en#x']:
            try:await a.fetch(v);raise AssertionError('invalid identifier accepted')
            except ValueError:pass
        for q,limit in [('',2),(' ',2),('a'*2001,2),('q',True),('q',0),('q',11)]:
            try:await a.search(q,limit);raise AssertionError('invalid query limit accepted')
            except ValueError:pass
        assert not c
        assert m.publication_reference(ID)==(ID,'en') and m.publication_reference('https://patents.google.com/patent/'+ID+'/en')==(ID,'en')
        bad=json.loads(SEARCH);bad['results']['cluster'][0]['result'][0]['patent']['publication_number']='US99999999B1'
        try:m.parse_search(json.dumps(bad).encode(),'q',5);raise AssertionError('mismatch accepted')
        except SourceError as e:assert e.status=='failed'
        try:m.parse_detail(DETAIL,'US99999999B1','q');raise AssertionError('detail mismatch accepted')
        except SourceError as e:assert e.status=='failed'
    await check('ID exact URL query limit and returned publication identity binding invalid inputs no GET',identifiers)
    async def abstract_claims():
        base='<dd itemprop="publicationNumber">'+ID+'</dd><section itemprop="abstract"><div class="abstract">Only abstract.</div></section>'
        doc=m.parse_detail(base.encode(),ID,'q');assert doc['abstract']=='Only abstract.' and not doc['claims'] and doc['claims_status']=='not_returned'
        claim='<div class="claim" id="CLM-00001" num="00001"><div class="claim-text">One claim</div></div>'
        for contents in [claim+claim,'<div class="claim" id="CLM-00001" num="00001">'+claim+'</div>',claim+'<span itemprop="count">2</span>']:
            d=m.parse_detail((base+'<section itemprop="claims">'+contents+'</section>').encode(),ID,'q');assert not d['claims'] and d['claims_status']=='ambiguous_not_accepted' and d['raw']['extraction']['issues']
    await check('abstract never promoted to claims duplicates nesting count ambiguity rejected',abstract_claims)
    async def classification():
        for body,code in [(b'<form>challenge</form>','blocked'),(b'{}','failed'),(b'{"results":{"cluster":[{}]}}','failed')]:
            a,c=client(lambda r,b=body:httpx.Response(200,content=b));await error(lambda:a.search('q'),code);assert len(c)==1
        a,c=client(lambda r:httpx.Response(200,json={'results':{'cluster':[]}}));assert await a.search('q')==[] and len(c)==1
        for status,code in [(302,'blocked'),(401,'blocked'),(403,'blocked'),(429,'rate_limited'),(500,'failed')]:
            a,c=client(lambda r,s=status:httpx.Response(s,text='SYNTHETIC_PRIVATE',headers={'location':'https://evil.invalid'}));await error(lambda:a.search('q'),code);assert len(c)==1
    await check('empty schema challenge HTTP redirect errors remain distinct singleGET no retry navigation',classification)
    async def compressed():
        class NeverRead(httpx.AsyncByteStream):
            async def __aiter__(self):raise AssertionError('compressed body consumed');yield b''
        a,c=client(lambda r:httpx.Response(200,headers={'Content-Encoding':'gzip'},stream=NeverRead()));await error(lambda:a.fetch(ID),'blocked');assert len(c)==1
    await check('compressed response rejected before consuming stream no decoding retry',compressed)
    async def caps():
        for cap,fn in [(m.SEARCH_BYTES,'search'),(m.DETAIL_BYTES,'fetch')]:
            state={'chunks':0}
            class Stream(httpx.AsyncByteStream):
                async def __aiter__(self):
                    for _ in range((cap+m.CHUNK_BYTES-1)//m.CHUNK_BYTES):state['chunks']+=1;yield b' '*m.CHUNK_BYTES
                    raise AssertionError('iterator requested after cap')
            a,c=client(lambda r:httpx.Response(200,stream=Stream()));await error(lambda:getattr(a,fn)('q' if fn=='search' else ID),'too_large');assert len(c)==1 and state['chunks']==(cap+m.CHUNK_BYTES-1)//m.CHUNK_BYTES
        obs['caps']=dict(search_bytes=m.SEARCH_BYTES,detail_bytes=m.DETAIL_BYTES,network_cap='reaching cap is rejected; no additional iterator request',parser_cap='standalone parser accepts byte length<=cap; network policy stricter at exact cap')
    await check('2MB search8MiB detail stream cap stops at threshold without requesting extra chunk',caps)
    async def errors_cancel():
        for ex in [httpx.ReadTimeout('SYNTHETIC_PRIVATE'),httpx.ConnectError('SYNTHETIC_PRIVATE')]:
            def fail(r,e=ex):raise e
            a,c=client(fail);await error(lambda:a.search('q'),'network_error');assert len(c)==1 and a.last_request['status']=='unknown'
        ev=asyncio.Event()
        async def pending(r):ev.set();await asyncio.Future()
        a,c=client(pending);t=asyncio.create_task(a.fetch(ID));await ev.wait();t.cancel()
        try:await t;raise AssertionError('cancel swallowed')
        except asyncio.CancelledError:pass
        assert len(c)==1 and a.last_request['status']=='unknown'
    await check('timeout network cancellation oneGET unknown outcome preserved no diagnostics leakage',errors_cancel)
    async def deadline():
        assert m.DEADLINE_SECONDS==9.5
        async def pending(r):await asyncio.Future()
        a,c=client(pending)
        with patch.object(m,'DEADLINE_SECONDS',.01):await error(lambda:a.search('q'),'network_error')
        assert len(c)==1 and a.last_request['status']=='unknown';obs['deadline_test']='Frozen constant9.5 checked; same outer asyncio deadline branch exercised with test-only .01s, not9.5s real-wall benchmark.'
    await check('whole-operation9.5s configured deadline cancellation branch no retry',deadline)
    async def config():
        for kw in [dict(enabled=1),dict(enabled='yes'),dict(proxy=123),dict(proxy=b'http://localhost'),dict(proxy='http://user:SYNTHETIC_PRIVATE@localhost:8'),dict(proxy='socks5://localhost:8'),dict(proxy='http://localhost:8/path'),dict(proxy='http://localhost:8/?x=y')]:
            try:m.PublicPatentConfig(**kw);raise AssertionError('bad config accepted')
            except ValueError as e:assert 'SYNTHETIC_PRIVATE' not in str(e)
        a,c=client(lambda r:httpx.Response(200,content=SEARCH),m.PublicPatentConfig());await error(lambda:a.search('q'),'unconfigured');assert not c and a.last_request is None
        with patch.dict(os.environ,{'PATENTS_PUBLIC_ENABLED':'1','HTTP_PROXY':'http://ambient.invalid:1','HTTPS_PROXY':'http://ambient.invalid:2'},clear=True):assert m.PublicPatentConfig.from_env()==m.PublicPatentConfig(enabled=True)
        conf=m.PublicPatentConfig(enabled=True,proxy='http://127.0.0.1:9999');assert '9999' not in repr(conf) and 'proxy' not in json.dumps(m.PublicPatents(conf).configuration_status()).replace('explicit_proxy','')
        real=httpx.AsyncClient;captured=[]
        def factory(**kw):
            captured.append({k:kw[k] for k in ['proxy','trust_env','follow_redirects','timeout']});kw.update(proxy=None,transport=httpx.MockTransport(lambda r:httpx.Response(200,content=SEARCH)));return real(**kw)
        with patch('httpx.AsyncClient',factory):assert len(await m.PublicPatents(conf).search('q',5))==5
        assert captured==[dict(proxy='http://127.0.0.1:9999',trust_env=False,follow_redirects=False,timeout=8)];obs['proxy_args']=captured
    await check('config bool proxy types rejection explicit enable env isolation opaque status no credentials',config)
    unchanged=all(hashlib.sha256((SNAP/n).read_bytes()).hexdigest()==v for n,v in hashes.items());assert unchanged and not attempts
    d=dict(role='testing',iteration=53,snapshot_commit='b20cd4d',hashes=hashes,snapshot_unchanged=unchanged,checks=checks,observations=obs,network_attempts=attempts,live_requests=0,model_calls=0,limits=['Module-only offline; fixed module and normalization dependencies archived, current coding files untouched','003 search/004 full HTML saved fixtures used with actual parser and httpx MockTransport under socket deny, not new live module testing','fetch accepts a validated publication ID independently of previous search; query is caller lineage not enforced same-instance search binding unlike YouTubePublic','Real proxy CONNECT not tested: constructor options captured then test transport substituted; outer deadline time scaled solely in test','Shared service reservation ledger, UI/MCP integration, legal status/patent scope/semantic claim interpretation remain unverified'])
    s=json.dumps(d,ensure_ascii=False,indent=2);(ROOT/'reports/testing-053-evidence.json').write_text(s,encoding='utf-8');(ROOT/'reports/testing-053.html').write_text('<!doctype html><meta charset="utf-8"><h1>053 PublicPatents独立离线模块验收</h1><p>复现：.venv/Scripts/python.exe tests/testing_patents_public_053.py。固定b20cd4d，003/004已保存夹具；真实18编号claims逐条匹配，不能用21wrapper/58text节点代替。未做模块live或服务集成，未作法律结论。</p><pre>'+html.escape(s)+'</pre>',encoding='utf-8');(ROOT/'coordination/testing-status.json').write_text(s,encoding='utf-8');sys.stdout.reconfigure(encoding='utf-8');print(json.dumps(dict(checks=checks,network_attempts=attempts),ensure_ascii=False,indent=2))
if __name__=='__main__':
    with deny_external_network(attempts):asyncio.run(main())

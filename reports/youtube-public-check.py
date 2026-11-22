import asyncio, copy, hashlib, io, json, logging, socket, sys, unittest
from pathlib import Path
BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE.parent))
from research_service.youtube_public import YouTubePublic, SourceError, parse_search, _hash
import httpx
SAMPLES=next(json.loads(s) for s in (BASE/'youtube-keyless-audit-002-search.jsonl').read_text(encoding='utf-8').splitlines() if json.loads(s)['stage']=='site_video_results')['sample']
OEMBED=next(json.loads(s) for s in (BASE/'youtube-keyless-audit-002-oembed.jsonl').read_text(encoding='utf-8').splitlines() if json.loads(s)['stage']=='metadata')['fields']
ID=SAMPLES[0]['videoId']
def page(samples=SAMPLES):
    return '<script>var ytInitialData = '+json.dumps({'contents':{'sectionListRenderer':{'contents':[{'videoRenderer':s} for s in samples]}}})+';</script>'
class Checks(unittest.IsolatedAsyncioTestCase):
    def make(self,handler=None):
        self.calls=[]
        def track(request):
            self.calls.append(request)
            return handler(request) if handler else httpx.Response(200,text=page()) if request.url.path=='/results' else httpx.Response(200,json=OEMBED)
        return YouTubePublic(transport=httpx.MockTransport(track))
    async def test_real_public_fields(self):
        x=self.make(); docs=await x.search('GPT Researcher',3)
        self.assertEqual(len(docs),3); self.assertEqual(len(self.calls),1)
        d=await x.fetch(ID,'GPT Researcher')
        self.assertEqual(len(self.calls),2); self.assertEqual(d['title'],OEMBED['title'])
        self.assertEqual(d['description'],''); self.assertEqual(d['read_depth'],'metadata')
        self.assertIsNone(d['published_at']); self.assertIsNone(d['duration_seconds'])
        self.assertEqual(d['raw']['search']['lengthText'],'12:12')
        self.assertEqual(d['raw']['search']['publishedTimeText'],'2y ago')
        self.assertEqual(d['field_sha256'],_hash(d['raw']))
        self.assertTrue(all('cookie' not in r.headers and 'authorization' not in r.headers for r in self.calls))
    async def test_ids_queries_and_limits(self):
        x=self.make()
        for v in ('../bad','http://evil','123'):
            with self.assertRaises(SourceError): await x.fetch(v)
        with self.assertRaises(SourceError): await x.fetch(ID)
        with self.assertRaises(SourceError): await x.search('x',True)
        self.assertEqual(self.calls,[])
        await x.search('A')
        with self.assertRaises(SourceError): await x.fetch(ID,'B')
        self.assertEqual(len(self.calls),1)
    async def test_empty_not_broken(self):
        x=self.make(lambda r:httpx.Response(200,text=page([])))
        self.assertEqual((await x.search_page('x'))['status'],'empty')
        x=self.make(lambda r:httpx.Response(200,text='<html>empty</html>'))
        with self.assertRaises(SourceError) as e: await x.search('x')
        self.assertEqual(e.exception.status,'unavailable')
    async def test_http_status_no_retry(self):
        for status,expected in [(401,'auth_required'),(403,'blocked'),(429,'rate_limited'),(404,'not_found'),(503,'unavailable'),(302,'blocked')]:
            x=self.make(lambda r:httpx.Response(status,text='SENSITIVE_DIAGNOSTIC'))
            with self.assertRaises(SourceError) as e: await x.search('x')
            self.assertEqual(e.exception.status,expected); self.assertEqual(len(self.calls),1)
            self.assertNotIn('SENSITIVE',str(e.exception))
    async def test_challenge(self):
        for response in [httpx.Response(302,headers={'location':'https://consent.youtube.com/m'}),httpx.Response(200,text='<div id="captcha">')]:
            x=self.make(lambda r:response)
            with self.assertRaises(SourceError) as e: await x.search('x')
            self.assertEqual(e.exception.status,'challenge_required')
            self.assertEqual(len(self.calls),1)
    async def test_large_body(self):
        x=self.make(lambda r:httpx.Response(200,content=b'x'*2_000_001))
        with self.assertRaises(SourceError): await x.search('x')
        self.assertEqual(len(self.calls),1)
    async def test_timeout_network(self):
        for exc,status in [(httpx.ConnectTimeout('secret'),'timeout'),(httpx.ConnectError('secret'),'network_error')]:
            def fail(r): raise exc
            x=self.make(fail)
            with self.assertRaises(SourceError) as e: await x.search('x')
            self.assertEqual(e.exception.status,status); self.assertNotIn('secret',str(e.exception))
    async def test_bad_oembed(self):
        x=self.make(lambda r:httpx.Response(200,text=page()) if r.url.path=='/results' else httpx.Response(200,json={'type':'link'}))
        await x.search('x')
        with self.assertRaises(SourceError): await x.fetch(ID)
    async def test_no_cookie_carry(self):
        x=self.make(lambda r:httpx.Response(200,text=page(),headers={'set-cookie':'secret=value'}))
        await x.search('x'); await x.search('x')
        self.assertTrue(all('cookie' not in r.headers for r in self.calls))
    async def test_proxy_validation(self):
        for p in ('http://user:pass@localhost:1','file:///x','http://localhost:4780/path'):
            with self.assertRaises(SourceError): YouTubePublic(proxy_url=p)
        x=YouTubePublic(proxy_url='http://127.0.0.1:4780',transport=httpx.MockTransport(lambda r:httpx.Response(200,text=page())))
        await x.search('x') # Injection explicitly prevents any proxy socket use.
    async def test_cancel(self):
        started=asyncio.Event()
        async def wait(r): started.set(); await asyncio.sleep(60)
        x=YouTubePublic(transport=httpx.MockTransport(wait))
        t=asyncio.create_task(x.search('x')); await started.wait(); t.cancel()
        with self.assertRaises(asyncio.CancelledError): await t
    async def test_malformed_and_duplicates(self):
        raw=copy.deepcopy(SAMPLES[0]); raw['thumbnail']={'thumbnails':None}; raw['ownerText']={'runs':None}
        docs=parse_search(page([raw,raw,{'videoId':'invalid'}]),'x',20)
        self.assertEqual(len(docs),1); self.assertIsNone(docs[0]['thumbnail_url'])

if __name__=='__main__':
    # All outbound network forbidden; on Windows allow only asyncio socketpair IPC.
    import threading
    ipc=threading.local(); old_pair=socket.socketpair; old_connect=socket.socket.connect
    def pair(*a,**k):
        ipc.active=True
        try:return old_pair(*a,**k)
        finally:ipc.active=False
    def connect(sock,address):
        if getattr(ipc,'active',False) and address[0] in ('127.0.0.1','::1'):return old_connect(sock,address)
        raise AssertionError('external network forbidden')
    def deny(*a,**k):raise AssertionError('external network forbidden')
    socket.socketpair=pair; socket.socket.connect=connect; socket.socket.connect_ex=deny; socket.getaddrinfo=deny; socket.create_connection=deny
    unittest.main()

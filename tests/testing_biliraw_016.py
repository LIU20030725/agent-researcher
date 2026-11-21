import asyncio,hashlib,html,io,json,sys,unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import AsyncMock,patch
import httpx
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from research_service.bilibili_raw import BilibiliRaw,normalize,SIGNER_VERSION
from research_service.bilibili import SourceError
SIGNER=Path('C:/Users/liuchengji/AppData/Local/pipx/pipx/venvs/bilibili-cli/Scripts/python.exe')
BV='BV1234567890'
NAV={'code':-101,'data':{'wbi_img':{'img_url':'https://i0.hdslb.com/bfs/wbi/'+'a'*32+'.png','sub_url':'https://i0.hdslb.com/bfs/wbi/'+'b'*32+'.png'}}}
ITEM={'bvid':BV,'title':'<em>fixture</em> &amp; title','pubdate':1700000000,'duration':'12:34','description':'metadata','aid':123}
observations={}

class RawTests(unittest.IsolatedAsyncioTestCase):
    def api(self,handler):
        requests=[]
        async def wrapped(request):
            requests.append(request)
            value=handler(request)
            if asyncio.iscoroutine(value):value=await value
            return value
        return BilibiliRaw(signer_python=SIGNER,transport=httpx.MockTransport(wrapped)),requests
    async def test_prepare_search_fetch_observed_three_http(self):
        self.assertTrue(SIGNER.is_file())
        def response(req):
            if req.url.path.endswith('/nav'):return httpx.Response(200,json=NAV,headers={'Set-Cookie':'fixture_cookie=TEST_ONLY'})
            if 'search/type' in req.url.path:return httpx.Response(200,json={'code':0,'data':{'result':[ITEM],'numPages':8}})
            return httpx.Response(200,json={'code':0,'data':{**ITEM,'duration':754,'desc':'detail'}})
        obj,requests=self.api(response)
        prepared=await obj.prepare_search();self.assertEqual(len(requests),1)
        page=await obj.search_page('industrial inspection',limit=1);self.assertEqual(len(requests),2)
        doc=await obj.fetch(BV);self.assertEqual(len(requests),3)
        self.assertEqual(page['next_page'],2);self.assertEqual(doc['duration_seconds'],754)
        self.assertEqual(doc['published_at'],'2023-11-14T22:13:20Z')
        self.assertTrue(all('cookie' not in r.headers for r in requests))
        observations['transport_observed_operations']=[{'path':r.url.path,'method':r.method,'cookie_present':'cookie' in r.headers} for r in requests]
        observations['pure_signer_version']=SIGNER_VERSION
        self.assertEqual(prepared['http_requests'],1)
    async def test_search_without_prepare_zero_http(self):
        obj,requests=self.api(lambda r:httpx.Response(200,json={}))
        with self.assertRaises(SourceError) as e:await obj.search('q')
        self.assertEqual(e.exception.status,'unconfigured');self.assertEqual(requests,[])
    async def test_prepare_missing_interpreter_zero_http(self):
        obj,requests=self.api(lambda r:httpx.Response(200,json={}));obj.signer_python=None
        with self.assertRaises(SourceError):await obj.prepare_search()
        self.assertEqual(requests,[])
    async def test_signature_rejection_does_not_refresh_retry(self):
        obj,requests=self.api(lambda r:httpx.Response(200,json={'code':-403,'data':{}}))
        obj._sign=AsyncMock(return_value={'keyword':'q'})
        with self.assertRaises(SourceError) as e:await obj.search('q')
        self.assertEqual(e.exception.status,'signature_rejected');self.assertEqual(len(requests),1)
        self.assertIn('search/type',requests[0].url.path)
    async def test_rate_and_auth_no_retries(self):
        for status,code,expected in [(429,0,'rate_limited'),(412,0,'rate_limited'),(401,0,'auth_required'),(200,-352,'rate_limited'),(200,-101,'auth_required')]:
            obj,requests=self.api(lambda r:httpx.Response(status,json={'code':code,'data':{}}))
            with self.assertRaises(SourceError) as e:await obj.fetch(BV)
            self.assertEqual(e.exception.status,expected);self.assertEqual(len(requests),1)
    async def test_fetch_mismatch_one_request(self):
        obj,requests=self.api(lambda r:httpx.Response(200,json={'code':0,'data':{**ITEM,'bvid':'BV0000000000'}}))
        with self.assertRaises(SourceError):await obj.fetch(BV)
        self.assertEqual(len(requests),1)
    async def test_metadata_source_fields_and_unknowns(self):
        doc=normalize(ITEM)
        self.assertEqual(doc['raw']['pubdate'],1700000000);self.assertEqual(doc['aid'],123)
        self.assertEqual(doc['title'],'fixture & title');self.assertEqual(doc['source_duration_unit'],'minutes:seconds')
        self.assertEqual(doc['subtitle_status'],'not_requested')
        unknown=normalize({**ITEM,'pubdate':True,'duration':999})
        self.assertIsNone(unknown['published_at']);self.assertIsNone(unknown['duration_seconds'])
    async def test_timeout_transport_no_retry(self):
        def fail(req):raise httpx.ReadTimeout('TEST timeout',request=req)
        obj,requests=self.api(fail)
        with self.assertRaises(SourceError) as e:await obj.fetch(BV)
        self.assertEqual(e.exception.status,'network_error');self.assertEqual(len(requests),1)
    async def test_cancellation_one_dispatch_no_followup(self):
        entered=asyncio.Event();cancelled=asyncio.Event()
        async def block(req):
            entered.set()
            try:await asyncio.Event().wait()
            except asyncio.CancelledError:cancelled.set();raise
        obj,requests=self.api(block)
        job=asyncio.create_task(obj.fetch(BV));await asyncio.wait_for(entered.wait(),2);job.cancel()
        with self.assertRaises(asyncio.CancelledError):await job
        self.assertTrue(cancelled.is_set());self.assertEqual(len(requests),1)
    async def test_signer_environment_isolation(self):
        obj,requests=self.api(lambda r:httpx.Response(200,json=NAV));await obj.prepare_search()
        actual=asyncio.create_subprocess_exec;captured=[]
        async def spawn(*a,**kw):captured.append((a,kw));return await actual(*a,**kw)
        with patch.dict('os.environ',{'SESSDATA':'TEST_ONLY','HTTP_PROXY':'http://invalid.test','PYTHONPATH':'TEST_ONLY'}),patch('research_service.bilibili_raw.asyncio.create_subprocess_exec',new=spawn):
            signed=await obj._sign({'keyword':'fixture','page':1})
        self.assertRegex(signed['w_rid'],r'^[0-9a-f]{32}$');self.assertEqual(len(requests),1)
        args,kw=captured[0];self.assertIn('-I',args)
        self.assertTrue({'SESSDATA','HTTP_PROXY','PYTHONPATH'}.isdisjoint(kw['env']))
    async def test_invalid_signer_response_zero_search_dispatch(self):
        obj,requests=self.api(lambda r:httpx.Response(200,json=NAV));await obj.prepare_search()
        process=AsyncMock();process.returncode=0;process.communicate.return_value=(b'{"ok":true,"version":"0","params":{}}',b'')
        with patch('research_service.bilibili_raw.asyncio.create_subprocess_exec',new=AsyncMock(return_value=process)):
            with self.assertRaises(SourceError):await obj.search('q')
        self.assertEqual(len(requests),1)

if __name__=='__main__':
    source=ROOT/'research_service/bilibili_raw.py';before=hashlib.sha256(source.read_bytes()).hexdigest()
    stream=io.StringIO();r=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(RawTests))
    after=hashlib.sha256(source.read_bytes()).hexdigest()
    data=dict(role='testing',iteration=16,updated_at=datetime.now(timezone.utc).isoformat(),run=r.testsRun,failures=len(r.failures)+len(r.errors),source_hash_before=before,source_hash_after=after,source_stable=before==after,observations=observations,report='reports/testing-016.html',live_http_calls=0,cookie_reads=0,real_model_calls=0,release_verdict='not_ready',limits=['service integration and persistent budget not tested','count evidence is MockTransport request capture, not subprocess count','actual pinned signer subprocess invoked with its socket/DNS guards; no remote signing service','Codex plugin installed/enabled is not host tool end-to-end acceptance'])
    (ROOT/'reports/testing-016-evidence.json').write_text(json.dumps({'result':data,'unittest':stream.getvalue()},ensure_ascii=False,indent=2),encoding='utf-8')
    doc='<!doctype html><html lang="zh"><meta charset="utf-8"><title>Testing 016</title><style>body{font:15px/1.7 system-ui;margin:32px}pre{white-space:pre-wrap}</style><h1>B站Raw独立传输计数与签名测试</h1><p>复现：.venv/Scripts/python.exe tests/testing_biliraw_016.py。实际BilibiliRaw、httpx.MockTransport请求观测、已有17.4.2签名Python实际子进程。没有真实HTTP、Cookie读取或模型调用；测试环境SESSDATA为人工哨兵值。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre><pre>'+html.escape(stream.getvalue())+'</pre><p>计数依据是传输层捕获的请求，不是CLI/subprocess次数。尚未验证服务是否分别预留prepare/search/fetch预算；未启用真实网络。失败项P1 open。插件安装状态与当前chat工具发现/调用仍分开。</p></html>'
    (ROOT/'reports/testing-016.html').write_text(doc,encoding='utf-8')
    (ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(data,ensure_ascii=False,indent=2));print(stream.getvalue())

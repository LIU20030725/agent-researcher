import asyncio,hashlib,html,io,json,logging,sys,unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
import httpx
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from research_service.youtube import YouTube
from research_service.patents import Patents,PatentConfig
from research_service.bilibili import SourceError
KEY='TEST_ONLY_SENTINEL_KEY_008'
FREE={'account_status':'Active','plan_name':'Free','plan_id':'free','plan_monthly_price':0,'extra_credits':0,'plan_searches_left':3}
SUCCESS={'search_metadata':{'status':'Success'},'organic_results':[]}
seen={}

class Checks(unittest.IsolatedAsyncioTestCase):
    def transport(self,payload,status=200):
        calls=[]
        def handle(req):
            calls.append(req)
            body=payload(req) if callable(payload) else payload
            return httpx.Response(status,json=body)
        return httpx.MockTransport(handle),calls
    def patent(self,transport):
        return Patents(PatentConfig(api_key=KEY,enabled=True,free_only=True,free_plan_confirmed=True),transport=transport)

    async def test_youtube_unconfigured_zero_dispatch(self):
        tr,calls=self.transport({})
        for obj in (YouTube(transport=tr),YouTube(KEY,transport=tr)):
            with self.assertRaises(SourceError) as e:await obj.search('q')
            self.assertEqual(e.exception.status,'unconfigured')
        self.assertEqual(len(calls),0)

    async def test_youtube_error_shapes_no_unhandled_exception(self):
        for payload in ([],None,{'error':[]},{'error':{'errors':None}},{'error':{'errors':[None,{'reason':[]}]}},{'items':{}}):
            tr,calls=self.transport(payload)
            with self.assertRaises(SourceError):await YouTube(KEY,free_only=True,transport=tr).search('q')
            self.assertEqual(len(calls),1)

    async def test_youtube_rate_auth_quota_distinct(self):
        for status,payload,expected in [(429,{},'rate_limited'),(401,{},'auth_required'),(403,{'error':{'errors':[{'reason':'quotaExceeded'}]}},'quota_exhausted')]:
            tr,calls=self.transport(payload,status)
            with self.assertRaises(SourceError) as e:await YouTube(KEY,free_only=True,transport=tr).search('q')
            self.assertEqual(e.exception.status,expected);self.assertEqual(len(calls),1)

    async def test_youtube_fetch_identity_mismatch(self):
        tr,calls=self.transport({'items':[{'id':'bbbbbbbbbbb','snippet':{}}]})
        with self.assertRaises(SourceError) as e:await YouTube(KEY,free_only=True,transport=tr).fetch('aaaaaaaaaaa')
        self.assertEqual(e.exception.status,'not_found');self.assertEqual(len(calls),1)

    async def test_youtube_info_logs_no_key(self):
        tr,calls=self.transport({'items':[]});logger=logging.getLogger('httpx');stream=io.StringIO();handler=logging.StreamHandler(stream);old=logger.level
        logger.addHandler(handler);logger.setLevel(logging.INFO)
        try:await YouTube(KEY,free_only=True,transport=tr).search('q')
        finally:logger.removeHandler(handler);logger.setLevel(old)
        self.assertNotIn(KEY,stream.getvalue());self.assertNotIn(KEY,str(calls[0].url))
        self.assertEqual(calls[0].headers['X-Goog-Api-Key'],KEY)
        seen['youtube_info_log']=stream.getvalue()

    async def test_patent_unconfigured_zero_dispatch(self):
        tr,calls=self.transport({});p=Patents(PatentConfig(),transport=tr)
        with self.assertRaises(SourceError):await p.preflight()
        with self.assertRaises(SourceError):await p.search('q')
        self.assertEqual(calls,[])

    async def test_patent_preflight_search_accounting_and_replay(self):
        tr,calls=self.transport(lambda r:FREE if r.url.path=='/account.json' else SUCCESS);p=self.patent(tr)
        permit=await p.preflight();self.assertEqual(len(calls),1)
        self.assertEqual((permit['provider_requests'],permit['quota_requests']),(1,0))
        self.assertEqual(await p.search('q',permit=permit['permit']),[])
        self.assertEqual(len(calls),2);self.assertEqual((p.last_request['provider_requests'],p.last_request['quota_requests']),(1,1))
        with self.assertRaises(SourceError):await p.search('q',permit=permit['permit'])
        self.assertEqual(len(calls),2)
        seen['patent_request_paths']=[r.url.path for r in calls]

    async def test_patent_expired_permit_zero_search(self):
        tr,calls=self.transport(FREE);p=self.patent(tr)
        with patch('research_service.patents.time.monotonic',return_value=100):permit=await p.preflight()
        with patch('research_service.patents.time.monotonic',return_value=131):
            with self.assertRaises(SourceError):await p.search('q',permit=permit['permit'])
        self.assertEqual(len(calls),1)

    async def test_patent_wrong_operation_permit_zero_search(self):
        tr,calls=self.transport(FREE);p=self.patent(tr);permit=await p.preflight('search')
        with self.assertRaises(SourceError):await p.fetch('US1234567B2','q',permit=permit['permit'])
        self.assertEqual(len(calls),1)

    async def test_patent_paid_or_exhausted_blocks_search(self):
        for account in ({**FREE,'plan_monthly_price':10},{**FREE,'plan_searches_left':0},{**FREE,'extra_credits':20}):
            tr,calls=self.transport(account);p=self.patent(tr)
            with self.assertRaises(SourceError):await p.preflight()
            self.assertEqual([r.url.path for r in calls],['/account.json'])

    async def test_patent_malformed_errors_handled(self):
        for payload in ([],None,{'error':['bad']},{'search_metadata':[]},{'search_metadata':{'status':'Success'},'organic_results':{}}):
            tr,calls=self.transport(lambda r:FREE if r.url.path=='/account.json' else payload);p=self.patent(tr);permit=await p.preflight()
            with self.assertRaises(SourceError):await p.search('q',permit=permit['permit'])
            self.assertEqual(len(calls),2)

    async def test_patent_detail_identity_mismatch(self):
        detail={'search_metadata':{'status':'Success'},'type':'patent','publication_number':'US7654321B2'}
        tr,calls=self.transport(lambda r:FREE if r.url.path=='/account.json' else detail);p=self.patent(tr);permit=await p.preflight('fetch')
        with self.assertRaises(SourceError):await p.fetch('US1234567B2','q',permit=permit['permit'])
        self.assertEqual(len(calls),2)

    async def test_patent_info_logs_no_key(self):
        tr,calls=self.transport(lambda r:FREE if r.url.path=='/account.json' else SUCCESS);p=self.patent(tr)
        logger=logging.getLogger('httpx');stream=io.StringIO();handler=logging.StreamHandler(stream);old=logger.level
        logger.addHandler(handler);logger.setLevel(logging.INFO)
        try:
            permit=await p.preflight();await p.search('q',permit=permit['permit'])
        finally:logger.removeHandler(handler);logger.setLevel(old)
        self.assertNotIn(KEY,stream.getvalue());self.assertIn('[REDACTED]',stream.getvalue())
        seen['patent_info_log']=stream.getvalue()

if __name__=='__main__':
    paths=[ROOT/'research_service/youtube.py',ROOT/'research_service/patents.py']
    before={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    log=io.StringIO();r=unittest.TextTestRunner(stream=log,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Checks))
    after={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    data=dict(role='testing',iteration=8,updated_at=datetime.now(timezone.utc).isoformat(),run=r.testsRun,failures=len(r.failures)+len(r.errors),source_hashes_before=before,source_hashes_after=after,source_stable=before==after,observations=seen,remote_calls=0,real_model_calls=0,report='reports/testing-008.html',release_verdict='not_ready')
    (ROOT/'reports/testing-008-evidence.json').write_text(json.dumps({'result':data,'unittest':log.getvalue()},ensure_ascii=False,indent=2),encoding='utf-8')
    doc='<!doctype html><html lang="zh"><meta charset="utf-8"><title>Testing 008</title><style>body{font:15px/1.7 system-ui;margin:32px}pre{white-space:pre-wrap}</style><h1>YouTube与专利独立失败路径测试</h1><p>复现：.venv/Scripts/python.exe tests/testing_sources_008.py。使用实际适配器和httpx.MockTransport；全部凭据为测试字符串，无注册、Cookie或真实远端调用。不是作者测试计数的转述。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre><h2>预期、实际与复现断言</h2><pre>'+html.escape(log.getvalue())+'</pre><p>专利每次preflight单独1次account GET、0次search额度；随后search/fetch各1次GET、1次额度。验证30秒过期、单次使用、用途绑定和零额度/付费档阻止。INFO测试仅证明httpx当前默认日志不含测试密钥，不承诺任意外部日志处理器。尚未验证服务层持久化配额、真实账号响应、真实YouTube或专利搜索；发布门槛保持未通过。失败项P1 open，源码前后hash不同时需复核。</p></html>'
    (ROOT/'reports/testing-008.html').write_text(doc,encoding='utf-8')
    (ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(data,ensure_ascii=False,indent=2));print(log.getvalue())

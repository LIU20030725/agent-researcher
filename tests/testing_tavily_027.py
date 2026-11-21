import asyncio,hashlib,html,io,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import httpx
import testing_tavily_024 as old
from offline_transport_guard import deny_external_network
ROOT=old.ROOT
class PersistentTests(unittest.IsolatedAsyncioTestCase):
    async def test_expired_unused_releases_but_timeout_remains(self):
        calls=[]
        def handler(req):
            calls.append(req.url.path)
            if req.url.path=='/search':raise httpx.ReadTimeout('mock',request=req)
            return httpx.Response(200,json=old.USAGE)
        t=old.Tavily(api_key='TEST_ONLY',enabled=True,free_only=True,paygo_disabled=True,transport=httpx.MockTransport(handler))
        with patch('research_service.tavily.time.monotonic',return_value=100):p=await t.preflight()
        with patch('research_service.tavily.time.monotonic',return_value=131):
            replacement=await t.preflight()
            with self.assertRaises(old.SourceError):await t.search('q',permit=p['permit'])
            with self.assertRaises(old.SourceError):await t.search('q',permit=replacement['permit'])
        with patch('research_service.tavily.time.monotonic',return_value=200):
            with self.assertRaises(old.SourceError):await t.preflight()
        self.assertEqual(calls.count('/search'),1)
    async def test_two_services_and_reopen_timeout_no_refund(self):
        with tempfile.TemporaryDirectory() as td:
            db=str(Path(td)/'db.sqlite');stores=[old.Store(db),old.Store(db)];services=[old.ResearchService(s) for s in stores];calls=[];ready=0;gate=asyncio.Event()
            async def handler(req):
                nonlocal ready
                calls.append(req.url.path)
                if req.url.path=='/usage':
                    ready+=1
                    if ready>=2:gate.set()
                    await gate.wait();return httpx.Response(200,json=old.USAGE)
                self.assertEqual(stores[0].quota_status()[0]['reserved'],1000)
                raise httpx.ReadTimeout('mock unknown outcome',request=req)
            def attach(service):service.tavily=old.Tavily(api_key='TEST_ONLY',enabled=True,free_only=True,paygo_disabled=True,transport=httpx.MockTransport(handler))
            tasks=[]
            for service in services:
                attach(service);tasks.append(service.create(old.ResearchBrief(query='fixture',sources=['web'],web_backend='tavily',max_source_calls=2)))
            await asyncio.gather(*(service.workers[t['task_id']] for service,t in zip(services,tasks)))
            self.assertEqual(calls.count('/search'),1);self.assertEqual(calls.count('/usage'),2)
            saved=[s.get(t['task_id']) for s,t in zip(stores,tasks)]
            self.assertEqual(sorted(t['calls_reserved'] for t in saved),[1,2])
            self.assertTrue(any(any(r['status']=='network_error' for r in t['source_runs']) for t in saved))
            for s in stores:s.db.close()
            reopened=old.Store(db)
            try:
                service=old.ResearchService(reopened);attach(service)
                t=service.create(old.ResearchBrief(query='fixture',sources=['web'],web_backend='tavily',max_source_calls=2));await service.workers[t['task_id']]
                self.assertEqual(calls.count('/search'),1);self.assertEqual(calls.count('/usage'),3);self.assertEqual(reopened.quota_status()[0]['reserved'],1000)
                old.observations['cross_instance_restart']={'paths':calls,'quota':reopened.quota_status(),'calls_reserved':[t['calls_reserved'] for t in saved]}
            finally:reopened.db.close()
class UpdatedServiceTests(old.ServiceTests):
    async def test_two_budget_persist_before_usage_and_search(self):
        got=await self.run_task(2);self.assertEqual(len(self.requests),2);self.assertEqual(got['calls_reserved'],2)
        self.assertEqual(self.requests[0]['quota_at_dispatch'],[])
        self.assertTrue(any(q['bucket']=='tavily:basic_search' and q['reserved']==1000 for q in self.requests[1]['quota_at_dispatch']))
        self.service.web.search.assert_not_awaited();self.service.web.fetch.assert_not_awaited()
if __name__=='__main__':
    paths=[ROOT/'research_service'/n for n in ('tavily.py','service.py','storage.py')];before={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    stream=io.StringIO();attempts=[]
    with deny_external_network(attempts):r=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromTestCase(c) for c in (old.TavilyTests,UpdatedServiceTests,PersistentTests)))
    after={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    data=dict(role='testing',iteration=27,run=r.testsRun,failures=len(r.failures)+len(r.errors),source_stable=before==after,source_hashes_before=before,source_hashes_after=after,unmocked_network_attempts=attempts,observations=old.observations,report='reports/testing-027.html',release_verdict='not_ready',limits=['Offline actual adapters/service/SQLite with MockTransport; no live account','024 reservation assertion updated: observed999 plus local1 yields high-water1000, not one local call','Cross-instance uses two SQLite connections; restart uses reopened DB and new service, not full OS restart','PAYGO toggle and other external clients are not controlled by local reservations'])
    (ROOT/'reports/testing-027-evidence.json').write_text(json.dumps(dict(result=data,execution=stream.getvalue()),ensure_ascii=False,indent=2),encoding='utf-8')
    (ROOT/'reports/testing-027.html').write_text('<!doctype html><meta charset="utf-8"><h1>Tavily P1独立复验</h1><p>复现：.venv/Scripts/python.exe tests/testing_tavily_027.py。期望剩1最多一次POST；并发双服务、超时后重开DB均不能重复消耗，未派发过期permit可释放。实际及断言如下。失败open；全部通过仅关闭024本地重复许可问题，不构成live免费计费保证。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre><pre>'+html.escape(stream.getvalue())+'</pre>',encoding='utf-8')
    (ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');print(stream.getvalue());print('stable',before==after,'attempts',attempts)

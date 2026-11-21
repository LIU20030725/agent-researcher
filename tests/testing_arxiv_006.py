"""Retest shared gate with real async scheduling and mocked network; zero remote calls."""
import asyncio, hashlib, html, io, json, tempfile, unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
from testing_arxiv_005 import ArxivTests,ROOT,Arxiv,SourceError,client,ResearchService,ResearchBrief,Store,observations
import research_service.arxiv as module

class SharedGateTests(ArxivTests):
    async def asyncSetUp(self):
        # IsolatedAsyncioTestCase starts a fresh loop per test, like a fresh service.
        # All tasks within a test still share the real gate and real 3-second timer.
        module._gate=asyncio.Lock();module._last_dispatch=float('-inf')

    async def test_question_query_is_not_one_exact_phrase(self):
        c=client()
        with patch('research_service.arxiv.httpx.AsyncClient',return_value=c):
            with self.assertRaises(SourceError):
                await Arxiv().search('Which anomaly detection methods support local industrial inspection with fewer than 100 normal images?')
        self.assertEqual(c.calls,[])

    async def test_service_explicit_source_query_preserves_brief(self):
        c=client()
        with tempfile.TemporaryDirectory() as tmp:
            s=Store(str(Path(tmp)/'db.sqlite'))
            try:
                service=ResearchService(s)
                with patch('research_service.arxiv.httpx.AsyncClient',return_value=c):
                    task=service.create(ResearchBrief(query='比较少样本金属质检方案，必须本地部署',hard_conditions=['local'],sources=['arxiv'],source_queries={'arxiv':'anomaly detection'},max_source_calls=1))
                    await service.workers[task['task_id']]
                got=s.get(task['task_id'])
                self.assertEqual(got['brief']['query'],task['brief']['query'])
                self.assertEqual(got['brief']['hard_conditions'],['local'])
                self.assertEqual(got['source_runs'][0]['query'],'anomaly detection')
                self.assertEqual(c.calls[0]['params']['search_query'],'all:"anomaly" AND all:"detection"')
            finally:s.db.close()

    async def test_bad_query_consumes_no_budget(self):
        c=client()
        with tempfile.TemporaryDirectory() as tmp:
            s=Store(str(Path(tmp)/'db.sqlite'))
            try:
                service=ResearchService(s)
                with patch('research_service.arxiv.httpx.AsyncClient',return_value=c):
                    task=service.create(ResearchBrief(query='word '*15,sources=['arxiv']))
                    await service.workers[task['task_id']]
                got=s.get(task['task_id'])
                self.assertEqual(got['calls_reserved'],0);self.assertEqual(c.calls,[])
                self.assertEqual(got['status'],'partial')
            finally:s.db.close()

if __name__=='__main__':
    hashes={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'research_service').glob('*.py')}
    log=io.StringIO();result=unittest.TextTestRunner(stream=log,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(SharedGateTests))
    data=dict(role='testing',iteration=6,updated_at=datetime.now(timezone.utc).isoformat(),run=result.testsRun,failures=len(result.failures)+len(result.errors),observations=observations,remote_calls=0,source_hashes=hashes,report='reports/testing-006.html',release_verdict='not_ready',limits=['shared gate validated inside one Python service process, not across independent processes/machines','new source_queries support does not itself implement automatic English query planning','no new live or HTTP arXiv end-to-end call'])
    evidence=log.getvalue()
    (ROOT/'reports/testing-006-evidence.json').write_text(json.dumps({'result':data,'unittest':evidence},ensure_ascii=False,indent=2),encoding='utf-8')
    doc='<!doctype html><html lang="zh"><meta charset="utf-8"><title>Testing 006</title><style>body{font:15px/1.7 system-ui;margin:32px}pre{white-space:pre-wrap}</style><h1>第六轮：共享限流修复后复测</h1><p>复现：.venv/Scripts/python.exe tests/testing_arxiv_006.py。真实应用模块与async调度、模拟HTTP；远端0请求。每个独立测试重置模块gate以匹配新服务启动，单项中的任务共享真实gate。使用真实3秒间隔验证，不向真实服务施压。</p><p>第五轮报告保留修复前4个失败及2次串行真实查询。此轮增加排队取消/额度、显式英文来源查询保留原需求、无效规划零调用。预期并发=1、间隔至少3秒；排队取消不派发、不扣调用；预期/实际见断言与观测。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre><pre>'+html.escape(evidence)+'</pre><p>仍失败项为P1 open；通过仅关闭对应回归。官方限制仍依据<a href="https://info.arxiv.org/help/api/tou.html">arXiv Terms of Use</a>，总体跨机器限制不能由单进程测试证明。当前唯一服务模式可共享gate，多进程部署须额外约束。没有修改应用源码。</p></html>'
    (ROOT/'reports/testing-006.html').write_text(doc,encoding='utf-8')
    (ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(data,ensure_ascii=False,indent=2)); print(evidence)

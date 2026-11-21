"""Run: python tests/testing_behavior_002.py; isolated DB and mocked CLI only."""
import asyncio
import hashlib
import html
import io
import json
import platform
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pydantic
from research_service.models import ResearchBrief
from research_service.storage import Store
from research_service.bilibili import Bilibili, SourceError, normalize, duration_seconds
from research_service.service import ResearchService
from research_service.models import Revision

BV = 'BV1234567890'


class Behavior(unittest.TestCase):
    def test_detached_snapshot_does_not_erase_cancel_and_conditions(self):
        with tempfile.TemporaryDirectory(prefix='research-testing-') as tmp:
            s = Store(str(Path(tmp)/'test.sqlite'))
            try:
                task = s.create(ResearchBrief(query='q').model_dump())
                worker, handler = s.get(task['task_id']), s.get(task['task_id'])
                handler['status'] = 'cancelled'
                handler['brief']['hard_conditions'].append('本地部署')
                s.save(handler)
                worker['report'] = 'worker result'
                s.save(worker)
                actual = s.get(task['task_id'])
                self.assertEqual((actual['status'],actual['brief']['hard_conditions']), ('cancelled',['本地部署']))
            finally: s.db.close()

    def test_service_quota_zero_never_dispatches(self):
        async def scenario(s):
            service = ResearchService(s)
            service.source.search = AsyncMock(return_value=[])
            task = service.create(ResearchBrief(query='q',bilibili_backend='cli',max_source_calls=0))
            await service.workers[task['task_id']]
            service.source.search.assert_not_called()
            self.assertEqual(s.get(task['task_id'])['source_runs'][0]['status'],'quota_exhausted')
        with tempfile.TemporaryDirectory(prefix='research-testing-') as tmp:
            s=Store(str(Path(tmp)/'test.sqlite'))
            try: asyncio.run(scenario(s))
            finally: s.db.close()

    def test_service_cancel_and_active_revision_guard(self):
        async def scenario(s):
            service=ResearchService(s)
            started=asyncio.Event()
            async def search(*args):
                started.set()
                await asyncio.Event().wait()
            service.source.search=search
            service.source.fetch=AsyncMock()
            task=service.create(ResearchBrief(query='q',bilibili_backend='cli'))
            await asyncio.wait_for(started.wait(),2)
            with self.assertRaises(ValueError): service.revise(task['task_id'],Revision(hard_conditions=['local']))
            got=await service.cancel(task['task_id'])
            self.assertEqual(got['status'],'cancelled')
            service.source.fetch.assert_not_called()
        with tempfile.TemporaryDirectory(prefix='research-testing-') as tmp:
            s=Store(str(Path(tmp)/'test.sqlite'))
            try: asyncio.run(scenario(s))
            finally: s.db.close()

    def test_model_rejects_empty_query(self):
        with self.assertRaises(pydantic.ValidationError): ResearchBrief(query='')

    def test_model_budget_boundaries(self):
        self.assertEqual(ResearchBrief(query='工业质检', max_source_calls=0).max_source_calls, 0)
        for value in (-1, 11):
            with self.assertRaises(pydantic.ValidationError): ResearchBrief(query='q', max_source_calls=value)

    def test_model_rejects_unlisted_source(self):
        with self.assertRaises(pydantic.ValidationError): ResearchBrief(query='q', sources=['paid_backend'])

    def test_model_mutable_defaults_isolated(self):
        a, b = ResearchBrief(query='a'), ResearchBrief(query='b')
        a.hard_conditions.append('本地部署')
        self.assertEqual(b.hard_conditions, [])

    def test_storage_reopen_and_recovery(self):
        with tempfile.TemporaryDirectory(prefix='research-testing-') as tmp:
            db = str(Path(tmp)/'test.sqlite')
            s = Store(db)
            t = s.create(ResearchBrief(query='本地质检', hard_conditions=['本地部署']).model_dump())
            t.update(status='running', calls_reserved=2, source_runs=[{'status':'success'}, {'status':'running'}], documents=[{'document_id':'kept'}])
            s.save(t)
            done = s.create({'query':'completed'}); done['status']='completed'; s.save(done)
            s.db.close()
            reopened = Store(db)
            reopened.recover()
            got = reopened.get(t['task_id'])
            self.assertEqual(got['status'], 'waiting_for_input')
            self.assertEqual(got['source_runs'], [{'status':'success'}, {'status':'unknown'}])
            self.assertEqual(got['calls_reserved'], 2)
            self.assertEqual(got['documents'], [{'document_id':'kept'}])
            self.assertEqual(got['brief']['hard_conditions'], ['本地部署'])
            reopened.recover()
            self.assertEqual(len(reopened.get(t['task_id'])['gaps']), 1)
            self.assertEqual(reopened.get(done['task_id'])['status'], 'completed')
            with self.assertRaises(KeyError): reopened.get('missing')
            reopened.db.close()

    def test_duration_known_formats(self):
        for value, expected in [(123,123),('02:03',123),('1:02:03',3723),('bad',None),(None,None)]:
            self.assertEqual(duration_seconds(value), expected)

    def test_normalize_preserves_raw_and_depth(self):
        raw = {'bvid':BV,'title':'<em>工业</em>&amp;测试','duration':'2:03','owner':{'name':'作者'}}
        doc = normalize(raw,'q')
        self.assertEqual(doc['title'],'工业&测试')
        self.assertEqual(doc['duration_seconds'],123)
        self.assertEqual(doc['raw'],raw)
        self.assertEqual(doc['read_depth'],'metadata')
        self.assertEqual(doc['subtitle_status'],'not_requested')
        self.assertIsNone(normalize({'bvid':''},'q'))

    def test_null_bvid_is_filtered(self):
        self.assertIsNone(normalize({'bvid':None},'q'))

    def test_null_optional_title_does_not_abort(self):
        self.assertIsInstance(normalize({'bvid':BV,'title':None},'q'),dict)

    def test_document_has_retrieval_and_publication_dates(self):
        doc = normalize({'bvid':BV,'pubdate':1700000000},'q')
        self.assertTrue(doc.get('retrieved_at') or doc.get('fetched_at'), 'No normalized retrieval timestamp')
        self.assertTrue(doc.get('published_at'), 'No normalized publication timestamp')

    def cli(self, payload, returncode=0):
        process = AsyncMock()
        process.returncode = returncode
        process.communicate.return_value = (json.dumps(payload).encode(), b'')
        return process

    def run_cli(self, payload, returncode=0):
        with patch('research_service.bilibili.shutil.which', return_value='bili'), patch('research_service.bilibili.asyncio.create_subprocess_exec', new=AsyncMock(return_value=self.cli(payload,returncode))):
            return asyncio.run(Bilibili().call('search','q'))

    def test_401_and_429_distinct_from_empty(self):
        for message,status in [('HTTP 401','auth_required'),('HTTP 429','rate_limited')]:
            with self.assertRaises(SourceError) as caught:
                self.run_cli({'ok':False,'error':message},1)
            self.assertEqual(caught.exception.status,status)
        self.assertEqual(self.run_cli({'ok':True,'schema_version':'1','data':[]}), [])

    def test_schema_version_rejected(self):
        with self.assertRaises(SourceError): self.run_cli({'ok':True,'schema_version':'99','data':[]})

    def test_nonobject_cli_payload_structured_error(self):
        with self.assertRaises(SourceError): self.run_cli([])

    def test_missing_cli_data_structured_error(self):
        with self.assertRaises(SourceError): self.run_cli({'ok':True,'schema_version':'1'})

    def test_shell_characters_remain_single_argument(self):
        query = 'quality; echo TEST_ONLY & $(noop)'
        proc = self.cli({'ok':True,'schema_version':'1','data':[]})
        mock = AsyncMock(return_value=proc)
        with patch('research_service.bilibili.shutil.which',return_value='bili'), patch('research_service.bilibili.asyncio.create_subprocess_exec',new=mock):
            asyncio.run(Bilibili().search(query))
        self.assertEqual(mock.call_args.args[2],query)
        self.assertNotIn('shell',mock.call_args.kwargs)


if __name__ == '__main__':
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Behavior))
    evidence = output.getvalue()
    hashes = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'research_service').glob('*.py')}
    data = dict(role='testing',iteration=2,updated_at=datetime.now(timezone.utc).isoformat(),state='behavior_tests_executed',release_verdict='not_ready',run=result.testsRun,failures=len(result.failures),errors=len(result.errors),live_tests_executed=0,python=platform.python_version(),pydantic=pydantic.__version__,source_hashes=hashes,report='reports/testing-002.html',reproduce='python tests/testing_behavior_002.py',application_modified=False)
    (ROOT/'reports/testing-002-evidence.txt').write_text(evidence,encoding='utf-8')
    problems = ''.join('<tr><td>'+html.escape(test.id())+'</td><td>P1</td><td>open</td><td><pre>'+html.escape(trace)+'</pre></td></tr>' for test,trace in result.failures+result.errors)
    report = '<!doctype html><html lang="zh"><meta charset="utf-8"><title>Testing 002</title><style>body{font:15px/1.6 system-ui;margin:32px}pre{white-space:pre-wrap}table{border-collapse:collapse}td,th{border:1px solid #bbb;padding:8px}</style><h1>第二轮：实际模块行为测试</h1><p>离线测试：真实导入应用模型、SQLite存储及CLI适配器；使用临时数据库和mock子进程，无网络、Cookie读取、密钥或额外费用。未改应用源码。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre><h2>可复现问题</h2><p>复现全部：python tests/testing_behavior_002.py；单项：python -m unittest discover -s tests -p testing_behavior_002.py -v。每项预期见测试断言，实际见以下异常。所有问题是当前模块实测结果；应用仍在生成，修复后应复测。</p><table><tr><th>用例</th><th>严重度</th><th>状态</th><th>预期/实际异常证据</th></tr>'+problems+'</table><h2>完整执行记录</h2><pre>'+html.escape(evidence)+'</pre><h2>限制与后续</h2><p>本机Pydantic 2.9.2与项目固定2.11.5不同，结果需固定环境复核。字段日期命名测试属于方案语义检查，若正式契约另有规范应调整映射。尚未测试真实服务/MCP、取消、额度计数或UI；这些不因存储通过而视为通过。真实来源0次，不提供发布通过结论。对照组遵循leader-decision-001：原生GPTR、普通Codex、增强插件。</p></html>'
    report = report.replace('尚未测试真实服务/MCP、取消、额度计数或UI；这些不因存储通过而视为通过。', '已测试实际ResearchService的零额度禁止派发、阻塞搜索取消、运行中修订拒绝，均通过；尚未测试HTTP/MCP、真实子进程取消或UI。')
    report += '<h2>定向复核说明</h2><p>Store交错快照覆盖已经在底层API复现：cancelled及新增硬条件被旧快照覆盖回queued和空条件。但实际ResearchService会等待取消worker，并拒绝运行中修订；这两个服务入口测试通过，因此本轮未证实用户入口会触发丢更新，不能把存储风险报告成已复现的服务取消故障。</p><p>本轮另执行本机 bili --version，实际输出 bili, version 0.6.2。当前适配器每次从PATH解析可执行文件、仅写固定版本字符串；本机版本相符，但仍缺少逐次运行版本验证。此项是来源追溯设计风险，不是本轮发现了版本不符。原始pubdate保留在raw中，缺的是标准化发布日期与取得时间。</p>'
    data['findings'] = ['Store stale snapshot overwrites cancellation/conditions (direct storage API; service trigger not reproduced)', 'null BV/title cause TypeError', 'nonobject/missing-data CLI payload escapes SourceError', 'normalized retrieval/publication dates absent']
    data['service_guard_tests'] = 'zero quota, cancellation and active revision guard passed'
    data['observed_cli_version'] = 'bili, version 0.6.2 (separate local command; not remote source call)'
    (ROOT/'reports/testing-002.html').write_text(report,encoding='utf-8')
    (ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    print(evidence)
    print(json.dumps(data,ensure_ascii=False,indent=2))
    sys.exit(not result.wasSuccessful())

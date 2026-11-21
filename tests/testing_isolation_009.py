import asyncio,hashlib,html,io,json,sqlite3,sys,tempfile,unittest
from contextlib import asynccontextmanager
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import AsyncMock
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from research_service.service import ResearchService
from research_service.storage import Store
from research_service.models import ResearchBrief
from research_service.bilibili import SourceError

DOC=dict(document_id='bilibili:BV1234567890',platform='bilibili',original_id='BV1234567890',url='https://www.bilibili.com/video/BV1234567890',title='Fixture source retained',description='Fixture metadata only',read_depth='metadata',subtitle_status='not_requested')
observations={}
@asynccontextmanager
async def no_slot(): yield

class Isolation(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.store=Store(str(Path(self.tmp.name)/'test.sqlite'));self.service=ResearchService(self.store)
        self.service.arxiv.slot=no_slot;self.service.arxiv.search=AsyncMock(return_value=[])
        self.service.source.search=AsyncMock(return_value=[DOC.copy()]);self.service.source.fetch=AsyncMock(return_value=DOC.copy())
    async def asyncTearDown(self):self.store.db.close();self.tmp.cleanup()
    async def run_task(self,sources):
        task=self.service.create(ResearchBrief(query='industrial inspection',bilibili_backend='cli',sources=sources,max_source_calls=5))
        await self.service.workers[task['task_id']]
        got=self.store.get(task['task_id'])
        observations[self._testMethodName]={'status':got['status'],'documents':len(got['documents']),'report_present':bool(got['report']),'source_runs':got['source_runs'],'gaps':got['gaps']}
        return got
    async def test_bili_fetch_valueerror_isolated(self):
        self.service.source.fetch.side_effect=ValueError('TEST_ONLY_RAW_SECRET_MUST_NOT_LEAK')
        got=await self.run_task(['bilibili','arxiv'])
        self.assertEqual(got['status'],'partial');self.assertEqual(len(got['documents']),1)
        self.service.arxiv.search.assert_awaited_once();self.assertTrue(got['report'])
        self.assertEqual(got['source_runs'][1]['status'],'failed')
        self.assertNotIn('running',[r['status'] for r in got['source_runs']])
        self.assertNotIn('TEST_ONLY_RAW_SECRET_MUST_NOT_LEAK',json.dumps(got))
    async def test_arxiv_valueerror_continues_bili(self):
        self.service.arxiv.search.side_effect=ValueError('parse failure')
        got=await self.run_task(['arxiv','bilibili'])
        self.assertEqual(got['status'],'partial');self.service.source.search.assert_awaited_once()
        self.assertTrue(got['report']);self.assertEqual(got['source_runs'][0]['status'],'failed')
    async def test_known_sourceerror_keeps_partial_report(self):
        self.service.source.fetch.side_effect=SourceError('network_error','No retry')
        got=await self.run_task(['bilibili','arxiv'])
        self.assertEqual(got['status'],'partial');self.service.arxiv.search.assert_awaited_once()
        self.assertEqual(got['source_runs'][1]['status'],'network_error');self.assertTrue(got['report'])
    async def test_reservation_storage_failure_stops_before_dispatch(self):
        original=self.store.save;raised=False
        def save(task):
            nonlocal raised
            if task['source_runs'] and not raised:
                raised=True;raise sqlite3.OperationalError('TEST disk failure')
            return original(task)
        self.store.save=save
        got=await self.run_task(['bilibili','arxiv'])
        self.assertEqual(got['status'],'failed');self.service.source.search.assert_not_awaited();self.service.arxiv.search.assert_not_awaited()
    async def test_post_dispatch_storage_failure_stops_next_source(self):
        original=self.store.save;raised=False
        def save(task):
            nonlocal raised
            if task['source_runs'] and task['source_runs'][0].get('finished_at') and not raised:
                raised=True;raise sqlite3.OperationalError('TEST commit failure')
            return original(task)
        self.store.save=save
        got=await self.run_task(['bilibili','arxiv'])
        self.assertEqual(got['status'],'failed');self.service.source.search.assert_awaited_once()
        self.service.source.fetch.assert_not_awaited();self.service.arxiv.search.assert_not_awaited()

if __name__=='__main__':
    hashes={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'research_service').glob('*.py')}
    stream=io.StringIO();r=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Isolation))
    after={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'research_service').glob('*.py')}
    data=dict(role='testing',iteration=9,updated_at=datetime.now(timezone.utc).isoformat(),run=r.testsRun,failures=len(r.failures)+len(r.errors),source_hashes=hashes,source_hashes_after=after,source_stable=hashes==after,observations=observations,report='reports/testing-009.html',remote_calls=0,model_calls=0,release_verdict='not_ready')
    (ROOT/'reports/testing-009-evidence.json').write_text(json.dumps({'result':data,'unittest':stream.getvalue()},ensure_ascii=False,indent=2),encoding='utf-8')
    doc='<!doctype html><html lang="zh"><meta charset="utf-8"><title>Testing 009</title><style>body{font:15px/1.7 system-ui;margin:32px}pre{white-space:pre-wrap}</style><h1>来源异常隔离独立回归</h1><p>复现：.venv/Scripts/python.exe tests/testing_isolation_009.py。实际ResearchService与临时SQLite，模拟适配器异常和持久化失败，无网络/模型请求。普通适配器异常应partial、保留已读资料、来源终态failed、报告可读且继续独立来源；持久化失败应停止派发。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre><pre>'+html.escape(stream.getvalue())+'</pre><p>失败项P1 open；存储异常用一次性save故障模拟，并不声称真实断电恢复通过。source_stable为false时需复核修改中的代码。未修改应用源码。</p></html>'
    (ROOT/'reports/testing-009.html').write_text(doc,encoding='utf-8')
    (ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(data,ensure_ascii=False,indent=2));print(stream.getvalue())

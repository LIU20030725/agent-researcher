import asyncio,hashlib,html,io,json,sys,tempfile,unittest
from datetime import datetime,timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from research_service.service import ResearchService
from research_service.storage import Store
from research_service.models import ResearchBrief,Revision
from research_service.bilibili import SourceError
DOC={'document_id':'bilibili:fixture','platform':'bilibili','original_id':'fixture','title':'Fixture','description':'Offline text','read_depth':'description','url':'https://example.invalid/fixture'}
observations={}

class Supplement(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.store=Store(str(Path(self.tmp.name)/'test.sqlite'));self.service=ResearchService(self.store)
        self.service.source.search=AsyncMock(return_value=[DOC.copy()]);self.service.source.fetch=AsyncMock(return_value=DOC.copy())
        self.service.patents=SimpleNamespace(configuration_status=lambda:{'status':'unverified'},preflight=AsyncMock(return_value={'permit':'fake'}),search=AsyncMock(return_value=[{**DOC,'document_id':'patents:US1234B2','platform':'patents','original_id':'US1234B2'}]),fetch=AsyncMock(return_value=DOC.copy()))
    async def asyncTearDown(self):
        for tid in list(self.service.workers):await self.service.cancel(tid)
        self.store.db.close();self.tmp.cleanup()
    def previous(self,maximum=5,used=1):
        task=self.store.create(ResearchBrief(query='initial query',bilibili_backend='cli',max_source_calls=min(maximum,10)).model_dump());task.update(status='completed',calls_reserved=used)
        task['brief']['max_source_calls']=maximum;self.store.save(task);return task
    def revise(self,task,budget,source='bilibili'):
        return self.service.revise(task['task_id'],Revision(hard_conditions=[],supplemental_queries={source:'new fixture'},additional_source_calls=budget))
    async def finish(self,task):
        await self.service.workers[task['task_id']]
        got=self.store.get(task['task_id']);observations[self._testMethodName]={'calls_reserved':got['calls_reserved'],'revision_delta':got['revision_delta'],'source_runs':got['source_runs'],'status':got['status']};return got
    async def test_old_unused_budget_cannot_expand_new_round(self):
        task=self.previous();self.revise(task,1);got=await self.finish(task)
        self.service.source.search.assert_awaited_once();self.service.source.fetch.assert_not_awaited()
        self.assertEqual(got['calls_reserved'],2);self.assertEqual(got['revision_delta']['new_source_calls'],1)
    async def test_exact_two_call_round(self):
        task=self.previous();self.revise(task,2);got=await self.finish(task)
        self.service.source.search.assert_awaited_once();self.service.source.fetch.assert_awaited_once()
        self.assertEqual(got['revision_delta']['new_source_calls'],2)
    async def test_lifetime_cap_rejection_is_atomic(self):
        task=self.previous(100,95);before=self.store.get(task['task_id'])
        with self.assertRaises(ValueError):self.revise(task,1)
        self.assertEqual(self.store.get(task['task_id']),before);self.assertEqual(self.service.workers,{})
    async def test_zero_addition_rejected_without_mutation(self):
        task=self.previous();before=self.store.get(task['task_id'])
        with self.assertRaises(ValueError):self.revise(task,0)
        self.assertEqual(self.store.get(task['task_id']),before)
    async def test_cancel_after_dispatch_counts_unknown(self):
        started=asyncio.Event()
        async def blocked(*args):started.set();await asyncio.Event().wait()
        self.service.source.search=AsyncMock(side_effect=blocked)
        task=self.previous();self.revise(task,1);await asyncio.wait_for(started.wait(),2)
        got=await self.service.cancel(task['task_id'])
        self.assertEqual(got['calls_reserved'],2);self.assertEqual(got['revision_delta']['new_source_calls'],1)
        self.assertEqual(got['source_runs'][-1]['status'],'unknown');self.service.source.fetch.assert_not_awaited()
    async def test_network_unknown_outcome_still_consumes_call(self):
        self.service.source.search.side_effect=SourceError('network_error','Outcome unknown')
        task=self.previous();self.revise(task,1);got=await self.finish(task)
        self.assertEqual(got['calls_reserved'],2);self.assertEqual(got['revision_delta']['new_source_calls'],1)
        self.assertEqual(got['source_runs'][-1]['status'],'network_error');self.service.source.fetch.assert_not_awaited()
    async def test_patent_one_call_round_cannot_start_two_call_operation(self):
        task=self.previous();self.revise(task,1,'patents');got=await self.finish(task)
        self.service.patents.preflight.assert_not_awaited();self.service.patents.search.assert_not_awaited()
        self.assertEqual(got['revision_delta']['new_source_calls'],0)
    async def test_patent_two_call_round_stops_before_detail_account(self):
        task=self.previous();self.revise(task,2,'patents');got=await self.finish(task)
        self.service.patents.preflight.assert_awaited_once();self.service.patents.search.assert_awaited_once();self.service.patents.fetch.assert_not_awaited()
        self.assertEqual(got['revision_delta']['new_source_calls'],2)

if __name__=='__main__':
    paths=[ROOT/'research_service/service.py',ROOT/'research_service/models.py']
    before={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    stream=io.StringIO();r=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Supplement))
    after={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    data=dict(role='testing',iteration=12,updated_at=datetime.now(timezone.utc).isoformat(),run=r.testsRun,failures=len(r.failures)+len(r.errors),source_hashes_before=before,source_hashes_after=after,source_stable=before==after,observations=observations,report='reports/testing-012.html',remote_calls=0,model_calls=0,release_verdict='not_ready')
    (ROOT/'reports/testing-012-evidence.json').write_text(json.dumps({'result':data,'unittest':stream.getvalue()},ensure_ascii=False,indent=2),encoding='utf-8')
    doc='<!doctype html><html lang="zh"><meta charset="utf-8"><title>Testing 012</title><style>body{font:15px/1.7 system-ui;margin:32px}pre{white-space:pre-wrap}</style><h1>补搜轮次预算独立回归</h1><p>复现：.venv/Scripts/python.exe tests/testing_supplement_012.py。实际service/SQLite，内存适配器，无网络。预期旧余额不能扩充本轮显式预算；取消/网络未知仍计数；累计100上限拒绝不修改任务；专利每个操作2HTTP必须整体满足当前轮剩余预算，不能只预检后越界。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre><pre>'+html.escape(stream.getvalue())+'</pre><h2>哈希语义更正</h2><p>原文件sha256是原始文件字节身份；提取后的content_hash应按实现约定独立描述。011的修改文本且不改sha测试只应解释为提取内容哈希检查，不能据此断言原文件哈希错误。最新源码已经使用规范化内容（含segments）计算content_hash，并保留sha256；待编码确认稳定后独立复测，页/行不随哈希修复自动关闭。</p><p>失败项P1 open；纯模拟计数不等于真实平台配额认证。</p></html>'
    (ROOT/'reports/testing-012.html').write_text(doc,encoding='utf-8')
    (ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(data,ensure_ascii=False,indent=2));print(stream.getvalue())

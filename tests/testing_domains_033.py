import copy,hashlib,html,io,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import AsyncMock,patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from research_service.models import ResearchBrief
from research_service.storage import Store
from research_service.service import ResearchService
from research_service.gptr import safe_source_payload
from research_service import gptr_worker as worker
from research_service.domains import matches_domains
from offline_transport_guard import deny_external_network
def doc(ident,platform,url):return dict(document_id=ident,platform=platform,url=url,title='fixture',description='fixture text',read_depth='snippet',original_id=ident)
class DomainTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.store=Store(str(Path(self.tmp.name)/'db'));self.service=ResearchService(self.store)
    async def asyncTearDown(self):self.store.db.close();self.tmp.cleanup()
    async def run_task(self,**kw):
        t=self.service.create(ResearchBrief(query='fixture',sources=['web'],query_domains=['example.com'],**kw));await self.service.workers[t['task_id']];return self.store.get(t['task_id'])
    async def test_domain_dot_boundary_and_invalid_fields(self):
        for url,expected in [('https://example.com',True),('https://a.example.com',True),('https://evil-example.com',False),('https://example.com.evil.com',False)]:self.assertEqual(matches_domains(url,['example.com']),expected)
        for domains in [['https://example.com'],['example.com/path'],['*.example.com'],['127.0.0.1']]:
            with self.assertRaises(ValueError):ResearchBrief(query='q',query_domains=domains)
        for options in [dict(report_type='summary_report'),dict(tone='invented')]:
            with self.assertRaises(ValueError):ResearchBrief(query='q',**options)
    async def test_explicit_outside_url_zero_requests(self):
        self.service.web.fetch=AsyncMock();self.service.web.search=AsyncMock()
        got=await self.run_task(source_urls=['https://example.com/ok','https://evil-example.com/no'],max_source_calls=4)
        self.service.web.fetch.assert_not_awaited();self.service.web.search.assert_not_awaited();self.assertEqual(got['calls_reserved'],0)
    async def test_outside_search_result_never_fetch(self):
        good=doc('web:good','web','https://sub.example.com/a');bad=doc('web:bad','web','https://evil-example.com/a')
        self.service.web.search=AsyncMock(return_value=[bad,good]);self.service.web.fetch=AsyncMock(return_value=good)
        got=await self.run_task(max_source_calls=3)
        self.service.web.fetch.assert_awaited_once_with(good['url'],'fixture');self.assertEqual([d['document_id'] for d in got['documents']],['web:good'])
        self.assertEqual(self.service.web.search.await_args.kwargs['query_domains'],['example.com'])
    async def test_payload_and_retriever_independently_guard_only_web(self):
        docs=[doc('web:bad','web','https://evil-example.com'),doc('web:good','web','https://a.example.com'),doc('bili','bilibili','https://www.bilibili.com/video/x'),doc('arxiv','arxiv','https://arxiv.org/abs/x'),doc('local','local','file:///selected.pdf')]
        task={'brief':ResearchBrief(query='fixture',query_domains=['example.com']).model_dump(),'documents':docs,'evidence':[]}
        safe=safe_source_payload(task);self.assertEqual({d['document_id'] for d in safe['documents']},{'web:good','bili','arxiv','local'})
        with patch.object(worker,'_documents',docs),patch.object(worker,'_retrieval_runs',[]):
            results=worker.SavedEvidenceRetriever('fixture',query_domains=['example.com']).search(5)
            self.assertEqual(len(results),4);self.assertNotIn('web:bad',worker._retrieval_runs[0]['selected_ids']);self.assertEqual(set(worker._retrieval_runs[0]['selected_ids']),{'web:good','bili','arxiv','local'})
    async def test_service_bilibili_not_filtered_by_web_domain(self):
        good=doc('bili','bilibili','https://www.bilibili.com/video/x');self.service.source.search=AsyncMock(return_value=[good]);self.service.source.fetch=AsyncMock(return_value=good)
        t=self.service.create(ResearchBrief(query='fixture',sources=['bilibili'],bilibili_backend='cli',query_domains=['example.com'],max_source_calls=2,max_results=1));await self.service.workers[t['task_id']]
        got=self.store.get(t['task_id']);self.assertEqual([d['document_id'] for d in got['documents']],['bili']);self.service.source.search.assert_awaited_once_with('fixture',1)
if __name__=='__main__':
    paths=list((ROOT/'research_service').glob('*.py'));before={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths};attempts=[];stream=io.StringIO()
    with deny_external_network(attempts):r=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(DomainTests))
    after={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    data=dict(role='testing',iteration=33,run=r.testsRun,failures=len(r.failures)+len(r.errors),source_stable=before==after,hashes_before=before,hashes_after=after,unmocked_network_attempts=attempts,report='reports/testing-033.html',release_verdict='not_ready',limits=['Service/SQLite actual; source adapter methods mocked','Payload and retriever independently receive out-of-domain inputs; no live domain DNS','Actual GPTR two-source final context covered separately by testing-032','No browser UI validation'])
    (ROOT/'reports/testing-033-evidence.json').write_text(json.dumps(dict(result=data,execution=stream.getvalue()),ensure_ascii=False,indent=2),encoding='utf-8')
    (ROOT/'reports/testing-033.html').write_text('<!doctype html><meta charset="utf-8"><h1>域名范围独立回归</h1><p>复现：.venv/Scripts/python.exe tests/testing_domains_033.py。预期web边界过滤、非web保留、越界指定URL零请求、越界搜索结果不fetch、payload/retriever重复守门。失败open，实际如下。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre><pre>'+html.escape(stream.getvalue())+'</pre>',encoding='utf-8')
    (ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');print(stream.getvalue());print('stable',before==after,'attempts',attempts)

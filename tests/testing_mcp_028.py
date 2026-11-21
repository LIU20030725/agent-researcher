import asyncio,hashlib,html,io,json,os,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit
import httpx
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from research_service import mcp_server as m
from research_service.storage import Store
from research_service.models import ResearchBrief
from research_service.service import ResearchService
from offline_transport_guard import deny_external_network
observations={}
class BoundaryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory(ignore_cleanup_errors=True);self.d=Path(self.tmp.name)
        with patch.dict(os.environ,{'RESEARCH_DB':str(self.d/'import.sqlite')}):import research_service.app as appmod
        self.store=Store(str(self.d/'db.sqlite'));self.service=ResearchService(self.store);self.paths=[]
        self.patches=[patch.object(appmod,'store',self.store),patch.object(appmod,'service',self.service),patch.dict(os.environ,{'TAVILY_API_KEY':'MODEL_SECRET_SENTINEL','RESEARCH_WORKER_KEY':'MODEL_SECRET_SENTINEL','YOUTUBE_API_KEY':'MODEL_SECRET_SENTINEL'})]
        for p in self.patches:p.start()
        self.client=httpx.AsyncClient(transport=httpx.ASGITransport(app=appmod.app),base_url='http://127.0.0.1:8765')
        loop=asyncio.get_running_loop();owner=self
        class Reply:
            def __init__(self,response):self.response=response;self.headers=response.headers
            def __enter__(self):return self
            def __exit__(self,*a):pass
            def read(self):return self.response.content
        class Opener:
            def open(self,req,timeout):
                owner.paths.append(req.full_url)
                response=asyncio.run_coroutine_threadsafe(owner.client.request(req.get_method(),req.full_url,content=req.data,headers=dict(req.header_items())),loop).result(5)
                return Reply(response)
        self.opener=patch.object(m,'build_opener',return_value=Opener());self.opener.start()
        t=self.store.create(ResearchBrief(query='export fixture',sources=['web'],max_source_calls=2).model_dump())
        t.update(revision_id=3,status='partial',calls_reserved=2,report='# 报告\r\nUnknown remains unknown.\n',documents=[dict(document_id='web:fixture',platform='web',original_id='https://example.invalid/public',url='https://example.invalid/public',title='Public title',description='Public snippet',read_depth='snippet',published_at='2020-01-01',raw={'source':'mock public'})],evidence=[dict(evidence_id='e1',document_id='web:fixture',quote='Public snippet',read_depth='snippet',locator={'field':'description','start':0,'end':14})],source_runs=[dict(platform='web',status='unknown',provider_requests=1)],model_run={'status':'unknown','ledger':[{'index':0,'status':'unknown','input_bytes_reserved':123,'output_tokens_reserved':10}]},revisions=[{'revision_id':2,'report':'old report','model_run':{'status':'unknown'}}])
        self.store.save(t);self.task=t
    async def asyncTearDown(self):
        self.opener.stop();await self.client.aclose()
        for p in reversed(self.patches):p.stop()
        self.store.db.close();self.tmp.cleanup()
    async def call(self,fn,*args,**kw):return await asyncio.to_thread(fn,*args,**kw)
    async def test_mcp_exports_exact_rich_saved_task_and_report(self):
        ident=self.task['task_id']
        for fn in (m.get_research,m.get_results):self.assertEqual(await self.call(fn,ident),self.task)
        result=await self.call(m.export_results,ident,'json');self.assertEqual(result,self.task)
        markdown=await self.call(m.export_results,ident,'markdown');self.assertEqual(markdown.encode(),self.task['report'].encode())
        self.assertNotIn('MODEL_SECRET_SENTINEL',json.dumps(result));self.assertEqual(self.store.get(ident),self.task)
        observations['export']='Exact saved revision3 task including evidence, original source fields, prior revision and unknown ledgers; Markdown exactly report only, not full audit export'
    async def test_source_status_no_configured_key_disclosure(self):
        result=await self.call(m.get_source_status);self.assertNotIn('MODEL_SECRET_SENTINEL',json.dumps(result));observations['source_status_keys']=list(result)
    async def test_invalid_export_format_zero_dispatch(self):
        with self.assertRaises(ValueError):await self.call(m.export_results,self.task['task_id'],'json&format=markdown')
        self.assertEqual(self.paths,[])
    async def test_task_id_cannot_change_read_route(self):
        malicious=self.task['task_id']+'/export?format=markdown'
        try:result=await self.call(m.get_research,malicious)
        except ValueError:result='rejected'
        observations['read_route_injection']={'request_paths':self.paths,'returned_report_instead_of_task':result==self.task['report']}
        self.assertEqual(self.paths,[],'Invalid task_id must be rejected before HTTP dispatch')
    async def test_all_task_entrypoints_reject_path_query_fragment(self):
        failures=[]
        for fn,args in [(m.get_results,()),(m.cancel_research,()),(m.revise_research,([],)),(m.resume_research,()),(m.export_results,())]:
            for suffix in ('/export','?format=markdown','#fragment','%2fexport'):
                self.paths.clear()
                try:await self.call(fn,self.task['task_id']+suffix,*args)
                except ValueError:pass
                if self.paths:failures.append({'tool':fn.__name__,'suffix':suffix,'dispatched':self.paths.copy()})
        observations['unvalidated_task_ids']=failures
        self.assertEqual(failures,[])
if __name__=='__main__':
    paths=[ROOT/'research_service'/n for n in ('mcp_server.py','app.py','models.py','storage.py')];before={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    stream=io.StringIO();attempts=[]
    with deny_external_network(attempts):r=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(BoundaryTests))
    after={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    data=dict(role='testing',iteration=28,run=r.testsRun,failures=len(r.failures)+len(r.errors),source_stable=before==after,source_hashes_before=before,source_hashes_after=after,unmocked_network_attempts=attempts,observations=observations,report='reports/testing-028.html',release_verdict='not_ready',limits=['Actual MCP registered function implementations and urllib Request construction; opener bridged to real ASGI routes, no socket or cached stdio process','003 already covered stdio handshake/basic state and plain exports;026 covered assessment Markdown bytes; new tests target rich evidence/unknown and route injection','Secret sentinel uses synthetic environment values; does not prove arbitrary provider raw or source text is secret-free','Markdown exports report only; JSON carries evidence/revisions/unknown accounting'])
    (ROOT/'reports/testing-028-evidence.json').write_text(json.dumps(dict(result=data,execution=stream.getvalue()),ensure_ascii=False,indent=2),encoding='utf-8')
    (ROOT/'reports/testing-028.html').write_text('<!doctype html><meta charset="utf-8"><h1>MCP入口与完整导出补缺</h1><p>复现：.venv/Scripts/python.exe tests/testing_mcp_028.py。预期task_id严格拒绝路径、查询、fragment与编码分隔符，且不派发HTTP。实际见下。路由注入为P1/open；只操作临时SQLite与ASGI夹具。JSON应完整返回已存任务，Markdown应字节等于report；不将Markdown称为完整审计账。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre><pre>'+html.escape(stream.getvalue())+'</pre>',encoding='utf-8')
    (ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');print(stream.getvalue());print('stable',before==after,'network attempts',attempts)


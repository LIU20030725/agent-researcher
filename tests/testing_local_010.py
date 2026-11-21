import asyncio,hashlib,html,io,json,os,sys,tempfile,unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch,Mock
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from research_service.local import LocalFiles,as_langchain_documents
from research_service.bilibili import SourceError
from testing_isolation_009 import Isolation

observations={}
class LocalTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='testing-local-');self.base=Path(self.tmp.name);self.root=self.base/'allowed';self.root.mkdir();self.outside=self.base/'outside';self.outside.mkdir()
        self.text=self.root/'selected.txt';self.text.write_text('line one\nline two\n',encoding='utf-8')
    async def asyncTearDown(self):self.tmp.cleanup()
    def pdf(self):
        import pymupdf
        p=self.root/'two-pages.pdf'
        with pymupdf.open() as doc:
            for text in ('PAGE_ONE_SENTINEL','PAGE_TWO_SENTINEL'):
                page=doc.new_page();page.insert_text((72,72),text)
            doc.save(p)
        return p
    async def test_selected_text_no_absolute_path_export(self):
        got=await LocalFiles([str(self.root)]).load([str(self.text)])
        self.assertEqual(got['documents'][0]['segments'][0]['line_end'],2)
        self.assertEqual(got['network_calls'],0);self.assertNotIn(str(self.base),json.dumps(got))
        self.assertEqual(got['documents'][0]['read_depth'],'full_text')
    async def test_mixed_selection_denied_before_read(self):
        out=self.outside/'secret.txt';out.write_text('SYNTHETIC_ONLY',encoding='utf-8')
        with patch('research_service.local._read_selected') as read:
            with self.assertRaises(SourceError) as e:await LocalFiles([self.root]).load([self.text,out])
            self.assertEqual(e.exception.status,'access_denied');read.assert_not_called()
    async def test_relative_traversal_network_and_ads_denied(self):
        paths=['relative.txt',str(self.root/'..'/'outside'/'x.txt'),'https://example.invalid/a.txt','\\\\invalid-host\\share\\x.txt',str(self.text)+':secret']
        obj=LocalFiles([self.root])
        for path in paths:
            with self.subTest(path_type=paths.index(path)):
                with self.assertRaises(SourceError):await obj.read(path)
    async def test_directory_no_recursion(self):
        with self.assertRaises(SourceError) as e:await LocalFiles([self.root]).load([self.root])
        self.assertEqual(e.exception.status,'invalid_selection')
    async def test_open_handle_outside_root_denied(self):
        outside=self.outside/'synthetic.txt';outside.write_text('TEST',encoding='utf-8')
        with patch('research_service.local._handle_path',return_value=outside):
            with self.assertRaises(SourceError) as e:await LocalFiles([self.root]).read(self.text)
        self.assertEqual(e.exception.status,'access_denied')
    async def test_byte_cap_no_parsing(self):
        with patch.object(LocalFiles,'_pdf') as parser:
            with self.assertRaises(SourceError) as e:await LocalFiles([self.root],max_file_bytes=3).read(self.text)
            self.assertEqual(e.exception.status,'limit_exceeded');parser.assert_not_called()
    async def test_failed_parse_consumes_total_byte_budget(self):
        bad=self.root/'bad.txt';bad.write_bytes(b'\xff\xfe\xff');good=self.root/'good.txt';good.write_bytes(b'ABC')
        got=await LocalFiles([self.root],max_total_bytes=5).load([bad,good])
        self.assertEqual(got['documents'],[]);self.assertEqual(got['bytes_read'],3)
        self.assertEqual([f['status'] for f in got['failures']],['encoding_error','limit_exceeded'])
    async def test_invalid_pdf_real_child_parse_error(self):
        bad=self.root/'broken.pdf';bad.write_bytes(b'not a PDF')
        with self.assertRaises(SourceError) as e:await LocalFiles([self.root]).read(bad)
        self.assertEqual(e.exception.status,'parse_failed');self.assertEqual(e.exception.bytes_read,9)
    async def test_pdf_real_child_page_references(self):
        got=await LocalFiles([self.root]).read(self.pdf())
        self.assertEqual(got['pages_read'],2);self.assertEqual([s['page'] for s in got['segments']],[1,2])
        docs=as_langchain_documents([got])
        self.assertTrue(docs[0].metadata['source'].endswith('#page=1'));self.assertIn('PAGE_TWO_SENTINEL',docs[1].page_content)
        self.assertNotIn(str(self.base),str([d.metadata for d in docs]))
    async def test_pdf_page_and_character_limits(self):
        got=await LocalFiles([self.root],max_pages=1,max_chars=5).read(self.pdf())
        self.assertEqual(got['pages_read'],1);self.assertEqual(len(got['description']),5)
        self.assertEqual(set(got['truncation']),{'page_limit','character_limit'});self.assertEqual(got['read_depth'],'partial_text')
    async def child_interrupt(self,cancel):
        pdf=self.pdf();real_spawn=asyncio.create_subprocess_exec;started=asyncio.Event();processes=[]
        async def spawn(*args,**kwargs):
            proc=await real_spawn(sys.executable,'-c','import time; time.sleep(30)',**kwargs)
            processes.append(proc);started.set();return proc
        with patch('research_service.local.asyncio.create_subprocess_exec',new=spawn):
            task=asyncio.create_task(LocalFiles([self.root],parse_timeout=1).read(pdf))
            await asyncio.wait_for(started.wait(),5)
            if cancel:
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):await task
            else:
                with self.assertRaises(SourceError) as e:await task
                self.assertEqual(e.exception.status,'timeout')
        self.assertIsNotNone(processes[0].returncode)
        observations['cancel' if cancel else 'timeout']={'child_exit':processes[0].returncode,'child_reaped':True}
    async def test_pdf_cancel_terminates_real_child(self):await self.child_interrupt(True)
    async def test_pdf_timeout_terminates_real_child(self):await self.child_interrupt(False)

if __name__=='__main__':
    paths=[ROOT/'research_service/local.py',ROOT/'research_service/service.py']
    before={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    suite=unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(LocalTests),unittest.defaultTestLoader.loadTestsFromTestCase(Isolation)])
    stream=io.StringIO();r=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
    after={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    data=dict(role='testing',iteration=10,updated_at=datetime.now(timezone.utc).isoformat(),run=r.testsRun,failures=len(r.failures)+len(r.errors),skipped=len(r.skipped),source_hashes_before=before,source_hashes_after=after,source_stable=before==after,observations=observations,report='reports/testing-010.html',remote_calls=0,real_user_files_read=0,model_calls=0,release_verdict='not_ready',limits=['local API integration not yet tested; request must never expand server allowed_roots','cancellation prompt at coroutine boundary; completed bounded reads cannot be recalled','source isolation retest triggered only after service hash changed from testing-009'])
    (ROOT/'reports/testing-010-evidence.json').write_text(json.dumps({'result':data,'unittest':stream.getvalue()},ensure_ascii=False,indent=2),encoding='utf-8')
    doc='<!doctype html><html lang="zh"><meta charset="utf-8"><title>Testing 010</title><style>body{font:15px/1.7 system-ui;margin:32px}pre{white-space:pre-wrap}</style><h1>本地文件独立测试与来源隔离复测</h1><p>复现：.venv/Scripts/python.exe tests/testing_local_010.py。所有材料由测试创建于临时目录，PDF为合成两页文本；没有读取用户资料。实际本地适配器与PyMuPDF子进程；取消/超时用实际可控休眠子进程验证终止。来源隔离测试绑定已变化的service源码。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre><h2>预期、实际及可复现断言</h2><pre>'+html.escape(stream.getvalue())+'</pre><p>失败项P1 open。路径检查包含列表预验证、路径逃逸、网络路径、ADS、打开句柄校验；页引用为真实解析结果。此轮不是HTTP授权边界测试；服务端allowed_roots集成后另验，不能由请求中的模型字段授权扩根。</p></html>'
    (ROOT/'reports/testing-010.html').write_text(doc,encoding='utf-8')
    (ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(data,ensure_ascii=False,indent=2));print(stream.getvalue())

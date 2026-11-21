import hashlib,html,io,json,sys,tempfile,unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import MagicMock,patch
from urllib.error import HTTPError,URLError
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from research_service import launcher

class LauncherTests(unittest.TestCase):
    def payload(self,**changes):
        digest=hashlib.sha256(b''.join(p.read_bytes() for p in sorted((ROOT/'research_service').glob('*.py')))).hexdigest()
        return {'status':'ok','upstream_commit':'ddd4db36208d9c8e49f3b2436efda97baecb5433','build_hash':digest,**changes}
    def opener(self,payload):
        opener=MagicMock();opener.open.return_value.__enter__.side_effect=lambda:io.BytesIO(json.dumps(payload).encode());return opener
    def test_matching_identity_accepted(self):
        with patch.object(launcher,'build_opener',return_value=self.opener(self.payload())):self.assertTrue(launcher.healthy())
    def test_stale_and_missing_build_rejected(self):
        for value in ('stale',None):
            with patch.object(launcher,'build_opener',return_value=self.opener(self.payload(build_hash=value))):self.assertFalse(launcher.healthy())
    def test_wrong_upstream_rejected(self):
        with patch.object(launcher,'build_opener',return_value=self.opener(self.payload(upstream_commit='other'))):self.assertFalse(launcher.healthy())
    def test_healthy_existing_service_no_spawn(self):
        with patch.object(launcher,'build_opener',return_value=self.opener(self.payload())),patch.object(launcher.subprocess,'Popen') as spawn:
            launcher.ensure_service();spawn.assert_not_called()
    def test_stale_active_service_refused_no_spawn_or_kill(self):
        process=MagicMock()
        with patch.object(launcher,'build_opener',return_value=self.opener(self.payload(build_hash='stale',active_tasks=2))),patch.object(launcher.subprocess,'Popen',return_value=process) as spawn:
            with self.assertRaisesRegex(RuntimeError,'stale|different'):launcher.ensure_service()
            spawn.assert_not_called();process.kill.assert_not_called();process.terminate.assert_not_called()
    def test_unknown_http_service_404_no_spawn(self):
        opener=MagicMock();opener.open.side_effect=HTTPError('http://127.0.0.1:8765/health',404,'Not Found',{},None)
        process=MagicMock();process.poll.return_value=0
        with tempfile.TemporaryDirectory() as tmp,patch.object(launcher,'ROOT',Path(tmp)),patch.object(launcher,'build_opener',return_value=opener),patch.object(launcher.subprocess,'Popen',return_value=process) as spawn:
            with self.assertRaises(RuntimeError):launcher.ensure_service()
            spawn.assert_not_called();process.kill.assert_not_called()
    def test_absent_service_single_hidden_spawn_then_ready(self):
        opener=MagicMock();opener.open.side_effect=URLError('TEST refused')
        process=MagicMock();process.poll.return_value=None
        with tempfile.TemporaryDirectory() as tmp,patch.object(launcher,'ROOT',Path(tmp)),patch.object(launcher,'healthy',side_effect=[False,False,True]),patch.object(launcher,'build_opener',return_value=opener),patch.object(launcher.subprocess,'Popen',return_value=process) as spawn:
            launcher.ensure_service();spawn.assert_called_once()
            self.assertEqual(spawn.call_args.kwargs['cwd'],Path(tmp))
            if launcher.os.name=='nt':self.assertEqual(spawn.call_args.kwargs['creationflags'],launcher.subprocess.CREATE_NO_WINDOW)
            process.kill.assert_not_called()

if __name__=='__main__':
    source=ROOT/'research_service/launcher.py';before=hashlib.sha256(source.read_bytes()).hexdigest()
    stream=io.StringIO();r=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(LauncherTests))
    after=hashlib.sha256(source.read_bytes()).hexdigest()
    data=dict(role='testing',iteration=13,updated_at=datetime.now(timezone.utc).isoformat(),run=r.testsRun,failures=len(r.failures)+len(r.errors),source_hash_before=before,source_hash_after=after,source_stable=before==after,report='reports/testing-013.html',network_calls=0,processes_started=0,release_verdict='not_ready')
    (ROOT/'reports/testing-013-evidence.json').write_text(json.dumps({'result':data,'unittest':stream.getvalue()},ensure_ascii=False,indent=2),encoding='utf-8')
    doc='<!doctype html><html lang="zh"><meta charset="utf-8"><title>Testing 013</title><style>body{font:15px/1.7 system-ui;margin:32px}pre{white-space:pre-wrap}</style><h1>Launcher身份及旧服务保护</h1><p>复现：.venv/Scripts/python.exe tests/testing_launcher_013.py。实际healthy/ensure_service，模拟HTTP与Popen，临时启动锁/日志；没有真实进程启动、网络或杀进程。预期匹配build与upstream才复用；旧服务有活动任务时明确拒绝，不能自动终止；未知端口占用不能当服务不存在。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre><pre>'+html.escape(stream.getvalue())+'</pre><p>若404用例失败，含义是已有HTTP服务但/health缺失时会尝试额外启动进程，属于P2 open，不等于误杀旧任务。仍需真实插件安装升级及跨工作目录启动验证。B站新原字段模块未调用。</p></html>'
    (ROOT/'reports/testing-013.html').write_text(doc,encoding='utf-8')
    (ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(data,ensure_ascii=False,indent=2));print(stream.getvalue())

import copy,hashlib,html,importlib.util,io,json,os,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from offline_transport_guard import deny_external_network
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('installer',ROOT/'scripts/install_local.py');installer=importlib.util.module_from_spec(spec);spec.loader.exec_module(installer)
fixture=json.loads((ROOT/'tests/testing-installer-fixture.json').read_text(encoding='utf-8-sig'));checkout=Path(fixture['isolated_target'])
observations={}
def tree(path):return {p.relative_to(path).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in path.rglob('*') if p.is_file()}
class InstallerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.valid=installer.validate_checkout(checkout)
        cls.probe=json.loads(installer.run([cls.valid['python'],'-I','-c',installer.PROBE],cwd=checkout,input='{}'))
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='独立安装 test ',dir=ROOT/'tests');self.root=Path(self.tmp.name);self.out=self.root/'插件 输出';self.cwd=self.root/'不同 cwd 中文';self.cwd.mkdir()
    def tearDown(self):self.tmp.cleanup()
    def cli(self):
        return subprocess.run([sys.executable,str(ROOT/'scripts/install_local.py'),'--checkout',str(checkout),'--python',self.valid['python'],'--output',str(self.out)],cwd=self.cwd,capture_output=True,text=True,encoding='utf-8',timeout=60)
    def test_real_cli_different_cwd_and_identical_repeat(self):
        first=self.cli();self.assertEqual(first.returncode,0,first.stderr);self.assertEqual(json.loads(first.stdout)['status'],'created')
        before=tree(self.out);mtimes={p.relative_to(self.out).as_posix():p.stat().st_mtime_ns for p in self.out.rglob('*') if p.is_file()}
        second=self.cli();self.assertEqual(second.returncode,0,second.stderr);self.assertEqual(json.loads(second.stdout)['status'],'unchanged');self.assertEqual(tree(self.out),before)
        self.assertEqual(mtimes,{p.relative_to(self.out).as_posix():p.stat().st_mtime_ns for p in self.out.rglob('*') if p.is_file()})
        config=json.loads((self.out/'plugins/codex-research-local/.mcp.json').read_text(encoding='utf-8'));server=config['mcpServers']['codex-research-local']
        self.assertEqual(server['command'],self.valid['python']);self.assertEqual(server['args'],['-m','research_service.launcher'])
        self.assertEqual(len(before),5);self.assertFalse(any('state/' in p or '.env' in p for p in before))
        observations['real_cli']={'first':json.loads(first.stdout),'repeat':json.loads(second.stdout),'files':list(before),'checked':self.valid}
    def test_existing_modified_or_extra_output_untouched(self):
        installer.prepare(self.valid,self.out);f=self.out/'local-install-record.json';f.write_bytes(b'USER CONTENT');extra=self.out/'user plugin state';extra.mkdir();(extra/'data').write_bytes(b'KEEP')
        before=tree(self.out)
        with self.assertRaises(installer.InstallError):installer.prepare(self.valid,self.out)
        self.assertEqual(tree(self.out),before)
    def test_existing_file_refused_untouched(self):
        self.out.write_bytes(b'KEEP')
        with self.assertRaises(installer.InstallError):installer.prepare(self.valid,self.out)
        self.assertEqual(self.out.read_bytes(),b'KEEP')
    def test_state_env_not_packaged_or_modified(self):
        # Synthetic selected root for prepare only; never change shared coding fixture.
        root=self.root/'synthetic checkout';root.mkdir()
        for relative in ('.codex-plugin/plugin.json','skills/research/SKILL.md'):
            dest=root/relative;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes((checkout/relative).read_bytes())
        (root/'state').mkdir();(root/'state/task.sqlite').write_bytes(b'PRIVATE STATE');(root/'.env').write_text('KEY=PRIVATE_SENTINEL')
        before=tree(root);installer.prepare({**self.valid,'checkout':str(root)},self.out)
        self.assertEqual(tree(root),before);self.assertFalse(any(b'PRIVATE_SENTINEL' in p.read_bytes() or b'PRIVATE STATE' in p.read_bytes() for p in self.out.rglob('*') if p.is_file()))
        record=json.loads((self.out/'local-install-record.json').read_text(encoding='utf-8'));self.assertEqual(record['kind'],'local-checkout-reference-not-standalone')
    def test_wrong_upstream_pin_rejected(self):
        real=installer.run
        def run(command,**kw):
            if command[-2:]==['rev-parse','HEAD']:return '0'*40
            return real(command,**kw)
        with patch.object(installer,'run',run):
            with self.assertRaisesRegex(installer.InstallError,'Wrong upstream commit'):installer.validate_checkout(checkout)
        self.assertFalse(self.out.exists())
    def test_missing_dependency_and_wrong_module_origin_rejected(self):
        real=installer.run;cases=[]
        for kind in ('dependency','research_service','gpt_researcher','entrypoint'):
            value=copy.deepcopy(self.probe)
            if kind=='dependency':value['dependency_errors']=['fixture-package: expected 1, found None']
            elif kind=='entrypoint':value['saved_retriever_entrypoint']=False
            else:value['origins'][kind]=str(self.root/'foreign'/'__init__.py')
            def run(command,**kw):return json.dumps(value) if '-I' in command else real(command,**kw)
            with patch.object(installer,'run',run):
                with self.assertRaises(installer.InstallError) as err:installer.validate_checkout(checkout)
            cases.append({'kind':kind,'error':str(err.exception)})
        observations['injected_probe_failures']=cases
if __name__=='__main__':
    paths=[ROOT/'scripts/install_local.py',checkout/'upstream.lock.json',checkout/'requirements.lock.txt',checkout/'requirements.gptr.lock.txt'];before={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    stream=io.StringIO();attempts=[]
    with deny_external_network(attempts):r=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(InstallerTests))
    after={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    data=dict(role='testing',iteration=31,run=r.testsRun,failures=len(r.failures)+len(r.errors),source_stable=before==after,hashes_before=before,hashes_after=after,unmocked_parent_network_attempts=attempts,observations=observations,report='reports/testing-031.html',release_verdict='not_ready',limits=['Independent local clone in Chinese/space path and synthetic venv sharing existing packages; coding fixture was intentionally wrong-pin and not modified','CLI validation uses real Git and isolated Python dependency/origin probe; negative Git/probe results injected, no dependency installation removed','Probe child has its own socket/DNS deny; installer code only runs local Git and probe, no download/service/registration commands','No user plugin store inspected/modified; unrecognized-output preservation tested with synthetic user data','Local checkout reference rebuild only; NOT clean-machine standalone distribution, installer or fresh dependency resolution'])
    (ROOT/'reports/testing-031-evidence.json').write_text(json.dumps(dict(result=data,execution=stream.getvalue()),ensure_ascii=False,indent=2),encoding='utf-8')
    (ROOT/'reports/testing-031.html').write_text('<!doctype html><meta charset="utf-8"><h1>F15 本地checkout重建独立验证</h1><p>复现：.venv/Scripts/python.exe tests/testing_installer_031.py。期望不同cwd与中文空格路径可创建；相同重装不改字节/mtime；已有内容拒覆盖；错误pin/依赖/origin拒绝；state/env不复制且不修改。实际及证据如下。失败open，通过仅代表本地已有环境重建，不是clean-machine独立发行验收。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre><pre>'+html.escape(stream.getvalue())+'</pre>',encoding='utf-8')
    (ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');print(stream.getvalue());print('stable',before==after,'network attempts',attempts)


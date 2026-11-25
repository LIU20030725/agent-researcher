"""Reviewed local-only child tails and OS cancellation; never historical reports."""
import ast,asyncio,hashlib,io,json,os,sys,tempfile,traceback,unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tests'),str(ROOT/'scripts')]
sys.stdout.reconfigure(encoding='utf-8')
from offline_transport_guard import deny_external_network
case=sys.argv[1];attempts=[];commands=[]
original_spawn=asyncio.create_subprocess_exec
FIXTURE=ROOT/'tests/phase1_model_tree_fixture.py'
WORKER=ROOT/'tests/phase1_worker_process_fixture.py'

def definitions(file):
    text=file.read_text(encoding='utf-8-sig');tree=ast.parse(text)
    nodes=[]
    for node in tree.body:
        if isinstance(node,(ast.Import,ast.ImportFrom,ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):nodes.append(node)
        elif isinstance(node,ast.Assign):
            if any(isinstance(t,ast.Subscript) for t in node.targets):continue
            if any(isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='run' for n in ast.walk(node)):continue
            if any(isinstance(t,ast.Name) and t.id in ('out','base','result') for t in node.targets):continue
            nodes.append(node)
        elif isinstance(node,ast.Expr) and 'sys.path.insert' in ast.unparse(node):nodes.append(node)
    ns={'__file__':str(file),'__name__':'audit050_loaded'}
    exec(compile(ast.Module(body=nodes,type_ignores=[]),str(file),'exec'),ns)
    return ns

async def run_case():
    if case=='model_tree':
        ns=definitions(ROOT/'tests/testing_phase1_model_tree_cancel.py')
        rows=await ns['main']();assert all(r['status']=='pass' for r in rows),rows
        return rows
    if case=='coordinator':
        ns=definitions(ROOT/'tests/testing_phase1_process_coordinator.py')
        await ns['main']();assert all(r['status']=='pass' for r in ns['checks']),ns['checks']
        return ns['checks']
    if case=='transport':
        ns=definitions(ROOT/'tests/testing_phase1_transport.py')
        await ns['main']();assert all(r['status']=='pass' for r in ns['checks']),ns['checks']
        return ns['checks']
    if case=='social_tail':
        from research_service.native_social_tools import run_social_tool
        from research_service.bilibili import SourceError
        try:await run_social_tool({'platform':'invalid-fixture','secret':'SYNTHETIC_SENTINEL'})
        except SourceError as e:assert e.status=='failed'
        else:raise AssertionError('invalid protocol accepted')
        return 'actual invalid-protocol child exited with controlled error; no library collection path'
    if case=='mediacrawler_tail':
        from research_service.native_mediacrawler import run_mediacrawler
        from research_service.bilibili import SourceError
        try:await run_mediacrawler({'configuration':{'python':'Z:/not-a-real-interpreter/python.exe'}})
        except SourceError as e:assert e.status=='unconfigured'
        else:raise AssertionError('missing interpreter accepted')
        return 'exact nonexistent-interpreter attempt returns unconfigured'
    if case=='pdf_tail':
        file=ROOT/'tests/testing_native_pdf_export_api.py';ns=definitions(file)
        import io
        from PIL import Image
        data=io.BytesIO();Image.new('RGB',(64,64),'red').save(data,format='PNG')
        report='# 中文结论\n\n|指标|值|\n|---|---|\n|测试|42|\n\n<img src="https://evil.invalid/track"><script>BAD_SCRIPT</script>'
        ns.update(data=data.getvalue(),report=report,alias='https://example.org/original',task={'sources':[{'url':'https://example.org/original','title':'已保存来源'}]})
        tree=ast.parse(file.read_text(encoding='utf-8-sig'));fn=next(n for n in tree.body if isinstance(n,ast.AsyncFunctionDef) and n.name=='verify')
        start=next(i for i,n in enumerate(fn.body) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='processes' for t in n.targets))
        fn.body=[n for n in fn.body[start:] if not (isinstance(n,ast.Assert) and 'a.native.get' in ast.unparse(n))]
        fn.args.args=[];exec(compile(ast.Module(body=[fn],type_ignores=[]),str(file),'exec'),ns)
        result=await ns['verify']()
        result.pop('source_alias_image_preserved',None)  # This flag belongs to the preceding ASGI half.
        return result
    if case=='provenance':
        from dependency_provenance import validate_upstream
        return validate_upstream(ROOT)
    raise ValueError(case)

record={'case':case,'scope':'local synthetic helpers; no live platform/model/service operations'}
try:
 with tempfile.TemporaryDirectory(prefix='audit050-child-guard-') as tmp,ExitStack() as stack:
    # Every Python child receives startup socket/DNS denial, including descendants.
    guard=Path(tmp)/'sitecustomize.py'
    guard.write_text('''import socket,traceback,subprocess,sys,os
_connect=socket.socket.connect
def denied(*a,**k):raise RuntimeError('audit050 child network prohibited')
def connect(s,address):
 if isinstance(address,tuple) and address[0] in ('127.0.0.1','::1') and any(f.name=='_fallback_socketpair' for f in traceback.extract_stack()):return _connect(s,address)
 return denied()
socket.socket.connect=connect
socket.socket.connect_ex=denied
socket.getaddrinfo=denied
_popen=subprocess.Popen
class GuardPopen(_popen):
 def __init__(self,args,*a,**kw):
  allowed=len(args)==4 and os.path.normcase(os.path.abspath(args[0]))==os.path.normcase(os.path.abspath(sys.executable)) and os.path.abspath(args[1])=='''+repr(str(FIXTURE))+''' and args[2] in ('--server','--leaf')
  if not allowed:raise RuntimeError('audit050 child process prohibited')
  kw.setdefault('creationflags',getattr(subprocess,'CREATE_NO_WINDOW',0))
  super().__init__(args,*a,**kw)
subprocess.Popen=GuardPopen
''',encoding='utf-8')
    safe={k:v for k,v in os.environ.items() if k.upper() in ('PATH','SYSTEMROOT','WINDIR','TEMP','TMP','SYSTEMDRIVE')}
    safe.update(PYTHONUTF8='1',PYTHONIOENCODING='utf-8',PYTHONPATH=str(Path(tmp))+os.pathsep+str(ROOT/'tests'),RESEARCH_DB=str(Path(tmp)/'isolated.sqlite'))
    stack.enter_context(patch.dict(os.environ,safe,clear=True));stack.enter_context(deny_external_network(attempts))
    async def spawn(*args,**kwargs):
        allowed=False
        if args[0]==sys.executable:
            allowed=(len(args)==4 and args[1]==str(FIXTURE) and args[2]=='--worker') or (len(args)==2 and args[1]==str(WORKER))
            allowed=allowed or args[1:]==('-m','research_service.native_social_tools')
            allowed=allowed or (len(args)==3 and args[1]=='-c' and args[2] in (
                'import sys,time;sys.stdin.buffer.read();time.sleep(60)',
                "import socket,runpy; deny=lambda *a,**k:(_ for _ in ()).throw(RuntimeError('network prohibited')); socket.socket.connect=deny; socket.getaddrinfo=deny; runpy.run_module('research_service.native_pdf_runner',run_name='__main__')"))
        allowed=allowed or args==('Z:/not-a-real-interpreter/python.exe','-m','research_service.native_mediacrawler')
        if args[0]=='Z:/not-a-real-interpreter/python.exe':assert not Path(args[0]).exists()
        assert allowed,'unreviewed child command'
        commands.append(list(args))
        kwargs['env']={**kwargs.get('env',safe),'PYTHONPATH':safe['PYTHONPATH']}
        kwargs.setdefault('creationflags',getattr(__import__('subprocess'),'CREATE_NO_WINDOW',0))
        return await original_spawn(*args,**kwargs)
    stack.enter_context(patch('asyncio.create_subprocess_exec',side_effect=spawn))
    if case=='provenance':
        import subprocess
        original_popen=subprocess.Popen
        from dependency_provenance import PIN,PATCHED_PIN
        allowed=[['rev-parse','--show-toplevel'],['rev-parse','HEAD'],['status','--porcelain','--untracked-files=no'],['merge-base','--is-ancestor',PIN,PATCHED_PIN],['diff','--binary','--no-ext-diff',PIN,PATCHED_PIN]]
        def popen(args,*a,**kwargs):
            assert args[:3]==['git','-C',str(ROOT/'upstream')] and args[3:] in allowed
            commands.append(args);kwargs.setdefault('creationflags',getattr(subprocess,'CREATE_NO_WINDOW',0));return original_popen(args,*a,**kwargs)
        stack.enter_context(patch('subprocess.Popen',side_effect=popen))
    record.update(result=asyncio.run(run_case()),status='pass')
    assert not attempts
except BaseException:record.update(status='fail',traceback=traceback.format_exc())
record.update(network_attempts=attempts,commands=commands)
record['source_hashes']={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [ROOT/'research_service'/n for n in ('native_worker.py','native_research.py','native_codex.py','owned_job.py','native_pdf_runner.py')]}
record['fixture_hashes']={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (FIXTURE,WORKER)}
with (ROOT/'work/audit050-offline-suite.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(record,ensure_ascii=False)+'\n')
print(json.dumps(record,ensure_ascii=False,indent=2));sys.exit(record['status']!='pass')

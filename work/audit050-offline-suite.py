"""One reviewed offline case per fresh Python; no historical evidence writes."""
import ast, asyncio, hashlib, importlib.util, inspect, io, json, os, sys, tempfile, traceback, unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'tests'), str(ROOT), str(ROOT/'upstream')]
sys.stdout.reconfigure(encoding='utf-8')
from offline_transport_guard import deny_external_network

name = sys.argv[1]
path = ROOT/'tests'/('testing_native_'+name+'.py')
cuts = {'pdf_export_api': '    # Real owned short child executions',
        'social': '        # Actual owned child protocol',
        'mediacrawler': ' # Actual owned process'}
attempts=[]
record={'case':name,'scope':'offline existing assertions; no live availability claim','skips':[]}
source=path.read_text(encoding='utf-8-sig')
record['test_sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
if name in cuts:
    start=source.index(cuts[name]); end=source.find("\nif __name__",start)
    # Preserve main functions but end verify before real child-process checks.
    if name in ('social','pdf_export_api'):
        end=source.index('\ndef main():',start)
    tail = '    return {}\n' if name=='pdf_export_api' else '        return checks\n' if name=='social' else ' return None\n'
    source=source[:start]+tail+'\n'*(source[start:end].count('\n')-1)+source[end:]
    record['skips'].append('verify tail: owned child processes / renderer process lifecycle')
tree=ast.parse(source,filename=str(path))
tree.body=[n for n in tree.body if not (isinstance(n,ast.If) and '__name__' in ast.unparse(n.test))]
module=type(sys)('audit050_'+name);module.__file__=str(path)
safe_env={k:v for k,v in os.environ.items() if k.upper() in ('PATH','SYSTEMROOT','WINDIR','TEMP','TMP','SYSTEMDRIVE')}
try:
 with tempfile.TemporaryDirectory(prefix='audit050-') as tmp, ExitStack() as stack:
    safe_env['RESEARCH_DB']=str(Path(tmp)/'isolated.sqlite')
    stack.enter_context(patch.dict(os.environ,safe_env,clear=True))
    stack.enter_context(deny_external_network(attempts))
    stack.enter_context(patch('subprocess.Popen',side_effect=AssertionError('child process prohibited')))
    stack.enter_context(patch('asyncio.create_subprocess_exec',side_effect=AssertionError('child process prohibited')))
    exec(compile(tree,str(path),'exec'),module.__dict__)
    classes=[v for v in module.__dict__.values() if inspect.isclass(v) and issubclass(v,unittest.TestCase)]
    if classes:
        suite=unittest.TestSuite()
        for cls in classes:
            for test in unittest.defaultTestLoader.loadTestsFromTestCase(cls):
                if name=='packaging' and test._testMethodName=='test_actual_reviewed_patch':
                    record['skips'].append('test_actual_reviewed_patch: git child processes');continue
                suite.addTest(test)
        stream=io.StringIO();result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
        record.update(tests=result.testsRun,details=stream.getvalue(),status='pass' if result.wasSuccessful() else 'fail')
    else:
        fn=getattr(module,'main',None) or module.verify
        if inspect.iscoroutinefunction(fn):asyncio.run(fn())
        else:fn()
        record['status']='pass'
    assert not attempts,attempts
except BaseException:
 record.update(status='fail',traceback=traceback.format_exc())
record['network_attempts']=attempts
out=ROOT/'work'/'audit050-offline-suite.jsonl'
with out.open('a',encoding='utf-8') as f:f.write(json.dumps(record,ensure_ascii=False)+'\n')
print(json.dumps(record,ensure_ascii=False,indent=2))
sys.exit(record['status']!='pass')

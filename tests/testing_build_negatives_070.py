from pathlib import Path
import sys,json,subprocess,hashlib
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];SNAP=ROOT/'tests/clarification-069-snapshot';sys.path.insert(0,str(SNAP))
import dependency_provenance as dp,install_local as ins
prior=json.loads((ROOT/'reports/testing-069.json').read_text(encoding='utf-8'));py=Path(prior['observations']['backend_python']);base=py.parents[2];source=base/'source';checks=[]
def snapshot():return json.loads(subprocess.check_output([str(py),'-I',str(SNAP/'dependency_provenance.py')],text=True,encoding='utf-8'))
def check(name,fn):
 try:checks.append({'name':name,'status':'pass','actual':fn()})
 except Exception as e:checks.append({'name':name,'status':'fail','error':repr(e),'traceback':__import__('traceback').format_exc()})
 print(name,checks[-1]['status'],flush=True)
saved=snapshot();receipt_path=py.parent.parent/'research-build-record.json'
receipt={'schema_version':1,'upstream_commit':dp.PIN,'checkout':str(source),'venv':str(py.parent.parent),'source_files':dp.source_files(source),'environment':saved,'project_commit':'synthetic-fixture-not-final-freeze','project_tracked_dirty':False}
# Only dependency expectation is narrowed to independently built backends + two editables.
# Actual local Git, subprocess PROBE, origin checks, source and environment inventories run unchanged.
def validate():
 with patch.object(ins,'pins',return_value={'setuptools':'84.2.1','poetry-core':'2.5.0'}):return ins.validate_checkout(source,py)
def refused(part):
 try:validate()
 except ins.InstallError as e:
  assert part in str(e),str(e);return str(e)
 raise AssertionError('unexpected acceptance')
def missing_receipt():
 assert not receipt_path.exists();msg=refused('Missing verified rebuild receipt');receipt_path.write_text(json.dumps(receipt),encoding='utf-8');validate();return {'missing_refusal':msg,'scoped_positive_validation':True}
check('N01 missing receipt rejected; actual four-distribution fixture passes scoped validation',missing_receipt)
def source_mutations():
 out=[]
 for name in ['research_service/static/research.js','requirements.build.artifacts.lock.txt']:
  f=source/name;original=f.read_bytes();f.write_bytes(original+b'\n# actual source tamper\n')
  try:out.append({'file':name,'refusal':refused('Source/lock/build files changed')})
  finally:f.write_bytes(original)
 return out
check('N02 actual source and build-lock bytes altered; installer refuses receipt mismatch',source_mutations)
def byte_mutations():
 f=py.parent.parent/'Lib/site-packages/setuptools/__init__.py';original=f.read_bytes();f.write_bytes(original+b'\n# independent byte mutation\n')
 try:tampered=refused('Installed dependency files changed');altered=snapshot();assert altered!=saved
 finally:f.write_bytes(original)
 renamed=f.with_name('__init__.py.independent-missing');f.rename(renamed)
 try:missing=refused('Installed dependency files changed');gone=snapshot();assert gone!=saved
 finally:renamed.rename(f)
 validate()
 return {'actual_byte_edit':tampered,'actual_file_missing':missing,'restored_and_revalidated':True,'missing_inventory_behavior':'Python metadata enumeration omits missing file; inventory succeeds with changed digest, installer compares receipt and rejects','initial_hash':saved['installed_tree_sha256'],'changed_hash':altered['installed_tree_sha256'],'missing_hash':gone['installed_tree_sha256']}
check('N03 real installed-file tamper and absence rejected by installer; restoration passes',byte_mutations)
result={'freeze':'7daf83c','checks':checks,'scope':'Independent four-distribution offline backend/editable environment; synthetic local receipt and patched expected dependency set ONLY. Real Git checks, metadata/origin subprocess, source inventory and environment rehash. Not final full dependency receipt proof. Full environment positive is separately 069 B05.','limitations':['No full runtime reinstallation, service, stdio, model, source or deployment.','Receipt is not authenticated; simultaneous deliberate receipt forgery is outside local integrity contract.']}
(ROOT/'reports/testing-070.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')

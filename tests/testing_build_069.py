from pathlib import Path
import sys,json,subprocess,hashlib,shutil,os,tarfile,io,time
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]; SNAP=ROOT/'tests/clarification-069-snapshot';sys.path.insert(0,str(SNAP))
SNAP.mkdir(exist_ok=True)
for name in ['dependency_provenance.py','rebuild_local.py','install_local.py']:
 (SNAP/name).write_bytes(subprocess.check_output(['git','show','7daf83c:scripts/'+name],cwd=ROOT))
import dependency_provenance as dp, install_local as ins, rebuild_local as rb
RESUME='--inventory-only' in sys.argv
REPORT=ROOT/'reports/testing-069.json'; checks=[]; observations={};FREEZE='7daf83cf38b6ec2fada2061936d5d141c98392ee'
if RESUME:
 previous=json.loads(REPORT.read_text(encoding='utf-8'));checks=previous['checks'];observations=previous['observations']
def save():REPORT.write_text(json.dumps({'freeze':FREEZE,'checks':checks,'observations':observations},ensure_ascii=False,indent=2),encoding='utf-8')
def check(name,fn):
 if RESUME:
  if not name.startswith('B04'):return
  checks[:]=[c for c in checks if c['name']!=name]
 try:
  result=fn();checks.append({'name':name,'status':'pass','actual':result})
 except Exception as e:checks.append({'name':name,'status':'fail','error':repr(e),'traceback':__import__('traceback').format_exc()})
 save();print(name,checks[-1]['status'],flush=True)
def command(args,cwd=ROOT):
 env={k:v for k,v in os.environ.items() if k.upper() in ('PATH','SYSTEMROOT','WINDIR','TEMP','TMP','SYSTEMDRIVE')};env.update(UV_OFFLINE='1',UV_NO_CONFIG='1',UV_PYTHON_DOWNLOADS='never',UV_LINK_MODE='copy')
 p=subprocess.run(list(map(str,args)),cwd=cwd,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding='utf-8',errors='replace');return p
base=Path(observations['backend_python']).parents[2] if RESUME else ROOT/'tests'/('clarification-069-'+__import__('uuid').uuid4().hex[:8]);source=base/'source'
if not RESUME:
 base.mkdir(exist_ok=False)
 source=base/'source';source.mkdir()
 archive=subprocess.check_output(['git','archive',FREEZE]);tf=tarfile.open(fileobj=io.BytesIO(archive))
 for m in tf.getmembers():
  if m.isfile() and (m.name.startswith(('research_service/','skills/','.codex-plugin/','scripts/')) or m.name.startswith('requirements.') or m.name in ['pyproject.toml','upstream.lock.json','.gitignore']):
   f=source/m.name;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(tf.extractfile(m).read())
 for args in [['git','init',str(source)],['git','-C',str(source),'add','.'],['git','-C',str(source),'-c','user.name=Independent Fixture','-c','user.email=fixture@example.invalid','commit','-m','Synthetic frozen file fixture'],['git','clone','--shared','--no-checkout',str(ROOT/'upstream'),str(source/'upstream')],['git','-C',str(source/'upstream'),'checkout','--detach',dp.PIN]]:
  p=command(args);assert p.returncode==0,p.stdout[-1500:]
 observations['fixture']='Files from frozen git archive in synthetic local Git root; actual pinned upstream local shared clone. Not a receipt for original project commit.'
def preflight():
 dp.validate_source_checkout(source);targets=[]
 def refuse(label,expected):
  target=base/label;targets.append(str(target));p=command([sys.executable,SNAP/'rebuild_local.py','--checkout',source,'--venv',target,'--python',sys.executable]);assert p.returncode!=0 and expected in p.stdout,p.stdout;assert not target.exists();return p.stdout[-600:]
 assert command(['git','-C',source/'upstream','-c','user.name=Independent Fixture','-c','user.email=fixture@example.invalid','commit','--allow-empty','-m','Wrong upstream HEAD fixture']).returncode==0
 wrong=refuse('wrong-head-env','Wrong upstream HEAD');assert command(['git','-C',source/'upstream','checkout','--detach',dp.PIN]).returncode==0
 f=source/'upstream/pyproject.toml';original=f.read_bytes();f.write_bytes(original+b'\n# independent dirty fixture\n')
 try:dirty=refuse('dirty-upstream-env','Modified tracked upstream')
 finally:f.write_bytes(original)
 return {'wrong_HEAD':wrong,'actual_tracked_file_edit':dirty,'venvs_not_created':targets}
check('B01 real wrong upstream HEAD and tracked edit refused before venv/build',preflight)

def locks():
 expected=dp.pins(source);assert len(expected)==200
 cases=[('missing_build_hash','requirements.build.artifacts.lock.txt',lambda s:s.replace('--hash=sha256:','--invalid=sha256:',1)),('missing_build_entry','requirements.build.artifacts.lock.txt',lambda s:s[:s.index('setuptools==')]),('extra_build_entry','requirements.build.artifacts.lock.txt',lambda s:s+'\nextra==1 --hash=sha256:'+'a'*64+'\n'),('build_version_drift','requirements.build.artifacts.lock.txt',lambda s:s.replace('84.2.1','84.0.0')),('missing_runtime_hash','requirements.artifacts.lock.txt',lambda s:s.replace('--hash=sha256:','--invalid=sha256:',1))]
 out=[]
 for label,name,fn in cases:
  f=source/name;original=f.read_bytes();f.write_text(fn(original.decode('utf-8').replace('\r\n','\n')),encoding='utf-8')
  try:
   try:dp.pins(source)
   except ValueError as e:out.append({'case':label,'refusal':str(e)})
   else:raise AssertionError(label+' accepted')
  finally:f.write_bytes(original)
 return {'pins':len(expected),'negative_cases':out,'runtime_lock_unchanged_for_build_cases':True}
check('B02 independent build hash lock omissions extras and drift rejected',locks)

def backends():
 uv=shutil.which('uv');venv=base/'backend-env';p=command([uv,'venv','--offline','--no-config','--python',sys.executable,venv]);assert p.returncode==0,p.stdout
 py=venv/'Scripts/python.exe';args=[uv,'pip','install','--offline','--no-config','--python',py,'--require-hashes','--no-deps','-r']
 bad=base/'bad-build-hash.txt';bad.write_text('setuptools==84.2.1 --hash=sha256:'+'0'*64+'\n');p=command(args+[bad]);assert p.returncode!=0,p.stdout
 badout=p.stdout[-2000:];p=command(args+[source/'requirements.build.artifacts.lock.txt']);assert p.returncode==0,p.stdout
 good=p.stdout;probe=command([py,'-I','-c','import importlib.metadata as m,json;print(json.dumps({d.metadata["Name"]:d.version for d in m.distributions()}))']);actual=json.loads(probe.stdout);assert actual=={'poetry-core':'2.5.0','setuptools':'84.2.1'},actual
 # Both real editable builds use only these two prepared exact backends, without dependency resolution.
 p=command([uv,'pip','install','--offline','--no-config','--python',py,'--no-build-isolation','--no-deps','-e',source/'upstream','-e',source]);assert p.returncode==0,p.stdout
 (base/'backend-build.log').write_text(badout+'\n'+good+'\n'+p.stdout,encoding='utf-8')
 observations['backend_python']=str(py)
 return {'invalid_actual_hash_refused':badout,'backend_versions_before_editables':actual,'editable_build_output':p.stdout,'scope':'Only two backends and two editable distributions; runtime suite not reinstalled'}
check('B03 actual offline hash enforcement and both editable builds with exact backends',backends)

def inventory():
 py=Path(observations['backend_python']);p=command([py,'-I',SNAP/'dependency_provenance.py']);assert p.returncode==0,p.stdout;snap=json.loads(p.stdout)
 f=py.parent.parent/'Lib/site-packages/setuptools/__init__.py';orig=f.read_bytes();f.write_bytes(orig+b'\n# actual independent byte tamper\n')
 try:
  p=command([py,'-I',SNAP/'dependency_provenance.py']);assert p.returncode==0,p.stdout;changed=json.loads(p.stdout);assert changed['installed_tree_sha256']!=snap['installed_tree_sha256'];assert changed['distributions']['setuptools']['files_sha256']!=snap['distributions']['setuptools']['files_sha256']
 finally:f.write_bytes(orig)
 missing=f.with_name('__init__.py.testing-missing');f.rename(missing)
 try:
  p=command([py,'-I',SNAP/'dependency_provenance.py']);assert p.returncode==0,p.stdout;missing_snapshot=json.loads(p.stdout);assert missing_snapshot!=snap
 finally:missing.rename(f)
 expected={'setuptools':'84.2.1','poetry-core':'2.5.0','gpt-researcher':'0.17.0','codex-research-service':'0.1.0'};dp.verify_versions(snap,expected)
 return {'real_file_tamper_detected':True,'real_missing_file_inventory_changed':True,'installer_missing_file_refusal':'separately executed in testing070 N03','restored':dp.sha(f)==hashlib.sha256(orig).hexdigest(),'distribution_versions':{k:v['version'] for k,v in snap['distributions'].items()},'original_tree':snap['installed_tree_sha256'],'tampered_tree':changed['installed_tree_sha256']}
check('B04 real isolated installed-file alteration and missing file detection',inventory)

def author_positive():
 py=ROOT/'work/coding-rebuild-039-final/Scripts/python.exe';receipt=json.loads((py.parent.parent/'research-build-record.json').read_text(encoding='utf-8'))
 assert receipt['project_commit']==FREEZE and receipt['project_tracked_dirty'] is False
 for n,h in receipt['source_files'].items():
  if not n.startswith('upstream/'):
   frozen_blob=subprocess.check_output(['git','rev-parse',FREEZE+':'+n],text=True).strip(); working_blob=subprocess.check_output(['git','hash-object','--path='+n,str(ROOT/n)],text=True).strip();assert working_blob==frozen_blob,n;assert dp.sha(ROOT/n)==h,n
 assert 'upstream/LICENSE' in receipt['source_files'];assert 'research_service/static/research.js' in receipt['source_files'];assert 'upstream/frontend/index.html' in receipt['source_files']
 checked=ins.validate_checkout(ROOT,py);observations['validated_author_environment']=str(py);observations['validated_receipt_sha256']=checked['build_record_sha256']
 output=base/'marketplace';assert ins.prepare(checked,output)['status']=='created';assert ins.prepare(checked,output)['status']=='unchanged'
 files={f.relative_to(output).as_posix():dp.sha(f) for f in output.rglob('*') if f.is_file()};assert len(files)==5
 record=json.loads((output/'local-install-record.json').read_text(encoding='utf-8'));assert record['build_record_sha256']==checked['build_record_sha256'];assert all(files[n]==h for n,h in record['files'].items());mcp=json.loads((output/'plugins/codex-research-local/.mcp.json').read_text(encoding='utf-8'));assert mcp['mcpServers']['codex-research-local']['command']==str(py.resolve())
 f=output/'.agents/plugins/marketplace.json';orig=f.read_bytes();f.write_bytes(orig+b' ')
 try:
  try:ins.prepare(checked,output)
  except ins.InstallError:pass
  else:raise AssertionError('changed marketplace accepted')
  assert f.read_bytes()==orig+b' '
 finally:f.write_bytes(orig)
 return {'full_real_environment_rehashed':True,'dependencies':checked['dependencies_checked'],'source_files':len(receipt['source_files']),'receipt_commit':receipt['project_commit'],'receipt_dirty':receipt['project_tracked_dirty'],'source_matches_frozen_git_with_checkout_line_endings':True,'marketplace_files':files,'second_prepare':'unchanged','tampered_output':'rejected, no overwrite','license':receipt['license'],'materials':receipt['materials'],'reuse':'Author-created final environment independently revalidated; not claimed independent full runtime rebuild'}
check('B05 real final environment rehash frozen source linkage marketplace idempotence',author_positive)
save()

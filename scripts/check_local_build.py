"""Verify a freshly rebuilt local venv and the existing five-file marketplace."""
import argparse,json,tempfile,hashlib
from pathlib import Path
from unittest.mock import patch
import install_local as installer
from dependency_provenance import sha
p=argparse.ArgumentParser();p.add_argument('--python',required=True);p.add_argument('--output',required=True);args=p.parse_args()
root=Path(__file__).resolve().parents[1];checks=[]
check=installer.validate_checkout(root,args.python);checks.append('real new venv: exact distribution set and bytes, source/lock hashes, editable module origins and retriever entry point verified without imports/service')
output=Path(args.output);assert installer.prepare(check,output)['status']=='created';assert installer.prepare(check,output)['status']=='unchanged';checks.append('five-file marketplace generated and second prepare byte-identical')
record=json.loads((output/'local-install-record.json').read_text(encoding='utf-8'));assert record['build_record_sha256']==sha(Path(args.python).resolve().parent.parent/'research-build-record.json')
for name,digest in record['files'].items():assert sha(output/name)==digest
assert len(list(p for p in output.rglob('*') if p.is_file()))==5
checks.append('four generated file hashes plus build/source/tools/environment receipt associated in fifth record')
manifest=output/'.agents/plugins/marketplace.json';saved=manifest.read_bytes();manifest.write_bytes(saved+b' ')
try:
 try:installer.prepare(check,output);raise AssertionError('changed output accepted')
 except installer.InstallError:pass
finally:manifest.write_bytes(saved)
checks.append('changed existing marketplace rejected without overwrite')
# Exercise byte-drift enforcement without re-reading the large environment: the
# positive path above ran the real isolated probe and full hash inventory.
real=installer.run
for label,alter in [('installed bytes',lambda x:x['environment']['distributions']['httpx'].update(files_sha256='0'*64)),('source hash',lambda x:x['source_files'].update({'pyproject.toml':'0'*64}))]:
 receipt_path=Path(args.python).resolve().parent.parent/'research-build-record.json';original=receipt_path.read_bytes();r=json.loads(original);alter(r);receipt_path.write_text(json.dumps(r),encoding='utf-8')
 def cached(command,**kw):
  if str(command[-1]).endswith('dependency_provenance.py'):return json.dumps(check['build_record']['environment'])
  return real(command,**kw)
 try:
  with patch.object(installer,'run',side_effect=cached):
   try:installer.validate_checkout(root,args.python);raise AssertionError('drift accepted')
   except installer.InstallError:pass
 finally:receipt_path.write_bytes(original)
 checks.append('synthetic '+label+' mismatch in receipt refused; original receipt restored')
r={'checks':checks,'python':str(Path(args.python).resolve()),'output':str(output.resolve()),'marketplace_files':{f.relative_to(output).as_posix():sha(f) for f in output.rglob('*') if f.is_file()},'build_record_sha256':record['build_record_sha256'],'project_commit':record['build_record']['project_commit'],'tracked_dirty':record['build_record']['project_tracked_dirty'],'dependencies':check['dependencies_checked'],'source_files':len(record['build_record']['source_files']),'network':'offline rebuild; installer only stdlib metadata/hash probes; no MCP or service subprocess'}
(root/'work/coding-local-build.json').write_text(json.dumps(r,indent=2),encoding='utf-8');print(len(checks),'local build/installer groups passed')

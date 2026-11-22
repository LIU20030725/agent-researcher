"""Offline negative checks for the local build contract; no installer/service execution."""
import json,tempfile,shutil,sys
from pathlib import Path
from unittest.mock import patch
from dependency_provenance import pins,LOCKS,validate_source_checkout,verify_versions
root=Path(__file__).resolve().parents[1];checks=[]
assert len(pins(root))==200;checks.append('200 exact runtime/build pins with separate hash locks accepted')
with tempfile.TemporaryDirectory(dir=root/'work') as td:
 t=Path(td)
 for name in (*LOCKS,'requirements.build.artifacts.lock.txt','pyproject.toml'):shutil.copyfile(root/name,t/name)
 for name,transform in [('requirements.artifacts.lock.txt',lambda s:s.replace('--hash=sha256:','--bad=sha256:',1)),('requirements.build.artifacts.lock.txt',lambda s:''),('requirements.build.lock.txt',lambda s:s.replace('84.2.1','84.0.0')),('requirements.gptr.lock.txt',lambda s:s.replace('setuptools==84.2.1','setuptools==84.0.0'))]:
  saved=(t/name).read_text(encoding='utf-8');(t/name).write_text(transform(saved),encoding='utf-8')
  try:pins(t);raise AssertionError('accepted altered '+name)
  except ValueError:checks.append('reject '+name+' missing hash/pin drift')
  (t/name).write_text(saved,encoding='utf-8')
 for change in [lambda x:x.update(extra={'version':'1'}),lambda x:x['a'].update(version='2')]:
  v={'a':{'version':'1'}};change(v)
  try:verify_versions({'distributions':v},{'a':'1'});raise AssertionError('version set accepted')
  except ValueError:pass
 checks.append('exact installed set rejects added distribution and changed version')
 # Incorrect upstream lock refuses before any git/build subprocess.
 (t/'upstream.lock.json').write_text('{"commit":"wrong"}')
 with patch('dependency_provenance.subprocess.check_output',return_value=str(t)+'\n') as call:
  try:validate_source_checkout(t);raise AssertionError('wrong pin accepted')
  except ValueError as exc:assert 'pin' in str(exc)
  assert call.call_count==1
 checks.append('upstream lock rejected before editable build or upstream commands')
 (t/'upstream.lock.json').write_text('{"commit":"ddd4db36208d9c8e49f3b2436efda97baecb5433"}')
 for outputs in [[str(t),str(t/'upstream'),'wrong'],[str(t),str(t/'upstream'),'ddd4db36208d9c8e49f3b2436efda97baecb5433',' M pyproject.toml']]:
  with patch('dependency_provenance.subprocess.check_output',side_effect=outputs):
   try:validate_source_checkout(t);raise AssertionError('unsafe upstream accepted')
   except ValueError:pass
 checks.append('wrong actual upstream HEAD and tracked modifications refused before build')
Path(root/'work/coding-build-contract.json').write_text(json.dumps({'checks':checks},indent=2),encoding='utf-8');print(len(checks),'build contract groups passed')

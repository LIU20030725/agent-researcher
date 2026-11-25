"""Explicit offline rebuild into a NEW venv. Never starts services or edits user config."""
import argparse,json,os,shutil,subprocess,sys
from pathlib import Path
from dependency_provenance import LOCKS,UV_VERSION,pins,source_files,sha,verify_versions,validate_source_checkout,validate_upstream

def run(args,cwd):
 env={k:v for k,v in os.environ.items() if k.upper() in ('PATH','SYSTEMROOT','WINDIR','TEMP','TMP','SYSTEMDRIVE')}
 env.update(UV_OFFLINE='1',UV_NO_CONFIG='1',UV_PYTHON_DOWNLOADS='never')
 subprocess.run(args,cwd=cwd,env=env,check=True)

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--checkout',required=True);p.add_argument('--venv',required=True);p.add_argument('--python',required=True,help='Existing CPython 3.12 Windows interpreter');p.add_argument('--wheelhouse',help='Optional existing wheels directory; no network fallback');a=p.parse_args()
 root=Path(a.checkout).resolve(strict=True);target=Path(a.venv).absolute();base=Path(a.python).resolve(strict=True)
 if os.name!='nt':raise ValueError('Only Windows CPython 3.12 is validated')
 if target.exists():raise ValueError('Target venv must not exist; no environment overwritten')
 validate_source_checkout(root)
 expected=pins(root);before=source_files(root);uv=shutil.which('uv')
 if not uv:raise ValueError('Explicit installed uv tool required')
 version=subprocess.check_output([uv,'--version'],text=True,encoding='utf-8').strip()
 if not version.startswith('uv '+UV_VERSION+' '):raise ValueError('Required uv version '+UV_VERSION)
 info=json.loads(subprocess.check_output([str(base),'-I','-c','import sys,json;print(json.dumps(list(sys.version_info[:2])))'],text=True,encoding='utf-8'))
 if info!=[3,12]:raise ValueError('Requires explicit existing Python 3.12; no interpreter download')
 run([uv,'venv','--offline','--no-config','--python',str(base),str(target)],root);python=target/'Scripts/python.exe'
 links=['--no-index','--find-links',str(Path(a.wheelhouse).resolve(strict=True))] if a.wheelhouse else []
 run([uv,'pip','install','--offline','--no-config','--python',str(python),'--require-hashes','--no-deps','-r',str(root/'requirements.build.artifacts.lock.txt')]+links,root)
 cmd=[uv,'pip','install','--offline','--no-config','--python',str(python),'--require-hashes','--no-build-isolation','--no-deps','-r',str(root/LOCKS[3])]
 cmd+=links
 run(cmd,root)
 # Upstream's unversioned poetry-core is constrained externally by the prepared
 # exact environment; isolation/downloads are disabled for BOTH editable builds.
 run([uv,'pip','install','--offline','--no-config','--python',str(python),'--no-build-isolation','--no-deps','-e',str(root/'upstream'),'-e',str(root)],root)
 snapshot=json.loads(subprocess.check_output([str(python),'-I',str(root/'scripts/dependency_provenance.py')],text=True,encoding='utf-8'))
 expected.update({'gpt-researcher':'0.17.0','codex-research-service':'0.1.0'});verify_versions(snapshot,expected)
 if before!=source_files(root):raise ValueError('Sources changed during rebuild; no receipt issued')
 receipt={'schema_version':1,'kind':'local-source-reference-build','checkout':str(root),'venv':str(target.resolve()),'source_files':before,'environment':snapshot,'project_tracked_dirty':bool(subprocess.check_output(['git','-C',str(root),'status','--porcelain','--untracked-files=no'],text=True,encoding='utf-8').strip()),'project_commit':subprocess.check_output(['git','-C',str(root),'rev-parse','HEAD'],text=True,encoding='utf-8').strip(),'upstream_provenance':validate_upstream(root),'upstream_commit':subprocess.check_output(['git','-C',str(root/'upstream'),'rev-parse','HEAD'],text=True,encoding='utf-8').strip(),'materials':'Artifact hashes are approved registry hashes from offline cached index metadata; uv --require-hashes governs cache/install. environment file hashes describe installed bytes, not original wheel/sdist bytes.', 'tools':{'uv_version':version,'uv_sha256':sha(uv),'python_sha256':sha(base)},'build':'offline, exact prepared backends, --no-build-isolation --no-deps','license':{'project':'unspecified','upstream':'LICENSE Apache text conflicts with MIT package metadata; not resolved'},'conditional_helpers':'External Bili CLI / X helper environments not covered; their transitive locks/readiness are not claimed','limits':'Not cross-OS or bit-for-bit reproducibility; receipt is local integrity evidence, not signed attestation'}
 (target/'research-build-record.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');print('Prepared verified local environment: '+str(target))
if __name__=='__main__':main()

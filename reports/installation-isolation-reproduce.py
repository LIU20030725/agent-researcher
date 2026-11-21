"""Reproduce fixed-commit, same-machine cache-only installation. Never deletes."""
import argparse,io,json,os,subprocess,sys,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
COMMIT='7f5140716467a25b4081c665356ddcb3fc46f9d2'
PIN='ddd4db36208d9c8e49f3b2436efda97baecb5433'
def main():
    parser=argparse.ArgumentParser();parser.add_argument('--work-name',required=True);args=parser.parse_args()
    assert sys.version_info[:2]==(3,12),'Use an existing local Python 3.12 interpreter.'
    work=(ROOT/'work'/args.work_name).resolve()
    assert work.parent==(ROOT/'work').resolve() and args.work_name.startswith('installation-isolation-')
    work.mkdir(exist_ok=False)
    snapshot=work/'snapshot'
    env={k:v for k,v in os.environ.items() if k.upper() in ('PATH','SYSTEMROOT','WINDIR','TEMP','TMP','LOCALAPPDATA','APPDATA','USERPROFILE','SYSTEMDRIVE')}
    env.update(UV_OFFLINE='1',PIP_NO_INDEX='1',PYTHONNOUSERSITE='1',UV_PYTHON_DOWNLOADS='never',PYTHONIOENCODING='utf-8')
    for repo,rev,target in [(ROOT,COMMIT,snapshot),(ROOT/'upstream',PIN,snapshot/'upstream')]:
        data=subprocess.check_output(['git','archive','--format=zip',rev],cwd=repo,env=env)
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            assert all((target/i.filename).resolve().is_relative_to(target.resolve()) for i in archive.infolist())
            archive.extractall(target)
    python=work/'venv/Scripts/python.exe'
    commands=[['uv','venv','--offline','--python',sys.executable,str(work/'venv')],
              ['uv','pip','install','--offline','--python',str(python),'-r',str(snapshot/'requirements.gptr.lock.txt'),'-r',str(snapshot/'requirements.lock.txt'),'-e',str(snapshot/'upstream'),'-e',str(snapshot)],
              ['uv','pip','check','--python',str(python)]]
    records=[]
    for command in commands:
        p=subprocess.run(command,cwd=work,env=env,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=300)
        records.append(dict(command=command,returncode=p.returncode,stdout=p.stdout,stderr=p.stderr))
        (work/'reproduction-log.json').write_text(json.dumps(records,indent=2),encoding='utf-8')
        if p.returncode:print(p.stderr);return p.returncode
    env.update(ISOLATION_WORK=str(work),RESEARCH_DB=str(work/'smoke.sqlite3'),HF_HUB_OFFLINE='1',LITELLM_LOCAL_MODEL_COST_MAP='True')
    p=subprocess.run([str(python),'-I',str(ROOT/'reports/installation-isolation-smoke.py')],cwd=work,env=env,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=120)
    (work/'reproduction-smoke-process.json').write_text(json.dumps(dict(returncode=p.returncode,stdout=p.stdout,stderr=p.stderr),indent=2),encoding='utf-8')
    print(p.stdout if not p.returncode else p.stderr);return p.returncode
if __name__=='__main__':raise SystemExit(main())

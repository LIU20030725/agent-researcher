"""Offline, local Git clones + fresh venv + actual installer. Creates only new work."""
import json,os,shutil,subprocess,sys,hashlib,argparse
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
COMMIT='f53a18855f0a7b79a59eca23233bfe8a33d9abab'
PIN='ddd4db36208d9c8e49f3b2436efda97baecb5433'
WORK=ROOT/'work/installation-package-f53a188-20261122'
BASE=Path(r'C:/Users/liuchengji/AppData/Roaming/uv/python/cpython-3.12-windows-x86_64-none/python.exe')
records=[]
def main():
    global WORK
    parser=argparse.ArgumentParser();parser.add_argument('--work-name',default=WORK.name);args=parser.parse_args()
    WORK=(ROOT/'work'/args.work_name).resolve()
    assert WORK.parent==(ROOT/'work').resolve() and WORK.name.startswith('installation-package-')
    assert shutil.disk_usage(ROOT).free>5*1024**3,'Need at least 5 GiB free before copying dependencies.'
    WORK.mkdir(exist_ok=False)
    target=WORK/'目标项目 中文';other=WORK/'调用目录 中文';other.mkdir()
    env={k:v for k,v in os.environ.items() if k.upper() in ('PATH','SYSTEMROOT','WINDIR','TEMP','TMP','LOCALAPPDATA','APPDATA','USERPROFILE','SYSTEMDRIVE')}
    env.update(UV_OFFLINE='1',PIP_NO_INDEX='1',UV_PYTHON_DOWNLOADS='never',PYTHONNOUSERSITE='1',PYTHONIOENCODING='utf-8',GIT_TERMINAL_PROMPT='0',GIT_CONFIG_NOSYSTEM='1')
    def run(command,cwd=WORK,timeout=300):
        p=subprocess.run([str(c) for c in command],cwd=cwd,env=env,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=timeout)
        record=dict(command=[str(c) for c in command],cwd=str(cwd),returncode=p.returncode,stdout=p.stdout,stderr=p.stderr);records.append(record)
        (WORK/'commands.json').write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf-8')
        if p.returncode:raise RuntimeError('Failed command; see isolated commands.json, no network fallback.')
        return p.stdout
    run(['git','clone','--local','--no-hardlinks','--no-checkout',ROOT,target])
    run(['git','checkout','--detach',COMMIT],target)
    run(['git','clone','--local','--no-hardlinks','--no-checkout',ROOT/'upstream',target/'upstream'])
    run(['git','checkout','--detach',PIN],target/'upstream')
    assert run(['git','rev-parse','HEAD'],target).strip()==COMMIT
    assert run(['git','rev-parse','HEAD'],target/'upstream').strip()==PIN
    run(['uv','venv','--offline','--python',BASE,target/'.venv'])
    python=target/'.venv/Scripts/python.exe'
    run(['uv','pip','install','--offline','--python',python,'-r',target/'requirements.lock.txt','-r',target/'requirements.gptr.lock.txt','-e',target/'upstream','-e',target])
    run(['uv','pip','check','--python',python])
    installer=target/'scripts/install_local.py';market=WORK/'插件市场 中文'
    ready=json.loads(run([python,'-I',installer,'--checkout',target,'--check-only'],other))
    assert ready['status']=='ready' and ready['dependencies_checked']==201
    created=json.loads(run([python,'-I',installer,'--checkout',target,'--output',market],other))
    assert created['status']=='created'
    def hashes():return {str(p.relative_to(market)):hashlib.sha256(p.read_bytes()).hexdigest() for p in market.rglob('*') if p.is_file()}
    before=hashes()
    unchanged=json.loads(run([python,'-I',installer,'--checkout',target,'--output',market],WORK))
    assert unchanged['status']=='unchanged' and hashes()==before
    mcp=json.loads((market/'plugins/codex-research-local/.mcp.json').read_text(encoding='utf-8'))
    conf=mcp['mcpServers']['codex-research-local']
    assert Path(conf['command']).resolve()==python.resolve() and conf['args']==['-m','research_service.launcher']
    record=json.loads((market/'local-install-record.json').read_text(encoding='utf-8'))
    assert Path(record['checkout']).resolve()==target.resolve() and Path(record['python']).resolve()==python.resolve()
    assert len(before)==5 and all(not any(part in ('state','.env') for part in Path(name).parts) for name in before)
    evidence=dict(commit=COMMIT,upstream_pin=PIN,work=str(WORK),target=str(target),python=str(python),marketplace=str(market),base_python=str(BASE),check_only=ready,first_output=created,repeat_output=unchanged,generated_hashes=before,manifest_launcher=conf,record=record,commands_log=str(WORK/'commands.json'),global_registration=False,listeners_started=False,network_downloads=False,editable=True)
    (WORK/'installation-result.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(evidence,ensure_ascii=True,indent=2))
if __name__=='__main__':main()

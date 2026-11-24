"""Real isolated Python processes; fixture replaces execute so zero model/source calls."""
import hashlib,html,json,os,subprocess,sys,time,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
checks=[]
env={k:v for k,v in os.environ.items() if not any(s in k.upper() for s in ('API_KEY','ACCESS_TOKEN','AUTH_TOKEN','OPENAI_BASE_URL'))}
env['PYTHONIOENCODING']='utf-8'
for mode in ('normal','import','cancel','early_cancel'):
  with tempfile.TemporaryDirectory(prefix='phase1-process-') as tmp:
    cancel=Path(tmp)/'cancel';child_env={**env,'RESEARCH_NATIVE_CANCEL_FILE':str(cancel)}
    if mode=='early_cancel':cancel.touch()
    with (Path(tmp)/'out').open('wb') as out_file,(Path(tmp)/'err').open('wb') as err_file:
      p=subprocess.Popen([sys.executable,str(ROOT/'tests/phase1_worker_process_fixture.py')],cwd=str(ROOT),env=child_env,stdin=subprocess.PIPE,stdout=out_file,stderr=err_file)
      started=time.monotonic();timed_out=False
      p.stdin.write((json.dumps({'mode':mode})+'\n').encode());p.stdin.flush();p.stdin.close()
      if mode=='cancel':time.sleep(1);cancel.touch()
      try:p.wait(timeout=15)
      except subprocess.TimeoutExpired:timed_out=True;p.kill();p.wait()
    out=(Path(tmp)/'out').read_text(encoding='utf-8',errors='replace');err=(Path(tmp)/'err').read_text(encoding='utf-8',errors='replace')
    expected=1 if mode in ('cancel','early_cancel') else 0
    checks.append({'name':mode,'status':'pass' if not timed_out and p.returncode==expected else 'fail','pid':p.pid,'timed_out':timed_out,'exit_code':p.returncode,'seconds':round(time.monotonic()-started,2),'stdout':out,'stderr':err[-4000:]})
result={'scope':'actual Python child with native_worker.main; execute replaced by zero-model fixture; no existing service/task touched','checks':checks,'source_sha256':hashlib.sha256((ROOT/'research_service/native_worker.py').read_bytes()).hexdigest()}
base=ROOT/'reports/testing-phase1-process'
base.with_suffix('.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
base.with_suffix('.html').write_text('<!doctype html><meta charset="utf-8"><h1>Native worker process entry check</h1><p>Run .venv/Scripts/python tests/testing_phase1_process.py. Own short-lived Python processes only. Execute replaced with fixture; no Codex child, model, source or existing service operation.</p><pre>'+html.escape(json.dumps(result,ensure_ascii=False,indent=2))+'</pre>',encoding='utf-8')
print(json.dumps(result,ensure_ascii=False));sys.exit(int(any(x['status']=='fail' for x in checks)))

"""One authorized native-Codex benchmark, fresh cwd and existing ChatGPT auth only."""
import datetime,hashlib,html,json,os,shutil,subprocess,tempfile,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'work/benchmark-20261123/native';OUT.mkdir(parents=True,exist_ok=True)
if (OUT/'execution.json').exists():raise SystemExit('Refusing duplicate benchmark execution; preserve prior run.')
shim=shutil.which('codex.cmd')
candidates=list((Path(shim).parent/'node_modules/@openai/codex/node_modules').glob('@openai/codex-win32-*/vendor/*/bin/codex.exe')) if shim else []
if len(candidates)!=1:raise SystemExit('Pinned native CLI unavailable')
binary=str(candidates[0]);version=subprocess.check_output([binary,'--version'],text=True).strip()
if version!='codex-cli 0.153.4':raise SystemExit('Runtime version mismatch')
help_text=subprocess.check_output([binary,'exec','--help'],text=True)
for arg in ['--ignore-user-config','--ephemeral','--json','--output-last-message','--sandbox']:assert arg in help_text
(OUT/'exec-help.txt').write_text(help_text,encoding='utf8')
manifest=json.loads((ROOT/'tests/testing-benchmark-012.json').read_text(encoding='utf8'));prompt=manifest['prompt']
(OUT/'prompt.txt').write_text(prompt,encoding='utf8')
env={k:v for k,v in os.environ.items() if not any(x in k.upper() for x in ['API_KEY','ACCESS_TOKEN','AUTH_TOKEN','OPENAI_BASE_URL','OPENAI_API_BASE','MODEL_PROVIDER'])}
config=['model_provider="openai"','forced_login_method="chatgpt"','web_search="live"','project_doc_max_bytes=0','skills.include_instructions=false','features.plugins=false','features.apps=false','features.hooks=false','features.plugin_hooks=false']
args=[binary,'exec','--ignore-user-config','--ephemeral','--json','--sandbox','read-only','-m','gpt-5.6-sol','--skip-git-repo-check','--color','never','-o',str(OUT/'report.md')]
for value in config:args+=['-c',value]
args+=['-']
start=time.monotonic();started=datetime.datetime.now(datetime.timezone.utc).isoformat()
record={'status':'running','model_requested':'gpt-5.6-sol','model_effective':None,'version':version,'started_at':started,'watchdog_seconds':720,'target_observable_tokens':60000,'token_hard_limit':False,'underlying_source_http_requests':None,'source_http_reason':'Native search backend request counts not observable','authentication':'existing ChatGPT login; forced_chatgpt; no copied credentials','paid_services_allowed':False,'incremental_non_token_cost':None,'non_token_cost_note':'No paid-service integration enabled; account billing not inspected','prompt_sha256':hashlib.sha256(prompt.encode()).hexdigest(),'prompt_matches_manifest':hashlib.sha256(prompt.encode()).hexdigest()==manifest['prompt_sha256'],'configuration':config,'fresh_cwd':True,'project_history_provided':False,'api_fallback_allowed':False,'comparison':'Approximate-budget product observation; model differs from original GPTR arm'}
(OUT/'execution.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf8')
with tempfile.TemporaryDirectory(prefix='native-research-benchmark-') as cwd,(OUT/'events.jsonl').open('wb') as stdout,(OUT/'stderr.txt').open('wb') as stderr:
 proc=subprocess.Popen(args,cwd=cwd,env=env,stdin=subprocess.PIPE,stdout=stdout,stderr=stderr)
 proc.stdin.write(prompt.encode('utf8'));proc.stdin.close()
 try:record['exit_code']=proc.wait(timeout=720);record['status']='process_completed' if proc.returncode==0 else 'failed'
 except subprocess.TimeoutExpired:
  subprocess.run(['taskkill','/PID',str(proc.pid),'/T','/F'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=False)
  try:proc.wait(timeout=10)
  except subprocess.TimeoutExpired:proc.kill();proc.wait()
  record.update(status='timed_out',exit_code=proc.returncode)
record['elapsed_seconds']=round(time.monotonic()-start,3);record['finished_at']=datetime.datetime.now(datetime.timezone.utc).isoformat()
events=[];parse_errors=0
for line in (OUT/'events.jsonl').read_text(encoding='utf8',errors='replace').splitlines():
 try:events.append(json.loads(line))
 except json.JSONDecodeError:parse_errors+=1
record['event_count']=len(events);record['event_parse_errors']=parse_errors
record['usage_events']=[e for e in events if e.get('type') in ['turn.completed','turn.failed','error']]
record['item_types']={}
for e in events:
 item=e.get('item',{});kind=item.get('type')
 if kind and e.get('type')=='item.completed':record['item_types'][kind]=record['item_types'].get(kind,0)+1
record['report_exists']=(OUT/'report.md').is_file() and bool((OUT/'report.md').read_text(encoding='utf8').strip())
record['status']='completed' if record['status']=='process_completed' and record['report_exists'] else record['status']
record['artifacts']={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in OUT.iterdir() if p.is_file() and p.name!='execution.json'}
record['limits']=['No independent citation truth scoring yet','Model requested recorded; effective model remains unknown unless protocol declares it','Observable token target not hard cap; source HTTP and billing unknown','One pilot; no superiority claim; native arm not enhanced API adapter']
(OUT/'execution.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf8')
for ext,value in [('json',json.dumps(record,ensure_ascii=False,indent=2)),('html','<!doctype html><meta charset="utf-8"><h1>Codex native benchmark execution</h1><p>真实单次运行记录；尚未盲评，不代表任何一路获胜。</p><pre>'+html.escape(json.dumps(record,ensure_ascii=False,indent=2))+'</pre>')]:
 (ROOT/f'reports/benchmark-native-021.{ext}').write_text(value,encoding='utf8')
print(json.dumps({'status':record['status'],'elapsed_seconds':record['elapsed_seconds'],'report_exists':record['report_exists'],'events':len(events)},ensure_ascii=False))

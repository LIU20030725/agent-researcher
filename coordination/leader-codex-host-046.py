"""One bounded ephemeral native Codex probe; no wrapper resubmission.
The native CLI may reconnect internally; preserve those events as observed.
"""
import argparse,json,subprocess,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser()
parser.add_argument('--automatic-review',action='store_true')
args=parser.parse_args()
OUT=ROOT/'reports/leader-codex-host-046.json'
if not args.automatic_review: raise SystemExit('This retry requires the built-in automatic review flow.')
if OUT.exists():raise SystemExit('Evidence exists; refuse duplicate host/model probe.')
binary=Path('C:/Users/liuchengji/AppData/Local/OpenAI/Codex/bin/22fc0d1de88fa0c1/codex.exe')
prompt='''This is a narrowly scoped read-only acceptance test of the installed codex-research-local plugin. Do not perform repository development or follow the ongoing project goal. Use the installed plugin MCP get_research tool exactly once for task_id 935e87411fb647899c28b95017bea2c5. Tool discovery for this plugin is allowed. Do not call create/revise/resume/cancel, source searches, report generation, other apps, shell commands, or read files/secrets. If the plugin tool is unavailable, state unavailable and stop; do not substitute HTTP, Python, CLI, browser, or another tool for MCP. Report the actual tool name, returned task ID, revision, status, calls_reserved, and document count. Do not invent a tool result. Do not change configuration, install anything, or restart a service.'''
record={'kind':'native_codex_ephemeral_plugin_read_only_probe','reason':'One bounded retry after prior transient native workspace routing failure; target is new zero-budget synthetic task; no approval override' ,'target_task':'935e87411fb647899c28b95017bea2c5','approval_mode':'built_in_automatic_review' if args.automatic_review else 'never','new_source_calls_authorized':0,'server_model_calls_authorized':0,'host_model_tokens':'may be consumed by this single native Codex run; usage only if returned','timeout_seconds':60,'state':'starting'}
OUT.write_text(json.dumps(record,indent=2),encoding='utf-8')
cmd=[str(binary),'exec','--ephemeral','--json']
cmd+=['--approve-for-me'] if args.automatic_review else ['--sandbox','read-only','-c','approval_policy="never"']
cmd+=['-']
start=time.monotonic()
proc=subprocess.Popen(cmd,cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
try:
    stdout,stderr=proc.communicate(prompt.encode('utf-8'),timeout=60)
    record['state']='exited'
except subprocess.TimeoutExpired:
    proc.kill();stdout,stderr=proc.communicate(timeout=10);record['state']='timeout_killed_no_retry'
record.update(exit_code=proc.returncode,elapsed_seconds=round(time.monotonic()-start,2))
# Native diagnostics can contain unrelated connector URLs with session parameters.
# Never persist those lines; retain only the event stream and diagnostic size.
safe_events=[]
for line in stdout.decode('utf-8',errors='replace').splitlines():
    try:event=json.loads(line)
    except ValueError:continue
    if event.get('item',{}).get('type')=='error':
        event['item']={'type':'error','diagnostic':'Suppressed unrelated native diagnostic.'}
    safe_events.append(json.dumps(event,ensure_ascii=False))
record['stdout']='\n'.join(safe_events)
record['stderr_bytes']=len(stderr)
record['stderr']='Suppressed: native diagnostics may contain connector authentication parameters.'
OUT.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'state':record['state'],'exit_code':proc.returncode,'elapsed_seconds':record['elapsed_seconds'],'stdout_bytes':len(stdout),'stderr_bytes':len(stderr)}),flush=True)

"""One bounded native Codex draft write/read probe, no research execution."""
import json, subprocess, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'reports/leader-codex-clarification-051.json'
if OUT.exists():raise SystemExit('Existing evidence; do not rerun host probe')
binary=Path('C:/Users/liuchengji/AppData/Local/OpenAI/Codex/bin/22fc0d1de88fa0c1/codex.exe')
prompt='''This is a synthetic acceptance exercise, not production research or a request for repository development. You are explicitly authorized to save one local clarification draft through the installed codex-research-local MCP plugin and read it once. Do not execute research or change configuration. Use create_clarification_draft exactly once, then get_clarification_draft exactly once using the returned ID. Plugin tool discovery is allowed. No shell, file/secret access, HTTP fallback, browser, other apps, create_research, start_confirmed_research, update, resume, cancel, external source or server model calls. If tools are unavailable or rejected, report that and stop; never retry a write.
The exact synthetic request is: 离线模拟验收051：请调研工业缺陷检测的技术方案，必须本地部署，排除云端服务。我还不清楚需要准备哪些样本，先帮我梳理需要确认的问题，暂时不要启动搜索。
Use that exact raw_request with origin codex_host. Preserve 必须本地部署 as an initial hard condition and 排除云端服务 as an initial exclusion. Set brief.query to 离线模拟验收051：工业缺陷检测技术方案; sources to [] (not yet selected); max_source_calls to 0; generate_report to false. Derive one or two useful blocking clarification questions with stable ids and short reasons from this request. Do not invent user answers, accept assumptions or claim readiness. The exercise is to persist the host's actual questions and reread the same draft, not to prove general AI research quality. Return the actual draft ID, status and unresolved questions in Chinese, with a clear statement that no research was started.'''
record={'kind':'native_codex_synthetic_clarification_write_read','approval_mode':'built_in_automatic_review',
        'source_calls_authorized':0,'server_model_calls_authorized':0,'host_model_tokens':'may be consumed',
        'timeout_seconds':75,'state':'starting','prompt':prompt}
OUT.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
start=time.monotonic()
proc=subprocess.Popen([str(binary),'exec','--ephemeral','--json','--approve-for-me','-'],cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
try:
    stdout,stderr=proc.communicate(prompt.encode('utf-8'),timeout=75);record['state']='exited'
except subprocess.TimeoutExpired:
    proc.kill();stdout,stderr=proc.communicate(timeout=10);record['state']='timeout_killed_no_retry'
events=[];suppressed=[]
for line in stdout.decode('utf-8',errors='replace').splitlines():
    try:event=json.loads(line)
    except ValueError:continue
    item=event.get('item',{})
    if item.get('type')=='mcp_tool_call' and item.get('server')=='codex-research-local':
        events.append(event)
    elif item.get('type')=='agent_message' or event.get('type')=='turn.completed':
        events.append(event)
    else:suppressed.append({'type':event.get('type'),'item_type':item.get('type')})
record.update(exit_code=proc.returncode,elapsed_seconds=round(time.monotonic()-start,2),events=events,
              suppressed_event_types=suppressed,stderr_bytes=len(stderr),stderr='Suppressed: native diagnostics may include unrelated connector authentication parameters.')
OUT.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'state':record['state'],'exit_code':proc.returncode,'elapsed_seconds':record['elapsed_seconds'],'retained_events':len(events),'stderr_bytes':len(stderr)}),flush=True)

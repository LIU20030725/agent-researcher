"""One bounded native Codex clear request start probe, zero external work."""
import json, subprocess, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'reports/leader-codex-clarification-053.json'
if OUT.exists():raise SystemExit('Existing evidence; do not rerun host probe')
binary=Path('C:/Users/liuchengji/AppData/Local/OpenAI/Codex/bin/22fc0d1de88fa0c1/codex.exe')
prompt='''This is a synthetic acceptance exercise for the installed codex-research-local MCP plugin after the arXiv query-preflight fix. Do not perform repository development. You are explicitly authorized to create one synthetic local draft and start one zero-source-budget, no-model task from this clear original request. Use create_clarification_draft once, then only if the returned card is ready and its conditions/safety fields match, start_confirmed_research once, then get_research once for the actual returned ID. Discovery is allowed. Never retry a write or repair the draft during this probe; on failure, ambiguity, unavailable tools or needs_input, stop and report the real result.
Exact raw_request and original authorization: 离线模拟验收053：调研金属表面缺陷定位方案，最多100张正常图片，没有缺陷图片或标注，必须本地部署，排除云端服务。只选择arxiv作为占位来源，来源预算为0，关闭模型报告。需求已明确，请保存需求卡并启动一次零预算模拟任务；不要执行真实搜索。
Set origin=codex_host, sources=['arxiv'], max_source_calls=0, generate_report=false. Preserve the verbatim hard conditions 最多100张正常图片 and 必须本地部署, and the verbatim exclusion 排除云端服务. No blocking questions or assumptions are needed for this deliberately clear exercise. Derive a short research outline and a concise English arxiv source query using the actual plugin constraints. Preserve the full original request independently of the concise search query; never silently truncate it.
Before start, verify the returned ready card and execution_validation, with no unsafe or unintended fields. Use returned version/hash, basis=clear_original_request, idempotency_key=synthetic-exercise-053-start and evidence channel=host_attested, reference=synthetic-exercise-053, user_text exactly the full raw_request above. This is clearly labelled synthetic test authorization, not a real customer's research confirmation. Do not ask another confirmation for this authorized zero-call exercise.
No shell, files, secrets, HTTP fallback, browser, other apps, update, resume, cancel, source searches, report generation, model configuration or additional tasks. Report actual task/draft IDs, generated query, saved conditions, status, source_runs and calls_reserved. Normal expected outcome is partial due to zero allowed requests, not a source-query-validation failure or completed real research.'''
record={'kind':'native_codex_clear_request_query_fix_probe','approval_mode':'built_in_automatic_review',
        'source_calls_authorized':0,'server_model_calls_authorized':0,'host_model_tokens':'may be consumed',
        'timeout_seconds':90,'state':'starting','prompt':prompt}
OUT.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
start=time.monotonic()
proc=subprocess.Popen([str(binary),'exec','--ephemeral','--json','--approve-for-me','-'],cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
try:
    stdout,stderr=proc.communicate(prompt.encode('utf-8'),timeout=90);record['state']='exited'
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

"""One bounded native Codex synthetic answer/start probe, zero external work."""
import json, subprocess, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'reports/leader-codex-clarification-052.json'
if OUT.exists():raise SystemExit('Existing evidence; do not rerun host probe')
binary=Path('C:/Users/liuchengji/AppData/Local/OpenAI/Codex/bin/22fc0d1de88fa0c1/codex.exe')
prompt='''Synthetic acceptance follow-up only. You are authorized to mutate the one synthetic clarification draft 10ea55eb1b6e49ff80b8f22f0410cbfb and launch its zero-budget, no-model task through the installed codex-research-local MCP plugin. This is an exercise input, not evidence that a real research customer answered these questions. Keep all evidence labels explicitly synthetic.
Use these tools in order: get_clarification_draft once, update_clarification_draft once, start_confirmed_research once, get_research once for the returned fixed task_id. Tool discovery is allowed. Never retry a write. If version conflict, unexpected existing launch, tool rejection, unavailable tool, or ambiguous result, stop and report it. No shell, files, secrets, HTTP fallback, browser, other apps, source search, report generation, model configuration, create_research, resume or cancel.
The synthetic answer and authorization are exactly: 验收模拟补充052：检测金属表面缺陷，需要定位缺陷区域。目前只有最多100张正常图片，没有缺陷图片，也没有缺陷标注。必须本地部署，排除云端服务。仅选择arXiv作为占位来源，来源预算保持0，关闭模型报告。我确认按这些条件更新需求卡并启动一次零预算模拟任务，不执行真实搜索。
On the current draft V1, answer inspection_target and sample_inventory using relevant exact clauses from that input, resolution=resolved, evidence channel=host_attested and reference=synthetic-exercise-052. Preserve all existing hard_conditions and exclusions in the replacement brief. Add 最多100张正常图片 only through an explicit condition_patches add entry with user evidence from the input. Replace the non-condition brief fields to sources=['arxiv'], max_source_calls=0, generate_report=false; derive a concise research outline and English arxiv query from the scenario. Do not add other assumptions or conditions, change report mode, or enable any external work.
After update, inspect returned version/hash/status and exact constraints. Start only if ready and those exact safety fields are present, with basis=explicit_current_card, idempotency_key=synthetic-exercise-052-start, evidence channel=host_attested/reference=synthetic-exercise-052/user_text equal to the entire synthetic answer and authorization above. Use the returned current expected_version and brief_hash, not guessed ones. Finally get_research once and report the real task ID, saved conditions, outline, status, calls_reserved and model state. A partial zero-source outcome is expected, not completed actual research.'''
record={'kind':'native_codex_synthetic_clarification_answer_start','approval_mode':'built_in_automatic_review',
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

"""Summarize already captured read-only live evidence; makes no HTTP requests."""
import hashlib,html,json
from pathlib import Path
root=Path(__file__).resolve().parents[1]
path=root/'reports/testing-codex-research-live-026.json'
data=json.loads(path.read_text(encoding='utf8'));task=data['task'];state=task['codex_research']
checks={
 'terminal_failure_visible':state['status']=='failed' and state['error']=='saved_evidence_required',
 'plan_short_platform_queries':all(0<len(q['query'])<=300 and q['query']!=task['brief']['query'] for q in state['plan']['queries']),
 'actual_plan_review_only':[t['kind'] for t in state['turns']]==['plan','review'] and all(t['status']=='success' for t in state['turns']),
 'model_budget_respected':state['turns_reserved']==2<=state['max_turns']==3,
 'source_budget_respected':task['calls_reserved']==sum(r['provider_requests'] for r in task['source_runs'])==4==task['brief']['max_source_calls'],
 'supplement_executed_once':len(state['executions'])==3 and state['executions'][-1]['query']==state['review']['supplemental_queries'][0]['query'],
 'irrelevant_document_excluded':state['excluded_document_ids']==['patents:CN115723688B'] and state['review']['documents'][0]['relevance']=='irrelevant',
 'no_fabricated_report':task['report']=='' and 'codex_run' not in task,
 'health_ok':data['health']['status']=='ok',
}
data['independent_review']={'verdict':'live_research_failed_no_usable_evidence; bounded orchestration observed, complete report not validated','checks':checks,'passed':sum(checks.values()),'failed':sum(not v for v in checks.values()),'evidence_interpretation':'The sole stored document is an abstract of Operating unit for a commercial vehicle, not robotic dexterous-hand tactile sensing; exclusion is consistent with its title and abstract. arXiv first returned rate_limited and supplement network_error.','report_citation_validation':'not_applicable_report_empty','reviewer_actions':{'localhost_task_GET':1,'localhost_health_GET':1,'source_requests':0,'model_requests':0,'writes_to_application':0},'limits':['Source/model counts are persisted service ledger observations, not independent network tracing.','Underlying model requests and token usage remain unknown; reserved turns are not token counts.','Root executed browser/model/source actions; reviewer did not independently click the UI.','This does not validate successful final synthesis, factual quality or general platform availability.'],'root_artifacts':{str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None for p in [root/'reports/leader-codex-research-026-failure.png',root/'reports/leader-codex-research-026-failure-ax.txt']}}
path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
(root/'reports/testing-codex-research-live-026.html').write_text('<!doctype html><meta charset="utf-8"><title>Codex research live 026</title><h1>真实链路：无有效证据，报告未生成</h1><p>模型计划、相关性审阅及一次补搜已执行；2/3 模型回合、4/4 来源请求。不能将本次运行标为调研成功。</p><p>arXiv 限流及网络失败；唯一专利为商用车操作手柄，被判不相关并排除。报告为空，引用质量未验。</p><pre>'+html.escape(json.dumps(data['independent_review'],ensure_ascii=False,indent=2))+'</pre>',encoding='utf8')
print(json.dumps(checks));assert all(checks.values())

"""One explicitly bounded supplemental search; run only after frozen validation."""
import json, time, urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'reports/leader-targeted-supplement-035.json'
if OUT.exists():raise SystemExit('Evidence exists; no automatic resubmission.')
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
def api(path,data=None):
    req=urllib.request.Request('http://127.0.0.1:8765'+path,data=None if data is None else json.dumps(data).encode(),headers={'Content-Type':'application/json'})
    with opener.open(req,timeout=15) as response:return json.load(response)
task_id='26b66aa8c37b419a92b70957492f4d25'
before=api('/api/research/'+task_id)
if before['revision_id']!=2 or before['status'] in ('queued','running') or before['brief']['generate_report']:
    raise SystemExit('Expected stopped V2 no-model fixture; no mutation.')
record={'kind':'live_targeted_bilibili_query_disambiguation_not_automatic_semantic_filter','task_id':task_id,'before':before,'health_before':api('/health'),'request':{'hard_conditions':[],'exclusions':[],'supplemental_queries':{'bilibili':'机械臂 抓取'},'additional_source_calls':3}}
def save():OUT.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
save()
after=api('/api/research/'+task_id+'/revise',record['request']);record['after']=after;save()
deadline=time.monotonic()+65
while after['status'] in ('queued','running') and time.monotonic()<deadline:
    time.sleep(1);after=api('/api/research/'+task_id);record['after']=after;save()
new_runs=after['source_runs'][len(before['source_runs']):]
old_snapshot=next(r for r in after['revisions'] if r['revision_id']==2)
record['checks']={'new_request_reservations_at_most_three':after['calls_reserved']-before['calls_reserved']<=3,'only_bilibili_new_runs':bool(new_runs) and all(r['platform']=='bilibili' for r in new_runs),'old_source_runs_unchanged':after['source_runs'][:len(before['source_runs'])]==before['source_runs'],'old_paper_unchanged':[d for d in before['documents'] if d['platform']=='arxiv']==[d for d in after['documents'] if d['platform']=='arxiv'],'old_report_unchanged':old_snapshot['report']==before['report'],'old_documents_unchanged':old_snapshot['documents']==before['documents'],'hard_conditions_retained':after['brief']['hard_conditions']==before['brief']['hard_conditions'],'exclusions_retained':after['brief']['exclusions']==before['brief']['exclusions'],'no_model_run':not after.get('model_run')}
record['new_source_runs']=new_runs;record['health_after']=api('/health');save()
print(json.dumps({'status':after['status'],'checks':record['checks'],'new_titles':[d['title'] for d in after['documents'] if d['document_id'] not in {x['document_id'] for x in before['documents']} ]},ensure_ascii=False))

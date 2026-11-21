import json, urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'reports/leader-live-revision-032.json'
if OUT.exists():raise SystemExit('Evidence already exists; refuse duplicate revision.')
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
def api(path,data=None):
    req=urllib.request.Request('http://127.0.0.1:8765'+path,data=None if data is None else json.dumps(data).encode(),headers={'Content-Type':'application/json'})
    with opener.open(req,timeout=15) as response:return json.load(response)
task_id='26b66aa8c37b419a92b70957492f4d25'
record={'task_id':task_id,'kind':'real_saved_sources_explicit_literal_revision_no_model','health_before':api('/health'),'before':api('/api/research/'+task_id),'request':{'hard_conditions':['资料用于真实机器人技术调研'],'exclusions':['饥荒'],'supplemental_queries':{},'additional_source_calls':0}}
def save():OUT.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
save()
record['after']=api('/api/research/'+task_id+'/revise',record['request']);save()
old=next(r for r in record['after']['revisions'] if r['revision_id']==record['before']['revision_id'])
record['checks']={'old_documents_equal':old['documents']==record['before']['documents'],'old_evidence_equal':old['evidence']==record['before']['evidence'],'old_report_equal':old['report']==record['before']['report'],'no_new_source_reservations':record['after']['calls_reserved']==record['before']['calls_reserved'],'no_model_run':not record['after'].get('model_run'),'game_literal_excluded':any(a['disposition']=='excluded_literal_match' and a['literal_exclusions']==['饥荒'] for a in record['after']['assessments'])}
save();print(json.dumps(record['checks']))
if not all(record['checks'].values()):raise SystemExit('Revision check failed; retain evidence.')

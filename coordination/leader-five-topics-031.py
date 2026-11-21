import json, time, urllib.request
from pathlib import Path
from datetime import datetime, timezone

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'reports/leader-five-topics-031.json'
if OUT.exists():raise SystemExit('Evidence already exists; refuse to resubmit live tasks.')
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
def api(path,data=None):
    request=urllib.request.Request('http://127.0.0.1:8765'+path,data=None if data is None else json.dumps(data).encode(),headers={'Content-Type':'application/json'})
    with opener.open(request,timeout=15) as response:return json.load(response)
record={'started_at':datetime.now(timezone.utc).isoformat(),'kind':'five_topic_live_source_smoke_not_model_quality','max_http_reservations':20,'model_enabled':False,'tasks':[],'health_before':api('/health')}
def save():OUT.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
save()
topics=[('机器人抓取','robot grasping'),('固态电池','solid state battery'),('大模型推理加速','large language model inference optimization'),('工业数字孪生','industrial digital twin'),('激光雷达定位','lidar localization')]
try:
    for chinese,english in topics:
        health=api('/health')
        if health['build_hash']!=record['health_before']['build_hash']:
            record['stop_reason']='Server build changed; no further task submitted';break
        entry={'topic':chinese,'request':{'query':chinese+'公开资料小样本','purpose':'免费来源五主题检索与字段验收；不验证模型质量','sources':['bilibili','arxiv'],'source_queries':{'bilibili':chinese,'arxiv':english},'bilibili_backend':'raw','max_source_calls':4,'max_results':1,'generate_report':False},'state':'create_not_yet_acknowledged'}
        record['tasks'].append(entry);save()
        task=api('/api/research',entry['request']);entry.update(task_id=task['task_id'],state='created');save()
        deadline=time.monotonic()+65
        while time.monotonic()<deadline:
            task=api('/api/research/'+entry['task_id']);entry['task']=task;save()
            if task['status'] not in ('queued','running','planning','researching','synthesizing'):break
            time.sleep(1)
        entry['state']='observed';save()
        print(json.dumps({'topic':chinese,'task_id':entry['task_id'],'status':task['status'],'calls_reserved':task['calls_reserved'],'documents':len(task['documents']),'source_statuses':[(r['platform'],r['operation'],r['status']) for r in task['source_runs']]},ensure_ascii=False),flush=True)
        if task['status'] in ('queued','running'):
            record['stop_reason']='Task still active at observation deadline; no automatic resubmission';break
        if any(r.get('status') not in ('success',) for r in task['source_runs']):
            record['stop_reason']='Source returned a non-success state; stop further probes';break
except Exception as exc:
    record['stop_reason']='Observation/creation exception: '+type(exc).__name__
    raise
finally:
    record['ended_at']=datetime.now(timezone.utc).isoformat();save()

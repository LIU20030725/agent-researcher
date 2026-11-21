import json, time, urllib.request
from pathlib import Path
from datetime import datetime, timezone
root=Path(__file__).resolve().parents[1]
out=root/'reports/leader-multisource-026.json'
if out.exists(): raise SystemExit('Evidence exists; no repeated task')
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
def api(path, data=None):
    req=urllib.request.Request('http://127.0.0.1:8765'+path, data=None if data is None else json.dumps(data).encode(), headers={'Content-Type':'application/json'})
    with opener.open(req,timeout=15) as r:return json.load(r)
record={'started_at':datetime.now(timezone.utc).isoformat(),'health_before':api('/health'),'kind':'live_multisource_no_model','model_calls':0}
record['request']={'query':'工业视觉异常检测技术资料整合验证','sources':['bilibili','arxiv'],'source_queries':{'bilibili':'工业视觉','arxiv':'anomaly detection'},'bilibili_backend':'raw','max_source_calls':4,'max_results':1,'generate_report':False,'hard_conditions':['支持本地部署'],'purpose':'验证公开多来源资料进入同一任务；不是模型质量基准'}
def save():out.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
save() # No automatic resubmission if interrupted after create.
task=api('/api/research',record['request']);record['task_id']=task['task_id'];save()
print('task_id='+task['task_id'],flush=True)
deadline=time.monotonic()+70
while time.monotonic()<deadline:
    task=api('/api/research/'+record['task_id']);record['task']=task;save()
    if task['status'] not in ('queued','running','planning','researching','synthesizing'):break
    time.sleep(1)
record['health_after']=api('/health');record['ended_at']=datetime.now(timezone.utc).isoformat();save()
print(json.dumps({'status':task['status'],'documents':len(task.get('documents',[])),'platforms':[d['platform'] for d in task.get('documents',[])],'source_runs':task.get('source_runs',[])},ensure_ascii=False),flush=True)

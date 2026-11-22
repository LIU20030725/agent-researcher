"""Temporary read-only UI verification, isolated DB, zero new source/model calls."""
import asyncio, copy, io, json, os, socket, subprocess, sys, tarfile, uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
COMMIT=subprocess.check_output(['git','-C',str(ROOT),'rev-parse','60b96c1'],text=True).strip()
OUT=ROOT/'reports/leader-incremental-ui-061.json'
if OUT.exists(): raise SystemExit('Existing evidence; no automatic rerun')
work=ROOT/'work'/('leader-incremental-'+uuid.uuid4().hex[:10]);snapshot=work/'snapshot'
for repo,rev,tree,target in [(ROOT,COMMIT,'research_service',snapshot),(ROOT/'upstream','ddd4db36208d9c8e49f3b2436efda97baecb5433','frontend',snapshot/'upstream')]:
    target.mkdir(parents=True,exist_ok=True)
    raw=subprocess.check_output(['git','-C',str(repo),'archive',rev,tree])
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive: archive.extractall(target,filter='data')
for key in list(os.environ):
    if key.upper() not in ('PATH','SYSTEMROOT','WINDIR','TEMP','TMP','PYTHONIOENCODING'): del os.environ[key]
os.environ['RESEARCH_DB']=str(work/'isolated.sqlite3')
sys.path.insert(0,str(snapshot))
from research_service.app import app,service,BUILD_HASH
from research_service.models import Revision
from research_service.evidence import materialize
import uvicorn
task=copy.deepcopy(json.loads((ROOT/'reports/leader-public-document-056.json').read_text(encoding='utf-8'))['final'])
task.update(task_id=uuid.uuid4().hex,revisions=[],revision_id=1,status='partial')
task.pop('_storage_version',None)
task['brief']['generate_report']=False
task['report']='界面复验：重放已保存的公开 README，追加中文 README 为待处理。本次没有新采集或模型报告。'
materialize(task); service.store.save(task)
added='https://raw.githubusercontent.com/assafelovic/gpt-researcher/ddd4db36208d9c8e49f3b2436efda97baecb5433/README-zh_CN.md'
original_connect=socket.socket.connect;attempts=[]
def local_only(sock,address):
    if isinstance(address,tuple) and address[0] not in ('127.0.0.1','::1','localhost'):
        attempts.append('blocked non-loopback');raise RuntimeError('Offline UI verification')
    return original_connect(sock,address)
async def main():
    socket.socket.connect=local_only
    before=service.store.get(task['task_id'])
    service.revise(task['task_id'],Revision(hard_conditions=[],additional_source_urls=[added],additional_source_calls=0))
    worker=service.workers.get(task['task_id'])
    if worker: await worker
    after=service.store.get(task['task_id'])
    checks={'calls_unchanged':after['calls_reserved']==before['calls_reserved'],
            'old_report_retained':after['report']==before['report'],
            'old_documents_retained':after['documents']==before['documents'],
            'pending_new_url':any(e['url']==added and e['status']=='pending' for e in after['url_ingestion']),
            'revision_two':after['revision_id']==2,'history_present':len(after['revisions'])==1}
    assert all(checks.values()),checks
    record={'commit':COMMIT,'build_hash':BUILD_HASH,'mode':'saved content + actual zero-budget revision, no new source/model',
            'url':'http://127.0.0.1:8766/?task_id='+task['task_id'],'checks':checks,'task':after,'database':str(work/'isolated.sqlite3')}
    OUT.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'url':record['url'],'checks':checks},ensure_ascii=False),flush=True)
    server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=8766,log_level='warning'))
    async def stop(): await asyncio.sleep(300);server.should_exit=True
    timer=asyncio.create_task(stop())
    try: await server.serve()
    finally:
        timer.cancel();socket.socket.connect=original_connect
        record.update(server_finished=True,server_outbound_attempts=attempts)
        OUT.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
asyncio.run(main())

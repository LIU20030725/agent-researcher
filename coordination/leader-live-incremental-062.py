"""One immutable public URL added to saved research; isolated frozen implementation."""
import asyncio,copy,hashlib,io,json,os,subprocess,sys,tarfile,uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
COMMIT=subprocess.check_output(['git','-C',str(ROOT),'rev-parse','ca644dc'],text=True).strip()
OUT=ROOT/'reports/leader-live-incremental-062.json'
record={'commit':COMMIT,'mode':'saved A plus one actual public B read; no model','finished':False}
with OUT.open('x',encoding='utf-8') as f: json.dump(record,f)
work=ROOT/'work'/('leader-incremental-live-'+uuid.uuid4().hex[:10]);snapshot=work/'snapshot'
for repo,rev,tree,target in [(ROOT,COMMIT,'research_service',snapshot),(ROOT/'upstream','ddd4db36208d9c8e49f3b2436efda97baecb5433','gpt_researcher/scraper/utils.py',snapshot/'upstream')]:
    target.mkdir(parents=True,exist_ok=True)
    raw=subprocess.check_output(['git','-C',str(repo),'archive',rev,tree])
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:archive.extractall(target,filter='data')
for k in list(os.environ):
    if k.upper() not in ('PATH','SYSTEMROOT','WINDIR','TEMP','TMP','PYTHONIOENCODING'):del os.environ[k]
sys.path.insert(0,str(snapshot))
from research_service.storage import Store
from research_service.service import ResearchService
from research_service.models import Revision
from research_service.evidence import materialize
db=work/'isolated.sqlite3';store=Store(str(db));service=ResearchService(store)
task=copy.deepcopy(json.loads((ROOT/'reports/leader-public-document-056.json').read_text(encoding='utf-8'))['final'])
task.update(task_id=uuid.uuid4().hex,revision_id=1,revisions=[])
task.pop('_storage_version',None);task['brief']['generate_report']=False
materialize(task);store.save(task)
url='https://raw.githubusercontent.com/assafelovic/gpt-researcher/ddd4db36208d9c8e49f3b2436efda97baecb5433/README-zh_CN.md'
def save(): OUT.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
async def main():
    before=store.get(task['task_id']);record.update(database=str(db),task_id=task['task_id'],before=before,added_url=url)
    save()
    try:
        service.revise(task['task_id'],Revision(hard_conditions=[],additional_source_urls=[url],additional_source_calls=1))
        worker=service.workers.get(task['task_id'])
        if worker:await asyncio.wait_for(worker,30)
        after=store.get(task['task_id']);record['after']=after
        added=[d for d in after['documents'] if d.get('requested_url')==url]
        blob=subprocess.check_output(['git','-C',str(ROOT/'upstream'),'show','ddd4db36208d9c8e49f3b2436efda97baecb5433:README-zh_CN.md'])
        record['checks']={'single_new_reservation':after['calls_reserved']-before['calls_reserved']==1,
          'old_report_retained':after['report']==before['report'],
          'old_document_retained':all(d in after['documents'] for d in before['documents']),
          'old_snapshot_retained':after['revisions'][0]['documents']==before['documents'],
          'new_document_present':len(added)==1,
          'new_bytes_match_pinned_git_blob':len(added)==1 and added[0].get('raw',{}).get('response_sha256')==hashlib.sha256(blob).hexdigest(),
          'new_read_depth':added[0]['read_depth'] if added else None,
          'no_model_run':not after.get('model_run')}
        # A second explicit append with zero budget checks observable duplicate
        # handling without authorizing another public request.
        if added:
            service.revise(task['task_id'],Revision(hard_conditions=[],additional_source_urls=[url],additional_source_calls=0))
            final=store.get(task['task_id']);record['duplicate_append']=final
            record['checks']['duplicate_ignored']=bool(final['revision_delta']['ignored_source_urls']) and not final['revision_delta']['additional_source_urls']
            record['checks']['duplicate_no_new_reservation']=final['calls_reserved']==after['calls_reserved']
        else:final=after
        store.db.close();reopened=Store(str(db))
        record['checks']['reopened_equal']=reopened.get(task['task_id'])==final
        reopened.db.close();record['finished']=True
    finally:save()
    print(json.dumps({'task_id':record['task_id'],'checks':record.get('checks'),'finished':record['finished']},ensure_ascii=False))
asyncio.run(main())

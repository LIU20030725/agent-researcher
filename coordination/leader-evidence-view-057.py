"""Read-only UI replay of saved public content against frozen evidence code."""
import asyncio, copy, io, json, os, socket, subprocess, sys, tarfile, uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMMIT = '48185c8f20a5a56dc6205aea552117696b11dc79'
work = ROOT / 'work' / ('leader-evidence-' + uuid.uuid4().hex[:10])
snapshot = work / 'snapshot'
snapshot.mkdir(parents=True)
for repo, rev, tree, target in [(ROOT, COMMIT, 'research_service', snapshot),
    (ROOT/'upstream', 'ddd4db36208d9c8e49f3b2436efda97baecb5433', 'frontend', snapshot/'upstream')]:
    target.mkdir(parents=True, exist_ok=True)
    raw = subprocess.check_output(['git','-C',str(repo),'archive',rev,tree])
    with tarfile.open(fileobj=io.BytesIO(raw)) as bundle:
        bundle.extractall(target, filter='data')
for key in list(os.environ):
    if key.upper() not in ('PATH','SYSTEMROOT','WINDIR','TEMP','TMP','PYTHONIOENCODING'):
        del os.environ[key]
os.environ['RESEARCH_DB'] = str(work/'isolated.sqlite3')
sys.path.insert(0, str(snapshot))
from research_service.app import app, service, BUILD_HASH
from research_service.evidence import materialize

original = json.loads((ROOT/'reports/leader-public-document-056.json').read_text(encoding='utf-8'))['final']
task = copy.deepcopy(original)
task.update(task_id=uuid.uuid4().hex, revision_id=1, revisions=[], source_runs=[], calls_reserved=0,
            status='partial', report='离线界面复验：重放 root056 已保存的公开 README。未重新联网，未生成模型报告。',
            gaps=['Saved public content replay only; not a new source or model run.'])
task.pop('_storage_version',None)
task['brief'].update(max_source_calls=0, generate_report=False)
materialize(task)
service.store.save(task)
matched = [e for e in task['evidence'] if 'Install Python 3.12 or later.' in e['quote']]
assert matched, 'Body fact has no stored evidence in frozen implementation'
original_connect = socket.socket.connect
attempts = []
def local_only(sock, address):
    if isinstance(address,tuple) and address[0] not in ('127.0.0.1','::1','localhost'):
        attempts.append('blocked non-loopback connect')
        raise RuntimeError('UI replay denies external source connections')
    return original_connect(sock,address)
socket.socket.connect = local_only

@app.get('/leader-fixture-status')
async def fixture_status():
    return {'commit':COMMIT, 'build_hash':BUILD_HASH,'task_id':task['task_id'],
            'server_outbound_attempts':attempts, 'mode':'saved-content-replay-only'}

import uvicorn
server = uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=8766,log_level='warning'))
async def main():
    record={'commit':COMMIT,'build_hash':BUILD_HASH,'url':'http://127.0.0.1:8766/?task_id='+task['task_id'],
            'task_id':task['task_id'],'database':str(work/'isolated.sqlite3'),'snapshot':str(snapshot),
            'mode':'saved public content replay, no new fetch/model', 'matching_evidence':matched,
            'task':service.store.get(task['task_id'])}
    out=ROOT/'reports/leader-evidence-ui-057.json'
    if out.exists():raise RuntimeError('Existing evidence; no second viewer')
    out.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:record[k] for k in ('url','task_id','build_hash','mode')},ensure_ascii=False),flush=True)
    async def stop():
        await asyncio.sleep(300)
        server.should_exit=True
    timer=asyncio.create_task(stop())
    try:await server.serve()
    finally:
        timer.cancel()
        record.update(server_outbound_attempts=attempts,server_finished=True)
        out.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
asyncio.run(main())

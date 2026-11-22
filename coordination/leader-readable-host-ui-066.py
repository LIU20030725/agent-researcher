"""Frozen original UI: synthetic discovery, real zero-budget worker, no external calls."""
import asyncio, io, json, os, socket, subprocess, sys, tarfile, uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
COMMIT=subprocess.check_output(['git','-C',str(ROOT),'rev-parse','2053ad7'],text=True).strip()
OUT=ROOT/'reports/leader-readable-host-ui-066.json'
if OUT.exists(): raise SystemExit('Existing evidence; no automatic rerun')
work=ROOT/'work'/('leader-readable-host-ui-'+uuid.uuid4().hex[:10]); snapshot=work/'snapshot'
for repo,rev,tree,target in [(ROOT,COMMIT,'research_service',snapshot),(ROOT/'upstream','ddd4db36208d9c8e49f3b2436efda97baecb5433','frontend',snapshot/'upstream')]:
    target.mkdir(parents=True,exist_ok=True)
    raw=subprocess.check_output(['git','-C',str(repo),'archive',rev,tree])
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive: archive.extractall(target,filter='data')
for key in list(os.environ):
    if key.upper() not in ('PATH','SYSTEMROOT','WINDIR','TEMP','TMP','PYTHONIOENCODING'): del os.environ[key]
os.environ['RESEARCH_DB']=str(work/'isolated.sqlite3')
sys.path.insert(0,str(snapshot))
from research_service.app import app,service,BUILD_HASH
from research_service.models import ResearchBrief
import uvicorn
original_connect=socket.socket.connect; attempts=[]
def local_only(sock,address):
    if isinstance(address,tuple) and address[0] not in ('127.0.0.1','::1','localhost'):
        attempts.append('blocked non-loopback'); raise RuntimeError('Offline UI verification')
    return original_connect(sock,address)
async def main():
    socket.socket.connect=local_only
    candidate=dict(result_id='synthetic_candidate_1',rank=1,url='https://example.com/research-ui-fixture',title='模拟候选：不是实际搜索结果',snippet='模拟发现片段；没有读取正文。<img src=x onerror=alert(1)>',selected=True,selection_reason='仅用于原版界面离线验证，不声称真实发现')
    discovery=dict(schema_version=1,host='codex',trust='host_attested',runs=[dict(run_id='synthetic_run_1',query='模拟搜索，仅界面验证',observed_at='2026-11-22T17:00:00+08:00',tool_name='synthetic.fixture.not_a_real_tool',call_reference=None,reference_kind='unavailable',outcome='results',results=[candidate],returned_count=1,omitted_count=0)],accounting=dict(host_tool_calls_observed=1,underlying_provider_requests=None,non_token_fee_status='unknown'))
    task=service.create(ResearchBrief(query='【模拟发现 / 零预算】核对来源链与未读状态',sources=['web'],source_urls=[candidate['url']],discovery_mode='host_discovered',host_discovery=discovery,max_source_calls=0,generate_report=False))
    await service.workers[task['task_id']]
    task=service.store.get(task['task_id'])
    checks={'zero_plugin_calls':task['calls_reserved']==0,'no_documents':not task['documents'],'pending_read':task['host_discovery_reads'][0]['status']=='pending','unknown_fee_retained':task['brief']['host_discovery']['accounting']['non_token_fee_status']=='unknown','no_model':task['brief']['generate_report'] is False}
    assert all(checks.values()),checks
    record=dict(commit=COMMIT,build_hash=BUILD_HASH,mode='synthetic host declaration, actual zero-budget worker, no real host/source/model call',url='http://127.0.0.1:8766/?task_id='+task['task_id'],database=str(work/'isolated.sqlite3'),checks=checks,task=task)
    OUT.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(dict(url=record['url'],checks=checks),ensure_ascii=False),flush=True)
    server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=8766,log_level='warning'))
    async def stop(): await asyncio.sleep(120);server.should_exit=True
    timer=asyncio.create_task(stop())
    try: await server.serve()
    finally:
        timer.cancel();socket.socket.connect=original_connect
        record.update(server_finished=True,server_outbound_attempts=attempts)
        OUT.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
asyncio.run(main())


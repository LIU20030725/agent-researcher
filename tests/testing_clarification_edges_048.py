"""Focused remaining clarification transaction/dispatch edges, frozen 43095f1."""
import asyncio,builtins,copy,hashlib,html,json,sys,threading,uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
import testing_clarification_046 as h
ROOT=h.ROOT;RUN=ROOT/'tests'/('clarification-048-run-'+uuid.uuid4().hex[:8]);RUN.mkdir();checks=[];obs={}
a=h.boot(RUN/'unused.sqlite',RUN/'events.jsonl')
from research_service.storage import Store
from research_service.service import ResearchService
def service(name):return ResearchService(Store(RUN/(name+'.sqlite')))
def check(name,fn):
    try:fn();checks.append(dict(name=name,status='pass'))
    except Exception as e:checks.append(dict(name=name,status='fail',error=str(e)))
def race():
    first=service('race');second=ResearchService(Store(first.store.path));d=first.clarifications.create(h.draft());barrier=threading.Barrier(2)
    def consume(s):barrier.wait();l=s.clarifications.consume(d['draft_id'],h.start(d));t=s.materialize_launch(l['launch_id']);return t['task_id'],s.claim_launch_dispatch(t['task_id'])
    with ThreadPoolExecutor(2) as ex:r=list(ex.map(consume,[first,second]))
    assert r[0][0]==r[1][0] and sum(token is not None for _,token in r)==1
    assert len(h.rows(first.store.path)['tasks'])==1 and len(h.rows(first.store.path)['clarification_outbox'])==1;obs['independent_connection_race']=dict(task_id=r[0][0],claims=1)
def enqueue_failure():
    s=service('enqueue');d=s.clarifications.create(h.draft());count=[]
    def fail(coroutine):count.append(1);raise RuntimeError('synthetic queue insertion error')
    with patch('asyncio.create_task',side_effect=fail):t=s.start_draft(d['draft_id'],h.start(d));again=s.start_draft(d['draft_id'],h.start(d))
    assert len(count)==1 and t['task_id']==again['task_id'];assert t['status']=='waiting_for_input' and t['clarification']['dispatch_state']=='enqueue_failed';assert not again['new_dispatch_claim'];obs['enqueue_failed']=dict(status=t['status'],state=t['clarification']['dispatch_state'],attempts=len(count))
def cancellation():
    s=service('cancel');d=s.clarifications.create(h.draft());l=s.clarifications.consume(d['draft_id'],h.start(d));t=s.materialize_launch(l['launch_id']);token=s.claim_launch_dispatch(t['task_id']);t=s.store.get(t['task_id']);t['status']='cancelled';s.store.save(t);before=h.rows(s.store.path);asyncio.run(s.run(t['task_id'],dispatch_claim=token));assert h.rows(s.store.path)==before
    t['status']='queued';s.store.save(t);before=h.rows(s.store.path);asyncio.run(s.run(t['task_id'],dispatch_claim='wrong'));assert h.rows(s.store.path)==before;assert not h.events(RUN/'events.jsonl')
def recovered_retry():
    previous=json.loads((ROOT/'reports/testing-046-evidence.json').read_text(encoding='utf-8'))
    for phase in ['prepared','materialized','claimed','enqueued','outbound']:
        db=Path(previous['runtime_dir'])/(phase+'.sqlite');s=ResearchService(Store(db));row=s.store.db.execute('SELECT draft_id FROM clarification_outbox').fetchone();d=s.clarifications.read(row[0],1);before=h.rows(db)
        with patch.object(s,'enqueue_launch',side_effect=AssertionError('must not reenqueue')):t=s.start_draft(d['draft_id'],h.start(d))
        assert not t['new_dispatch_claim'] and t['task_id']==previous['observations']['crash_'+phase]['fixed_task_id'];assert h.rows(db)==before
async def no_file_read():
    import httpx
    selected=RUN/'selected.txt';selected.write_text('SYNTHETIC PRIVATE FILE BODY',encoding='utf-8');attempts=[]
    def deny(*args,**kwargs):attempts.append('file_content');raise AssertionError('draft read selected file')
    original=builtins.open;readtext=Path.read_text;readbytes=Path.read_bytes
    def watched_open(file,*args,**kwargs):
        if str(file)==str(selected):return deny()
        return original(file,*args,**kwargs)
    def watched_text(p,*args,**kwargs):return deny() if p==selected else readtext(p,*args,**kwargs)
    def watched_bytes(p,*args,**kwargs):return deny() if p==selected else readbytes(p,*args,**kwargs)
    payload=h.draft();payload['brief'].update(sources=['local'],local_files=[str(selected)],source_urls=['https://source-probe.invalid/private'])
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=a.app),base_url='http://127.0.0.1') as c:
      with patch('builtins.open',watched_open),patch.object(Path,'read_text',watched_text),patch.object(Path,'read_bytes',watched_bytes):
        r=await c.post('/api/clarifications',json=payload);assert r.status_code==201;d=r.json();r=await c.get('/api/clarifications/'+d['draft_id']);assert r.status_code==200
        r=await c.post('/api/clarifications/'+d['draft_id']+'/update',json={'expected_version':1,'brief':{**d['brief'],'purpose':'synthetic update'}});assert r.status_code==200
    assert not attempts and not a.store.list_tasks() and not a.store.quota_status();assert not h.events(RUN/'events.jsonl');obs['selected_file_probe']=dict(read_attempts=attempts,task_count=0,quota_rows=0)
def corrupt_startup():
    s=service('corrupt');d=s.clarifications.create(h.draft());l=s.clarifications.consume(d['draft_id'],h.start(d));s.store.db.execute('DELETE FROM clarification_versions WHERE id=?',(d['draft_id'],));s.store.db.commit()
    async def probe():
      with patch.object(a,'store',s.store),patch.object(a,'service',s):
        try:
          async with a.lifespan(a.app):raise AssertionError('unexpected startup success')
        except KeyError:return
      raise AssertionError('expected known audit KeyError')
    asyncio.run(probe());obs['open_issue']=dict(severity='P2',status='open',trigger='Synthetic loss of immutable version referenced by prepared outbox',actual='Actual ASGI lifespan fails KeyError before serving unrelated requests',expected='Quarantine corrupt entry or explicitly handle per-record failure; no phantom dispatch',normal_api_trigger=False,launch_id=l['launch_id']);checks.append(dict(name='corrupt prepared row startup resilience',status='fail',severity='P2',error='Known audit issue reproduced in actual lifespan: missing version KeyError'))
check('two independent SQLite connections consume materialize claim race one task one claim',race)
check('actual enqueue failure closes coroutine persists state retry never requeues',enqueue_failure)
check('actual worker cancelled-before-run and wrong claim token return without mutation',cancellation)
check('post-crash same original request retries retain fixed ID without writes or replay all five windows',recovered_retry)
check('actual ASGI create read update local selected file URL zero content reads source calls quota/tasks',lambda:asyncio.run(no_file_read()))
check('known corrupt prepared startup failure reproduction',corrupt_startup)
snapshot=json.loads((h.SNAP/'snapshot.json').read_text());snapshot['unchanged']=all(h.digest((h.SNAP/k).read_bytes())==v for k,v in snapshot['hashes'].items())
d=dict(role='testing',iteration=48,snapshot=snapshot,checks=checks,observations=obs,runtime_dir=str(RUN),limits=['Frozen copied modules; no application edits or live providers','Corrupt-row failure is an existing audit P2 requiring explicit corruption; not normal user-input failure','Independent connections complement actual process ownership046; real worker invoked only cancellation/wrong-token early-return paths'])
s=json.dumps(d,ensure_ascii=False,indent=2);(ROOT/'reports/testing-048-evidence.json').write_text(s,encoding='utf-8');(ROOT/'reports/testing-048.html').write_text('<!doctype html><meta charset="utf-8"><h1>048 澄清边界补充及已知P2复现</h1><p>复现：.venv/Scripts/python.exe tests/testing_clarification_edges_048.py。先执行046以生成崩溃数据库夹具。预期/实际/P2触发条件及范围如下。正常路径与合成损坏韧性分开判断。</p><pre>'+html.escape(s)+'</pre>',encoding='utf-8');print(json.dumps(dict(checks=checks,observations=obs),ensure_ascii=False,indent=2))

"""Independent frozen integration tests. Only synthetic DBs and loopback transport."""
import asyncio,copy,hashlib,html,importlib,json,os,queue,socket,sqlite3,subprocess,sys,threading,time,traceback,uuid
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
SNAP=ROOT/'tests/clarification-046-snapshot'
RUN=Path(os.environ.get('TEST046_RUN',str(ROOT/'tests'/('clarification-046-run-'+uuid.uuid4().hex[:8]))))
BRIEF=dict(query='OFFLINE independent fixture',sources=['arxiv'],max_source_calls=0,generate_report=False,hard_conditions=['Offline'])
RAW='Research now: Offline independent fixture, zero source and model budget.'
def evidence(text='Explicit synthetic acceptance'):return dict(channel='host_attested',reference='synthetic-test-user',user_text=text)
def draft(blocked=False):
    d=dict(raw_request=RAW,origin='codex_host',brief=copy.deepcopy(BRIEF))
    if blocked:d.update(questions=[dict(id='q',text='Scope?',reason='Ambiguous scope')],assumptions=[dict(id='a',text='Metadata only')])
    return d
def start(d,key='once',basis='explicit_current_card'):return dict(expected_version=d['version'],brief_hash=d['brief_hash'],idempotency_key=key,basis=basis,evidence=evidence(RAW if basis=='clear_original_request' else 'Explicit synthetic acceptance'))
def digest(b):return hashlib.sha256(b).hexdigest()
def rows(db):
    c=sqlite3.connect(str(db));r={t:c.execute('SELECT * FROM '+t+' ORDER BY rowid').fetchall() for t in ['tasks','quota','clarification_drafts','clarification_versions','clarification_outbox']};c.close();return r
def log(event_path,event,**kw):
    with open(event_path,'a',encoding='utf-8') as f:f.write(json.dumps(dict(event=event,pid=os.getpid(),**kw),ensure_ascii=False)+'\n')
def boot(db,eventfile):
    os.environ['RESEARCH_DB']=str(db)
    for k in list(os.environ):
        if any(x in k.upper() for x in ['API_KEY','ACCESS_TOKEN','PROXY','RESEARCH_LOCAL_ROOTS','BILIBILI_RAW_PYTHON']):os.environ.pop(k,None)
    sys.path.insert(0,str(SNAP))
    original=socket.socket.connect;original_dns=socket.getaddrinfo
    def connect(s,address):
        if isinstance(address,tuple) and address[0] in ('127.0.0.1','::1'):return original(s,address)
        log(eventfile,'blocked_network',address=str(address));raise RuntimeError('external network denied')
    def dns(host,*args,**kw):
        if host in ('127.0.0.1','localhost','::1',None):return original_dns(host,*args,**kw)
        log(eventfile,'blocked_dns',host=str(host));raise RuntimeError('external DNS denied')
    socket.socket.connect=connect;socket.getaddrinfo=dns
    a=importlib.import_module('research_service.app')
    for obj,name in [(a.store,'recover'),(a.service,'recover_prepared_launches')]:
        fn=getattr(obj,name)
        def observed(*args,_fn=fn,_name=name,**kwargs):log(eventfile,'recovery_entry',method=_name);return _fn(*args,**kwargs)
        setattr(obj,name,observed)
    async def fake_run(task_id,**kw):log(eventfile,'worker_spy',task_id=task_id,**kw)
    a.service.run=fake_run
    return a
def child():
    mode,db,eventfile=sys.argv[2:5];a=boot(db,eventfile)
    async def life():
        if mode=='startup_failure':
            def fail():log(eventfile,'injected_recovery_failure');raise RuntimeError('synthetic recovery failure')
            a.service.recover_prepared_launches=fail
        async with a.lifespan(a.app):
            if mode=='owner':
                t=a.store.create(BRIEF);t['status']='running';a.store.save(t);log(eventfile,'ready',task_id=t['task_id'])
                while not Path(str(eventfile)+'.continue').exists():await asyncio.sleep(.05)
                a.store.save(t);log(eventfile,'owner_save_success',task_id=t['task_id'])
            else:log(eventfile,'ready',tasks=a.store.list_tasks())
    if mode.startswith('crash_'):
        d=a.service.clarifications.create(draft());launch=a.service.clarifications.consume(d['draft_id'],start(d));tid=launch['task_id'];phase=mode[6:]
        if phase!='prepared':a.service.materialize_launch(launch['launch_id'])
        if phase in ('claimed','enqueued','outbound'):a.service.claim_launch_dispatch(tid)
        if phase in ('enqueued','outbound'):log(eventfile,'enqueue_spy',task_id=tid)
        if phase=='outbound':
            t=a.store.get(tid);t['status']='running';t['source_runs']=[dict(platform='arxiv',status='running',query='synthetic request recorded before simulated dispatch')];a.store.save(t)
        log(eventfile,'crash_checkpoint',phase=phase,task_id=tid,launch_id=launch['launch_id']);os._exit(23)
    if mode=='server':
        import uvicorn
        @a.app.middleware('http')
        async def observe(req,call_next):
            body=await req.body();log(eventfile,'http',method=req.method,path=req.url.path,origin=req.headers.get('origin'),body=body.decode() if body else '')
            response=await call_next(req);log(eventfile,'http_response',path=req.url.path,status=response.status_code);return response
        uvicorn.run(a.app,host='127.0.0.1',port=int(sys.argv[5]),log_level='error');return
    if mode=='stdio':
        m=importlib.import_module('research_service.mcp_server');m.BASE=sys.argv[5];m.mcp.run(transport='stdio');return
    try:asyncio.run(life())
    except Exception as e:log(eventfile,'startup_error',type=type(e).__name__,message=str(e));sys.exit(2)
def events(p):return [json.loads(s) for s in Path(p).read_text(encoding='utf-8').splitlines()] if Path(p).exists() else []
def launch(mode,db,label,*args):
    e=RUN/(label+'.jsonl');err=open(RUN/(label+'.stderr'),'w',encoding='utf-8');env={**os.environ,'PYTHONUTF8':'1','TEST046_RUN':str(RUN)}
    p=subprocess.Popen([sys.executable,str(Path(__file__)),'child',mode,str(db),str(e),*map(str,args)],cwd=SNAP,env=env,stdout=subprocess.DEVNULL,stderr=err);err.close();return p,e
def wait_event(p,e,name):
    deadline=time.monotonic()+20
    while time.monotonic()<deadline:
        found=[r for r in events(e) if r['event']==name]
        if found:return found[-1]
        if p.poll() is not None:raise AssertionError('Child exited '+str(p.returncode)+' events '+str(events(e)))
        time.sleep(.05)
    raise AssertionError('Child timeout '+str(e))
def stop(p):
    if p.poll() is None:p.kill()
    p.wait(timeout=10)
checks=[];observations={}
def check(name,fn):
    try:r=fn();checks.append(dict(name=name,status='pass'));return r
    except Exception as e:checks.append(dict(name=name,status='fail',error=str(e),traceback=traceback.format_exc()));return None
def process_cases():
    db=RUN/'owner.sqlite';p,e=launch('owner',db,'owner');ready=wait_event(p,e,'ready');before=rows(db)
    try:
        for name,other in [('same',db),('alias',db.parent/'nested'/'..'/db.name)]:
            (db.parent/'nested').mkdir(exist_ok=True);q,f=launch('recover',other,name);q.wait(timeout=20)
            assert q.returncode==2 and not any(x['event']=='recovery_entry' for x in events(f));assert rows(db)==before
        q,f=launch('recover',RUN/'other.sqlite','other');q.wait(timeout=20);assert q.returncode==0
        Path(str(e)+'.continue').touch();p.wait(timeout=20);assert any(x['event']=='owner_save_success' for x in events(e))
        observations['same_db_active_payload_sha256']=digest(before['tasks'][0][1].encode());observations['same_db_events']=events(RUN/'same.jsonl')
    finally:stop(p)
    q,f=launch('recover',db,'graceful');q.wait(timeout=20);assert q.returncode==0
    p,e=launch('owner',db,'kill-owner');wait_event(p,e,'ready');stop(p)
    q,f=launch('recover',db,'after-kill');q.wait(timeout=20);assert q.returncode==0 and all(t['status']=='waiting_for_input' for t in [json.loads(r[1]) for r in rows(db)['tasks']])
    q,f=launch('startup_failure',RUN/'failure.sqlite','failure');q.wait(timeout=20);assert q.returncode==2
    q,f=launch('recover',RUN/'failure.sqlite','after-failure');q.wait(timeout=20);assert q.returncode==0
def crash_case(phase):
    db=RUN/(phase+'.sqlite');p,e=launch('crash_'+phase,db,'crash-'+phase);p.wait(timeout=20);assert p.returncode==23
    fixed=next(x for x in events(e) if x['event']=='crash_checkpoint');q,f=launch('recover',db,'recover-'+phase);q.wait(timeout=20);assert q.returncode==0
    r=rows(db);assert len(r['tasks'])==1 and r['tasks'][0][0]==fixed['task_id'];t=json.loads(r['tasks'][0][1]);assert t['status']=='waiting_for_input';assert r['clarification_outbox'][0][4]=='materialized';assert not any(x['event']=='worker_spy' for x in events(f))
    assert t['clarification']['dispatch_state']==('recovered_unstarted' if phase in ('prepared','materialized') else 'recovered_unknown')
    if phase=='outbound':assert t['source_runs'][0]['status']=='unknown'
    before=rows(db);q,f=launch('recover',db,'recover2-'+phase);q.wait(timeout=20);assert q.returncode==0 and rows(db)==before
    observations['crash_'+phase]=dict(fixed_task_id=fixed['task_id'],status=t['status'],dispatch=t['clarification']['dispatch_state'],worker_replayed=False)
async def api_cases():
    import httpx
    db=RUN/'api.sqlite';e=RUN/'api-events.jsonl';a=boot(db,e)
    async with a.lifespan(a.app):
      async with httpx.AsyncClient(transport=httpx.ASGITransport(app=a.app),base_url='http://127.0.0.1') as c:
        async def req(method,path,data=None,status=200):
            r=await c.request(method,path,json=data);assert r.status_code==status,(path,r.status_code,r.text);return r.json()
        d=await req('POST','/api/clarifications',draft(True),201);did=d['draft_id'];url='/api/clarifications/'+did
        before=rows(db);changes=a.store.db.total_changes
        for path in [url,url+'?version=1','/api/research',url,url+'?version=1']:await req('GET',path)
        assert rows(db)==before and a.store.db.total_changes==changes;checks.append(dict(name='actual ASGI repeated current history GET zero mutations/dispatch',status='pass'))
        await req('POST',url+'/start',start(d),422)
        d=await req('POST',url+'/update',dict(expected_version=1,answers=[dict(id='q',evidence=evidence('not sure'))]))
        assert d['blockers']==['q','a'];await req('POST',url+'/start',start(d),422)
        d=await req('POST',url+'/update',dict(expected_version=2,answers=[dict(id='q',resolution='resolved',evidence=evidence('scope clear'))]));assert d['blockers']==['a'];await req('POST',url+'/start',start(d),422)
        d=await req('POST',url+'/update',dict(expected_version=3,accept_assumptions=[dict(id='a',resolution='resolved',evidence=evidence('accept metadata'))]));assert d['status']=='ready';checks.append(dict(name='ASGI unresolved nonempty answer and assumptions independently gate start',status='pass'))
        before=rows(db)
        for v in [dict(expected_version=1),dict(brief_hash='0'*64)]:await req('POST',url+'/start',{**start(d),**v},409)
        await req('POST',url+'/update',dict(expected_version=1),409);await req('POST',url+'/update',dict(expected_version=True),422);await req('POST',url+'/update',dict(expected_version=4,extra=True),422)
        assert rows(db)==before;checks.append(dict(name='ASGI stale version hash strict bool extra rejected without mutation',status='pass'))
        cid=d['conditions'][0]['id'];d=await req('POST',url+'/update',dict(expected_version=4,condition_patches=[dict(operation='replace',condition_id=cid,text='Offline inference',evidence=evidence('training may be online'))],brief={**d['brief'],'outline':['Scope','Gaps']}))
        assert d['conditions'][0]['original_text']=='Offline';old=await req('GET',url+'?version=4');assert old['brief']['hard_conditions']==['Offline'];assert d['version_diff']['changes'];checks.append(dict(name='ASGI stable condition ID original text historical snapshot outline diff',status='pass'))
        payload=start(d);results=await asyncio.gather(*[req('POST',url+'/start',payload,202) for _ in range(2)]);await asyncio.sleep(.05)
        assert results[0]['task_id']==results[1]['task_id'];assert sum(x['new_dispatch_claim'] for x in results)==1
        assert len([x for x in events(e) if x['event']=='worker_spy'])==1;assert len(rows(db)['tasks'])==1
        await req('POST',url+'/start',{**payload,'idempotency_key':'changed'},409);await req('POST',url+'/start',{**payload,'evidence':evidence('changed')},409);await req('POST',url+'/update',dict(expected_version=5),409)
        checks.append(dict(name='ASGI concurrent duplicate start one fixed ID one actual enqueue-worker spy conflict retries locked',status='pass'))
        clear=await req('POST','/api/clarifications',draft(),201);t=await req('POST','/api/clarifications/'+clear['draft_id']+'/start',start(clear,'clear','clear_original_request'),202);assert t['clarification']['authorization']['basis']=='clear_original_request';checks.append(dict(name='ASGI clear original V1 request starts without ritual reconfirmation',status='pass'))
        r=await c.post('/api/clarifications',json=draft(),headers={'Origin':'http://127.0.0.1:19999'});assert r.status_code==403
        checks.append(dict(name='ASGI foreign/random-port origin rejected as configured',status='pass'))
        # Real transaction fault after insertion but before outbox acknowledgement.
        d=a.service.clarifications.create(draft());l=a.service.clarifications.consume(d['draft_id'],start(d,'atomic'))
        with patch.object(a.service.clarifications,'mark_materialized_in_transaction',side_effect=RuntimeError('fault between insert and ack')):
            try:a.service.materialize_launch(l['launch_id']);assert False
            except RuntimeError:pass
        assert not a.store.db.execute('SELECT 1 FROM tasks WHERE id=?',(l['task_id'],)).fetchone();assert a.store.db.execute('SELECT state FROM clarification_outbox WHERE id=?',(l['launch_id'],)).fetchone()[0]=='prepared'
        assert a.service.materialize_launch(l['launch_id'])['task_id']==l['task_id'];checks.append(dict(name='actual task insert ack transaction rollback retains fixed ID',status='pass'))
        # A single corrupt row remains an audit limitation, reported explicitly.
        bad=a.service.clarifications.create(draft());l=a.service.clarifications.consume(bad['draft_id'],start(bad,'corrupt'));a.store.db.execute('DELETE FROM clarification_versions WHERE id=?',(bad['draft_id'],));a.store.db.commit()
        try:a.service.recover_prepared_launches();observations['corrupt_prepared']='handled'
        except KeyError:observations['corrupt_prepared']='KeyError propagates: audit P2 remains open; synthetic corruption only'
        observations['api_events']=events(e)
def main():
    RUN.mkdir(parents=True,exist_ok=True)
    check('real process lifespan same DB pre-recovery refusal active bytes aliases different DB owner death/reacquire startup-failure release',process_cases)
    for phase in ['prepared','materialized','claimed','enqueued','outbound']:check('process crash recovery '+phase,lambda p=phase:crash_case(p))
    check('actual ASGI/API transaction integration batch',lambda:asyncio.run(api_cases()))
    snapshot=json.loads((SNAP/'snapshot.json').read_text());snapshot['unchanged']=all(digest((SNAP/k).read_bytes())==v for k,v in snapshot['hashes'].items())
    all_events=[x for p in RUN.glob('*.jsonl') for x in events(p)];blocked=[x for x in all_events if x['event'].startswith('blocked')]
    data=dict(role='testing',iteration=46,state='backend_executed_stdio_ui_pending',snapshot=snapshot,checks=checks,observations=observations,blocked_network=blocked,runtime_dir=str(RUN),limits=['Independent subprocess/actual ASGI checks; worker replaced by spy; source/model calls prohibited','Enqueued and outbound crash phases use durable synthetic markers, not actual providers','MCP stdio and original UI evidence to be recorded separately; author22+7 not counted','Corrupt prepared immutable-version loss is an additional known audit P2 resilience limitation, not normal API input'])
    write(data);print(json.dumps(dict(checks=checks,corrupt_prepared=observations.get('corrupt_prepared'),runtime_dir=str(RUN)),ensure_ascii=False,indent=2))
def write(data):
    s=json.dumps(data,ensure_ascii=False,indent=2);(ROOT/'reports/testing-046-evidence.json').write_text(s,encoding='utf-8');(ROOT/'reports/testing-046.html').write_text('<!doctype html><meta charset="utf-8"><h1>046 冻结澄清集成独立验收</h1><p>复现：.venv/Scripts/python.exe tests/testing_clarification_046.py。固定43095f1归档，隔离DB，真实子进程/ASGI；预期单owner/固定ID/无自动重放/只读GET。每项实际结果如下，未执行项目不计通过。</p><pre>'+html.escape(s)+'</pre>',encoding='utf-8');(ROOT/'coordination/testing-status.json').write_text(s,encoding='utf-8')
if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='child':child()
    else:main()

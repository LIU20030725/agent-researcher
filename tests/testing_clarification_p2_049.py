"""Independent frozen P2 retest; actual parser, ASGI lifespan and process restart."""
import asyncio,copy,hashlib,html,importlib,io,json,os,sqlite3,subprocess,sys,traceback,uuid,zipfile
from pathlib import Path
from unittest.mock import patch
import testing_clarification_046 as h
ROOT=h.ROOT;SNAP=ROOT/'tests/clarification-049-snapshot';RUN=Path(os.environ.get('TEST049_RUN',str(ROOT/'tests'/('clarification-049-run-'+uuid.uuid4().hex[:8]))))
QUERY='metal surface defect detection localization normal images only limited training data unsupervised anomaly detection local deployment'
def prepare():
    SNAP.mkdir(exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(subprocess.check_output(['git','archive','--format=zip','f53a188','research_service'],cwd=ROOT))) as z:z.extractall(SNAP)
    hashes={p.relative_to(SNAP).as_posix():h.digest(p.read_bytes()) for p in (SNAP/'research_service').rglob('*') if p.is_file() and '__pycache__' not in p.parts}
    (SNAP/'snapshot.json').write_text(json.dumps(dict(commit='f53a188',query_commit='d6c8f16',handoff='479ad05',hashes=hashes,normalized_worktree_mismatches=[k for k in hashes if (SNAP/k).read_bytes().replace(b'\r\n',b'\n')!=(ROOT/k).read_bytes().replace(b'\r\n',b'\n')]),indent=2))
def boot(db,label,old=False):
    h.SNAP=ROOT/'tests/clarification-046-snapshot' if old else SNAP
    return h.boot(db,RUN/(label+'.jsonl'))
def rows(db):
    c=sqlite3.connect(str(db));tables=[r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")];d={t:c.execute('SELECT * FROM '+t+' ORDER BY rowid').fetchall() for t in tables};c.close();return d
def raw_hash(v):return dict(type=type(v).__name__,sha256=h.digest(v if isinstance(v,bytes) else str(v).encode()))
def child():
    mode,db,label=sys.argv[2:5];a=boot(db,label,mode=='legacy')
    if mode=='legacy':
        r=h.draft();r['brief']['source_queries']={'arxiv':QUERY};d=a.service.clarifications.create(r);assert d['status']=='ready';(RUN/'legacy-card.json').write_text(json.dumps(d));return
    from fastapi.testclient import TestClient
    calls=[];original=a.service.materialize_launch
    def observed(lid):calls.append(lid);return original(lid)
    a.service.materialize_launch=observed
    with TestClient(a.app) as c:
        assert c.get('/health').status_code==200
        for t in a.store.list_tasks():assert c.get('/api/research/'+t['task_id']).status_code==200
        for row in a.store.db.execute('SELECT id FROM clarification_drafts').fetchall():assert c.get('/api/clarifications/'+row[0]).status_code==200
        result=dict(materialize_calls=calls,errors=a.service.clarifications.launch_errors(),tasks=a.store.list_tasks(),events=h.events(RUN/(label+'.jsonl')))
    (RUN/(label+'.result.json')).write_text(json.dumps(result),encoding='utf-8')
def process(mode,db,label):
    r=subprocess.run([sys.executable,str(Path(__file__)),'child',mode,str(db),label],cwd=ROOT,env={**os.environ,'TEST049_RUN':str(RUN),'PYTHONUTF8':'1'},capture_output=True,text=True,encoding='utf-8',timeout=30)
    (RUN/(label+'.stderr')).write_text(r.stderr,encoding='utf-8');assert r.returncode==0,(label,r.returncode,r.stderr[-1500:]);return json.loads((RUN/(label+'.result.json')).read_text()) if mode!='legacy' else None
checks=[];obs={}
def check(name,fn):
    try:fn();checks.append(dict(name=name,status='pass'))
    except Exception as e:checks.append(dict(name=name,status='fail',error=str(e),traceback=traceback.format_exc()))
def main():
    RUN.mkdir();prepare();legacydb=RUN/'legacy.sqlite';process('legacy',legacydb,'legacy');a=boot(RUN/'base.sqlite','main')
    from research_service.service import ResearchService
    from research_service.storage import Store
    from research_service.arxiv import build_query
    from research_service.bilibili import SourceError
    from fastapi.testclient import TestClient
    service_module=importlib.import_module('research_service.service')
    dispatch=[]
    def svc(db):
        s=ResearchService(Store(db))
        async def spy(task_id,**kw):dispatch.append(task_id)
        s.run=spy;return s
    def client(s):
        class C:
            def __enter__(self):
                self.ps=patch.object(a,'store',s.store);self.pv=patch.object(a,'service',s);self.ps.start();self.pv.start();self.c=TestClient(a.app);return self.c.__enter__()
            def __exit__(self,*args):
                try:return self.c.__exit__(*args)
                finally:self.pv.stop();self.ps.stop()
        return C()
    s=svc(RUN/'query.sqlite');parser_results=[]
    cases={'root052_16_words':(QUERY,False),'words12':(' '.join('term'+str(i) for i in range(12)),True),'words13':(' '.join('term'+str(i) for i in range(13)),False),'token40':('a'*40,True),'token41':('a'*41,False),'chinese12':('研'*12,True),'chinese13':('研'*13,False),'chinese_long':('金属表面缺陷检测只有少量正常图片需要本地部署并定位缺陷区域不能使用任何云端服务',False),'chinese13_spaced':(' '.join(['检测']*13),False),'punctuation_only':('!?，。',False)}
    with client(s) as c:
      for name,(query,expected) in cases.items():
        def case(q=query,ex=expected,n=name):
            try:compiled=build_query(q);accepted=True
            except SourceError as e:compiled=e.message;accepted=False
            assert accepted==ex
            r=h.draft();r['brief'].update(query='原始研究问题：'+QUERY,source_queries={'arxiv':q});d=c.post('/api/clarifications',json=r).json()
            assert d['execution_validation']['valid']==accepted and (d['status']=='ready')==accepted
            assert d['brief']['source_queries']['arxiv']==q and d['brief']['query']==r['brief']['query'] and d['raw_request']==h.RAW and d['brief']['hard_conditions']==['Offline']
            if not accepted:
                before=rows(s.store.path);res=c.post('/api/clarifications/'+d['draft_id']+'/start',json=h.start(d,n));assert res.status_code==422;assert rows(s.store.path)==before
            parser_results.append(dict(case=n,input=q,accepted=accepted,parser_output=compiled,draft_status=d['status']))
        check('actual parser and ASGI parity '+name,case)
      def selected_only():
        for sources in [['web'],[],['arxiv']]:
            r=h.draft();r['brief'].update(query=QUERY,sources=sources,source_queries={});d=c.post('/api/clarifications',json=r).json();assert d['execution_validation']['valid']==('arxiv' not in sources)
            if sources==[]:assert d['blockers']==['sources_required']
            if sources==['arxiv']:assert 'arxiv_query_invalid' in d['blockers']
        r=h.draft();r['brief'].update(query=QUERY,source_queries={'arxiv':'metal anomaly'});d=c.post('/api/clarifications',json=r).json();assert d['status']=='ready' and d['brief']['query']==QUERY
      check('only selected arxiv gate and exact effective-query fallback no raw truncation',selected_only)
      assert not rows(s.store.path)['tasks'] and not rows(s.store.path)['clarification_outbox'] and not dispatch
    obs['parser_cases']=parser_results
    legacy=svc(legacydb);original=json.loads((RUN/'legacy-card.json').read_text());did=original['draft_id'];url='/api/clarifications/'+did
    with client(legacy) as c:
      def legacy_get():
        before=rows(legacydb);changes=legacy.store.db.total_changes
        for suffix in ['', '?version=1', '', '?version=1']:
            response=c.get(url+suffix);assert response.status_code==200;d=response.json();assert not d['execution_validation']['valid'];assert d['version']==1 and d['brief_hash']==original['brief_hash']
            if not suffix:assert d['status']=='needs_input' and d['stored_status']=='ready'
        assert rows(legacydb)==before and legacy.store.db.total_changes==changes
        obs['legacy_read']=dict(before_sha256=h.digest(repr(before).encode()),after_sha256=h.digest(repr(rows(legacydb)).encode()),version=1,brief_hash=original['brief_hash'])
      check('actual43095f1 legacy ready GET diagnosis no database version hash changes',legacy_get)
      def legacy_reject():
        before=rows(legacydb);res=c.post(url+'/start',json=h.start(original));assert res.status_code==422 and 'arxiv' in res.text;assert rows(legacydb)==before and not rows(legacydb)['tasks'] and not rows(legacydb)['clarification_outbox']
      check('consume independently rechecks old ready confirmation zero task outbox mutation',legacy_reject)
      def correction():
        r=c.post(url+'/update',json=dict(expected_version=1,brief={**original['brief'],'source_queries':{'arxiv':'metal surface anomaly detection'}}));assert r.status_code==200;d=r.json();assert d['version']==2 and d['brief_hash']!=original['brief_hash'] and d['status']=='ready';assert d['raw_request']==original['raw_request'] and d['conditions']==original['conditions'];assert legacy.clarifications.read(did,1)==original
        before=rows(legacydb)
        for p in [h.start(original),{**h.start(d),'brief_hash':original['brief_hash']}]:assert c.post(url+'/start',json=p).status_code==409
        assert rows(legacydb)==before
        t=c.post(url+'/start',json=h.start(d,'corrected'));assert t.status_code==202;tid=t.json()['task_id'];assert c.post(url+'/start',json=h.start(d,'corrected')).json()['task_id']==tid;assert dispatch.count(tid)==1
        obs['corrected']=dict(version=d['version'],task_id=tid,original_question_preserved=True)
      check('dedicated query correction new version start old confirmations rejected exact original history retained',correction)
    def seed(s,kind,key):
        d=s.clarifications.create(h.draft());l=s.clarifications.consume(d['draft_id'],h.start(d,key));db=s.store.db;lid=l['launch_id'];code=None
        if kind=='missing':db.execute('DELETE FROM clarification_versions WHERE id=?',(d['draft_id'],));code='missing_immutable_version'
        elif kind=='json':db.execute('UPDATE clarification_outbox SET data=? WHERE id=?',('{broken',lid));code='invalid_launch_json'
        elif kind=='type':db.execute('UPDATE clarification_outbox SET data=? WHERE id=?',('[]',lid));code='invalid_launch_schema'
        elif kind=='mismatch':
            card=s.clarifications.read(d['draft_id'],1);card['brief']['query']='tampered';db.execute('UPDATE clarification_versions SET data=? WHERE id=?',(json.dumps(card),d['draft_id']));code='immutable_snapshot_mismatch'
        elif kind=='collision':
            t=s.store.new_task(h.BRIEF,l['task_id']);t['status']='completed';db.execute('INSERT INTO tasks VALUES(?,?)',(t['task_id'],json.dumps(t)));code='fixed_task_id_collision'
        elif kind=='nullid':db.execute('UPDATE clarification_outbox SET id=NULL WHERE id=?',(lid,));lid=None;code='invalid_launch_id'
        elif kind=='blob':db.execute('UPDATE clarification_outbox SET data=? WHERE id=?',(sqlite3.Binary(b'\xff\xfe invalid UTF8'),lid));code='invalid_launch_json'
        elif kind=='immutable_json':db.execute('UPDATE clarification_versions SET data=? WHERE id=?',('{bad',d['draft_id']));code='invalid_immutable_json'
        db.commit();return dict(kind=kind,launch_id=lid,task_id=l['task_id'],draft_id=d['draft_id'],start=h.start(d,key),code=code)
    mixed=svc(RUN/'mixed.sqlite');spec=[]
    for i,kind in enumerate(['missing','json','type','mismatch','collision','nullid','blob','immutable_json']):
        spec.append(seed(mixed,kind,'bad'+str(i)))
        if i in [1,5]:spec.append(seed(mixed,'valid','valid'+str(i)))
    unrelated=mixed.store.create(h.BRIEF);unrelated['status']='completed';unrelated['report']='Unrelated exact bytes';mixed.store.save(unrelated)
    before=rows(mixed.store.path);raw_before={row[0]:raw_hash(row[5]) for row in before['clarification_outbox']};completed={row[0]:row[1] for row in before['tasks']}
    first={}
    def first_life():
        first.update(process('recover',mixed.store.path,'first-life'));after=rows(mixed.store.path);out={r[0]:r for r in after['clarification_outbox']};errors={x['launch_id']:x for x in first['errors']}
        assert len(errors)==8
        for x in spec:
            row=out[x['launch_id']];assert raw_hash(row[5])==raw_before[x['launch_id']]
            if x['kind']=='valid':assert row[4]=='materialized';assert mixed.store.get(x['task_id'])['status']=='waiting_for_input'
            else:
                assert row[4]=='quarantined' and errors[x['launch_id']]['code']==x['code']
                if x['kind']!='collision':assert not any(t[0]==x['task_id'] for t in after['tasks'])
        assert all(dict(after['tasks'])[k]==v for k,v in completed.items());assert after['clarification_versions']==before['clarification_versions'] and after['clarification_drafts']==before['clarification_drafts'];assert not any(e['event']=='worker_spy' for e in first['events']);obs['quarantine']=dict(expected=spec,errors=first['errors'],raw_before=raw_before,raw_after={r[0]:raw_hash(r[5]) for r in after['clarification_outbox']},immutable_versions_before_sha256=h.digest(repr(before['clarification_versions']).encode()),immutable_versions_after_sha256=h.digest(repr(after['clarification_versions']).encode()),original_draft_rows_unchanged=True)
    check('real subprocess lifespan eight corrupt shapes exact bytes diagnostics mixed legal recovery and API reads',first_life)
    def second_life():
        before=rows(mixed.store.path);second=process('recover',mixed.store.path,'second-life');assert second['materialize_calls']==[] and rows(mixed.store.path)==before;assert second['errors']==first['errors'];assert not any(e['event']=='worker_spy' for e in second['events']);obs['lifespan_processes']=[first['events'],second['events']]
    check('second real subprocess startup no rematerialization no repeat diagnostics no replay',second_life)
    with client(mixed) as c:
      def diagnosed_retry():
        for x in spec:
            if x['kind']=='valid' or x['kind']=='nullid':continue
            d=c.get('/api/clarifications/'+x['draft_id']).json();assert d['launch_state']=='quarantined' and d['launch_error']==x['code'] and 'task_id' not in d
            before=rows(mixed.store.path);res=c.post('/api/clarifications/'+x['draft_id']+'/start',json=x['start']);assert res.status_code==409;assert rows(mixed.store.path)==before
      check('quarantined draft readable diagnosed no phantom task exact retries rejected unchanged',diagnosed_retry)
    class DBFault:
        def __init__(self,db,needle):self.db=db;self.needle=needle;self.hits=0
        def execute(self,sql,*args,**kw):
            if self.needle in sql:self.hits+=1;raise sqlite3.OperationalError('synthetic disk I/O error')
            return self.db.execute(sql,*args,**kw)
        def __getattr__(self,key):return getattr(self.db,key)
    def io_case(needle,name):
        s=svc(RUN/(name+'.sqlite'));seed(s,'missing','io');before=rows(s.store.path);original=s.store.db;proxy=DBFault(original,needle)
        s.store.db=proxy;s.clarifications.db=proxy
        try:
            with client(s):raise AssertionError('I/O failure swallowed')
        except sqlite3.OperationalError as e:assert 'disk I/O' in str(e)
        finally:s.store.db=original;s.clarifications.db=original
        assert proxy.hits==1 and rows(s.store.path)==before
        with client(s) as c:assert c.get('/health').status_code==200
        assert len(s.clarifications.launch_errors())==1;obs[name]=dict(injected_at=needle,hits=proxy.hits,propagated=True,rollback_preserved=True,reacquire_succeeded=True)
    check('actual lifespan pending SELECT database I/O error propagates no quarantine lock released',lambda:io_case("SELECT id FROM clarification_outbox WHERE state='prepared'",'select-io'))
    check('actual lifespan quarantine UPDATE I/O error rolls back inserted diagnostic and state then lock reacquires',lambda:io_case("UPDATE clarification_outbox SET state='quarantined'",'update-io'))
    def system_error():
        s=svc(RUN/'system.sqlite');seed(s,'valid','system');before=rows(s.store.path)
        with patch.object(service_module,'_launch_json',side_effect=OSError('synthetic system failure at decode boundary')):
            try:
                with client(s):raise AssertionError('system failure swallowed')
            except OSError:pass
        assert rows(s.store.path)==before
        with client(s) as c:assert c.get('/health').status_code==200
        assert not s.clarifications.launch_errors()
    check('actual lifespan unexpected system decoder OSError propagates not quarantined and ownership released',system_error)
    snapshot=json.loads((SNAP/'snapshot.json').read_text());snapshot['unchanged']=all(h.digest((SNAP/k).read_bytes())==v for k,v in snapshot['hashes'].items())
    events=[e for p in RUN.glob('*.jsonl') for e in h.events(p)];blocked=[e for e in events if e['event'].startswith('blocked')]
    check('no attempted external calls and fixed snapshot unchanged',lambda:assert_final(blocked,snapshot))
    data=dict(role='testing',iteration=49,state='executed',checks=checks,snapshot=snapshot,observations=obs,network_attempts=blocked,runtime_dir=str(RUN),scoped_verdict='Both targeted P2 defects pass independent retest at f53a188; old048/root052 failure records retained' if all(x['status']=='pass' for x in checks) else 'Targeted defects not closed; inspect failed checks',release_verdict='not_full_release_acceptance',limits=['Actual parser and original43095f1 legacy fixture; new frozen f53a188 ASGI TestClient including actual lifespan; no production DB or8765/8766','Recovery uses two separate real child processes with actual lifespan and API reads; no fake replacement of recover/materialize','Worker replaced by spy for authorized corrected start; no live source/model/planner capability claim','DB I/O and decoder system failures deliberately injected at stated boundaries; not physical disk corruption','Eight promised corrupt record classes verified, not arbitrary repair of all databases or UI/host behavior','Direct research API compatibility, existing consumed tasks and real-host query generation are not re-certified by these draft-specific checks'])
    s=json.dumps(data,ensure_ascii=False,indent=2);(ROOT/'reports/testing-049-evidence.json').write_text(s,encoding='utf-8');(ROOT/'reports/testing-049.html').write_text('<!doctype html><meta charset="utf-8"><h1>049 两项P2冻结独立复测</h1><p>复现：先准备046旧快照，再运行.venv/Scripts/python.exe tests/testing_clarification_p2_049.py；自动从f53a188本地git归档新快照。真实parser边界、旧草稿GET/consume、实际lifespan子进程恢复与故障注入。逐项预期和实际结果如下，旧048与root052保留。</p><pre>'+html.escape(s)+'</pre>',encoding='utf-8');(ROOT/'coordination/testing-status.json').write_text(s,encoding='utf-8');print(json.dumps(dict(checks=checks,network_attempts=blocked),ensure_ascii=False,indent=2))
def assert_final(blocked,snapshot):assert not blocked and snapshot['unchanged']
if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='child':child()
    else:main()

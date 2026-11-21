import copy,hashlib,html,io,json,sys,tempfile,threading,unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from research_service.storage import Store
from research_service.clarification import ClarificationStore,Conflict,InvalidDraft
from offline_transport_guard import deny_external_network
observations={}
RAW='离线模拟/验收夹具：现在研究，不出网、只接受开源、近三年；来源预算0。'
def evidence(text='明确接受当前卡'):return dict(channel='host_attested',reference='synthetic-user-turn',user_text=text)
def request():return dict(raw_request=RAW,origin='codex_host',brief=dict(query='离线模拟/验收夹具',sources=['web'],hard_conditions=['不出网','只接受开源','近三年'],max_source_calls=0))
def start(d,key='once',basis='explicit_current_card'):return dict(expected_version=d['version'],brief_hash=d['brief_hash'],idempotency_key=key,basis=basis,evidence=evidence(RAW if basis=='clear_original_request' else '明确接受当前卡'))
class Tests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'db.sqlite';self.store=Store(str(self.path));self.c=ClarificationStore(self.store)
    def tearDown(self):self.store.db.close();self.tmp.cleanup()
    def test_answered_not_resolved_and_assumption_gate(self):
        r=request();r.update(questions=[dict(id='q',text='训练也不出网吗',reason='影响证据范围')],assumptions=[dict(id='a',text='假设不要求商业授权')]);d=self.c.create(r)
        d=self.c.update(d['draft_id'],dict(expected_version=1,answers=[dict(id='q',evidence=evidence('不确定'))],accept_assumptions=[dict(id='a',evidence=evidence('还没决定'))]))
        self.assertEqual(d['status'],'needs_input');self.assertEqual(set(d['blockers']),{'q','a'})
        with self.assertRaises(InvalidDraft):self.c.consume(d['draft_id'],start(d))
        d=self.c.update(d['draft_id'],dict(expected_version=2,answers=[dict(id='q',resolution='resolved',evidence=evidence('训练也必须离线'))]))
        self.assertEqual(d['blockers'],['a'])
        d=self.c.update(d['draft_id'],dict(expected_version=3,accept_assumptions=[dict(id='a',resolution='resolved',evidence=evidence('接受假设'))]))
        self.assertEqual(d['status'],'ready');self.assertEqual(d['brief']['hard_conditions'],request()['brief']['hard_conditions'])
    def test_verbatim_and_explicit_patch_history(self):
        bad=request();bad['brief']['hard_conditions']=['优先离线']
        with self.assertRaises(InvalidDraft):self.c.create(bad)
        d=self.c.create(request());before=copy.deepcopy(d);changed=copy.deepcopy(d['brief']);changed['hard_conditions']=['优先离线']
        with self.assertRaises(InvalidDraft):self.c.update(d['draft_id'],dict(expected_version=1,brief=changed))
        with self.assertRaises(ValueError):self.c.update(d['draft_id'],dict(expected_version=1,condition_patches=[dict(operation='remove',condition_id=d['conditions'][0]['id'])]))
        self.assertEqual(self.c.read(d['draft_id']),before)
        d=self.c.update(d['draft_id'],dict(expected_version=1,condition_patches=[dict(operation='replace',condition_id=d['conditions'][0]['id'],text='仅推理离线',evidence=evidence('允许训练联网，仅推理离线'))]))
        self.assertEqual(d['conditions'][0]['original_text'],'不出网');self.assertEqual(d['conditions'][0]['text'],'仅推理离线');self.assertEqual(self.c.read(d['draft_id'],1),before)
        d=self.c.update(d['draft_id'],dict(expected_version=2,condition_patches=[dict(operation='remove',condition_id=d['conditions'][1]['id'],evidence=evidence('明确删除开源要求'))]))
        self.assertFalse(d['conditions'][1]['active']);self.assertEqual(d['conditions'][1]['original_text'],'只接受开源')
    def test_stale_version_hash_and_clear_request(self):
        d=self.c.create(request());old=copy.deepcopy(d);brief=copy.deepcopy(d['brief']);brief['purpose']='new purpose'
        d=self.c.update(d['draft_id'],dict(expected_version=1,brief=brief))
        with self.assertRaises(Conflict):self.c.update(d['draft_id'],dict(expected_version=1))
        for arg in (start(old),{**start(d),'brief_hash':old['brief_hash']}):
            with self.assertRaises(Conflict):self.c.consume(d['draft_id'],arg)
        self.assertEqual(self.c.pending_launches(),[])
        clear=self.c.create(request());launch=self.c.consume(clear['draft_id'],start(clear,'clear','clear_original_request'))
        self.assertFalse(launch['dispatch_allowed']);self.assertEqual(launch['authorization']['channel'],'host_attested');self.assertNotIn('authenticated',launch['authorization'])
    def test_strict_schema_and_opaque_ids(self):
        d=self.c.create(request())
        for arg in ({'expected_version':True},{'expected_version':'1'},{'expected_version':1,'confirmed':True}):
            with self.assertRaises(ValueError):self.c.update(d['draft_id'],arg)
        for key,value in [('max_source_calls',True),('unknown_field','x')]:
            r=request();r['brief'][key]=value
            with self.assertRaises(ValueError):self.c.create(r)
        for ident in (None,True,d['draft_id']+'/start',d['draft_id']+'?x=1'):
            with self.assertRaises(ValueError):self.c.read(ident)
        self.assertEqual(self.c.read(d['draft_id']),d)
    def concurrent(self,same):
        d=self.c.create(request());other=Store(str(self.path));c2=ClarificationStore(other);barrier=threading.Barrier(2)
        def consume(pair):
            c,key=pair;barrier.wait()
            try:return c.consume(d['draft_id'],start(d,key))
            except Conflict:return 'conflict'
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(consume,[(self.c,'race'),(c2,'race' if same else 'different')]))
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM clarification_outbox').fetchone()[0],1)
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM tasks').fetchone()[0],0)
        if same:self.assertEqual(results[0]['task_id'],results[1]['task_id']);self.assertEqual(sum(r['newly_prepared'] for r in results),1)
        else:self.assertEqual(results.count('conflict'),1)
        other.db.close()
    def test_concurrent_same_key_one_outbox(self):self.concurrent(True)
    def test_concurrent_different_keys_one_outbox(self):self.concurrent(False)
    def test_materialization_rollback_and_reopen(self):
        d=self.c.create(request());launch=self.c.consume(d['draft_id'],start(d));lid=launch['launch_id'];tid=launch['task_id']
        with self.assertRaises(Conflict):self.c.mark_materialized_in_transaction(lid)
        with self.store.lock:
            self.store.db.execute('BEGIN IMMEDIATE');self.store.db.execute('INSERT INTO tasks VALUES(?,?)',(tid,json.dumps({'task_id':tid,'synthetic':True})));self.c.mark_materialized_in_transaction(lid);self.store.db.rollback()
        other=Store(str(self.path));c2=ClarificationStore(other)
        self.assertEqual(len(c2.pending_launches()),1);self.assertEqual(other.db.execute('SELECT count(*) FROM tasks').fetchone()[0],0)
        with other.lock:
            other.db.execute('BEGIN IMMEDIATE');other.db.execute('INSERT INTO tasks VALUES(?,?)',(tid,json.dumps({'task_id':tid,'synthetic':True})));c2.mark_materialized_in_transaction(lid);other.db.commit()
        self.assertEqual(c2.pending_launches(),[]);self.assertEqual(c2.consume(d['draft_id'],start(d))['task_id'],tid)
        with other.lock:
            other.db.execute('BEGIN IMMEDIATE')
            with self.assertRaises(Conflict):c2.mark_materialized_in_transaction(lid)
            other.db.rollback()
        self.assertEqual(other.db.execute('SELECT count(*) FROM tasks').fetchone()[0],1);other.db.close()
    def test_draft_lifecycle_no_source_file_model_dispatch(self):
        r=request();r['brief'].update(local_files=['synthetic-private/NEVER_READ.txt'],source_urls=['https://example.com/NEVER_FETCH'])
        with patch('builtins.open',side_effect=AssertionError('file content access forbidden')),patch.object(Path,'read_text',side_effect=AssertionError('file read forbidden')),patch.object(Path,'read_bytes',side_effect=AssertionError('file read forbidden')):
            d=self.c.create(r);d=self.c.update(d['draft_id'],dict(expected_version=1));launch=self.c.consume(d['draft_id'],start(d));self.c.read(d['draft_id']);self.c.pending_launches()
        self.assertFalse(launch['dispatch_allowed']);self.assertEqual(self.store.db.execute('SELECT count(*) FROM tasks').fetchone()[0],0)
if __name__=='__main__':
    paths=[ROOT/'research_service'/n for n in ('clarification.py','models.py','storage.py')];before={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths};stream=io.StringIO();attempts=[]
    with deny_external_network(attempts):r=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    after={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    data=dict(role='testing',iteration=41,run=r.testsRun,failures=len(r.failures)+len(r.errors),source_stable=before==after,hashes_before=before,hashes_after=after,unmocked_network_attempts=attempts,report='reports/testing-041.html',release_verdict='not_ready',limits=['Isolated clarification primitives and actual SQLite only; no API/UI/MCP/host integration claim','Two independent SQLite connections race same/different keys; prepared outbox only, no actual dispatcher integration','Caller transaction rollback tested by synthetic fixed-ID task insert+ack; crash after real outbound dispatch remains integration work','host_attested is client assertion, not independently authenticated user; resolved explicit flag does not prove semantics','Root answered-not-resolved failure preserved; Deep modules not executed'])
    (ROOT/'reports/testing-041-evidence.json').write_text(json.dumps(dict(result=data,execution=stream.getvalue()),ensure_ascii=False,indent=2),encoding='utf-8');(ROOT/'reports/testing-041.html').write_text('<!doctype html><meta charset="utf-8"><h1>澄清隔离协议独立SQLite验收</h1><p>复现：.venv/Scripts/python.exe tests/testing_clarification_041.py。非空回答默认不解决、假设闸门、条件原文/显式patch、旧版本/hash、并发唯一outbox、物化事务rollback和严格schema。失败open；未集成宿主或UI。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre><pre>'+html.escape(stream.getvalue())+'</pre>',encoding='utf-8');(ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');print(stream.getvalue());print('stable',before==after,'attempts',attempts)

import os,sys,json,copy,tempfile,sqlite3,logging
from pathlib import Path
from unittest.mock import patch
logging.disable(logging.CRITICAL);ROOT=Path.cwd();sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
tmp=tempfile.TemporaryDirectory(dir=ROOT/'work');os.environ['RESEARCH_DB']=str(Path(tmp.name)/'db')
import research_service.app as a
from research_service.models import ResearchBrief
from fastapi.testclient import TestClient
from offline_transport_guard import deny_external_network
checks=[];attempts=[];s=a.service;c=s.clarifications;db=a.store.db

def prepared():
 db.commit()
 d=c.create(dict(raw_request='offline inference',origin='codex_host',brief=dict(query='offline inference',sources=['arxiv'],hard_conditions=['offline'],max_source_calls=0)))
 p=dict(expected_version=d['version'],brief_hash=d['brief_hash'],idempotency_key='start-'+d['draft_id'],basis='clear_original_request',evidence=dict(channel='host_attested',reference='synthetic-user',user_text=d['raw_request']))
 return d,p,c.consume(d['draft_id'],p)
def state(l):return db.execute('select state,data from clarification_outbox where id IS ?',(l,)).fetchone()
with deny_external_network(attempts):
 history=a.store.create(ResearchBrief(query='unrelated saved history',sources=['web'],max_source_calls=0).model_dump());history['status']='completed';history['report']='UNCHANGED HISTORY';a.store.save(history);history_bytes=db.execute('select data from tasks where id=?',(history['task_id'],)).fetchone()[0]
 cases=[]
 d,p,l=prepared();db.execute('delete from clarification_versions where id=?',(d['draft_id'],));cases.append((d,p,l,'missing_immutable_version'))
 d,p,l=prepared();db.execute('update clarification_outbox set data=? where id=?',('{broken',l['launch_id']));cases.append((d,p,l,'invalid_launch_json'))
 d,p,l=prepared();data=copy.deepcopy(l);data.pop('task_id');data.pop('newly_prepared');data.pop('outbox_state');db.execute('update clarification_outbox set data=? where id=?',(json.dumps(data),l['launch_id']));cases.append((d,p,l,'invalid_launch_schema'))
 d,p,l=prepared();card=c.read(d['draft_id'],1);card['brief']['query']='corrupted content';db.execute('update clarification_versions set data=? where id=?',(json.dumps(card),d['draft_id']));cases.append((d,p,l,'immutable_snapshot_mismatch'))
 d,p,l=prepared();data=copy.deepcopy(l);data['task_id']=history['task_id'];data.pop('newly_prepared');data.pop('outbox_state');db.execute('update clarification_outbox set data=? where id=?',(json.dumps(data),l['launch_id']));cases.append((d,p,l,'fixed_task_id_collision'))
 # SQLite TEXT PRIMARY KEY permits NULL; bad IDs must not cause an infinite recovery loop.
 d,p,l=prepared();db.execute('update clarification_outbox set id=NULL where id=?',(l['launch_id'],));cases.append((d,p,{**l,'launch_id':None},'invalid_launch_id'));db.commit()
 d,p,l=prepared();db.execute('update clarification_outbox set data=? where id=?',(b'\xff',l['launch_id']));cases.append((d,p,l,'invalid_launch_json'))
 d,p,l=prepared();db.execute('update clarification_versions set data=? where id=?',(b'\xff',d['draft_id']));cases.append((d,p,l,'invalid_immutable_json'));db.commit()
 good,gp,gl=prepared();original={l['launch_id']:state(l['launch_id'])[1] for d,p,l,code in cases}
 with patch.object(s,'enqueue_launch',side_effect=AssertionError('startup dispatch prohibited')):
  with TestClient(a.app) as client:
   assert client.get('/health').status_code==200
   errors=client.get('/api/clarification-recovery').json()['errors'];assert len(errors)==8
   for d,p,l,code in cases:
    assert state(l['launch_id'])==('quarantined',original[l['launch_id']]);assert any(e['launch_id']==l['launch_id'] and e['code']==code for e in errors)
    assert db.execute('select count(*) from tasks where id=?',(l['task_id'],)).fetchone()[0]==0
    assert client.post('/api/clarifications/'+d['draft_id']+'/start',json=p).status_code==409
    if l['launch_id'] is not None:
     view=client.get('/api/clarifications/'+d['draft_id']).json();assert view['launch_state']=='quarantined' and view['launch_error']==code and 'task_id' not in view
   assert client.get('/api/research/'+history['task_id']).json()['report']=='UNCHANGED HISTORY'
   assert db.execute('select data from tasks where id=?',(history['task_id'],)).fetchone()[0]==history_bytes
   task=client.get('/api/research/'+gl['task_id']).json();assert task['status']=='waiting_for_input' and task['calls_reserved']==0
   assert client.get('/api/clarifications/'+good['draft_id']+'?version=1').status_code==200
   fresh=client.post('/api/clarifications',json=dict(raw_request='new independent draft',origin='manual',brief=dict(query='new independent draft',sources=['web'],max_source_calls=0)));assert fresh.status_code==201
   assert not s.workers and not a.store.quota_status()
 checks.append('actual lifespan isolates eight corrupt prepared shapes; all bad bytes retained, precise durable error state, zero bad tasks/dispatch')
 checks.append('unrelated completed task byte-identical, legal prepared task recovered waiting, history/read/create APIs remain available')
 checks.append('quarantined exact start retry returns409; current draft shows diagnosis without phantom task link')
 before=c.launch_errors()
 with patch.object(s,'materialize_launch',side_effect=AssertionError('quarantine replay')):
  with TestClient(a.app) as client:assert client.get('/api/clarification-recovery').json()['errors']==before
 checks.append('second actual lifespan never rematerializes quarantined rows; errors unchanged')
 d,p,l=prepared()
 with patch.object(s,'materialize_launch',side_effect=sqlite3.OperationalError('synthetic storage outage')):
  try:
   with TestClient(a.app):pass
   raise AssertionError('storage error swallowed')
  except sqlite3.OperationalError:pass
 assert state(l['launch_id'])[0]=='prepared' and c.launch_errors()==before;checks.append('SQLite operational failure propagates, never misclassified or quarantined')
 # Actual quarantine transaction failure must roll back its diagnostic insertion and state update.
 db.execute('delete from clarification_versions where id=?',(d['draft_id'],));db.execute("CREATE TRIGGER fail_quarantine BEFORE UPDATE OF state ON clarification_outbox WHEN NEW.state='quarantined' BEGIN SELECT RAISE(ABORT,'synthetic quarantine write failure'); END");db.commit()
 try:
  with TestClient(a.app):pass
  raise AssertionError('quarantine database error swallowed')
 except sqlite3.IntegrityError:pass
 assert state(l['launch_id'])[0]=='prepared' and c.launch_errors()==before
 db.execute('DROP TRIGGER fail_quarantine');db.commit()
 with TestClient(a.app) as client:assert client.get('/health').status_code==200 and state(l['launch_id'])[0]=='quarantined'
 checks.append('quarantine SQL failure aborts startup and rolls back error+state atomically; lock released and later recovery succeeds')
from research_service.service import _launch_json
from research_service.clarification import InvalidLaunchRecord
for bad in [object(), memoryview(b'{}')]:
 try:_launch_json(bad,'invalid_launch_json');raise AssertionError('decoder type accepted')
 except InvalidLaunchRecord as exc:assert exc.code=='invalid_launch_json'
with patch('research_service.service.json.loads',side_effect=OSError('system failure')):
 try:_launch_json('{}','invalid_launch_json');raise AssertionError('system failure swallowed')
 except OSError:pass
checks.append('parsing boundary handles malformed BLOB encoding and decoder TypeError only; system OSError propagates')
assert not attempts
result=dict(checks=checks,count=len(checks),network_attempts=attempts,real_model_calls=0,real_source_calls=0,errors=c.launch_errors());Path('work/coding-outbox-quarantine.json').write_text(json.dumps(result,indent=2));db.close();tmp.cleanup();print(len(checks),'outbox quarantine/lifespan groups passed')

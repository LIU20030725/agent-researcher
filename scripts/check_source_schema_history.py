import sys,tempfile,json,hashlib,uuid
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
from research_service.storage import Store
from research_service.service import ResearchService
from research_service.clarification import _json,InvalidLaunchRecord
checks=[]
with tempfile.TemporaryDirectory(dir='work') as tmp:
 st=Store(str(Path(tmp)/'db'));svc=ResearchService(st);c=svc.clarifications
 for remove in [('youtube_backend','patents_backend'),('patents_backend',),()]:
  d=c.create(dict(raw_request='offline fixture',origin='codex_host',brief=dict(query='offline fixture',sources=['youtube'],max_source_calls=0)))
  for k in remove:d['brief'].pop(k)
  d['brief_hash']=hashlib.sha256(_json({k:d[k] for k in ('raw_request','origin','brief','conditions','questions','assumptions')}).encode()).hexdigest()
  st.db.execute('update clarification_drafts set data=? where id=?',(_json(d),d['draft_id']));st.db.execute('update clarification_versions set data=? where id=?',(_json(d),d['draft_id']));st.db.commit()
  old=st.db.execute('select data from clarification_versions where id=?',(d['draft_id'],)).fetchone()[0]
  start=dict(expected_version=1,brief_hash=d['brief_hash'],idempotency_key=uuid.uuid4().hex,basis='clear_original_request',evidence=dict(channel='host_attested',reference='fixture',user_text=d['raw_request']))
  launch=c.consume(d['draft_id'],start);assert launch['brief']==d['brief'];task=svc.materialize_launch(launch['launch_id']);assert task['brief']==d['brief'] and task['calls_reserved']==0;assert st.db.execute('select data from clarification_versions where id=?',(d['draft_id'],)).fetchone()[0]==old
  checks.append('legacy immutable brief absent '+repr(remove)+' consumed/materialized with exact signed field set; no rewrite or dispatch')
 # A changed explicit backend cannot pass equality/hash checks.
 d=c.create(dict(raw_request='offline fixture',origin='codex_host',brief=dict(query='offline fixture',sources=['youtube'],max_source_calls=0)));start.update(brief_hash=d['brief_hash'],idempotency_key=uuid.uuid4().hex);l=c.consume(d['draft_id'],start)
 row=json.loads(st.db.execute('select data from clarification_outbox where id=?',(l['launch_id'],)).fetchone()[0]);row['brief']['youtube_backend']='public';st.db.execute('update clarification_outbox set data=? where id=?',(_json(row),l['launch_id']));st.db.commit()
 try:svc.materialize_launch(l['launch_id']);raise AssertionError('accepted tampering')
 except InvalidLaunchRecord as e:assert str(e)=='immutable_snapshot_mismatch'
 checks.append('explicit changed backend rejected by immutable snapshot check')
 st.db.close()
Path('work/coding-source-schema-history.json').write_text(json.dumps({'checks':checks},indent=2),encoding='utf-8');print(len(checks),'source schema history checks passed')

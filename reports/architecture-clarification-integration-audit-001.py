import json,tempfile,hashlib,socket
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from research_service.storage import Store
from research_service.service import ResearchService
from research_service.clarification import ClarificationStore
files=['service.py','storage.py','app.py','mcp_server.py','clarification.py']
def hashes():return {f:hashlib.sha256((Path('research_service')/f).read_bytes()).hexdigest() for f in files}
before=hashes();observations={}
def service(store):
 s=ResearchService.__new__(ResearchService);s.store=store;s.workers={};s.clarifications=ClarificationStore(store);return s
def launch(s,key):
 d=s.clarifications.create({'raw_request':'离线调研','origin':'codex_host','brief':{'query':'离线调研','sources':['bilibili'],'max_source_calls':0}})
 r={'expected_version':1,'brief_hash':d['brief_hash'],'idempotency_key':key,'basis':'clear_original_request','evidence':{'channel':'host_attested','reference':'synthetic-turn','user_text':'离线调研'}}
 return d,s.clarifications.consume(d['draft_id'],r)
old=socket.socket.connect
socket.socket.connect=lambda *a,**k:(_ for _ in ()).throw(AssertionError('network forbidden'))
try:
 with tempfile.TemporaryDirectory() as tmp:
  a=service(Store(Path(tmp)/'db.sqlite'));b=service(Store(Path(tmp)/'db.sqlite'))
  d,l=launch(a,'race');task=a.materialize_launch(l['launch_id'])
  with ThreadPoolExecutor(max_workers=2) as pool:tokens=list(pool.map(lambda s:s.claim_launch_dispatch(task['task_id']),[a,b]))
  observations['cross_instance_claim_winners']=sum(t is not None for t in tokens)
  prior=a.store.db.total_changes;a.draft_view(d['draft_id']);a.draft_view(d['draft_id'],1)
  observations['draft_get_database_changes']=a.store.db.total_changes-prior
  t=a.store.get(task['task_id']);t['status']='running';a.store.save(t)
  b.store.recover()
  observations['second_instance_recovery_changes_live_running_task']=a.store.get(task['task_id'])['status']
  try:a.store.save(t)
  except Exception as e:observations['first_instance_next_save']=type(e).__name__
  d2,l2=launch(a,'poison')
  # Synthetic corruption fixture only: missing immutable version after prior consume.
  a.store.db.execute('DELETE FROM clarification_versions WHERE id=?',(d2['draft_id'],));a.store.db.commit()
  try:b.recover_prepared_launches()
  except Exception as e:observations['startup_recovery_propagates_bad_row']=type(e).__name__
  a.store.db.close();b.store.db.close()
finally:socket.socket.connect=old
result={'before':before,'after':hashes(),'unfrozen_worktree':True,'observations':observations,'live_calls':0,'limits':'No app import/server/UI; object.__new__ avoids provider credential constructors; no enqueue/run or paid source paths'}
Path('reports/architecture-clarification-integration-audit-001-evidence.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=False,indent=2))

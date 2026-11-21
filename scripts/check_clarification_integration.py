import asyncio,copy,json,os,sys,tempfile,uuid,subprocess,logging
logging.disable(logging.CRITICAL)
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
ROOT=Path.cwd();sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'tests'))
from offline_transport_guard import deny_external_network
TMP=tempfile.TemporaryDirectory(dir=ROOT/'work');os.environ['RESEARCH_DB']=str(Path(TMP.name)/'api.sqlite3')
from research_service.storage import Store
from research_service.service import ResearchService
from research_service.clarification import Conflict
from research_service.local import LocalFiles
from fastapi.testclient import TestClient
import research_service.app as appmod
import research_service.mcp_server as mcpmod
from research_service.clarification import CreateDraft,UpdateDraft,StartDraft
checks=[];attempts=[];dispatch=[]
def ok(name):checks.append(name)
def ev(text='synthetic actual user answer',channel='host_attested'):return dict(channel=channel,reference='fixture-user-turn',user_text=text)
def req():return dict(raw_request='Research offline, open-source only',origin='codex_host',brief=dict(query='fixture',sources=['arxiv'],hard_conditions=['offline'],exclusions=['open-source only'],max_source_calls=0,generate_report=False))
def start(d,key=None,basis='explicit_current_card'):return dict(expected_version=d['version'],brief_hash=d['brief_hash'],idempotency_key=key or uuid.uuid4().hex,basis=basis,evidence=ev(d['raw_request'] if basis=='clear_original_request' else 'Start this saved version'))
def service(name):return ResearchService(Store(str(Path(TMP.name)/(name+'.sqlite3'))))
async def fake_run(self,task_id,**kwargs):dispatch.append(task_id);t=self.store.get(task_id);t['status']='completed';self.store.save(t)
def api_tests():
 with patch.object(ResearchService,'run',fake_run),patch.object(LocalFiles,'read',side_effect=AssertionError('selected file read')):
  with TestClient(appmod.app) as client:
   def post(url,data,code=200):
    r=client.post(url,json=data);assert r.status_code==code,(url,r.status_code,r.text);return r.json()
   d=post('/api/clarifications',{**req(), 'questions':[dict(id='q',text='Scope?',reason='Changes search')],'assumptions':[dict(id='a',text='Only metadata')]},201);url='/api/clarifications/'+d['draft_id'];old=copy.deepcopy(d)
   assert len(appmod.store.list_tasks())==0 and not dispatch;ok('draft create zero tasks / zero dispatch')
   post(url+'/start',start(d),422)
   d=post(url+'/update',dict(expected_version=1,answers=[dict(id='q',evidence=ev('unsure'))]));assert d['status']=='needs_input' and d['questions'][0]['answer']['resolution']=='needs_followup';ok('nonempty answer does not resolve blocker')
   d=post(url+'/update',dict(expected_version=2,answers=[dict(id='q',resolution='resolved',evidence=ev('offline abstract only'))],accept_assumptions=[dict(id='a',resolution='resolved',evidence=ev('Accept metadata'))]));assert d['status']=='ready';ok('actual answer / explicit assumption acceptance ready')
   for data in [dict(expected_version=True),dict(expected_version='3'),dict(expected_version=3,confirmed=True)]:post(url+'/update',data,422)
   post(url+'/update',dict(expected_version=2),409);post(url+'/start',start(old),409);post(url+'/start',{**start(d),'brief_hash':'0'*64},409);ok('strict 422 / stale version and hash 409')
   brief=copy.deepcopy(d['brief']);brief['hard_conditions']=[];post(url+'/update',dict(expected_version=3,brief=brief),422)
   brief=copy.deepcopy(d['brief']);brief['outline']=['Scope','Evidence gaps'];cid=d['conditions'][0]['id'];d=post(url+'/update',dict(expected_version=3,brief=brief,condition_patches=[dict(operation='replace',condition_id=cid,text='offline inference',evidence=ev('Allow online training, offline inference'))]));assert d['conditions'][0]['id']==cid and d['conditions'][0]['original_text']=='offline';assert d['version_diff']['changes'];assert client.get(url+'?version=1').json()==old;ok('stable condition ID / original text / immutable history / outline diff')
   def bridge(path,data=None):
    r=client.get(path) if data is None else client.post(path,json=data);r.raise_for_status();return r.json()
   with patch.object(mcpmod,'request',bridge):
    assert mcpmod.get_clarification_draft(d['draft_id'])==d
    md=mcpmod.create_clarification_draft(CreateDraft.model_validate(req()));md=mcpmod.update_clarification_draft(md['draft_id'],UpdateDraft(expected_version=1));mt=mcpmod.start_confirmed_research(md['draft_id'],StartDraft.model_validate(start(md)));assert mt['clarification']['draft_version']==2
    for invalid in [d['draft_id']+'/start',d['draft_id']+'?version=1']:
     try:mcpmod.get_clarification_draft(invalid);raise AssertionError('path accepted')
     except ValueError:pass
   ok('MCP typed create/get/update/start route parity / ID boundary')
   payload=start(d);a=post(url+'/start',payload,202);b=post(url+'/start',payload,202);assert a['task_id']==b['task_id'];assert dispatch.count(a['task_id'])==1;assert not b['new_dispatch_claim'];assert b['clarification']['card_snapshot']['brief']==d['brief'];post(url+'/start',{**payload,'idempotency_key':'different'},409);post(url+'/start',{**payload,'evidence':ev('changed')},409);post(url+'/update',dict(expected_version=4),409);assert client.get(url).json()['task_id']==a['task_id'];ok('same key double submit one dispatch / changed key or evidence conflict / consumed locked')
   clear=post('/api/clarifications',req(),201);c=post('/api/clarifications/'+clear['draft_id']+'/start',start(clear,basis='clear_original_request'),202);assert c['clarification']['authorization']['channel']=='host_attested';ok('clear original V1 starts without extra confirmation')
   ui=post('/api/clarifications',{**req(),'origin':'manual'},201);payload=start(ui);payload['evidence']=ev('Clicked exact card','direct_ui');c=post('/api/clarifications/'+ui['draft_id']+'/start',payload,202);assert c['clarification']['card_snapshot']['origin']=='manual' and c['clarification']['authorization']['channel']=='direct_ui';ok('manual/direct_ui distinct from host_attested')
   for value in [True,'0',-1]:post('/api/clarifications',{**req(),'brief':{**req()['brief'],'max_source_calls':value}},422)
   assert client.get('/api/clarifications/not-an-id').status_code==422;assert client.get(url+'?version=0').status_code==422;assert client.get(url+'?version=99').status_code==404;ok('API schema and history missing boundaries')
   local=post('/api/clarifications',{**req(),'brief':{**req()['brief'],'sources':['local'],'local_files':['C:/definitely-never-read-fixture.txt']}},201);post('/api/clarifications/'+local['draft_id']+'/update',dict(expected_version=1));assert not appmod.store.quota_status();ok('local file draft zero content read / zero quota')
async def annotations():
 tools=await mcpmod.mcp.list_tools();by={t.name:t for t in tools};assert len(by)==13
 for n in ['create_clarification_draft','update_clarification_draft']:
  a=by[n].annotations;assert not a.readOnlyHint and not a.idempotentHint and not a.openWorldHint and not a.destructiveHint
 a=by['get_clarification_draft'].annotations;assert a.readOnlyHint and a.idempotentHint and not a.openWorldHint
 a=by['start_confirmed_research'].annotations;assert not a.readOnlyHint and a.idempotentHint and a.openWorldHint
 for n,arg in [('create_clarification_draft','draft'),('update_clarification_draft','update'),('start_confirmed_research','start')]:assert arg in by[n].inputSchema['properties']
 ok('13 tools / typed nested schemas / accurate mutation annotations')
 with patch.object(mcpmod,'request',side_effect=AssertionError('invalid MCP input reached HTTP')):
  for name,args in [('get_clarification_draft',dict(draft_id='a'*32,version=True)),('create_clarification_draft',dict(draft={**req(),'forged':True})),('update_clarification_draft',dict(draft_id='a'*32,update=dict(expected_version=True)))]:
   try:await mcpmod.mcp.call_tool(name,args);raise AssertionError('invalid MCP input accepted')
   except Exception as exc:assert 'validation' in str(exc).lower(),str(exc)
 ok('actual MCP tool validation rejects bool version / bool expected_version / extra fields before HTTP')

def crash_tests():
 for mode in ['prepared','materialized','claimed']:
  s=service(mode);d=s.clarifications.create(req());p=start(d);launch=s.clarifications.consume(d['draft_id'],p)
  if mode!='prepared':s.materialize_launch(launch['launch_id'])
  if mode=='claimed':assert s.claim_launch_dispatch(launch['task_id'])
  s.recover_prepared_launches();s.store.recover();t=s.store.get(launch['task_id']);assert t['status']=='waiting_for_input';assert not s.claim_launch_dispatch(t['task_id']);assert s.start_draft(d['draft_id'],p)['task_id']==t['task_id'];assert len(s.store.list_tasks())==1 and not s.workers;s.store.db.close();ok('crash '+mode+' recovery fixed ID / no replay')
 s=service('rollback');d=s.clarifications.create(req());l=s.clarifications.consume(d['draft_id'],start(d))
 with patch.object(s.clarifications,'mark_materialized_in_transaction',side_effect=RuntimeError('crash before ack')):
  try:s.materialize_launch(l['launch_id']);raise AssertionError('missing crash')
  except RuntimeError:pass
 assert not s.store.list_tasks() and len(s.clarifications.pending_launches())==1;s.materialize_launch(l['launch_id']);assert len(s.store.list_tasks())==1 and not s.clarifications.pending_launches();s.store.db.close();ok('task insert and ack rollback atomically')
 s=service('multiconsumer');other=ResearchService(Store(str(Path(TMP.name)/'multiconsumer.sqlite3')));d=s.clarifications.create(req());l=s.clarifications.consume(d['draft_id'],start(d))
 with ThreadPoolExecutor(2) as pool:rows=list(pool.map(lambda x:x.materialize_launch(l['launch_id']),[s,other]));claims=list(pool.map(lambda x:x.claim_launch_dispatch(l['task_id']),[s,other]))
 assert {x['task_id'] for x in rows}=={l['task_id']} and sum(bool(x) for x in claims)==1 and len(s.store.list_tasks())==1;s.store.db.close();other.store.db.close();ok('two SQLite consumers one task and one durable dispatch claim')
 s=service('enqueuefailure');d=s.clarifications.create(req());p=start(d)
 with patch('research_service.service.asyncio.create_task',side_effect=RuntimeError('queue unavailable')):t=s.start_draft(d['draft_id'],p)
 assert t['status']=='waiting_for_input' and t['clarification']['dispatch_state']=='enqueue_failed';assert not s.start_draft(d['draft_id'],p)['new_dispatch_claim'];s.store.db.close();ok('enqueue failure retained / exact retry no new dispatch')
async def cancellation_test():
 s=service('cancelguard');d=s.clarifications.create(req());l=s.clarifications.consume(d['draft_id'],start(d));s.materialize_launch(l['launch_id']);token=s.claim_launch_dispatch(l['task_id']);t=s.store.get(l['task_id']);t['status']='cancelled';s.store.save(t)
 with patch.object(s,'invoke',side_effect=AssertionError('must not execute')):await s.run(t['task_id'],dispatch_claim=token)
 assert s.store.get(t['task_id'])['status']=='cancelled';s.store.db.close();ok('cancelled-before-run durable claim cannot execute')
def ownership_test():
 from research_service.ownership import ServiceOwnership
 s=service('owned');t=s.store.create(req()['brief']);t['status']='running';s.store.save(t);before=s.store.get(t['task_id'])
 code="from research_service.ownership import ServiceOwnership; import sys; owner=ServiceOwnership(sys.argv[1]); owner.__enter__(); print('acquired'); owner.__exit__(None,None,None)"
 with ServiceOwnership(s.store.path):
  result=subprocess.run([sys.executable,'-c',code,s.store.path],capture_output=True,text=True)
  assert result.returncode!=0 and 'startup refused before recovery' in result.stderr
  assert s.store.get(t['task_id'])==before
  with ServiceOwnership(str(Path(TMP.name)/'other.sqlite3')):pass
 result=subprocess.run([sys.executable,'-c',code,s.store.path],capture_output=True,text=True);assert result.returncode==0,result.stderr
 s.store.db.close();ok('process owner refuses same DB / active task unchanged / independent DB allowed / release reacquires')
 # Exercise actual lifespan ordering with recovery spies; failure must happen first.
 with ServiceOwnership(appmod.store.path),patch.object(appmod.service,'recover_prepared_launches',side_effect=AssertionError('recovery must not run')),patch.object(appmod.store,'recover',side_effect=AssertionError('recovery must not run')):
  try:
   with TestClient(appmod.app):pass
   raise AssertionError('second owner accepted')
  except RuntimeError as exc:assert 'startup refused before recovery' in str(exc)
 ok('actual lifespan rejects second owner before either recovery function')

with deny_external_network(attempts):api_tests();asyncio.run(annotations());crash_tests();asyncio.run(cancellation_test());ownership_test()
assert not attempts
appmod.store.db.close();TMP.cleanup();Path('work/coding-clarification-backend-evidence.json').write_text(json.dumps(dict(checks=checks,count=len(checks),network_attempts=attempts,dispatch='fake worker for API starts; actual pre-run cancellation guard',pass_=True),indent=2));print(f'{len(checks)} backend integration checks passed')

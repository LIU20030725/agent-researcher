import asyncio,json,os,sys,tempfile,copy
from pathlib import Path
from unittest.mock import patch
ROOT=Path.cwd();sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
from offline_transport_guard import deny_external_network
from research_service.storage import Store
from research_service.service import ResearchService
from research_service.models import ResearchBrief
from research_service.clarification import InvalidDraft
from research_service.arxiv import build_query
from research_service.bilibili import SourceError
checks=[];attempts=[]
def evidence():return dict(channel='host_attested',reference='synthetic-turn',user_text='Start this card')
def request(query,sources=['arxiv'],specific=True):
 raw='Preserve the entire original detailed research request and every hard condition: offline only.'
 return dict(raw_request=raw,origin='codex_host',brief=dict(query=raw if specific else query,hard_conditions=['offline only'],sources=sources,source_queries={'arxiv':query} if specific else {},max_source_calls=0))
def start(d):return dict(expected_version=d['version'],brief_hash=d['brief_hash'],idempotency_key='key-'+d['draft_id'],basis='explicit_current_card',evidence=evidence())
async def main():
 with tempfile.TemporaryDirectory(dir=ROOT/'work') as tmp:
  store=Store(str(Path(tmp)/'db'));service=ResearchService(store)
  cases=[(' '.join('term'+str(i) for i in range(16)),False),(' '.join('term'+str(i) for i in range(12)),True),('a'*41,False),('a'*40,True),('中'*13,False),('中'*12,True),('!!!',False),('graph neural retrieval',True)]
  for query,valid in cases:
   r=request(query);d=service.clarifications.create(r);assert d['execution_validation']['valid']==valid;assert d['brief']['source_queries']['arxiv']==query and d['raw_request']==r['raw_request'] and d['brief']['hard_conditions']==r['brief']['hard_conditions']
   if not valid:
    assert d['status']=='needs_input' and 'arxiv_query_invalid' in d['blockers']
    before=store.db.execute('select data from clarification_drafts where id=?',(d['draft_id'],)).fetchone()[0]
    try:service.start_draft(d['draft_id'],start(d));raise AssertionError('invalid started')
    except InvalidDraft:pass
    assert store.db.execute('select data from clarification_drafts where id=?',(d['draft_id'],)).fetchone()[0]==before
  checks.append('8 exact parser boundary cases / no truncation / full request and hard conditions preserved')
  assert not store.list_tasks() and store.db.execute('select count(*) from clarification_outbox').fetchone()[0]==0 and not store.quota_status();checks.append('invalid starts create no tasks outbox quotas or workers')
  fallback=service.clarifications.create(request(' '.join(['many']*16),specific=False));assert not fallback['execution_validation']['valid'];ignored=service.clarifications.create(request(' '.join(['many']*16),sources=['web']));assert ignored['status']=='ready';checks.append('effective source query fallback matches executor; unselected arxiv not blocked')
  legacy=service.clarifications.create(request(' '.join(['long']*16)));legacy['status']='ready';legacy['blockers']=[];legacy.pop('execution_validation')
  encoded=json.dumps(legacy)
  store.db.execute('update clarification_drafts set data=? where id=?',(encoded,legacy['draft_id']));store.db.execute('update clarification_versions set data=? where id=?',(encoded,legacy['draft_id']));store.db.commit()
  view=service.draft_view(legacy['draft_id']);assert view['status']=='needs_input' and view['stored_status']=='ready' and not view['execution_validation']['valid'];assert store.db.execute('select data from clarification_drafts where id=?',(legacy['draft_id'],)).fetchone()[0]==encoded
  try:service.start_draft(legacy['draft_id'],start(legacy));raise AssertionError('legacy bypass')
  except InvalidDraft:pass
  checks.append('legacy invalid ready draft diagnosed read-only and revalidated before consume')
  brief=copy.deepcopy(legacy['brief']);brief['source_queries']['arxiv']='offline inference'
  fixed=service.clarifications.update(legacy['draft_id'],dict(expected_version=1,brief=brief));assert fixed['status']=='ready' and fixed['version']==2 and fixed['raw_request']==legacy['raw_request'];assert service.clarifications.read(legacy['draft_id'],1)==legacy;checks.append('legacy correction new version preserves original immutable snapshot')
  l=service.clarifications.consume(fixed['draft_id'],start(fixed));assert l['brief']['source_queries']['arxiv']=='offline inference';checks.append('corrected version can consume without platform execution')
  t=store.create(ResearchBrief(**request(' '.join(['bad']*16))['brief']).model_dump());await service.run(t['task_id']);t=store.get(t['task_id']);assert t['source_runs'][0]['status']=='failed' and t['calls_reserved']==0;checks.append('legacy direct run retains honest failed status with zero reservations')
  store.db.close()
with deny_external_network(attempts):asyncio.run(main())
assert not attempts
result=dict(checks=checks,count=len(checks),network_attempts=attempts,real_model_calls=0,real_source_calls=0);Path('work/coding-arxiv-preflight.json').write_text(json.dumps(result,indent=2));print(len(checks),'arxiv preflight contract groups passed')

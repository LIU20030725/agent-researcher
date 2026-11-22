import os,sys,json,copy,asyncio,tempfile,hashlib,logging
from pathlib import Path
from unittest.mock import patch
sys.path[:0]=[str(Path.cwd()),str(Path.cwd()/'tests')];logging.disable(logging.CRITICAL)
import httpx
from pydantic import ValidationError
from offline_transport_guard import deny_external_network
from research_service.models import ResearchBrief,Revision,Resume
from research_service.host_discovery import HostDiscovery,markdown_provenance
from research_service.clarification import _json,InvalidDraft
from research_service.service import ResearchService
from research_service.storage import Store
from research_service.gptr import safe_source_payload
from research_service import mcp_server
A='https://example.com/a';B='https://example.com/b';C='https://example.com/c';marker='UNTRUSTED_HOST_SNIPPET_NOT_BODY'
checks=[];attempts=[]
def record():
 def candidate(id,rank,url,selected=True):return dict(result_id=id,rank=rank,url=url,title='host title',snippet=marker,selected=selected,selection_reason='Selected for task scope' if selected else 'Outside chosen scope')
 return dict(schema_version=1,host='codex',trust='host_attested',runs=[dict(run_id='r1',query='actual fixture search',observed_at='2026-11-22T16:30:00+08:00',tool_name='fixture.search',call_reference=None,reference_kind='unavailable',outcome='results',results=[candidate('c1',1,A),candidate('c2',2,B),candidate('c3',3,C,False)],returned_count=3,omitted_count=0),dict(run_id='r2',query='second observed fixture search',observed_at='2026-11-22T16:31:00+08:00',tool_name='fixture.search',call_reference='honest context label',reference_kind='contextual',outcome='results',results=[candidate('c4',1,A)],returned_count=1,omitted_count=0)],accounting=dict(host_tool_calls_observed=2,underlying_provider_requests=None,non_token_fee_status='unknown'))
def brief(**kw):return dict(query='Read selected public sources',sources=['web'],source_urls=[A,B],discovery_mode='host_discovered',host_discovery=record(),max_source_calls=2,**kw)
def rejected(value):
 try:ResearchBrief.model_validate(value);raise AssertionError('accepted invalid discovery')
 except ValidationError:pass
rejected(dict(brief(),host_discover={}))
for change in [lambda b:b['host_discovery']['runs'].append(copy.deepcopy(b['host_discovery']['runs'][0])),lambda b:b['host_discovery']['runs'][0].update(results=b['host_discovery']['runs'][0]['results']*4),lambda b:b['host_discovery']['accounting'].update(underlying_provider_requests='unknown')]:
 b=brief();change(b);rejected(b)
checks.append('top-level typo, host run/candidate bounds and unknown HTTP string rejected')
valid=ResearchBrief.model_validate(brief());assert valid.host_discovery.accounting.underlying_provider_requests is None
for change in [lambda b:b.pop('host_discovery'),lambda b:b.update(source_urls=[C]),lambda b:b.update(sources=['arxiv']),lambda b:b.update(query_domains=['other.com']),lambda b:b['host_discovery'].update(headers={'Cookie':'secret'}),lambda b:b['host_discovery']['runs'][0]['results'][0].update(selected='yes'),lambda b:b['host_discovery']['runs'][0]['results'][0].update(url='http://127.0.0.1/private'),lambda b:b['host_discovery']['runs'][0]['results'][0].update(url=A+'?access_token=secret'),lambda b:b['host_discovery']['runs'][0].update(query='Cookie: secret'),lambda b:b['host_discovery']['runs'][0]['results'][0].update(snippet='x'*1001),lambda b:b['host_discovery'].update(trust='receipt_available'),lambda b:b['host_discovery']['accounting'].update(non_token_fee_status='verified_no_incremental'),lambda b:b['host_discovery']['runs'][0].update(outcome='failed'),lambda b:b['host_discovery']['runs'][0].update(outcome='unknown'),lambda b:b['host_discovery']['runs'][1]['results'][0].update(result_id='c1'),lambda b:b['host_discovery']['accounting'].update(host_tool_calls_observed=1),lambda b:b['host_discovery']['runs'][0].update(observed_at='2026-11-22T00:00:00'),lambda b:b['host_discovery']['runs'][0].update(omitted_count=4)]:
 b=brief();change(b);rejected(b)
checks.append('18 strict schema/relation negatives: extra fields, sizes, URLs, credentials, types, selected-set/domain, duplicate IDs, counts, timestamps, receipts and failed/unknown selection')
b=brief();b['host_discovery']['trust']='receipt_available'
for r in b['host_discovery']['runs']:r.update(reference_kind='tool_call',call_reference='declared_tool_reference')
b['host_discovery']['accounting'].update(non_token_fee_status='verified_no_incremental',fee_basis_reference='declared basis, not server verified');assert ResearchBrief.model_validate(b).host_discovery.trust=='receipt_available';checks.append('declared receipt/fee basis accepted only as metadata, never authenticated or a dispatch trigger')
async def main():
 for name,args in [('create_research',{'query':'fixture','host_discover':{}}),('revise_research',{'task_id':'a'*32,'hard_conditions':[],'host_discovery':record()}),('resume_research',{'task_id':'a'*32,'host_discovery':record()})]:
  with patch.object(mcp_server,'request',return_value={}) as dispatch:
   try:await mcp_server.mcp.call_tool(name,args);raise AssertionError('MCP ignored unknown field')
   except Exception as exc:assert 'extra_forbidden' in str(exc),str(exc)
   assert dispatch.call_count==0
 checks.append('actual FastMCP mutation validation rejects typo/create and unsupported incremental provenance before dispatch')
 with tempfile.TemporaryDirectory(dir='work') as tmp:
  st=Store(str(Path(tmp)/'db'));svc=ResearchService(st);calls=[]
  async def handler(req):
   running=next(json.loads(row[0]) for row in st.db.execute("select data from tasks where json_extract(data,'$.status')='running'"));run=running['source_runs'][-1];assert run['status']=='running' and run['requested_url']==str(req.url) and run['discovery_result_ids'];calls.append(str(req.url))
   if str(req.url)==B:return httpx.Response(503)
   return httpx.Response(200,text='<html><title>FETCHED title</title><body>FETCHED BODY</body></html>',headers={'content-type':'text/html'})
  async def single(url,**kw):
   async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:r=await client.get(url)
   return r.status_code,dict(r.headers),r.content
  async def forbidden(*a,**kw):raise AssertionError('host/plugin search or model forbidden')
  svc.web._single=single;svc.web.search=forbidden;svc.tavily.search=forbidden;svc.tavily.preflight=forbidden
  t=st.create(valid.model_dump());await svc.run(t['task_id']);t=st.get(t['task_id']);assert calls==[A,B] and t['calls_reserved']==2;assert t['host_discovery_reads'][0]['discovery_result_ids']==['c1','c4'];assert [e['status'] for e in t['host_discovery_reads']]==['success','failed'];assert t['source_runs'][1]['discovery_result_ids']==['c2'];assert t['documents'][0]['discovery_result_ids']==['c1','c4'] and t['documents'][0]['evidence_ids'];assert t['host_discovery_reads'][0]['evidence_ids']==t['documents'][0]['evidence_ids'];assert marker not in json.dumps(t['evidence']) and marker not in json.dumps(safe_source_payload(t));assert 'host_discovery' not in json.dumps(safe_source_payload(t));checks.append('actual worker: duplicate discovery A one fetch retains both IDs; B failure links candidate; persisted before HTTP, docs/evidence link only fetched content; no host snippet/model payload leakage')
  old=copy.deepcopy(t);md=markdown_provenance(t);assert markdown_provenance(dict(t,url_ingestion=None));assert 'fixture.search' in md and marker not in md and 'not authenticated' in md
  from research_service.models import Revision
  t=svc.revise(t['task_id'],Revision(hard_conditions=['new condition']));assert t['revisions'][0]['brief']['host_discovery']==old['brief']['host_discovery'] and t['revisions'][0]['host_discovery_reads']==old['host_discovery_reads'];checks.append('condition revision preserves immutable declared discovery and per-URL read snapshots; Markdown omits snippets and labels declaration')
  n=len(calls);zero=brief();zero['max_source_calls']=0;z=st.create(ResearchBrief.model_validate(zero).model_dump());await svc.run(z['task_id']);z=st.get(z['task_id']);assert len(calls)==n and z['calls_reserved']==0 and all(e['status']=='pending' for e in z['host_discovery_reads']);checks.append('zero plugin budget: host declaration preserved, all selected reads pending, zero requests')
  # New unrelated explicit URL remains supported without inventing new host provenance.
  async def single_plain(url,**kw):calls.append(url);return 200,{'content-type':'text/html'},b'<html><title>new</title><body>FETCHED C</body></html>'
  svc.web._single=single_plain;t=svc.revise(t['task_id'],Revision(hard_conditions=[],additional_source_urls=[C],additional_source_calls=1));await svc.workers[t['task_id']];t=st.get(t['task_id']);assert calls[-1]==C and t['brief']['host_discovery']==old['brief']['host_discovery'];assert not next(d for d in t['documents'] if d['url']==C).get('discovery_result_ids');checks.append('plain additional_source_urls remains usable, keeps old chain, never labels new C as host-discovered')
  # Draft version/hash must contain metadata and reject its omission.
  d=svc.clarifications.create(dict(raw_request='Read selected public sources',origin='codex_host',brief=brief()));assert d['status']=='ready';oldhash=d['brief_hash'];changed=copy.deepcopy(d['brief']);changed['host_discovery']['runs'][0]['results'][0]['selection_reason']='Updated actual selection rationale';d2=svc.clarifications.update(d['draft_id'],dict(expected_version=1,brief=changed));assert d2['brief_hash']!=oldhash and svc.clarifications.read(d['draft_id'],1)['brief_hash']==oldhash
  stripped=copy.deepcopy(changed);stripped.pop('host_discovery');stripped.pop('discovery_mode')
  try:svc.clarifications.update(d['draft_id'],dict(expected_version=2,brief=stripped));raise AssertionError('erased provenance')
  except InvalidDraft:pass
  checks.append('draft hash/version binds discovery rationale; prior version unchanged; full brief omission cannot silently erase chain')
  # Legacy signed field set without either new field stays identical through consume/materialize.
  d=svc.clarifications.create(dict(raw_request='legacy fixture',origin='codex_host',brief=dict(query='legacy fixture',sources=['web'],max_source_calls=0)))
  for k in ['discovery_mode','host_discovery']:d['brief'].pop(k)
  d['brief_hash']=hashlib.sha256(_json({k:d[k] for k in ('raw_request','origin','brief','conditions','questions','assumptions')}).encode()).hexdigest();st.db.execute('update clarification_drafts set data=? where id=?',(_json(d),d['draft_id']));st.db.execute('update clarification_versions set data=? where id=?',(_json(d),d['draft_id']));st.db.commit()
  request=dict(expected_version=1,brief_hash=d['brief_hash'],idempotency_key='legacy-start',basis='clear_original_request',evidence=dict(channel='host_attested',reference='fixture',user_text=d['raw_request']));launch=svc.clarifications.consume(d['draft_id'],request);legacy=svc.materialize_launch(launch['launch_id']);assert legacy['brief']==d['brief'];checks.append('old signed drafts missing new defaults consume/materialize with exact signed field set; zero dispatch')
  saved=st.get(t['task_id']);st.db.close();st=Store(str(Path(tmp)/'db'));assert st.get(t['task_id'])==saved;st.db.close();checks.append('complete chain/read results survive DB reopen unchanged')
with deny_external_network(attempts):
 asyncio.run(main())
 for model,payload in [(Revision,dict(hard_conditions=[],host_discovery=record())),(Resume,dict(additional_source_calls=1,discovery_mode='host_discovered',host_discovery=record()))]:
  try:model.model_validate(payload);raise AssertionError('incremental chain silently accepted')
  except ValidationError:pass
 with patch.object(mcp_server,'request',side_effect=lambda p,d:d):
  payload=mcp_server.create_research('fixture',sources=['web'],source_urls=[A,B],discovery_mode='host_discovered',host_discovery=HostDiscovery.model_validate(record()));assert payload['host_discovery']['accounting']['underlying_provider_requests'] is None
 checks.append('MCP forwards typed full declaration; unsupported incremental discovery fields explicitly rejected')
 task={'brief':brief()};task['brief']['host_discovery']['runs'][0]['query']='untrusted ``` and `````` fence';md=markdown_provenance(task);assert '\n```````json\n' in md and md.endswith('\n```````\n');checks.append('Markdown dynamic fence exceeds all untrusted backtick runs')
assert not attempts
Path('work/coding-host-discovery.json').write_text(json.dumps({'checks':checks,'count':len(checks),'network_attempts':attempts,'real_source_calls':0,'real_model_calls':0},indent=2),encoding='utf-8');Path('work/coding-host-discovery-fixture.json').write_text(json.dumps({'brief':brief()},ensure_ascii=False),encoding='utf-8');print(len(checks),'host discovery groups passed')

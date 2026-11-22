"""No service or MCP subprocess: actual FastMCP validation -> ASGI TestClient only."""
import asyncio,copy,hashlib,html,importlib.util,io,json,os,sys,zipfile,subprocess,traceback
from pathlib import Path
from unittest.mock import patch
import httpx
from fastapi.testclient import TestClient
from offline_transport_guard import deny_external_network
from host_provenance_fixtures_066 import brief,A,B
ROOT=Path(__file__).resolve().parents[1];SNAP=ROOT/'tests/clarification-066-snapshot';RUN=ROOT/'tests/clarification-067-inprocess';RUN.mkdir(exist_ok=True)
for k in list(os.environ):
 if any(x in k for x in ['API_KEY','ACCESS_TOKEN','PROXY','MODEL_CONFIG','LOCAL_ROOTS']):os.environ.pop(k,None)
db=RUN/'isolated.sqlite'
if db.exists():db.unlink()
# Legacy packages load under separate Python module names, no subprocess/service startup.
seeds=[]
for freeze in ['48185c8','5cc203d','ca63646']:
 folder=RUN/freeze;folder.mkdir(exist_ok=True)
 with zipfile.ZipFile(io.BytesIO(subprocess.check_output(['git','archive','--format=zip',freeze,'research_service'],cwd=ROOT))) as z:z.extractall(folder)
 alias='legacy_'+freeze;spec=importlib.util.spec_from_file_location(alias,folder/'research_service/__init__.py',submodule_search_locations=[str(folder/'research_service')]);pkg=importlib.util.module_from_spec(spec);sys.modules[alias]=pkg;spec.loader.exec_module(pkg)
 storage=__import__(alias+'.storage',fromlist=['Store']);clar=__import__(alias+'.clarification',fromlist=['ClarificationStore']);s=storage.Store(str(db));c=clar.ClarificationStore(s)
 for prepared in [False,True]:
  raw='Offline legacy zero budget';d=c.create(dict(raw_request=raw,origin='codex_host',brief=dict(query='legacy offline',sources=['web'],source_urls=[A],max_source_calls=0,generate_report=False)))
  item=dict(freeze=freeze,draft=d,immutable=s.db.execute('select data from clarification_versions where id=? and version=1',(d['draft_id'],)).fetchone()[0]);assert 'host_discovery' not in d['brief']
  if prepared:item['launch']=c.consume(d['draft_id'],dict(expected_version=1,brief_hash=d['brief_hash'],idempotency_key=freeze,basis='clear_original_request',evidence=dict(channel='host_attested',reference='synthetic',user_text=raw)))
  seeds.append(item)
 s.db.close()
os.environ['RESEARCH_DB']=str(db);sys.path.insert(0,str(SNAP))
from research_service import app as m,mcp_server as mc
checks=[];obs={};attempts=[];api=[]
async def forbidden(*a,**kw):raise AssertionError('No network/model expected in zero-budget checks')
m.service.web._single=forbidden
import research_service.service as sm
sm.synthesize=forbidden

def check(name,fn):
 try:fn();checks.append(dict(name=name,status='pass'))
 except Exception as e:checks.append(dict(name=name,status='fail',error=str(e),traceback=traceback.format_exc()))
with deny_external_network(attempts),TestClient(m.app,base_url='http://testserver') as client:
 def request(path,data=None):
  api.append(dict(path=path,method='POST' if data is not None else 'GET'));r=client.post(path,json=data) if data is not None else client.get(path);r.raise_for_status();return r.json()
 def legacy():
  for item in seeds:
   d=item['draft'];current=request('/api/clarifications/'+d['draft_id']);assert current['brief_hash']==d['brief_hash'] and current['brief']==d['brief']
   if item.get('launch'):t=request('/api/research/'+item['launch']['task_id']);assert current['launch_state']=='materialized'
   else:
    start=dict(expected_version=1,brief_hash=d['brief_hash'],idempotency_key='ready-'+d['draft_id'],basis='clear_original_request',evidence=dict(channel='host_attested',reference='synthetic',user_text=d['raw_request']))
    first=request('/api/clarifications/'+d['draft_id']+'/start',start);second=request('/api/clarifications/'+d['draft_id']+'/start',start);assert first['task_id']==second['task_id'];t=request('/api/research/'+first['task_id'])
   assert t['brief']==d['brief'] and t['calls_reserved']==0 and 'host_discovery' not in t['brief'];assert m.store.db.execute('select data from clarification_versions where id=? and version=1',(d['draft_id'],)).fetchone()[0]==item['immutable']
  obs['legacy']='6 real archived ready/prepared records across48185c8,5cc203d,ca63646; signed fieldset/hash/immutable rows retained; new ASGI lifespan recovery no source dispatch.'
 check('HD12 three old signed schemas ready start prepared recovery exact immutable rows',legacy)
 async def mcp_checks():
  async def call(name,args,invalid=False):
   before=len(api)
   try:r=await mc.mcp.call_tool(name,args)
   except Exception:
    assert invalid;assert len(api)==before;return None
   if invalid:raise AssertionError('extra arguments accepted: '+name)
   return json.loads(next(x.text for x in r if getattr(x,'type',None)=='text'))
  with patch.object(mc,'request',request):
   t=await call('create_research',brief([A],0));assert t['brief']['host_discovery']==m.store.get(t['task_id'])['brief']['host_discovery']
   d=await call('create_clarification_draft',dict(draft=dict(raw_request='Read URLs offline.',origin='codex_host',brief=dict(brief([A],0),hard_conditions=[]))))
   start=dict(expected_version=d['version'],brief_hash=d['brief_hash'],idempotency_key='mcp-start',basis='explicit_current_card',evidence=dict(channel='host_attested',reference='synthetic',user_text='explicit fixture approval'))
   args={'create_research':brief([A],0),'revise_research':dict(task_id=t['task_id'],hard_conditions=[]),'resume_research':dict(task_id=t['task_id'],additional_source_calls=1),'create_clarification_draft':dict(draft=dict(raw_request='Read URLs offline.',origin='codex_host',brief=dict(brief([A],0),hard_conditions=[]))),'update_clarification_draft':dict(draft_id=d['draft_id'],update=dict(expected_version=1,brief=d['brief'])),'start_confirmed_research':dict(draft_id=d['draft_id'],start=start)}
   for name,value in args.items():
    tool=mc.mcp._tool_manager.get_tool(name);assert tool.parameters.get('additionalProperties') is False
    await call(name,dict(value,unsupported_top=True),True)
   bad=brief([A],0);bad['host_discovery']['runs'][0]['results'][0]['extra']='no';await call('create_research',bad,True)
   await call('revise_research',dict(task_id=t['task_id'],hard_conditions=[],host_discovery=brief()['host_discovery']),True)
   out=await call('export_results',dict(task_id=t['task_id']));assert out['brief']['host_discovery']==t['brief']['host_discovery']
   obs['mcp']=dict(six_mutation_schemas_extra_forbid=True,nested_rejected_before_bridge=True,provenance_create_export=True,transport='FastMCP.call_tool -> patched request bridge -> actual ASGI TestClient; NOT stdio subprocess')
 check('HD15 FastMCP actual argument models six top boundaries nested extras no ASGI dispatch',lambda:asyncio.run(mcp_checks()))
d=dict(iteration=67,freeze='f4dbcbb',checks=checks,observations=obs,api_bridge_calls=api,network_attempts=attempts,model_calls=0,limits=['Automatic approval rejected generating prior subprocess integration harness, reason only blocked by policy. Command never ran; no split/retry.','This replacement uses in-process aliased old packages and ASGI TestClient; no new server or MCP subprocess. Actual FastMCP validation tested, stdio transport remains unexecuted for this freeze.','HD16 UI separately executed. No real host discovery/billing/source/model.'])
s=json.dumps(d,ensure_ascii=False,indent=2);(ROOT/'reports/testing-067-evidence.json').write_text(s,encoding='utf-8');(ROOT/'reports/testing-067.html').write_text('<!doctype html><meta charset="utf-8"><h1>067 宿主来源链旧签名与FastMCP参数验证</h1><p>固定f4dbcbb，复现 python tests/testing_host_inprocess_067.py。无服务子进程；FastMCP实际参数模型经请求桥接ASGI，不是stdio验收。生成先前子进程测试脚本的命令被自动审批以blocked by policy拒绝，无具体理由；未拆分重试。</p><pre>'+html.escape(s)+'</pre>',encoding='utf-8');(ROOT/'coordination/testing-status.json').write_text(s,encoding='utf-8');sys.stdout.reconfigure(encoding='utf-8');print(json.dumps(checks,ensure_ascii=False,indent=2))

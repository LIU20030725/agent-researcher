"""Minimal fixed snapshot reproduction: selected URL additions via revision/resume."""
import asyncio,hashlib,html,io,json,os,sqlite3,subprocess,sys,zipfile
from pathlib import Path
import httpx
from offline_transport_guard import deny_external_network
ROOT=Path(__file__).resolve().parents[1];SNAP=ROOT/'tests/clarification-059-snapshot';SNAP.mkdir(exist_ok=True)
with zipfile.ZipFile(io.BytesIO(subprocess.check_output(['git','archive','--format=zip','1a1fafa','research_service'],cwd=ROOT))) as z:z.extractall(SNAP)
p=SNAP/'upstream/gpt_researcher/scraper/utils.py';p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(subprocess.check_output(['git','-C','upstream','show','ddd4db36208d9c8e49f3b2436efda97baecb5433:gpt_researcher/scraper/utils.py'],cwd=ROOT))
for k in list(os.environ):
 if any(x in k for x in ['API_KEY','ACCESS_TOKEN','PROXY','MODEL_CONFIG','LOCAL_ROOTS']):os.environ.pop(k,None)
db=SNAP/'isolated.sqlite'
if db.exists():db.unlink()
os.environ['RESEARCH_DB']=str(db);sys.path.insert(0,str(SNAP))
from research_service import app as m
from research_service.models import Revision,Resume
A='https://example.com/old-a';B='https://example.com/new-b';calls=[];obs={};attempts=[];hanging=False;entered=None
async def upstream(req):
 global entered
 with sqlite3.connect(db) as c:tasks=[json.loads(x[0]) for x in c.execute('select data from tasks')]
 t=next(t for t in tasks if t['status']=='running');assert t['source_runs'][-1]['status']=='running'
 calls.append(dict(url=str(req.url),task_id=t['task_id'],revision=t['revision_id'],calls_reserved=t['calls_reserved'],operation=t['source_runs'][-1]['operation'],query=t['source_runs'][-1]['query']))
 if hanging:entered.set();await asyncio.Event().wait()
 return httpx.Response(200,text='<html><head><title>Fixture '+req.url.path+'</title></head><body><p>Saved synthetic text at '+str(req.url)+'</p></body></html>',headers={'Content-Type':'text/html; charset=utf-8'})
async def single(url,**kw):
 async with httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as c:r=await c.get(url)
 return r.status_code,dict(r.headers),r.content
m.service.web._single=single
async def forbidden(*a,**k):raise AssertionError('model not authorized')
import research_service.service as service_module
service_module.synthesize=forbidden
async def main():
 global hanging,entered
 async with m.app.router.lifespan_context(m.app),httpx.AsyncClient(transport=httpx.ASGITransport(app=m.app),base_url='http://testserver') as c:
  async def post(path,data):
   r=await c.post(path,json=data);assert r.status_code in (200,202),(r.status_code,r.text);return r.json()
  async def settle(t):
   worker=m.service.workers.get(t['task_id'])
   if worker:await worker
   return (await c.get('/api/research/'+t['task_id'])).json()
  base=dict(query='selected URL collection',sources=['web'],source_urls=[A],max_source_calls=1,generate_report=False,hard_conditions=[])
  t=await settle(await post('/api/research',base));assert t['calls_reserved']==1 and t['documents'][0]['url']==A
  original=json.dumps(t['brief'],sort_keys=True);obs['initial']=dict(task_id=t['task_id'],status=t['status'],source_urls=t['brief']['source_urls'])
  # Current schemas ignore unknown keys instead of rejecting the requested addition.
  body=dict(hard_conditions=[],source_urls=[B],additional_source_calls=1)
  parsed=Revision.model_validate(body).model_dump();assert 'source_urls' not in parsed
  t=await settle(await post('/api/research/'+t['task_id']+'/revise',body));assert t['calls_reserved']==1 and t['brief']['source_urls']==[A]
  obs['url_only_revision']=dict(http_status=200,status=t['status'],calls_reserved=t['calls_reserved'],source_urls=t['brief']['source_urls'],revision_delta=t['revision_delta'],new_url_present=any(d['url']==B for d in t['documents']))
  body=dict(hard_conditions=[],source_urls=[B],supplemental_queries={'web':'read additional new-b material'},additional_source_calls=1)
  t=await settle(await post('/api/research/'+t['task_id']+'/revise',body));assert t['calls_reserved']==2 and t['brief']['source_urls']==[A]
  assert calls[-1]['url']==A and calls[-1]['operation']=='fetch' and calls[-1]['query']=='read additional new-b material'
  assert t['revisions'][0]['brief']['source_urls']==[A] and not any(d['url']==B for d in t['documents'])
  obs['supplemental_revision']=dict(http_status=200,status=t['status'],source_urls=t['brief']['source_urls'],calls_reserved=t['calls_reserved'],documents=[d['url'] for d in t['documents']],last_request=calls[-1],report=t['report'],gaps=t['gaps'])
  # Real cancellation produces a stopped task eligible for source resume.
  hanging=True;entered=asyncio.Event();stopped=await post('/api/research',base);await asyncio.wait_for(entered.wait(),5)
  stopped=await post('/api/research/'+stopped['task_id']+'/cancel',{});assert stopped['status']=='cancelled';hanging=False
  body=dict(mode='sources',source_urls=[B],supplemental_queries={'web':'resume with new-b'},additional_source_calls=1)
  assert 'source_urls' not in Resume.model_validate(body).model_dump()
  t=await settle(await post('/api/research/'+stopped['task_id']+'/resume',body));assert t['calls_reserved']==2 and t['brief']['source_urls']==[A] and calls[-1]['url']==A
  obs['resume']=dict(http_status=200,status=t['status'],source_urls=t['brief']['source_urls'],calls_reserved=t['calls_reserved'],last_request=calls[-1],documents=[d['url'] for d in t['documents']],gaps=t['gaps'])
  # Positive control: the new URL itself is accepted by the existing creation contract.
  t=await settle(await post('/api/research',dict(base,source_urls=[B])));assert t['documents'][0]['url']==B and calls[-1]['url']==B
  obs['new_task_control']=dict(status=t['status'],source_urls=t['brief']['source_urls'],calls_reserved=t['calls_reserved'])
with deny_external_network(attempts):asyncio.run(main())
assert not attempts
result=dict(iteration=59,freeze='1a1fafa',status='gap_reproduced',severity='P2 contract ambiguity / silently ignored URL addition',observations=obs,calls=calls,network_attempts=attempts,model_calls=0,design_limit='Revision and Resume declare no source_urls. Existing selected URLs take priority over supplemental web search queries; current supported behavior is re-fetch old selected URLs.',defect='API accepts unknown source_urls with HTTP200 and silently drops it. With supplemental query it consumes the newly authorized call fetching old A, finishes partial in this reproduction, and never collects B. No false completed task status reproduced; any external claim that append is complete is unsupported.',suggested_minimal_contract=['Until append exists, reject unknown source_urls in Revision/Resume with422; explicitly explain selected-URL supplemental queries re-read existing URLs.','Add a distinct additional_source_urls list with strict schema, validated public URLs/domain scope, stable deduplication, bounded combined set, explicit additional_source_calls.','Persist append intent and actual requested URLs per revision/run before dispatch; fetch only newly accepted URLs, preserve old documents/evidence/history.','Keep retry/refresh of old URLs a distinct explicit action; supplemental query alone must not be described as discovering new material when selected URLs override search.','Return accepted/skipped/failed URLs and coverage gaps; completed must not imply ignored additions were read.'],limits=['Minimal offline API/service reproduction only; no host discovery feature, MCP/UI implementation test or app edits.','Actual Web fetch/get/parser with only _single network seam routed to MockTransport; DNS/TLS/live fetching untested.','Old URL refresh may be intentional; absence of append is a feature limitation. Silent acceptance and claimed user-intent completion are separate contract concerns.'],hashes={str(p.relative_to(SNAP)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (SNAP/'research_service').glob('*.py')})
s=json.dumps(result,ensure_ascii=False,indent=2);(ROOT/'reports/testing-059-evidence.json').write_text(s,encoding='utf-8');(ROOT/'reports/testing-059.html').write_text('<!doctype html><meta charset="utf-8"><h1>059 追加URL最小离线复现：缺口确认</h1><p>固定1a1fafa。复现 python tests/testing_append_urls_059.py。创建A → 修订提交B → supplemental web query → 取消后resume提交B。预期用户追加B应读取B或明确拒绝；实际API200静默忽略B，有补充查询时花新预算重读A，最终partial，未复现completed误标。对照新任务创建B可正常读取。现代码未提供append契约；旧URL优先是现有设计，不能宣称新资料已追加；区分功能缺口与未复现的completed误标。P2建议先严格拒绝未知字段，再单独实现additional_source_urls；不扩展宿主搜索。</p><pre>'+html.escape(s)+'</pre>',encoding='utf-8');(ROOT/'coordination/testing-status.json').write_text(s,encoding='utf-8');sys.stdout.reconfigure(encoding='utf-8');print(json.dumps({k:result[k] for k in ['status','observations','calls','network_attempts']},ensure_ascii=False,indent=2))

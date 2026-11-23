"""Prepare/serve a dedicated loopback fixture backend; never uses the main database."""
from pathlib import Path
import argparse,json,os,sys,uuid,subprocess,io,zipfile,asyncio,socket,traceback
ROOT=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser();p.add_argument('--prepare-only',action='store_true');p.add_argument('--selfcheck',action='store_true');p.add_argument('--config');args=p.parse_args()
if args.prepare_only:
 base=ROOT/'tests'/('clarification-085-cua-'+uuid.uuid4().hex[:8]);base.mkdir();snap=base/'snapshot';snap.mkdir()
 with zipfile.ZipFile(io.BytesIO(subprocess.check_output(['git','archive','--format=zip','4f1aaea','research_service'],cwd=ROOT))) as z:z.extractall(snap)
 parser=snap/'upstream/gpt_researcher/scraper/utils.py';parser.parent.mkdir(parents=True);parser.write_bytes(subprocess.check_output(['git','-C',str(ROOT/'upstream'),'show','ddd4db36208d9c8e49f3b2436efda97baecb5433:gpt_researcher/scraper/utils.py']))
 config={'base':str(base),'snapshot':str(snap),'database':str(base/'isolated.sqlite'),'host':'127.0.0.1','port':8773,'backend_freeze':'4f1aaea','models':'disabled; saved model results synthetic only','source_transport':'synthetic example.com text only','served':False,'fixture_notes':{'slow':'Create web-only selected URL https://example.com/slow with budget1/modeloff for synthetic20s run/cancel','failure':'Set purpose containing [SIMULATE_503]; mock503 before mutation, remove marker to save','models':'Report/assessment resume intentionally rejected; saved synthetic results only'}};config_path=base/'config.json';config_path.write_text(json.dumps(config,indent=2),encoding='utf-8')
else:
 if not args.config:raise SystemExit('--config required; use --prepare-only first')
 config_path=Path(args.config).resolve(strict=True);config=json.loads(config_path.read_text(encoding='utf-8'));base=Path(config['base']).resolve();snap=Path(config['snapshot']).resolve()
 if not base.is_relative_to(ROOT/'tests') or not base.name.startswith('clarification-085-cua-'):raise SystemExit('Invalid fixture root')
 if Path(config['database']).resolve()!=base/'isolated.sqlite' or config['host']!='127.0.0.1' or config['port']!=8773:raise SystemExit('Fixture identity mismatch')
for k in list(os.environ):
 if any(x in k for x in ['API_KEY','ACCESS_TOKEN','PROXY','MODEL_CONFIG','LOCAL_ROOTS']):os.environ.pop(k,None)
if args.selfcheck:
 import shutil
 test_db=base/('selfcheck-'+uuid.uuid4().hex[:8]+'.sqlite');shutil.copy2(config['database'],test_db);config['database']=str(test_db)
os.environ['RESEARCH_DB']=config['database'];sys.path.insert(0,str(snap))
from offline_transport_guard import deny_external_network
network_attempts=[]
if args.prepare_only or args.selfcheck:
 isolation_guard=deny_external_network(network_attempts);isolation_guard.__enter__()
from research_service import app as m
from research_service import service as sm
from research_service.bilibili import SourceError
from fastapi.responses import JSONResponse
async def fake_single(url,**kw):
 from urllib.parse import urlsplit
 if urlsplit(str(url)).hostname!='example.com':raise SourceError('unconfigured','Fixture backend permits example.com synthetic sources only')
 with (base/'synthetic-calls.jsonl').open('a',encoding='utf-8') as log:log.write(json.dumps({'url':str(url),'synthetic':True})+'\n')
 if '/slow' in str(url):await asyncio.sleep(20)
 if '/fail' in str(url):raise SourceError('failed','模拟来源失败；没有真实请求')
 return 200,{'content-type':'text/html'},('<html><title>本地模拟资料</title><body>合成证据，不是真实来源 '+str(url)+'</body></html>').encode()
m.service.web._single=fake_single
model_events=[]
sm.model_config=lambda:({'max_model_calls':3,'max_total_input_bytes':100000,'max_output_tokens':128},{})
# No checkpoints from any pre-existing local/model directory are read.
from research_service import gptr as gm
for module in (sm,gm):
 for name in ('read_ledger','read_report_checkpoint','read_draft_checkpoint'):
  if hasattr(module,name):setattr(module,name,lambda *a,**k:None)
async def fake_model(task,configured=None,*,assessment_only=False,prior_task=None):
 model_events.append({'task_id':task['task_id'],'revision':task['revision_id'],'assessment_only':assessment_only,'synthetic':True})
 with (base/'synthetic-model.jsonl').open('a',encoding='utf8') as f:f.write(json.dumps(model_events[-1])+'\n')
 if '[MODEL_SLOW]' in task['brief']['query']:await asyncio.sleep(20)
 if '[MODEL_FAIL]' in task['brief']['query']:return {'ok':False,'model_ledger':[{'status':'failed','synthetic':True}],'error':'模拟模型失败'}
 cells=[]
 for doc in task['documents']:
  refs=[e['evidence_id'] for e in task['evidence'] if e['document_id']==doc['document_id']]
  cells.append({'document_id':doc['document_id'],'conditions':[{'condition_id':'c%03d'%i,'condition':c,'status':'supported' if refs else 'unknown','reason':'确定性模拟判断，未经事实核实','evidence_ids':refs[:1],'validation':'schema_and_provenance_valid_not_fact_checked'} for i,c in enumerate(task['brief']['hard_conditions'])]})
 return {'ok':True,'report':prior_task['report'] if assessment_only else '# 【模拟模型报告】\n\n仅供UI验收，不是真实模型输出。','engine':'DETERMINISTIC_TEST_FAKE','model_ledger':[{'status':'success','synthetic':True}], 'assessment_run':{'revision_id':task['revision_id'],'status':'completed','result':{'validation_status':'valid','fact_verified':False,'assessments':cells}}}
sm.synthesize=fake_model
@m.app.middleware('http')
async def guard(request,call_next):
 if request.method=='POST':
  payload=await request.json();card=payload.get('brief',payload)
  if '[SIMULATE_503]' in str(card.get('purpose','')):
   return JSONResponse({'detail':'模拟503：输入应保留；不是实际后端故障'},status_code=503)
  if card.get('local_files'):
   return JSONResponse({'detail':'隔离测试环境禁止本机文件内容读取；模型只有确定性模拟'},status_code=422)
  if card.get('max_source_calls',0)>0 and any(x!='web' for x in card.get('sources',['web'])):
   return JSONResponse({'detail':'隔离测试环境只提供模拟网页读取'},status_code=422)
 return await call_next(request)
if args.prepare_only:
 fixtures=json.loads((ROOT/'reports/testing-073-backend.json').read_text(encoding='utf-8'))['fixtures'];ids={}
 for key,t in fixtures.items():
  old_id=t['task_id'];t['task_id']=uuid.uuid4().hex
  def rebind(value):
   if isinstance(value,dict):return {k:(t['task_id'] if k=='task_id' and v==old_id else rebind(v)) for k,v in value.items()}
   if isinstance(value,list):return [rebind(v) for v in value]
   return value
  t=rebind(t);t['brief']['generate_report']=False;t['brief']['query']='【离线模拟085】'+t['brief']['query'];t['fixture_provenance']={'synthetic':True,'origin':'saved073','live_source':False,'live_model':False};m.store.save(t);ids[key]=t['task_id']
 # Ready and blocking-question drafts use real isolated storage/protocol.
 for key,questions in [('ready',[]),('questions',[{'id':'q1','text':'离线范围是否包括训练？','reason':'明确范围','blocking':True}])]:
  d=m.service.clarifications.create({'raw_request':'研究离线方案，必须离线','origin':'manual','brief':{'query':'本地隔离测试：离线方案','sources':['web'],'source_urls':['https://example.com/fixture'],'max_source_calls':0,'generate_report':False,'hard_conditions':['必须离线']},'questions':questions,'assumptions':([{'id':'a1','text':'模拟假设：本轮仅验证界面，不代表事实核实'}] if key=='questions' else [])});ids[key+'_draft']=d['draft_id']
 # Independent clones for each dynamic branch; leave original fixture unchanged.
 import copy
 seed=m.store.get(ids['assessment_overlay_task'])
 for key,marker in [('report_resume',''),('assessment_resume',''),('model_failure','[MODEL_FAIL]'),('model_cancel','[MODEL_SLOW]')]:
  t=copy.deepcopy(seed);old=t['task_id'];new=uuid.uuid4().hex
  def bind(v):
   if isinstance(v,dict):return {k:(new if k=='task_id' and x==old else bind(x)) for k,x in v.items()}
   if isinstance(v,list):return [bind(x) for x in v]
   return v
  t=bind(t);t.pop('_storage_version',None);t['status']='partial';t['brief']['query']='【离线模拟085】'+marker+key;t['model_run']={'status':'success','engine':'DETERMINISTIC_TEST_FAKE','ledger':[{'synthetic':True}]};m.store.save(t);ids[key]=new
 # Saved provenance and hostile-content display fixtures, with synthetic transport.
 from host_provenance_fixtures_066 import brief as host_brief
 from research_service.models import ResearchBrief
 async def prepare_host():
  t=m.service.create(ResearchBrief(**host_brief(budget=1)))
  w=m.service.workers.get(t['task_id'])
  if w:await w
  return t['task_id']
 ids['host_provenance']=asyncio.run(prepare_host())
 hostile=copy.deepcopy(seed);old=hostile['task_id'];new=uuid.uuid4().hex
 def scrub(v):
  if isinstance(v,dict):return {k:(new if k=='task_id' and x==old else scrub(x)) for k,x in v.items()}
  if isinstance(v,list):return [scrub(x) for x in v]
  return v
 hostile=scrub(hostile);hostile.pop('_storage_version',None);hostile['brief']['query']='【离线模拟085】危险文本展示';hostile['report']='# 合成安全测试\n<script>window.syntheticProbe=1</script><img src="https://evil.invalid/pixel"><a href="javascript:alert(1)">危险链接</a>\n普通用户原文';m.store.save(hostile);ids['hostile_text']=new
 config['models']='deterministic fake only; no real provider';config['fixture_notes']['models']='report/assessment use deterministic fake, MODEL_FAIL/ MODEL_SLOW query markers';config['fixture_notes']['history']='nested task_id/citation_scope normalized to cloned ID; stored content remains synthetic';config['fixture_ids']=ids;config_path.write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf-8');(ROOT/'reports/testing-085-service-config.json').write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf-8');print(str(config_path));m.store.db.close()
elif args.selfcheck:
 exec((ROOT/'tests/testing_cua_selfcheck_085.py').read_text(encoding='utf8'))
else:
 original_connect=socket.socket.connect;original_resolve=socket.getaddrinfo
 def deny(*a,**kw):raise RuntimeError('Fixture backend outbound network prohibited')
 def connect(sock,address):
  if isinstance(address,tuple) and address[0] in ('127.0.0.1','::1') and any(f.name=='_fallback_socketpair' for f in traceback.extract_stack()):return original_connect(sock,address)
  return deny()
 def resolve(host,*a,**kw):
  if host in ('127.0.0.1','::1'):return original_resolve(host,*a,**kw)
  return deny()
 socket.socket.connect=connect;socket.socket.connect_ex=deny;socket.getaddrinfo=resolve
 import uvicorn
 uvicorn.run(m.app,host='127.0.0.1',port=8773,access_log=False)


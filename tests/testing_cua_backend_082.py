"""Prepare/serve a dedicated loopback fixture backend; never uses the main database."""
from pathlib import Path
import argparse,json,os,sys,uuid,subprocess,io,zipfile,asyncio,socket,traceback
ROOT=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser();p.add_argument('--prepare-only',action='store_true');p.add_argument('--config');args=p.parse_args()
if args.prepare_only:
 base=ROOT/'tests'/('clarification-082-cua-'+uuid.uuid4().hex[:8]);base.mkdir();snap=base/'snapshot';snap.mkdir()
 with zipfile.ZipFile(io.BytesIO(subprocess.check_output(['git','archive','--format=zip','ed73681','research_service'],cwd=ROOT))) as z:z.extractall(snap)
 parser=snap/'upstream/gpt_researcher/scraper/utils.py';parser.parent.mkdir(parents=True);parser.write_bytes(subprocess.check_output(['git','-C',str(ROOT/'upstream'),'show','ddd4db36208d9c8e49f3b2436efda97baecb5433:gpt_researcher/scraper/utils.py']))
 config={'base':str(base),'snapshot':str(snap),'database':str(base/'isolated.sqlite'),'host':'127.0.0.1','port':8773,'backend_freeze':'ed73681','models':'disabled; saved model results synthetic only','source_transport':'synthetic example.com text only','served':False,'fixture_notes':{'slow':'Create web-only selected URL https://example.com/slow with budget1/modeloff for synthetic20s run/cancel','failure':'Set purpose containing [SIMULATE_503]; mock503 before mutation, remove marker to save','models':'Report/assessment resume intentionally rejected; saved synthetic results only'}};config_path=base/'config.json';config_path.write_text(json.dumps(config,indent=2),encoding='utf-8')
else:
 if not args.config:raise SystemExit('--config required; use --prepare-only first')
 config_path=Path(args.config).resolve(strict=True);config=json.loads(config_path.read_text(encoding='utf-8'));base=Path(config['base']).resolve();snap=Path(config['snapshot']).resolve()
 if not base.is_relative_to(ROOT/'tests') or not base.name.startswith('clarification-082-cua-'):raise SystemExit('Invalid fixture root')
 if Path(config['database']).resolve()!=base/'isolated.sqlite' or config['host']!='127.0.0.1' or config['port']!=8773:raise SystemExit('Fixture identity mismatch')
for k in list(os.environ):
 if any(x in k for x in ['API_KEY','ACCESS_TOKEN','PROXY','MODEL_CONFIG','LOCAL_ROOTS']):os.environ.pop(k,None)
os.environ['RESEARCH_DB']=config['database'];sys.path.insert(0,str(snap))
from research_service import app as m
from research_service import service as sm
from research_service.bilibili import SourceError
from fastapi.responses import JSONResponse
async def fake_single(url,**kw):
 from urllib.parse import urlsplit
 if urlsplit(str(url)).hostname!='example.com':raise SourceError('unconfigured','Fixture backend permits example.com synthetic sources only')
 with (base/'synthetic-calls.jsonl').open('a',encoding='utf-8') as log:log.write(json.dumps({'url':str(url),'synthetic':True})+'\n')
 if '/slow' in str(url):await asyncio.sleep(20)
 return 200,{'content-type':'text/html'},('<html><title>本地模拟资料</title><body>合成证据，不是真实来源 '+str(url)+'</body></html>').encode()
m.service.web._single=fake_single
sm.model_config=lambda: (_ for _ in ()).throw(SourceError('unconfigured','Fixture backend: all real model calls disabled'))
async def never_model(*a,**kw):raise AssertionError('Fixture forbids model invocation')
sm.synthesize=never_model
@m.app.middleware('http')
async def guard(request,call_next):
 if request.method=='POST':
  payload=await request.json();card=payload.get('brief',payload)
  if '[SIMULATE_503]' in str(card.get('purpose','')):
   return JSONResponse({'detail':'模拟503：输入应保留；不是实际后端故障'},status_code=503)
  if card.get('generate_report') or card.get('local_files') or payload.get('mode') in ('report','assessment'):
   return JSONResponse({'detail':'隔离测试环境禁止模型调用和本机文件内容读取'},status_code=422)
  if card.get('max_source_calls',0)>0 and any(x!='web' for x in card.get('sources',['web'])):
   return JSONResponse({'detail':'隔离测试环境只提供模拟网页读取'},status_code=422)
 return await call_next(request)
if args.prepare_only:
 fixtures=json.loads((ROOT/'reports/testing-073-backend.json').read_text(encoding='utf-8'))['fixtures'];ids={}
 for key,t in fixtures.items():
  t['task_id']=uuid.uuid4().hex;t['brief']['generate_report']=False;t['brief']['query']='【离线模拟082】'+t['brief']['query'];t['fixture_provenance']={'synthetic':True,'origin':'saved073','live_source':False,'live_model':False};m.store.save(t);ids[key]=t['task_id']
 # Ready and blocking-question drafts use real isolated storage/protocol.
 for key,questions in [('ready',[]),('questions',[{'id':'q1','text':'离线范围是否包括训练？','reason':'明确范围','blocking':True}])]:
  d=m.service.clarifications.create({'raw_request':'研究离线方案，必须离线','origin':'manual','brief':{'query':'本地隔离测试：离线方案','sources':['web'],'source_urls':['https://example.com/fixture'],'max_source_calls':0,'generate_report':False,'hard_conditions':['必须离线']},'questions':questions,'assumptions':([{'id':'a1','text':'模拟假设：本轮仅验证界面，不代表事实核实'}] if key=='questions' else [])});ids[key+'_draft']=d['draft_id']
 config['fixture_ids']=ids;config_path.write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf-8');(ROOT/'reports/testing-082-service-config.json').write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf-8');print(str(config_path));m.store.db.close()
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


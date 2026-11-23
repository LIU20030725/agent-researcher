"""Single bounded upstream baseline. No changes to upstream or project service."""
import asyncio, contextlib, ctypes, hashlib, html, importlib.metadata, json, os, subprocess, sys, time
from pathlib import Path
from datetime import datetime, timezone
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'work/benchmark-20261123/original'
FIRST = OUT
ROUND2 = '--round2' in sys.argv
SHARED = '--shared' in sys.argv
if ROUND2: OUT = FIRST/'round2'
if SHARED: OUT = FIRST/'shared-evidence'
MAX_CALLS = 3 if SHARED else 8
MODEL = 'deepseek-v4.1-flash-1017'
PIN = 'ddd4db36208d9c8e49f3b2436efda97baecb5433'
CONFIG = dict(RETRIEVER='duckduckgo', FAST_LLM='openai:'+MODEL, SMART_LLM='openai:'+MODEL,
 STRATEGIC_LLM='openai:'+MODEL, CONTEXT_FILTER='keyword', IMAGE_GENERATION_ENABLED=False,
 MCP_STRATEGY='disabled', MCP_SERVERS=[], LANGUAGE='chinese', REPORT_SOURCE='web', SCRAPER='bs',
 MAX_SCRAPER_WORKERS=1, MAX_ITERATIONS=2, MAX_SEARCH_RESULTS_PER_QUERY=3, TOTAL_WORDS=2000,
 FAST_TOKEN_LIMIT=4096, SMART_TOKEN_LIMIT=4096, STRATEGIC_TOKEN_LIMIT=4096,
 LLM_KWARGS={'max_retries':0,'timeout':90,'max_tokens':4096}, VERBOSE=False)
if ROUND2 or SHARED: CONFIG['LLM_KWARGS']['extra_body']={'thinking':{'type':'disabled'}}
def now(): return datetime.now(timezone.utc).isoformat()
def write(name, value):
 OUT.mkdir(parents=True, exist_ok=True)
 (OUT/name).write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str), encoding='utf8')
class StopRun(BaseException): pass
def clean_env():
 allowed={'PATH','SYSTEMROOT','WINDIR','TEMP','TMP','USERPROFILE','APPDATA','LOCALAPPDATA','COMSPEC',
          'HTTP_PROXY','HTTPS_PROXY','ALL_PROXY','NO_PROXY'}
 keep={k:v for k,v in os.environ.items() if k.upper() in allowed}
 os.environ.clear(); os.environ.update(keep)
 os.environ.update(PYTHON_DOTENV_DISABLED='1', LANGCHAIN_TRACING_V2='false', LLM_TIMEOUT='90')
def decrypt_key():
 # Windows ConvertFrom-SecureString default DPAPI format, decrypted only in child memory.
 raw=bytes.fromhex((ROOT/'work/model-gateway-key.dpapi').read_text(encoding='utf-8-sig').strip())
 class Blob(ctypes.Structure): _fields_=[('length',ctypes.c_uint32),('data',ctypes.POINTER(ctypes.c_byte))]
 buf=ctypes.create_string_buffer(raw); source=Blob(len(raw),ctypes.cast(buf,ctypes.POINTER(ctypes.c_byte))); target=Blob()
 if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(source),None,None,None,None,0,ctypes.byref(target)):
  raise StopRun('credential_decryption_failed')
 try: return ctypes.string_at(target.data,target.length).decode('utf-16-le')
 finally: ctypes.windll.kernel32.LocalFree(target.data)
def verify():
 actual=subprocess.check_output(['git','-C',str(ROOT/'upstream'),'rev-parse','HEAD'],text=True).strip()
 if actual!=PIN: raise StopRun('upstream_pin_mismatch')
 if subprocess.check_output(['git','-C',str(ROOT/'upstream'),'status','--porcelain'],text=True).strip():
  raise StopRun('upstream_not_clean')
 if importlib.metadata.version('ddgs')!='9.16.1': raise StopRun('ddgs_version_mismatch')
def probe():
 verify(); clean_env(); sys.path.insert(0,str(ROOT/'upstream'))
 from gpt_researcher.retrievers.duckduckgo.duckduckgo import Duckduckgo
 result={'started_at':now(),'retriever':'original Duckduckgo','ddgs_version':'9.16.1','query':'机器人 灵巧手 行业 2026','underlying_http_calls':None,'model_calls':0}
 with (OUT/'probe.log').open('w',encoding='utf8') as log,contextlib.redirect_stdout(log),contextlib.redirect_stderr(log):
  try:
   rows=Duckduckgo(result['query']).search(max_results=3)
   result.update(status='reachable' if rows else 'empty_or_failed',results=rows)
  except BaseException as exc: result.update(status='failed',error_type=type(exc).__name__)
 result['finished_at']=now(); write('probe.json',result)
 return result['status']=='reachable'
async def research():
 verify(); clean_env(); sys.path.insert(0,str(ROOT/'upstream'))
 conf=json.loads((ROOT/'work/model-config.local.json').read_text(encoding='utf-8-sig'))
 if conf['base_url']!='https://token.x2robot.com:13033/v1' or conf['model']!=MODEL: raise StopRun('gateway_config_mismatch')
 key=decrypt_key(); os.environ.update(OPENAI_API_KEY=key,OPENAI_BASE_URL=conf['base_url'])
 from gpt_researcher import GPTResearcher
 from gpt_researcher.config.config import Config
 import gpt_researcher.actions.retriever as retrieval
 from gpt_researcher.llm_provider.generic.base import GenericLLMProvider
 from langchain_openai._compat import httpx
 ledger={'started_at':now(),'status':'running','model_http':[],'provider_calls':[], 'input_bytes':0,'provider_input_bytes':0,'searches':[],
         'source_http_requests':None,'source_http_reason':'DDGS and scraper internal HTTP not fully instrumented',
         'incremental_non_token_cost':0,'model_usage_tokens':None,'gateway_price_unknown':True}
 write('config.json',CONFIG); cfg=Config(str(OUT/'config.json'))
 def no_fallback(*a,**kw): raise StopRun('paid_retriever_fallback_blocked')
 retrieval.get_default_retriever=no_fallback
 classes=retrieval.get_retrievers({},cfg)
 if len(classes)!=1 or classes[0].__name__!='Duckduckgo': raise StopRun('retriever_not_duckduckgo')
 original_search=classes[0].search
 def search(self,*a,**kw):
  if SHARED:raise StopRun('shared_evidence_search_forbidden')
  row={'query':self.query,'started_at':now(),'status':'running'};ledger['searches'].append(row);write('ledger.json',ledger)
  try:
   results=original_search(self,*a,**kw); row.update(status='returned',results=results);return results
  finally: row['finished_at']=now();write('ledger.json',ledger)
 classes[0].search=search
 original_send=httpx.AsyncClient.send
 async def send(client,request,*a,**kw):
  if request.url.host=='token.x2robot.com':
   if request.url.path!='/v1/chat/completions': raise StopRun('unexpected_model_endpoint')
   body=json.loads(request.content); size=len(json.dumps(body.get('messages',[]),ensure_ascii=False).encode())
   if body.get('model')!=MODEL or not 0<int(body.get('max_completion_tokens',body.get('max_tokens',0)))<=4096: raise StopRun('model_output_gate')
   if len(ledger['model_http'])>=MAX_CALLS or ledger['input_bytes']+size>120000: raise StopRun('model_budget_exhausted')
   row={'ordinal':len(ledger['model_http'])+1,'started_at':now(),'input_bytes':size,'status':'reserved'}
   ledger['model_http'].append(row);ledger['input_bytes']+=size;write('ledger.json',ledger)
   try:
    response=await original_send(client,request,*a,**kw);row.update(http_status=response.status_code,status='response_headers')
    if response.status_code>=400: raise StopRun('model_http_failure')
    return response
   except Exception as exc: row['error_type']=type(exc).__name__;raise StopRun('model_transport_failure') from None
   finally: write('ledger.json',ledger)
  if SHARED:raise StopRun('shared_evidence_external_request_forbidden')
  return await original_send(client,request,*a,**kw)
 httpx.AsyncClient.send=send
 original_response=GenericLLMProvider.get_chat_response
 async def response(provider,messages,stream,websocket=None,**kw):
  size=len(json.dumps(messages,ensure_ascii=False,default=str).encode())
  if len(ledger['provider_calls'])>=MAX_CALLS or ledger['provider_input_bytes']+size>120000:raise StopRun('provider_budget_exhausted')
  row={'started_at':now(),'status':'reserved','input_bytes':size};ledger['provider_calls'].append(row);ledger['provider_input_bytes']+=size;write('ledger.json',ledger)
  try:
   value=await original_response(provider,messages,stream,websocket,**kw)
   row.update(usage=provider.last_usage_metadata,finish_reason=provider.last_response_metadata.get('finish_reason'))
   if not value: raise StopRun('empty_model_response')
   row.update(status='success',usage=provider.last_usage_metadata);return value
  except Exception as exc: row.update(status='failed',error_type=type(exc).__name__);raise StopRun('provider_failure_no_retry') from None
  finally: row['finished_at']=now();write('ledger.json',ledger)
 GenericLLMProvider.get_chat_response=response
 prompt=json.loads((ROOT/'tests/testing-benchmark-012.json').read_text(encoding='utf8'))['prompt']
 if SHARED:prompt='调研一下机器人灵巧手行业的发展情况'
 (OUT/'prompt.txt').write_text(prompt,encoding='utf8')
 agent=None
 class Redactor:
  def __init__(self,f):self.f=f
  def write(self,s):return self.f.write(s.replace(key,'[REDACTED]'))
  def flush(self):self.f.flush()
 with (OUT/'run.log').open('w',encoding='utf8') as log,contextlib.redirect_stdout(Redactor(log)),contextlib.redirect_stderr(Redactor(log)):
  try:
   if SHARED:
    docs=json.loads((OUT/'input-documents.json').read_text(encoding='utf8'))
    context=[json.dumps(d,ensure_ascii=False) for d in docs]
    agent=GPTResearcher(query=prompt,report_type='research_report',config_path=str(OUT/'config.json'),verbose=False,source_urls=[d['url'] for d in docs])
    report=await agent.write_report(ext_context=context)
   else:
    agent=GPTResearcher(query=prompt,report_type='research_report',config_path=str(OUT/'config.json'),verbose=False)
    await agent.conduct_research()
    write('sources-after-research.json',agent.get_research_sources())
    report=await agent.write_report()
   (OUT/'report.md').write_text(report,encoding='utf8')
   ledger['status']='completed' if report.strip() else 'empty_report'
  except BaseException as exc:
   ledger.update(status='stopped',error_type=type(exc).__name__,stop_reason=str(exc) if isinstance(exc,StopRun) else 'upstream_failure')
  finally:
   if agent:
    write('sources.json',agent.get_research_sources());write('source-urls.json',agent.get_source_urls());write('context.json',agent.get_research_context())
   ledger['finished_at']=now();write('ledger.json',ledger)
def supervise(mode,seconds):
 child=subprocess.Popen([sys.executable,str(Path(__file__).resolve()),'--child-'+mode]+(['--round2'] if ROUND2 else [])+(['--shared'] if SHARED else []),cwd=OUT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 try:return child.wait(timeout=seconds)
 except subprocess.TimeoutExpired:
  subprocess.run(['taskkill','/PID',str(child.pid),'/T','/F'],capture_output=True);child.wait(timeout=10)
  write(mode+'-timeout.json',{'status':'supervisor_timeout','seconds':seconds,'at':now()});return 124
def artifact_report():
 data={'upstream_commit':PIN,'config':CONFIG,'ddgs_version':'9.16.1','limits':{'model_requests':MAX_CALLS,'per_request_output':4096,'total_input_bytes':120000,'seconds':720},
       'comparability':'approximate-budget product observation, not equal-budget causal evaluation','artifact_directory':str(OUT),
       'probe':json.loads((FIRST/'probe.json').read_text(encoding='utf8')) if (FIRST/'probe.json').exists() else {'status':'not_completed'},
       'run':json.loads((OUT/'ledger.json').read_text(encoding='utf8')) if (OUT/'ledger.json').exists() else {'status':'not_run'},
       'artifacts':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in OUT.iterdir() if p.is_file()},
       'limitations':['Native source HTTP and retries unknown; model HTTP budget separately enforced','Different model from Codex; no winner inferred','Images in upstream metadata do not prove actual downloaded pixels or visual analysis']}
 if ROUND2:
  data['first_attempt']=json.loads((FIRST/'ledger.json').read_text(encoding='utf8'))
  data['first_attempt']['actual_model_http_count']=None
  data['first_attempt']['model_http_correction']='httpx2 actual SDK transport bypassed httpx hook; provider calls=1; exact usage/count unknown, not zero'
  data['diagnostic']=json.loads((FIRST/'gateway-probe.json').read_text(encoding='utf8'))
  data['intervention']='Explicit second round: corrected httpx2 gate, added provider pre-reservation and disabled thinking to fit 4096 output ceiling; first attempt retained, no best-of selection'
  data['thinking_config_reference']='https://api-docs.deepseek.com/guides/thinking_mode/'
 report=(OUT/'report.md').read_text(encoding='utf8') if (OUT/'report.md').exists() else ''
 sources=json.loads((OUT/'sources.json').read_text(encoding='utf8')) if (OUT/'sources.json').exists() else []
 data['research_outcome']='no_sources_not_report' if report and not sources and report.startswith('I could not gather any source material') else data['run']['status']
 data['source_document_count']=len(sources)
 calls=data['run'].get('provider_calls',[])
 data['recorded_usage']={k:sum((c.get('usage') or {}).get(k,0) for c in calls) for k in ['input_tokens','output_tokens','total_tokens']}
 data['recorded_usage']['complete_for_this_round']=bool(calls) and all(c.get('usage') for c in calls)
 data['actual_model_http_requests_this_round']=len(data['run'].get('model_http',[])) if ROUND2 or SHARED else None
 data['report_artifact_is_research_report']=data['research_outcome']=='completed' and bool(sources)
 if SHARED:
  data['comparability']='S auxiliary writing sample with manually supplied four saved documents; not E end-to-end and not a fresh same-evidence three-way experiment'
  data['input_manifest']=json.loads((OUT/'input-manifest.json').read_text(encoding='utf8'))
  data['source_document_count']=4
  data['report_artifact_is_research_report']=data['run']['status']=='completed' and bool(report.strip())
  data['run']['source_http_requests']=0
  data['run']['source_http_reason']='Only native write_report(ext_context) called; conduct_research and retriever not called; gateway-only HTTP transport gate'
 page='<!doctype html><meta charset="utf-8"><title>原版 GPT Researcher 真实基线</title><style>body{max-width:1050px;margin:40px auto;padding:20px;background:#f1eddf;color:#302e29;font:17px/1.7 Georgia,serif}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.6 monospace}.notice{border-left:4px solid #a64e32;padding:16px;background:#faf7ef}</style><h1>原版 GPT Researcher：本次实际结果</h1>'
 page+='<p class="notice">结果：'+html.escape(data['research_outcome'])+'。本次不能形成三份成功研究报告的质量排名；失败不能作为原版普遍能力差的证据。</p>'
 page+='<p>原版固定提交 '+PIN+'。免费原生 Duckduckgo 检索器，ddgs 9.16.1；实际底层包含多搜索引擎，HTTP 请求次数未知。模型 '+MODEL+'；不同模型与预算，仅属产品观察。</p>'
 page+='<h2>原样输出</h2><pre>'+html.escape(report or '未生成输出')+'</pre><h2>运行、成本与证据</h2><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre>'
 if SHARED:
  page=page.replace('原版 GPT Researcher：本次实际结果','原版 GPT Researcher：S 辅助写作样本')
  page=page.replace('本次不能形成三份成功研究报告的质量排名；失败不能作为原版普遍能力差的证据。','本次是人工提供既存四份正文后的原生写作结果；没有运行搜索，不代表原版端到端检索成功，也不是三路严格同证据对照。')
  page=page.replace('免费原生 Duckduckgo 检索器，ddgs 9.16.1；实际底层包含多搜索引擎，HTTP 请求次数未知。','只使用保存的四份 document 正文与来源元数据；未输入增强版报告、模型证据结论或图片。原生 write_report(ext_context) 入口，零新增检索。')
  (ROOT/'reports/benchmark-original-shared-022.md').write_text(report,encoding='utf8')
 for suffix,body in [('json',json.dumps(data,ensure_ascii=False,indent=2)),('html',page)]:
  (ROOT/f'reports/benchmark-original-{"shared-022" if SHARED else "021"}.{suffix}').write_text(body,encoding='utf8')
 print(json.dumps({'probe':data['probe']['status'],'run':data['run']['status'],'model_calls':len(data['run'].get('model_http',[]))}))
if __name__=='__main__':
 OUT.mkdir(parents=True,exist_ok=True)
 mode=sys.argv[1]
 if mode=='--child-probe':sys.exit(0 if probe() else 2)
 if mode=='--child-run':asyncio.run(research())
 if mode=='--probe':
  if (OUT/'probe.json').exists():raise SystemExit('probe already recorded; refusing repeat')
  supervise('probe',90);artifact_report()
 if mode=='--run':
  if (OUT/'ledger.json').exists():raise SystemExit('run already recorded; refusing repeat')
  if json.loads((FIRST/'probe.json').read_text(encoding='utf8'))['status']!='reachable':raise SystemExit('free retriever probe failed')
  supervise('run',720);artifact_report()
 if mode=='--summarize':artifact_report()
 if mode=='--prepare-shared':
  if not SHARED or (OUT/'input-documents.json').exists():raise SystemExit('shared input already frozen or missing mode')
  import httpx
  task=httpx.get('http://127.0.0.1:8765/api/research/de55d12f392a420fb051b436e914c516',timeout=10).json()
  if task.get('revision_id')!=8 or len(task.get('documents',[]))!=4:raise SystemExit('shared input revision mismatch')
  fields=['document_id','url','title','content','read_depth','content_truncated','published_at','fetched_at']
  docs=[{k:d.get(k) for k in fields} for d in task['documents']]
  write('input-documents.json',docs)
  write('input-manifest.json',{'task_id':task['task_id'] if 'task_id' in task else 'de55d12f392a420fb051b436e914c516','revision_id':8,'scope':'documents raw saved body only; no generated report/evidence conclusions/images','captured_at':now(),'documents':[{'document_id':d['document_id'],'url':d['url'],'content_bytes':len(d['content'].encode()),'content_sha256':hashlib.sha256(d['content'].encode()).hexdigest()} for d in docs]})

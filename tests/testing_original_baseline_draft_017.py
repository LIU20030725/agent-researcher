"""Dry-run baseline preparation. No live execution path or dependency installation."""
import asyncio,html,importlib.util,json,os,sys,tempfile,traceback
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'upstream'),str(ROOT)]
from offline_transport_guard import deny_external_network
MODEL='deepseek-v4.1-flash-1017'
CONFIG={'RETRIEVER':'duckduckgo','FAST_LLM':'openai:'+MODEL,'SMART_LLM':'openai:'+MODEL,'STRATEGIC_LLM':'openai:'+MODEL,'CONTEXT_FILTER':'keyword','IMAGE_GENERATION_ENABLED':False,'MCP_STRATEGY':'disabled','MCP_SERVERS':[],'LANGUAGE':'chinese','REPORT_SOURCE':'web','SCRAPER':'bs','MAX_SCRAPER_WORKERS':1,'MAX_ITERATIONS':2,'MAX_SEARCH_RESULTS_PER_QUERY':3,'TOTAL_WORDS':2000,'FAST_TOKEN_LIMIT':6000,'SMART_TOKEN_LIMIT':8000,'STRATEGIC_TOKEN_LIMIT':6000,'LLM_KWARGS':{'max_retries':0,'timeout':45}}
checks=[];network=[];calls=[]
def check(name,fn):
 try:fn();checks.append({'name':name,'status':'pass'})
 except Exception as e:checks.append({'name':name,'status':'fail','error_type':type(e).__name__})
with tempfile.TemporaryDirectory(prefix='original-dry-') as tmp,deny_external_network(network),patch.dict(os.environ,{},clear=True):
 from gpt_researcher.config.config import Config
 from gpt_researcher.actions import retriever as r
 from gpt_researcher.utils import llm
 p=Path(tmp)/'config.json';p.write_text(json.dumps(CONFIG),encoding='utf8');cfg=Config(str(p))
 def config_check():
  for role in ['fast','smart','strategic']:
   assert getattr(cfg,role+'_llm_provider')=='openai' and getattr(cfg,role+'_llm_model')==MODEL
  assert cfg.context_filter=='keyword' and cfg.image_generation_enabled is False and cfg.mcp_strategy=='disabled'
 check('three_roles_same_model_no_external_filter',config_check)
 def retriever_check():
  with patch.object(r,'get_default_retriever',side_effect=AssertionError('paid fallback prohibited')):
   classes=r.get_retrievers({},cfg);assert len(classes)==1 and classes[0].__name__=='Duckduckgo'
 check('explicit_original_duckduckgo_without_tavily_fallback',retriever_check)
 def provider_check():
  class Fake:
   async def get_chat_response(self,*a,**kw):return 'mock completion'
  def factory(provider,**kw):calls.append({'provider':provider,'model':kw['model'],'base_url_matches':kw.get('openai_api_base')=='https://token.x2robot.com:13033/v1','max_retries':kw.get('max_retries')});return Fake()
  async def run():
   for role in ['fast','smart','strategic']:
    result=await llm.create_chat_completion([{'role':'user','content':'offline fixture'}],model=getattr(cfg,role+'_llm_model'),llm_provider=getattr(cfg,role+'_llm_provider'),llm_kwargs=cfg.llm_kwargs,max_tokens=getattr(cfg,role+'_token_limit'));assert result=='mock completion'
  with patch.object(llm,'get_llm',factory),patch.dict(os.environ,{'OPENAI_BASE_URL':'https://token.x2robot.com:13033/v1'}):asyncio.run(run())
  assert len(calls)==3 and all(c['provider']=='openai' and c['model']==MODEL and c['base_url_matches'] and c['max_retries']==0 for c in calls)
 check('actual_completion_factory_three_role_gateway_wiring_mocked',provider_check)
result={'execution_status':'not_run','scope':'Original Config/retriever factory and three completion-role mock calls; not full research execution','config_draft':CONFIG,'checks':checks,'passed':sum(x['status']=='pass' for x in checks),'failed':sum(x['status']=='fail' for x in checks),'mock_provider_calls':calls,'network_attempts':network,'real_source_calls':0,'real_model_calls':0,'blockers':['Gateway authentication pending user key path or explicit no-auth confirmation','ddgs dependency absent; no install performed','Free retriever live reachability unverified','Original application may retry LLM up to10 times; SDK max_retries0 alone is insufficient; total-call/token external enforcement not implemented','DDGS hidden underlying request count unknown; cannot claim strict equal HTTP budget'],'limits':['Mock factory verifies configured role entrances only, not every complete research branch','Models differ across arms: product-level comparison, not enhancement causal effect','Draft values must be frozen with other arms; no automatic paid fallback or image generation','This script has no live execution option']}
for ext,value in [('json',json.dumps(result,ensure_ascii=False,indent=2)),('html','<!doctype html><meta charset="utf-8"><h1>Original baseline dry-run draft</h1><pre>'+html.escape(json.dumps(result,ensure_ascii=False,indent=2))+'</pre>')]:
 (ROOT/f'reports/testing-original-baseline-017.{ext}').write_text(value,encoding='utf8')
print(json.dumps({'passed':result['passed'],'failed':result['failed'],'execution_status':'not_run'}));sys.exit(bool(result['failed']))

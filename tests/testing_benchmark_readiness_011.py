"""Read-only local baseline readiness. No services, model calls, credential values or installs."""
import hashlib,html,importlib.metadata,json,os,subprocess,sys,tempfile,traceback
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from offline_transport_guard import deny_external_network
observations={};network=[]
observations['upstream_commit']=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT/'upstream',text=True).strip()
observations['upstream_dirty']=bool(subprocess.check_output(['git','status','--porcelain'],cwd=ROOT/'upstream',text=True).strip())
observations['python']=sys.version.split()[0]
packages=['gpt-researcher','langchain','langchain-core','langchain-openai','langchain-community','langgraph','openai','ddgs','tavily-python','python-dotenv','beautifulsoup4','lxml']
observations['dependencies']={}
for package in packages:
 try:observations['dependencies'][package]={'installed':True,'version':importlib.metadata.version(package)}
 except importlib.metadata.PackageNotFoundError:observations['dependencies'][package]={'installed':False,'version':None}
keys=['OPENAI_API_KEY','RESEARCH_GATEWAY_API_KEY','TAVILY_API_KEY','ANTHROPIC_API_KEY','GOOGLE_API_KEY']
observations['environment_key_presence']={key:bool(os.environ.get(key)) for key in keys}
observations['config_files']={str(p.relative_to(ROOT)):p.is_file() for p in [ROOT/'.env',ROOT/'.env.local',ROOT/'upstream/.env',ROOT/'work/model-config.local.json']}
cfg=ROOT/'work/model-config.local.json'
if cfg.is_file():
 data=json.loads(cfg.read_text(encoding='utf-8-sig'));envname=data.get('api_key_env');model=data.get('model')
 observations['gateway_config']={'confirmed_model':'deepseek-v4.1-flash-1017','model_matches_confirmed':model=='deepseek-v4.1-flash-1017','auth_status':'pending_key_or_explicit_noauth_confirmation','model_nonplaceholder':bool(isinstance(model,str) and model and not model.startswith('REPLACE_')),'referenced_key_environment_present':bool(isinstance(envname,str) and os.environ.get(envname)),'endpoint_configured':bool(data.get('base_url'))}
# Import original package from exact checkout under isolated temporary cwd; no inference or help CLI.
prior=Path.cwd()
with tempfile.TemporaryDirectory(prefix='gptr-import-readiness-') as tmp,deny_external_network(network):
 os.chdir(tmp);sys.path.insert(0,str(ROOT/'upstream'))
 try:
  from gpt_researcher import GPTResearcher
  observations['upstream_import']={'success':True,'module':GPTResearcher.__module__}
 except Exception as e:observations['upstream_import']={'success':False,'error_type':type(e).__name__,'error':'dependency/import failure; no credentials logged'}
 finally:os.chdir(prior)
observations['external_network_attempts']=network
observations['real_model_calls']=0
observations['real_source_calls']=0
observations['defaults']={'retriever':'tavily','model_auth':'API provider; existing Codex ChatGPT sign-in is not a GPTR API key','image_generation_enabled':False}
observations['execution_status']='not_run'
observations['limits']=['Import success does not prove provider model access or free search availability','Current process environment absence does not prove keys absent from user secret stores','No account balance, billing or network API was inspected','No dependencies installed or upstream code modified']
for ext,value in [('json',json.dumps(observations,ensure_ascii=False,indent=2)),('html','<!doctype html><meta charset="utf-8"><h1>Original GPTR local readiness</h1><pre>'+html.escape(json.dumps(observations,ensure_ascii=False,indent=2))+'</pre>')]:
 (ROOT/f'reports/testing-benchmark-readiness-011.{ext}').write_text(value,encoding='utf8')
print(json.dumps(observations,ensure_ascii=False,indent=2))

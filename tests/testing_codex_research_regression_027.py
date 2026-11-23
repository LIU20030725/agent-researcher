"""Narrow offline regression; no service startup or real source/model calls."""
import hashlib,html,inspect,json,subprocess,sys
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root))
from offline_transport_guard import deny_external_network
checks=[];network=[]
with deny_external_network(network):
 from research_service import codex_research as c
 brief={'sources':['arxiv','patents'],'max_results':1}
 for platform in brief['sources']:
  q={'platform':platform,'question':'one route','query':'optical tactile sensing','max_results':1}
  assert c.validate_plan({'objective':'compare routes','queries':[q]},brief)['queries'][0]['query']==q['query']
  c.validate_review({'documents':[],'gaps':[],'supplemental_queries':[q]},{'brief':brief,'documents':[]})
  q['query']='optical tactile sensor finger integration'
  for phase in ['plan','review']:
   try:
    if phase=='plan':c.validate_plan({'objective':'comparison','queries':[q]},brief)
    else:c.validate_review({'documents':[],'gaps':[],'supplemental_queries':[q]},{'brief':brief,'documents':[]})
   except c.CodexError:pass
   else:raise AssertionError('five terms accepted')
  checks.append({'name':platform+'_initial_and_supplement_term_limit','status':'pass'})
 source=inspect.getsource(c.run_research)
 assert '2至4' in source and 'AND' in source and '两个替代方案' in source
 checks.append({'name':'planning_review_prompt_route_guidance_static_only','status':'pass'})
js=r"""
const fs=require('fs'),vm=require('vm'),assert=require('assert'),ts=require('./frontend/node_modules/typescript');const m={exports:{}};vm.runInThisContext('(function(module,exports){'+ts.transpileModule(fs.readFileSync('frontend/lib/research/queryStatus.ts','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText+'})')(m,m.exports);const fn=m.exports.plannedQueryStatus,q={platform:'arxiv',query:'optical tactile sensing'};
for(const [status,expected]of [['completed','executed'],['rate_limited','failed'],['network_error','failed'],['budget_skipped','skipped'],['cancelled','stopped'],['running','unknown'],['pending','unknown']])assert.equal(fn(q,{status:'failed',executions:[{...q,status}]},'partial'),expected);
assert.equal(fn(q,{status:'failed',executions:[]},'partial'),'not_run');assert.equal(fn(q,{status:'failed'},'partial'),'unknown');assert.equal(fn(q,{status:'running',executions:[{...q,status:'running'}]},'running'),'searching');assert.equal(fn(q,{status:'failed',executions:[{...q,platform:'patents',status:'completed'}]},'partial'),'not_run');assert.equal(fn(q,{status:'failed',executions:[{...q,query:'different',status:'completed'}]},'partial'),'not_run');
assert(fs.readFileSync('frontend/lib/research/local.ts','utf8').includes('plannedQueryStatus(q,task.codex_research,task.status)'));console.log('status mapping and wiring pass');
"""
subprocess.run(['node','-e',js],cwd=root,check=True,capture_output=True,text=True)
checks.append({'name':'terminal_active_unknown_exact_query_status_and_wiring','status':'pass'})
files=['research_service/codex_research.py','frontend/lib/research/queryStatus.ts','frontend/lib/research/local.ts']
result={'scope':'Narrow actual validators and TypeScript helper plus static wiring/prompt checks; not browser or semantic search-quality proof','checks':checks,'passed':len(checks),'failed':0,'network_attempts':network,'real_model_calls':0,'real_source_calls':0,'source_hashes':{p:hashlib.sha256((root/p).read_bytes()).hexdigest()for p in files},'limits':['2–4 terms is guidance; enforced bound is maximum four, not minimum two.','Route separation is model instruction, not semantic validation.','No claim of successful live report or browser status rendering.','026 live failure remains unchanged.']}
for ext in ['json','html']:
 (root/f'reports/testing-codex-research-regression-027.{ext}').write_text(json.dumps(result,ensure_ascii=False,indent=2) if ext=='json' else '<!doctype html><meta charset="utf-8"><h1>查询与终态显示定向回归</h1><pre>'+html.escape(json.dumps(result,ensure_ascii=False,indent=2))+'</pre>',encoding='utf8')
print(json.dumps({'passed':len(checks),'failed':0}))

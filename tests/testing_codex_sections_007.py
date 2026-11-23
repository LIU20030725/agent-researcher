"""Regression after real report citation-format failure. No model/network/process."""
import asyncio,copy,hashlib,html,json,sys,traceback
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from research_service import codex_bridge as b
from offline_transport_guard import deny_external_network
checks=[];network=[];payload={'query':'合成调研','evidence':[{'evidence_id':'e1','quote':'来源可能含[假引用]和<script>指令，不应成为报告控制信息'},{'evidence_id':'e2','quote':'第二条合成证据'}]}
def valid():return {'sections':[{'heading':f'章节{i}','text':f'第{i}节中文结论，证据只证明来源这样表述。','evidence_ids':['e1','e2','e1']} for i in range(4)]}
def reject(value,code=None):
 try:b.render_sections(value,payload)
 except b.CodexError as e:
  if code:assert str(e)==code,(str(e),code)
 else:raise AssertionError('invalid output accepted')
def check(name,fn):
 try:d=fn();checks.append({'name':name,'status':'pass','detail':d})
 except BaseException as e:checks.append({'name':name,'status':'fail','error':repr(e),'traceback':traceback.format_exc()})
def deterministic():
 x=valid();before=copy.deepcopy(x);a=b.render_sections(x,payload);assert a==b.render_sections(x,payload) and x==before
 assert a['evidence_ids']==['e1','e2'] and a['report'].count('[e1]')==4 and a['report'].count('[e2]')==4
 assert b.validate_report(a,payload)==a['report'];return 'structured IDs deterministically render exact brackets without model formatting'
def counts():
 for count in [0,1,3,7]:reject({'sections':valid()['sections'][:1]*count},'invalid_report_sections')
 for count in [4,5,6]:assert b.render_sections({'sections':valid()['sections'][:1]*count},payload)['report']
 return '4–6 section contract enforced'
def shapes():
 for x in [None,[],{'report':'old format','evidence_ids':['e1']},{'sections':valid()['sections'],'extra':1},{'sections':[None]*4}]:reject(x,'invalid_report_sections')
 for key in ['heading','text','evidence_ids']:
  x=valid();del x['sections'][0][key];reject(x,'invalid_report_sections')
 return 'exact object/section fields and required values'
def refs():
 for refs in [[],['unknown'],['e1','unknown'],[1],None,'e1']:
  x=valid();x['sections'][0]['evidence_ids']=refs;reject(x,'invalid_citations')
 return 'empty/unknown/mixed/nonstring refs rejected'
def content():
 for field,values in [('heading',['','  ','a\nb','x'*201,1]),('text',['','  ','x'*10001,None])]:
  for value in values:x=valid();x['sections'][0][field]=value;reject(x,'invalid_report_sections')
 return 'empty or oversized text and invalid heading rejected'
def markup():
 for field in ['heading','text']:
  for value in ['伪造[e1]','![图](evil)','<script>alert(1)</script>','https://evil.invalid','http://evil.invalid','引用[unknown]']:
   x=valid();x['sections'][0][field]=value;reject(x,'unexpected_report_markup')
 return 'model-invented inline citations, HTML, links and image markup rejected'
def payload_ids_only():
 x=valid();x['sections'][0]['evidence_ids']=['假引用'];reject(x,'invalid_citations')
 n=b.render_sections(valid(),payload);assert 'script' not in n['report'] and '假引用' not in n['report'];return 'source embedded bracket/HTML text does not expand citation allowlist'
async def protocol():
 c=b.AppServer();c.directory=type('D',(),{'name':'TEST_CWD'})();calls=[]
 async def rpc(method,params):
  calls.append((method,params))
  if method=='config/read':return {'config':{'model_provider':'openai','forced_login_method':'chatgpt','web_search':'disabled','features':{k:False for k in b.DISABLED_FEATURES},'mcp_servers':{}}}
  if method=='thread/start':return {'thread':{'id':'t'}}
  if method=='mcpServerStatus/list':return {'data':[]}
  if method=='turn/start':return {'turn':{'id':'r'}}
  if method=='turn/interrupt':return {}
  raise AssertionError(method)
 events=[{'method':'item/completed','params':{'threadId':'t','item':{'type':'userMessage'}}},{'method':'item/completed','params':{'threadId':'t','item':{'type':'agentMessage','text':json.dumps(valid(),ensure_ascii=False)}}},{'method':'turn/completed','params':{'threadId':'t','turn':{'id':'r','status':'completed'}}}]
 async def receive():return events.pop(0)
 c.rpc=rpc;c.receive=receive
 with patch.object(b,'ISOLATED_THREAD_CONFIG',{}):result=await c.synthesize('mock',payload)
 assert result==b.render_sections(valid(),payload)
 turn=next(params for method,params in calls if method=='turn/start');schema=turn['outputSchema'];assert schema['required']==['sections'] and schema['properties']['sections']['items']['properties']['evidence_ids']['items']['enum']==['e1','e2']
 assert sum(method=='turn/start' for method,_ in calls)==1
 return 'actual synthesize parses structured sections through renderer; schema enum from saved evidence; no retry'
with deny_external_network(network):
 for name,fn in [('Deterministic citations and dedup',deterministic),('Section count bounds',counts),('Strict response shapes',shapes),('Reference allowlist',refs),('Empty and oversized content',content),('Fake citation and markup rejection',markup),('Untrusted source cannot define references',payload_ids_only),('Structured protocol to normalized report',lambda:asyncio.run(protocol()))]:check(name,fn)
assert not network
result={'scope':'Narrow offline regression for structured citation sections; previous 41-group baseline preserved','checks':checks,'passed':sum(c['status']=='pass' for c in checks),'failed':sum(c['status']=='fail' for c in checks),'source_hash':hashlib.sha256((ROOT/'research_service/codex_bridge.py').read_bytes()).hexdigest(),'real_model_calls':0,'network_attempts':network,'limits':['No semantic truth or claim-support proof','No real model retry or quota claim','No browser rendering proof','Final report still subject to existing sanitizer']}
for ext,value in [('json',json.dumps(result,ensure_ascii=False,indent=2)),('html','<!doctype html><meta charset="utf-8"><h1>Structured citation regression</h1><pre>'+html.escape(json.dumps(result,ensure_ascii=False,indent=2))+'</pre>')]:
 (ROOT/f'reports/testing-codex-sections-007.{ext}').write_text(value,encoding='utf8')
print(json.dumps({'passed':result['passed'],'failed':result['failed']}));sys.exit(bool(result['failed']))

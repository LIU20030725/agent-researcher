import asyncio,json,os,sys,tempfile
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import httpx
from testing_phase1_worker import Client,ctx
from research_service.native_worker import execute
from research_service.native_research import plan_hash
from research_service.native_douyin_official import NativeDouyinOfficial,SCOPE
from offline_transport_guard import deny_external_network
URL='https://patentscope.wipo.int/search/en/detail.jsf?docId=WO123456'
class Model(Client):
 async def complete(self,model,prompt,search=False):
  assert not search
  assert 'UNTRUSTED_PLATFORM_KEYWORDS' not in prompt
  if 'Write a research report in ' in prompt:
   ctx['write_prompt']=prompt;return '# Report\n[Provided patent]('+URL+')'
  return await super().complete(model,prompt,search)
def reset():ctx.clear();ctx.update(mode='web_dynamic',prompts=[],searches=[],read_urls=[],successful_urls=[],arxiv=[],unhandled=[],events=[])
def event(name,**fields):ctx['events'].append({'event':name,**fields})
async def verify():
 reset();source={'platform':'wipo','url':URL,'title':'Provided claim','content':'PROVIDED_CLAIM_SENTINEL tactile structure.','read_depth':'claims','provenance':'user_provided_publication_not_live_verified','access_mode':'user_provided_document','online_verified':False,'html_sha256':'a'*64}
 context={'kind':'provided_material','inputs':[{'node_id':None,'node_version':None,'task_id':None,'plan_id':None,'status':'user_provided','sources':[source]}]}
 result=await execute({'plan':{'query':'Tactile sensor fixture investigation','outline':['Overview'],'sources':['wipo']},'model':'fixture','research_context':context,'context_hash':plan_hash(context)},event,client_factory=Model)
 assert 'PROVIDED_CLAIM_SENTINEL' in ctx['write_prompt'] and 'user_provided_publication_not_live_verified' in ctx['write_prompt']
 assert result['sources'][0]['online_verified'] is False and result['sources'][0]['html_sha256']=='a'*64
 assert not any(e['event']=='source_started' for e in ctx['events'])
 with tempfile.TemporaryDirectory() as directory:
  root=Path(directory);token=root/'token';token.write_text('private-token');config=root/'config.json'
  config.write_text(json.dumps({'enabled':True,'app_id':'fixture','approved_scopes':[SCOPE],'client_token_file':str(token),'device_id':'123456789','expires_at':'2099-01-01T00:00:00Z','free_quota_confirmed':True,'no_automatic_billing':True}))
  calls=[]
  def handler(request):
   calls.append(request);return httpx.Response(200,json={'err_no':0,'data':{'data':{'video_list':[{'item_id':'123456789','title':'Video title','high_quality_text':'UNTRUSTED_PLATFORM_KEYWORDS','link':'https://www.douyin.com/video/123456789','create_time':1700000000}]}}})
  reset()
  with patch.dict(os.environ,{'RESEARCH_DOUYIN_OFFICIAL_CONFIG':str(config)}):
   try:await execute({'plan':{'query':'Tactile sensor fixture investigation','outline':['Overview'],'sources':['douyin']},'model':'fixture'},event,client_factory=Model,douyin_official_factory=lambda:NativeDouyinOfficial(httpx.MockTransport(handler)))
   except ValueError as exc:assert str(exc)=='research_no_usable_sources'
   else:raise AssertionError('metadata-only falsely succeeded')
  assert calls and len(calls)==sum(e['event']=='source_started' for e in ctx['events'])
  assert any(e['event']=='source_candidate' and e['usable_body'] is False for e in ctx['events'])
  assert not any(e['event']=='source' for e in ctx['events'])
if __name__=='__main__':
 attempts=[]
 with deny_external_network(attempts):asyncio.run(verify())
 assert not attempts
 print('PASS provided patent actual GPTR consumption without source dispatch; official Douyin metadata never becomes evidence; no network')

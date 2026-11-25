import asyncio,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from testing_phase1_worker import Client,ctx
from offline_transport_guard import deny_external_network
from research_service.native_worker import execute
from research_service.native_research import NativePlan
class Web:
 max_redirects=0
 async def fetch(self,url,query):
  assert url=='https://www.gov.cn/policy/fixture'
  return dict(url=url,original_id=url,platform='web',title='Policy',content='Synthetic original policy evidence.',read_depth='page_text',content_truncated=False,query=query)
class Model(Client):
 async def complete(self,model,prompt,search=False):
  if search:
   assert 'site:www.gov.cn' in prompt
   return {'sources':[{'url':'https://evil.example/fixture','title':'Outside','snippet':'Reject'},{'url':'https://www.gov.cn/policy/fixture','title':'Policy','snippet':'Public'}]}
  if 'Write a research report in ' in prompt:
   ctx['write_prompt']=prompt
   return '# Report\n[Policy](https://www.gov.cn/policy/fixture)'
  return await super().complete(model,prompt,search)
async def verify():
 old=NativePlan(query='Fixture',outline=['Overview'],sources=['web']).model_dump()
 assert 'source_domains' not in old
 scoped=NativePlan(query='Fixture',outline=['Overview'],sources=['company_ir'],source_domains={'company_ir':['example.org']}).model_dump()
 assert scoped['source_domains']=={'company_ir':['example.org']}
 ctx.clear();ctx.update(mode='web_dynamic',prompts=[],searches=[],read_urls=[],successful_urls=[],arxiv=[],unhandled=[],events=[])
 result=await execute({'plan':{'query':'Tactile sensor fixture investigation','outline':['Overview'],'sources':['gov_cn']},'model':'fixture-model'},lambda name,**fields:ctx['events'].append({'event':name,**fields}),client_factory=Model,web_factory=Web)
 assert result['sources'][0]['platform']=='gov_cn' and result['sources'][0]['extraction_backend']=='web'
 assert 'Synthetic original policy evidence.' in ctx['write_prompt']
 assert any(e['event']=='source_candidate_rejected' for e in ctx['events'])
if __name__=='__main__':
 attempts=[]
 with deny_external_network(attempts): asyncio.run(verify())
 assert not attempts
 print('Site discovery exact scope, writer consumption, legacy plan serialization passed; no network')

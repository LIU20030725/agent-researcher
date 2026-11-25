import asyncio,base64,sys,os
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import httpx
from testing_phase1_worker import Client,ctx
from testing_native_github_content import repo,issue,release
from offline_transport_guard import deny_external_network
from research_service.native_github_content import NativeGitHub
from research_service.native_worker import execute
class Model(Client):
 async def complete(self,model,prompt,search=False):
  assert not search
  if 'Write a research report in ' in prompt:
   ctx['write_prompt']=prompt
   return '# Report\n[Issue](https://github.com/org/repo/issues/2)'
  return await super().complete(model,prompt,search)
async def verify():
 calls=[]
 def handler(request):
  calls.append(request)
  if request.url.path=='/search/repositories': data={'items':[repo]}
  elif request.url.path=='/search/issues': data={'items':[issue]}
  elif request.url.path.endswith('/issues/2'): data=issue
  elif request.url.path.endswith('/releases'): data=[release]
  elif request.url.path.endswith('/releases/3'): data=release
  elif request.url.path.endswith('/readme'): data={'encoding':'base64','content':base64.b64encode(b'Readme evidence').decode(),'html_url':'https://github.com/org/repo/blob/main/README.md','path':'README.md','sha':'a'*40}
  else: raise AssertionError(request.url.path)
  return httpx.Response(200,json=data)
 ctx.clear();ctx.update(mode='web_dynamic',prompts=[],searches=[],read_urls=[],successful_urls=[],arxiv=[],unhandled=[],events=[])
 with patch.dict(os.environ,{'RESEARCH_GITHUB_TOKEN_FILE':''}):
  result=await execute({'plan':{'query':'Tactile sensor fixture investigation','outline':['Overview'],'sources':['github']},'model':'fixture-model'},lambda name,**fields:ctx['events'].append({'event':name,**fields}),client_factory=Model,github_factory=lambda:NativeGitHub(httpx.MockTransport(handler)))
 assert len(calls)==len([e for e in ctx['events'] if e['event']=='source_started'])
 assert any(s['read_depth']=='issue_text' for s in result['sources'])
 assert 'Issue body' in ctx['write_prompt']
 assert any(e['event']=='source_component_status' and e['component']=='discussions' and e['state']=='unconfigured' for e in ctx['events'])
if __name__=='__main__':
 attempts=[]
 with deny_external_network(attempts): asyncio.run(verify())
 assert not attempts
 print('PASS actual NativeGitHub+GPTR callback dispatch accounting and component scopes; no network')

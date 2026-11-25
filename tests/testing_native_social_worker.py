import asyncio,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from testing_phase1_worker import Client,ctx
from offline_transport_guard import deny_external_network
from research_service.native_worker import execute
class Adapter:
 def configuration_status(self): return {'status':'unverified'}
 async def search(self,query,limit=3): return [{'original_id':'fixture','url':'https://www.youtube.com/watch?v=abcdefghijk','title':'Video'}]
 async def fetch(self,identity,query): return {'original_id':identity,'url':'https://www.youtube.com/watch?v=abcdefghijk','platform':'youtube','title':'Video','query':query,'content':'Synthetic saved video description.','read_depth':'description','content_kind':'video_metadata','video_content_read':False,'transcript_read':False,'request_accounting':'tool_operation_internal_http_unknown','content_truncated':False}
class Model(Client):
 async def complete(self,model,prompt,search=False):
  assert not search
  if 'Write a research report in ' in prompt:
   ctx['write_prompt']=prompt
   return '# Report\n[Video](https://www.youtube.com/watch?v=abcdefghijk)'
  return await super().complete(model,prompt,search)
async def verify():
 ctx.clear();ctx.update(mode='web_dynamic',prompts=[],searches=[],read_urls=[],successful_urls=[],arxiv=[],unhandled=[],events=[])
 result=await execute({'plan':{'query':'Tactile sensor fixture investigation','outline':['Overview'],'sources':['youtube']},'model':'fixture-model'},lambda name,**fields:ctx['events'].append({'event':name,**fields}),client_factory=Model,youtube_factory=Adapter)
 source=result['sources'][0]
 assert source['read_depth']=='description' and source['video_content_read'] is False and source['transcript_read'] is False
 assert 'Synthetic saved video description.' in ctx['write_prompt']
 assert all(e['request_accounting']=='tool_operation_internal_http_unknown' for e in ctx['events'] if e['event']=='source_started')
if __name__=='__main__':
 attempts=[]
 with deny_external_network(attempts): asyncio.run(verify())
 assert not attempts
 print(json.dumps({'passed':'actual GPTR consumes metadata scope and preserves unknown internal HTTP accounting','network_attempts':attempts}))

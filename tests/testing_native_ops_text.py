"""OPS official constituent shapes with synthetic transport; no patent requests."""
import asyncio,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import httpx
from research_service.native_patents import NativeOPS
from testing_native_patents import XML,CONFIG,PUBLICATION
from offline_transport_guard import deny_external_network
REF='<publication-reference><document-id document-id-type="docdb"><country>EP</country><doc-number>1000000</doc-number><kind>A1</kind></document-id></publication-reference>'
AVAIL=('<world-patent-data><fulltext-inquiry><inquiry-result>'+REF+''.join('<fulltext-instance system="ops.epo.org" lang="EN" desc="'+kind+'"><fulltext-format-options><fulltext-format>text-only</fulltext-format></fulltext-format-options></fulltext-instance>' for kind in ('claims','description'))+'</inquiry-result></fulltext-inquiry></world-patent-data>').encode()
def part(kind):
 body='<claim num="1"><claim-text>OPS_CLAIM_SENTINEL sensor component.</claim-text></claim>' if kind=='claims' else '<p num="0001">OPS_DESCRIPTION_SENTINEL physical construction.</p>'
 return ('<fulltext-documents><fulltext-document><bibliographic-data>'+REF+'</bibliographic-data><'+kind+' lang="EN">'+body+'</'+kind+'></fulltext-document></fulltext-documents>').encode()
def adapter_for(mode,calls):
 def handler(request):
  calls.append(request.url.path)
  path=request.url.path
  if path.endswith('accesstoken'):return httpx.Response(200,json={'access_token':'private-token','expires_in':'1199'})
  if path.endswith('/fulltext'):return httpx.Response(200,content=AVAIL.replace(b'A1',b'B1') if mode=='wrong_availability' else AVAIL)
  if path.endswith('/claims'):
   if mode=='limited':return httpx.Response(429)
   return httpx.Response(200,content=part('claims').replace(b'A1',b'B1') if mode=='wrong_content' else part('claims'))
  if path.endswith('/description'):return httpx.Response(200,content=part('description'))
  if mode=='no_abstract' and path.endswith('/abstract'):return httpx.Response(404)
  return httpx.Response(200,content=XML)
 adapter=NativeOPS(CONFIG,httpx.MockTransport(handler));adapter.search_interval=0;return adapter
async def verify():
 for mode in ('ok','wrong_availability','wrong_content','limited','no_abstract'):
  calls=[];adapter=adapter_for(mode,calls);await adapter.search('fixture',1);doc=await adapter.fetch(PUBLICATION,'fixture')
  assert doc['full_patent_read'] is False and doc['legal_status_read'] is False
  assert 'private-token' not in json.dumps(doc)
  if mode=='wrong_availability':
   assert len(calls)==4 and doc['read_depth']=='abstract' and doc['patent_read_status']['availability']['status']=='failed'
  elif mode=='limited':
   assert len(calls)==5 and doc['channel_status']=='rate_limited' and doc['patent_read_status']['description']['status']=='not_dispatched'
  else:
   assert len(calls)==6 and 'OPS_DESCRIPTION_SENTINEL' in doc['content']
   assert doc['patent_sections'][-1]['entries'][0]['number']=='0001'
   if mode=='wrong_content': assert 'OPS_CLAIM_SENTINEL' not in doc['content']
   else: assert 'OPS_CLAIM_SENTINEL' in doc['content']
 from testing_phase1_worker import Client,ctx
 from research_service.native_worker import execute
 class Model(Client):
  async def complete(self,model,prompt,search=False):
   assert not search
   if 'Write a research report in ' in prompt:
    ctx['write_prompt']=prompt
    return '# Report\n[Claims](https://ops.epo.org/3.2/rest-services/published-data/publication/docdb/EP.1000000.A1/claims)'
   return await super().complete(model,prompt,search)
 ctx.clear();ctx.update(mode='web_dynamic',prompts=[],searches=[],read_urls=[],successful_urls=[],arxiv=[],unhandled=[],events=[])
 calls=[]
 result=await execute({'plan':{'query':'Tactile sensor fixture investigation','outline':['Overview'],'sources':['epo_ops']},'model':'fixture'},lambda name,**fields:ctx['events'].append({'event':name,**fields}),client_factory=Model,ops_factory=lambda:adapter_for('ok',calls))
 assert 'OPS_CLAIM_SENTINEL' in ctx['write_prompt'] and 'OPS_DESCRIPTION_SENTINEL' in ctx['write_prompt']
 assert result['sources'][0]['patent_read_status']['description']['status']=='read'
 assert len(calls)==len([e for e in ctx['events'] if e['event']=='source_started'])
 assert len(result['sources'])==1
if __name__=='__main__':
 attempts=[]
 with deny_external_network(attempts):asyncio.run(verify())
 assert not attempts
 print('PASS OPS availability/exact-version/claims/description/partial-failure/quota + real GPTR consumption; no network')

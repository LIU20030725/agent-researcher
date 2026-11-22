import os,sys,tempfile,json,asyncio,logging
from pathlib import Path
sys.path[:0]=[str(Path.cwd()),str(Path.cwd()/'tests')];logging.disable(logging.CRITICAL)
import httpx
from offline_transport_guard import deny_external_network
work=tempfile.TemporaryDirectory(dir='work');os.environ['RESEARCH_DB']=str(Path(work.name)/'db')
from research_service import app as m
calls=[];checks=[];attempts=[]
async def single(url,**kw):calls.append(url);return 200,{'content-type':'text/html'},('<html><title>fixture</title><body>'+url+'</body></html>').encode()
m.service.web._single=single
async def main():
 async with m.app.router.lifespan_context(m.app),httpx.AsyncClient(transport=httpx.ASGITransport(app=m.app),base_url='http://testserver') as c:
  async def settle(response):
   assert response.status_code in (200,202),response.text;t=response.json();worker=m.service.workers.get(t['task_id'])
   if worker:await worker
   return (await c.get('/api/research/'+t['task_id'])).json()
  t=await settle(await c.post('/api/research',json={'query':'fixture','sources':['web'],'source_urls':['https://example.com/a'],'max_source_calls':1}));old=t['report'];url='/api/research/'+t['task_id'];assert (await c.get('/api/sources')).json()['web']['additional_source_urls'] is True
  t=await settle(await c.post(url+'/revise',json={'hard_conditions':[],'additional_source_urls':['https://example.com/b','https://example.com/c'],'additional_source_calls':1}));assert calls==['https://example.com/a','https://example.com/b'] and t['report']==old and t['url_ingestion'][1]['status']=='pending'
  t=await settle(await c.post(url+'/resume',json={'mode':'sources','additional_source_calls':1}));assert calls[-1]=='https://example.com/c' and len(calls)==3;checks.append('actual HTTP create/revise/resume A then B then C; partial pending recovery, preserved report and capability marker')
  before=(await c.get(url)).json()
  for route,payload in [('revise',{'hard_conditions':[],'source_urls':['https://example.com/d']}),('resume',{'mode':'assessment','model_call_limit':1,'additional_source_urls':['https://example.com/d']}),('revise',{'hard_conditions':[],'supplemental_queries':{'web':'different query'},'additional_source_calls':1}),('revise',{'hard_conditions':[],'additional_source_urls':['http://127.0.0.1/private'],'additional_source_calls':1})]:
   r=await c.post(url+'/'+route,json=payload);assert r.status_code==(422 if route=='resume' or 'source_urls' in payload else 409),(r.status_code,r.text)
  assert (await c.get(url)).json()==before and len(calls)==3;checks.append('HTTP422 schema errors / HTTP409 service preflight conflicts for old field, assessment URL, ambiguous query and private URL; no mutation/calls')
with deny_external_network(attempts):asyncio.run(main())
m.store.db.close();work.cleanup();assert not attempts
Path('work/coding-additional-urls-api.json').write_text(json.dumps({'checks':checks,'calls':calls,'network_attempts':attempts},indent=2),encoding='utf-8');print(len(checks),'incremental URL API groups passed')

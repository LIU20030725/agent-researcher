import os,sys,json,asyncio,tempfile,logging
from pathlib import Path
sys.path[:0]=[str(Path.cwd()),str(Path.cwd()/'tests')];logging.disable(logging.CRITICAL)
import httpx
from offline_transport_guard import deny_external_network
work=tempfile.TemporaryDirectory(dir='work');os.environ['RESEARCH_DB']=str(Path(work.name)/'db')
from research_service import app as m
brief=json.loads(Path('work/coding-host-discovery-fixture.json').read_text(encoding='utf-8'))['brief'];brief['max_source_calls']=0
from research_service.models import ResearchBrief
brief=ResearchBrief.model_validate(brief).model_dump()
checks=[];attempts=[]
async def main():
 async with m.app.router.lifespan_context(m.app),httpx.AsyncClient(transport=httpx.ASGITransport(app=m.app),base_url='http://testserver') as c:
  for payload in [dict(brief,host_discover={}),dict(brief,host_discovery={})]:
   assert (await c.post('/api/research',json=payload)).status_code==422
  checks.append('API rejects typo and malformed provenance')
  r=await c.post('/api/research',json=brief);assert r.status_code in (200,202),r.text;t=r.json();w=m.service.workers.get(t['task_id'])
  if w:await w
  url='/api/research/'+t['task_id'];t=(await c.get(url)).json();assert t['brief']['host_discovery']==brief['host_discovery'];assert all(e['status']=='pending' for e in t['host_discovery_reads'])
  assert (await c.get('/api/sources')).json()['web']['host_discovery']['new_tasks_only']
  full=(await c.get(url+'/export?format=json')).json();assert full['brief']['host_discovery']==brief['host_discovery']
  md=(await c.get(url+'/export?format=markdown')).text;assert 'fixture.search' in md and 'UNTRUSTED_HOST_SNIPPET_NOT_BODY' not in md
  checks.append('API zero-budget persistence, capability marker and JSON/Markdown exports')
  for route,payload in [('revise',{'hard_conditions':[],'host_discovery':brief['host_discovery']}),('resume',{'host_discovery':brief['host_discovery']})]:assert (await c.post(url+'/'+route,json=payload)).status_code==422
  assert (await c.get(url)).json()==t
  checks.append('unsupported incremental host record rejected without mutation')
with deny_external_network(attempts):asyncio.run(main())
m.store.db.close();work.cleanup();assert not attempts
Path('work/coding-host-discovery-api.json').write_text(json.dumps({'checks':checks,'network_attempts':attempts},indent=2),encoding='utf-8');print(len(checks),'host discovery API groups passed')

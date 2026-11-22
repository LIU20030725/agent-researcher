"""Offline service -> actual YouTube adapter -> MockTransport date bridge checks."""
import sys,json,asyncio,tempfile
from pathlib import Path
sys.path[:0]=[str(Path.cwd()),str(Path.cwd()/'tests')]
import httpx
from offline_transport_guard import deny_external_network
from research_service.service import ResearchService
from research_service.storage import Store
from research_service.models import ResearchBrief
from research_service.youtube import YouTube
from research_service.bilibili import SourceError
from research_service.evidence import date_disposition
attempts=[];records=[]
async def case(dates,expected,cap=1,detail=False):
 with tempfile.TemporaryDirectory(dir='work') as tmp:
  store=Store(str(Path(tmp)/'fixture.sqlite'));svc=ResearchService.__new__(ResearchService);svc.store=store
  task=store.create(ResearchBrief(query='fixture',sources=['youtube'],max_source_calls=cap,max_results=1,**dates).model_dump());seen=[]
  def handler(req):
   stored=store.get(task['task_id']);assert stored['calls_reserved']==len(seen)+1
   params=dict(req.url.params);seen.append({'operation':req.url.path.rsplit('/',1)[-1],'params':params})
   if req.url.path.endswith('/search'):
    items=[{'id':{'videoId':'abcdefghijk'},'snippet':{'title':'fixture','publishedAt':'2024-02-29T12:00:00Z'}}] if detail else []
   else:items=[{'id':'abcdefghijk','snippet':{'title':'fixture detail','publishedAt':'2024-02-29T12:00:00Z'},'contentDetails':{'duration':'PT1M'}}]
   return httpx.Response(200,json={'items':items})
  svc.youtube=YouTube('synthetic-not-a-real-key',free_only=True,transport=httpx.MockTransport(handler))
  error=None
  try:await svc.specialized(task,'youtube')
  except SourceError as exc:error=exc.status
  assert task['calls_reserved']==len(seen)
  if cap==0:assert not seen and error=='quota_exhausted'
  else:
   actual={k:v for k,v in seen[0]['params'].items() if k in ('publishedAfter','publishedBefore')}
   if '--baseline' in sys.argv:assert actual=={} and expected
   else:assert actual==expected,(dates,actual,expected)
   assert seen[0]['params']['q']=='fixture' and seen[0]['params']['maxResults']=='1' and seen[0]['params']['order']=='relevance'
   if detail:assert len(seen)==2 and not any(k.startswith('published') for k in seen[1]['params'])
   else:assert len(seen)==1
  saved=store.get(task['task_id']);assert saved['calls_reserved']==len(seen);assert all(r['retries']==0 for r in saved['source_runs']);store.db.close()
  records.append({'dates':dates,'expected':expected,'requests':seen,'reserved':len(seen),'error':error})
async def main():
 await case({'date_from':'2024-02-29','date_to':'2024-02-29'},{'publishedAfter':'2024-02-29T00:00:00Z','publishedBefore':'2024-02-29T23:59:59.999999Z'})
 if '--baseline' in sys.argv:return
 await case({},{});await case({'date_from':'2024-01-01'},{'publishedAfter':'2024-01-01T00:00:00Z'})
 await case({'date_to':'2024-12-31'},{'publishedBefore':'2024-12-31T23:59:59.999999Z'})
 await case({'date_from':'0001-01-01','date_to':'9999-12-31'},{'publishedAfter':'0001-01-01T00:00:00Z','publishedBefore':'9999-12-31T23:59:59.999999Z'})
 await case({'date_to':'2024-02-29'},{},cap=0)
 await case({'date_to':'2024-02-29'},{'publishedBefore':'2024-02-29T23:59:59.999999Z'},cap=2,detail=True)
 brief={'date_from':'2024-02-29','date_to':'2024-02-29'}
 for stamp,status in [('2024-02-29T00:00:00Z','within_range'),('2024-02-29T23:59:59.999999Z','within_range'),('2024-03-01T00:00:00Z','outside_range'),(None,'unknown')]:assert date_disposition({'published_at':stamp},brief)==status
with deny_external_network(attempts):asyncio.run(main())
assert not attempts
mode='before' if '--baseline' in sys.argv else 'after';Path('work/coding-youtube-date-'+mode+'.json').write_text(json.dumps({'records':records,'network_attempts':attempts,'real_source_model_calls':0},indent=2),encoding='utf-8');print(mode,len(records),'date bridge cases; no network/model/service startup')

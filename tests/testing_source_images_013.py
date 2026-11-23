"""Independent offline image worker/raster tests. Temporary SQLite; no real IO network."""
import asyncio,hashlib,html,io,json,sys,tempfile,traceback
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from bs4 import BeautifulSoup
from PIL import Image
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from research_service import source_images as m
from research_service.storage import Store
from research_service.models import ResearchBrief
from research_service.service import ResearchService
from research_service.bilibili import SourceError
from offline_transport_guard import deny_external_network
checks=[];network=[]
def png(size=(64,64),fmt='PNG'):
 b=io.BytesIO();Image.new('RGB',size,'red').save(b,format=fmt);return b.getvalue()
def rejects(fn):
 try:fn()
 except SourceError:return
 raise AssertionError('Expected SourceError')
def candidate_test():
 soup=BeautifulSoup('<main><img src="http://127.0.0.1/a"><img src="/a.png"><img src="/a.png"><img src="/b.png"><img src="/c.png"><img src="/d.png"></main>','html.parser')
 c=m.candidates(soup,'https://example.com/page','d1');assert len(c)==3 and len({x['asset_id'] for x in c})==3
 assert all(x['status']=='discovered' and x['visual_analysis'] is False for x in c)
def raster_test():
 for fmt,mime in [('PNG','image/png'),('JPEG','image/jpeg'),('WEBP','image/webp')]:
  clean,w,h=m.raster(png(fmt=fmt),mime);assert clean.startswith(b'\x89PNG') and (w,h)==(64,64)
 for body,mime in [(b'<svg/>','image/svg+xml'),(png(),'image/jpeg'),(png((16,64)),'image/png'),(png((2100,2100)),'image/png'),(b'x'*2_000_001,'image/png'),(b'broken','image/png')]:rejects(lambda:m.raster(body,mime))
 b=io.BytesIO();Image.new('RGB',(64,64),'red').save(b,format='PNG',save_all=True,append_images=[Image.new('RGB',(64,64),'blue')]);rejects(lambda:m.raster(b.getvalue(),'image/png'))
async def worker_test(mode):
 with tempfile.TemporaryDirectory(prefix='image-test-') as tmp:
  store=Store(str(Path(tmp)/'temp.sqlite'));s=SimpleNamespace(store=store,workers={},web=SimpleNamespace(network_backend=object()))
  t=store.create(ResearchBrief(query='offline image',sources=['web'],max_source_calls=0).model_dump());candidate=m.candidates(BeautifulSoup('<main><img src="/a.png"></main>','html.parser'),'https://example.com/p','d1')[0]
  t.update(status='partial',report='旧报告',documents=[dict(document_id='d1',url='https://example.com/p',image_candidates=[candidate])],codex_run=dict(status='success',revision_id=1,evidence_ids=['e1']));store.save(t)
  seen=[];entered=asyncio.Event()
  async def fake(self,url):
   n=store.get(t['task_id']);assert n['calls_reserved']==1 and n['brief']['max_source_calls']==1 and n['source_runs'][-1]['provider_requests']==1
   seen.append(url);entered.set()
   if mode=='cancel_running':await asyncio.Event().wait()
   if mode=='timeout':raise TimeoutError()
   if mode=='redirect':return 302,{'location':'https://example.com/next'},b''
   return 200,{'content-type':'image/png'},png()
  with patch.object(m.Web,'_single',fake):
   if mode=='stale':
    rejects(lambda:m.start_image(s,t['task_id'],candidate['asset_id'],2,1));assert store.get(t['task_id'])['calls_reserved']==0
   elif mode=='budget':
    rejects(lambda:m.start_image(s,t['task_id'],candidate['asset_id'],1,0));assert store.get(t['task_id'])['calls_reserved']==0
   else:
    m.start_image(s,t['task_id'],candidate['asset_id'],1,1)
    if mode=='cancel_queued':await ResearchService.cancel(s,t['task_id'])
    elif mode=='cancel_running':await entered.wait();await ResearchService.cancel(s,t['task_id'])
    else:await s.workers[t['task_id']]
    n=store.get(t['task_id']);assert n['report']=='旧报告' and n['report_origin_revision']==1 and n['revisions'][0]['revision_id']==1 and n['revision_id']==2
    assert n['calls_reserved']==1 and t['task_id'] not in s.workers
    a=n['source_images'][-1]
    if mode=='success':
     assert a['status']=='cached' and a['visual_analysis'] is False
     data=(m.cache_dir(store)/(a['sha256']+'.png')).read_bytes();assert hashlib.sha256(data).hexdigest()==a['sha256']
     again=m.start_image(s,t['task_id'],candidate['asset_id'],2,1);assert again['revision_id']==2 and again['calls_reserved']==1 and len(seen)==1
    elif mode.startswith('cancel'):assert a['status']=='cancelled' and n['status']=='cancelled'
    else:assert a['status']=='failed' and n['status']=='partial' and len(seen)==1
    if mode=='cancel_queued':assert seen==[] and n['source_runs'][-1]['provider_requests']==0
  store.db.close()
with deny_external_network(network):
 for name,fn in [('candidates_no_dispatch',candidate_test),('bounded_raster_formats',raster_test)]+[(mode,lambda mode=mode:asyncio.run(worker_test(mode))) for mode in ['success','stale','budget','redirect','timeout','cancel_queued','cancel_running']]:
  try:fn();checks.append(dict(name=name,status='pass'))
  except Exception as e:checks.append(dict(name=name,status='fail',error=repr(e),traceback=traceback.format_exc()))
result=dict(scope='Offline actual image worker and temporary SQLite plus raster; no browser or real image/source/model',checks=checks,passed=sum(x['status']=='pass' for x in checks),failed=sum(x['status']=='fail' for x in checks),network_attempts=network,source_calls=0,model_calls=0,source_hashes={p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in ['research_service/source_images.py','research_service/service.py','research_service/app.py']},limits=['ASGI cache route and browser not yet tested','Fake transport does not verify live server MIME, availability or license'])
for ext,value in [('json',json.dumps(result,ensure_ascii=False,indent=2)),('html','<!doctype html><meta charset="utf-8"><h1>Independent source image checks</h1><pre>'+html.escape(json.dumps(result,ensure_ascii=False,indent=2))+'</pre>')]:
 (ROOT/f'reports/testing-source-images-013.{ext}').write_text(value,encoding='utf-8')
print(json.dumps(dict(passed=result['passed'],failed=result['failed'])));sys.exit(bool(result['failed']))

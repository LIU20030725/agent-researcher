"""New candidate rediscovery worker: actual HTML parser, fake single GET, isolated DB."""
import asyncio,copy,hashlib,html,json,sys,tempfile,traceback
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from research_service import source_images as m
from research_service.storage import Store
from research_service.service import ResearchService
from research_service.bilibili import SourceError
from offline_transport_guard import deny_external_network
checks=[];network=[]
async def run(mode):
 with tempfile.TemporaryDirectory(prefix='discover-test-') as tmp:
  store=Store(str(Path(tmp)/'temp.sqlite'));s=SimpleNamespace(store=store,workers={},web=SimpleNamespace(network_backend=object()))
  t=store.create({'max_source_calls':0,'query':'fixture'});t.update(status='partial',report='old report',evidence=[{'evidence_id':'old'}],documents=[dict(document_id='web:legacy',platform='web',url='https://example.com/p',description='old text',read_depth='page_text')],codex_run={'status':'success','revision_id':1});store.save(t);before=copy.deepcopy(t)
  body=b'<html><title>fresh</title><article><p>This is fresh and different source text for rediscovery.</p><img data-src="/product.png" alt="hand"><img src="/logo.png"></article></html>'
  seen=[];entered=asyncio.Event()
  async def fake(self,url):
   n=store.get(t['task_id']);assert n['calls_reserved']==1 and n['source_runs'][-1]['provider_requests']==1
   seen.append(url);entered.set()
   if mode=='running_cancel':await asyncio.Event().wait()
   if mode=='http_error':return 403,{'content-type':'text/html'},b'no'
   return 200,{'content-type':'text/html'},body
  with patch.object(m.Web,'_single',fake):
   if mode in ['stale','zero_budget','nonweb']:
    if mode=='nonweb':t['documents'][0]['platform']='youtube';store.save(t)
    try:m.start_discovery(s,t['task_id'],'web:legacy',2 if mode=='stale' else 1,0 if mode=='zero_budget' else 1)
    except SourceError:pass
    else:raise AssertionError('must reject before dispatch')
    assert store.get(t['task_id'])['calls_reserved']==0 and seen==[]
   else:
    m.start_discovery(s,t['task_id'],'web:legacy',1,1)
    if mode=='queued_cancel':await ResearchService.cancel(s,t['task_id'])
    elif mode=='running_cancel':await entered.wait();await ResearchService.cancel(s,t['task_id'])
    else:await s.workers[t['task_id']]
    n=store.get(t['task_id']);assert n['report']==before['report'] and n['evidence']==before['evidence'] and n['documents'][0]['description']=='old text'
    assert n['revision_id']==2 and n['report_origin_revision']==1 and n['revisions'][0]['documents']==before['documents'] and not s.workers
    assert not n.get('source_images') and not m.cache_dir(store).exists(),'Candidate discovery must not download images'
    if mode=='success':
     d=n['documents'][0];assert len(d['image_candidates'])==1 and d['image_candidates'][0]['document_id']=='web:legacy'
     info=d['image_discovery'];assert info['response_sha256']==hashlib.sha256(body).hexdigest() and info['fetched_at'] and info['not_same_snapshot'] and info['visual_analysis'] is False
     assert seen==['https://example.com/p'] and n['source_runs'][-1]['operation']=='image_discover'
    elif mode=='http_error':assert n['source_runs'][-1]['status']!='success' and len(seen)==1
    else:assert n['status']=='cancelled' and n['source_runs'][-1]['status'] in ['cancelled','unknown']
    if mode=='queued_cancel':assert seen==[] and n['source_runs'][-1]['provider_requests']==0
  store.db.close()
with deny_external_network(network):
 for mode in ['success','stale','zero_budget','nonweb','http_error','queued_cancel','running_cancel']:
  try:asyncio.run(run(mode));checks.append(dict(name=mode,status='pass'))
  except Exception as e:checks.append(dict(name=mode,status='fail',error=repr(e),traceback=traceback.format_exc()))
result=dict(scope='Candidate rediscovery actual HTML parser/worker and temp SQLite, mocked single GET',checks=checks,passed=sum(c['status']=='pass' for c in checks),failed=sum(c['status']=='fail' for c in checks),network_attempts=network,real_source_calls=0,model_calls=0,source_hashes={p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in ['research_service/source_images.py','research_service/service.py','research_service/web.py']},limits=['No browser or live webpage; discovery route ASGI not covered here'])
for ext,value in [('json',json.dumps(result,ensure_ascii=False,indent=2)),('html','<!doctype html><meta charset="utf-8"><h1>Image rediscovery</h1><pre>'+html.escape(json.dumps(result,ensure_ascii=False,indent=2))+'</pre>')]:
 (ROOT/f'reports/testing-image-discovery-015.{ext}').write_text(value,encoding='utf-8')
print(json.dumps(dict(passed=result['passed'],failed=result['failed'])));sys.exit(bool(result['failed']))

"""Image API offline ASGI + isolated SQLite; no listening service."""
import asyncio,hashlib,html,json,os,sys,tempfile,traceback
from pathlib import Path
from unittest.mock import patch
import httpx
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from offline_transport_guard import deny_external_network
checks=[];network=[]
with tempfile.TemporaryDirectory(prefix='image-api-') as tmp,patch.dict(os.environ,{'RESEARCH_DB':str(Path(tmp)/'test.sqlite')}),deny_external_network(network):
 from research_service import app as a
 async def run():
  task=a.store.create({'max_source_calls':0});other=a.store.create({'max_source_calls':0});asset='a'*64;body=b'local fixture bytes';digest=hashlib.sha256(body).hexdigest()
  task['source_images']=[{'asset_id':asset,'status':'cached','sha256':digest}];a.store.save(task)
  directory=a.cache_dir(a.store);directory.mkdir();path=directory/(digest+'.png');path.write_bytes(body)
  endpoint='/api/research/'+task['task_id']+'/images';payload={'asset_id':asset,'expected_revision':1,'additional_source_calls':1}
  async with httpx.AsyncClient(transport=httpx.ASGITransport(app=a.app),base_url='http://127.0.0.1:8765') as c:
   async def check(name,fn):
    try:await fn();checks.append(dict(name=name,status='pass'))
    except Exception as e:checks.append(dict(name=name,status='fail',error=repr(e),traceback=traceback.format_exc()))
   async def schema():
    with patch.object(a,'start_image',side_effect=AssertionError('must not dispatch')):
     for delta in [{'asset_id':'../x'},{'additional_source_calls':0},{'additional_source_calls':2},{'additional_source_calls':True},{'expected_revision':'1'},{'extra_url':'https://example.com'}]:
      r=await c.post(endpoint,json={**payload,**delta});assert r.status_code==422,r.text
     r=await c.post(endpoint,json=payload,headers={'Origin':'https://evil.invalid'});assert r.status_code==403
   async def discovery_schema():
    good={'document_id':'web:legacy','expected_revision':1,'additional_source_calls':1}
    with patch.object(a,'start_discovery',side_effect=AssertionError('must not dispatch')):
     for delta in [{'additional_source_calls':0},{'additional_source_calls':2},{'additional_source_calls':True},{'expected_revision':'1'},{'url':'https://example.com'}]:
      r=await c.post(endpoint+'/discover',json={**good,**delta});assert r.status_code==422,r.text
     r=await c.post(endpoint+'/discover',json=good,headers={'Origin':'https://evil.invalid'});assert r.status_code==403
    with patch.object(a,'start_discovery',return_value={'marker':'fake_discover'}) as dispatch:
     r=await c.post(endpoint+'/discover',json=good);assert r.status_code==202 and r.json()['marker']=='fake_discover'
     assert dispatch.call_args.args[1:]==(task['task_id'],'web:legacy',1,1)
   async def cached():
    r=await c.get(endpoint+'/'+asset);assert r.status_code==200 and r.content==body and r.headers['content-type']=='image/png' and r.headers['x-content-type-options']=='nosniff'
   async def isolation():
    r=await c.get('/api/research/'+other['task_id']+'/images/'+asset);assert r.status_code==404
    r=await c.get(endpoint+'/'+'b'*64);assert r.status_code==404
   async def corrupt():
    large=b'x'*2_000_001;large_hash=hashlib.sha256(large).hexdigest();large_path=directory/(large_hash+'.png');large_path.write_bytes(large)
    current=a.store.get(task['task_id']);current['source_images'].append({'asset_id':'c'*64,'status':'cached','sha256':large_hash});a.store.save(current)
    r=await c.get(endpoint+'/'+'c'*64);assert r.status_code==404,'Valid hash does not exempt oversized cache'
    path.write_bytes(b'changed');r=await c.get(endpoint+'/'+asset);assert r.status_code==404
    path.unlink();r=await c.get(endpoint+'/'+asset);assert r.status_code==404
   for name,fn in [('strict_request_and_origin',schema),('discover_schema_origin_wiring',discovery_schema),('cached_read_headers',cached),('task_asset_isolation',isolation),('corrupt_missing_cache_refused',corrupt)]:await check(name,fn)
 asyncio.run(run());a.store.db.close()
result=dict(scope='Offline ASGI cache reads/schema, temporary SQLite, synthetic bytes; no real images/browser',checks=checks,passed=sum(x['status']=='pass' for x in checks),failed=sum(x['status']=='fail' for x in checks),network_attempts=network,model_calls=0,source_calls=0,source_hashes={p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in ['research_service/app.py','research_service/source_images.py']},limits=['Not browser or live image retrieval','Synthetic cache bytes check delivery/hash, raster decode separately tested in013'])
for ext,value in [('json',json.dumps(result,ensure_ascii=False,indent=2)),('html','<!doctype html><meta charset="utf-8"><h1>Image API checks</h1><pre>'+html.escape(json.dumps(result,ensure_ascii=False,indent=2))+'</pre>')]:
 (ROOT/f'reports/testing-image-api-014.{ext}').write_text(value,encoding='utf-8')
print(json.dumps(dict(passed=result['passed'],failed=result['failed'])));sys.exit(bool(result['failed']))

"""ASGI endpoint validation with temporary database; no socket listener or Codex."""
import asyncio,hashlib,html,json,os,sys,tempfile,traceback
from pathlib import Path
from unittest.mock import patch
import httpx
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from offline_transport_guard import deny_external_network
checks=[];network=[]
with tempfile.TemporaryDirectory(prefix='codex-api-test-') as tmp,patch.dict(os.environ,{'RESEARCH_DB':str(Path(tmp)/'test.sqlite')}),deny_external_network(network):
 from research_service import app as a
 from research_service import codex_bridge as b
 async def run():
  async with httpx.AsyncClient(transport=httpx.ASGITransport(app=a.app),base_url='http://127.0.0.1:8765') as c:
   async def check(name,fn):
    try:d=await fn();checks.append({'name':name,'status':'pass','detail':d})
    except BaseException as e:checks.append({'name':name,'status':'fail','error':repr(e),'traceback':traceback.format_exc()})
   endpoint='/api/research/'+'a'*32+'/codex-report';body={'model':'mock','expected_revision':1,'max_turns':1}
   async def strict():
    for delta in [{'max_turns':True},{'max_turns':0},{'max_turns':2},{'expected_revision':True},{'expected_revision':'1'},{'model':''},{'api_key':'SECRET'}]:
     r=await c.post(endpoint,json={**body,**delta});assert r.status_code==422,(delta,r.status_code)
    return '7 invalid request shapes rejected before dispatch'
   await check('Strict bounded report request schema',strict)
   async def gate():
    with patch.object(b,'ISOLATED_THREAD_CONFIG',None):
     r=await c.post(endpoint,json=body);assert r.status_code==409 and r.json()['detail']=='tool_isolation_not_verified'
    return 'unverified isolation returns409 before task lookup/model call'
   await check('Report endpoint closed while isolation unverified',gate)
   async def origin():
    r=await c.post(endpoint,json=body,headers={'Origin':'https://evil.invalid'});assert r.status_code==403
    return 'existing same-origin guard retained'
   await check('Cross-origin write rejection',origin)
   async def status():
    count=[]
    async def fake():count.append(1);return {'available':True,'authenticated':True,'auth_mode':'chatgpt','models':[],'report_enabled':False}
    with patch.object(a,'connection_status',fake):
     r=await c.get('/api/codex/status');assert r.status_code==200 and r.json()['auth_mode']=='chatgpt' and len(count)==1
    return 'status endpoint wiring exercised with fake metadata'
   await check('Connection metadata route',status)
 asyncio.run(run());a.store.db.close()
assert not network
files=['research_service/app.py','research_service/codex_bridge.py','research_service/service.py']
result={'scope':'In-memory ASGI, isolated actual SQLite startup, mocked status; no live services', 'checks':checks,'passed':sum(x['status']=='pass' for x in checks),'failed':sum(x['status']=='fail' for x in checks),'source_hashes':{p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in files},'external_network_attempts':network,'real_model_calls':0}
for ext,text in [('json',json.dumps(result,ensure_ascii=False,indent=2)),('html','<!doctype html><meta charset="utf-8"><h1>Codex API validation</h1><pre>'+html.escape(json.dumps(result,ensure_ascii=False,indent=2))+'</pre>')]:
 (ROOT/f'reports/testing-codex-api-004.{ext}').write_text(text,encoding='utf8')
print(json.dumps({'passed':result['passed'],'failed':result['failed']}));sys.exit(bool(result['failed']))

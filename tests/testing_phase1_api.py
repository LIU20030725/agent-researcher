"""Actual FastAPI + native plan/start/read/cancel + SQLite; execution held offline."""
import asyncio,hashlib,html,json,os,sys,tempfile
from pathlib import Path
from unittest.mock import patch
import httpx
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from offline_transport_guard import deny_external_network
checks=[];network=[];dispatch=[]

async def main(a):
    async def held(task_id):
        dispatch.append(task_id)
        await asyncio.Event().wait()
    a.native.run=held
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=a.app),base_url='http://testserver') as client:
        base={'query':'fixture research','outline':['Overview','Comparison'],'sources':['web'],'region':'China','date_from':'2025-01-01','date_to':'2026-01-01'}
        for name,change in [('invalid_date',{'date_from':'2025-02-30'}),('reversed',{'date_from':'2027-01-01'}),('unsupported_source',{'sources':['x']}),('unsupported_mode',{'report_type':'deep'}),('unknown_field',{'paid_fallback':True})]:
            r=await client.post('/api/native/plans',json={**base,**change});assert r.status_code==422,(name,r.text);checks.append({'name':name,'status':'pass'})
        r=await client.post('/api/native/plans',json=base,headers={'origin':'https://external.example'});assert r.status_code==403;checks.append({'name':'cross_origin_rejected','status':'pass'})
        r=await client.post('/api/native/plans',json=base);assert r.status_code==200,r.text;p=r.json()
        assert (await client.get('/api/native/plans/'+p['plan_id'])).json()==p
        launch={'expected_hash':p['plan_hash'],'idempotency_key':'c'*32,'model':'fixture-model','confirmed':True}
        for name,change,code in [('not_confirmed',{'confirmed':False},422),('stale_hash',{'expected_hash':'0'*64},409)]:
            r=await client.post('/api/native/plans/'+p['plan_id']+'/start',json={**launch,**change});assert r.status_code==code,(name,r.text);checks.append({'name':name,'status':'pass'})
        assert not dispatch
        r=await client.post('/api/native/plans/'+p['plan_id']+'/start',json=launch);assert r.status_code==200,r.text;t=r.json()
        await asyncio.sleep(0)
        r=await client.post('/api/native/plans/'+p['plan_id']+'/start',json=launch);assert r.json()['task_id']==t['task_id'] and len(dispatch)==1
        r=await client.post('/api/native/plans/'+p['plan_id']+'/start',json={**launch,'model':'other'});assert r.status_code==409
        current=(await client.get('/api/native/tasks/'+t['task_id'])).json();assert current['plan']==p['plan'] and current['plan_hash']==p['plan_hash'];checks.append({'name':'fixed_plan_idempotency','status':'pass'})
        r=await client.post('/api/native/tasks/'+t['task_id']+'/cancel',json={});assert r.status_code==200 and r.json()['status']=='cancelled';checks.append({'name':'cancel_route','status':'pass'})
        assert (await client.get('/api/native/tasks/'+'f'*32)).status_code==404;checks.append({'name':'missing_task','status':'pass'})

with tempfile.TemporaryDirectory(prefix='phase1-api-') as tmp,patch.dict(os.environ,{'RESEARCH_DB':str(Path(tmp)/'isolated.sqlite')}),deny_external_network(network),patch('asyncio.create_subprocess_exec',side_effect=AssertionError('process forbidden')):
    from research_service import app as a
    assert Path(a.store.path).parent==Path(tmp)
    try:asyncio.run(main(a))
    except BaseException as e:checks.append({'name':'suite','status':'fail','error':type(e).__name__+': '+str(e)})
    finally:a.store.db.close()
result={'scope':'actual ASGI and SQLite; held execution, no GPTR or process; no browser origin/proxy acceptance','checks':checks,'network_attempts':network,'dispatches':len(dispatch),'hashes':{p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in ['research_service/app.py','research_service/native_research.py']}}
out=ROOT/'reports/testing-phase1-api'
out.with_suffix('.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
out.with_suffix('.html').write_text('<!doctype html><meta charset="utf-8"><h1>Native ASGI offline verification</h1><p>Run .venv/Scripts/python tests/testing_phase1_api.py. Actual ASGI coordinator/storage; worker held. Zero external model/source calls. Does not prove actual frontend proxy or browser interactions.</p><pre>'+html.escape(json.dumps(result,ensure_ascii=False,indent=2))+'</pre>',encoding='utf-8')
print(json.dumps(result,ensure_ascii=False));sys.exit(int(bool(network) or any(c['status']=='fail' for c in checks)))

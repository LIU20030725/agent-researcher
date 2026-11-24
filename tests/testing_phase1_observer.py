"""Observer reconnect tests with HTTP MockTransport only; no real service/model."""
import asyncio,hashlib,html,importlib.util,json,sys,tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import httpx
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from offline_transport_guard import deny_external_network
spec=importlib.util.spec_from_file_location('phase1_verify',ROOT/'scripts/verify-native-phase1.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
checks=[];network=[];OriginalClient=httpx.AsyncClient
async def case(mode):
  with tempfile.TemporaryDirectory(prefix='phase1-observer-') as tmp:
    temp=Path(tmp);(temp/'reports').mkdir();(temp/'research_service').mkdir()
    original={'task_id':'a'*32,'status':'running','plan_id':'b'*32,'plan_hash':'c'*64,'idempotency_key':'d'*32,'model':'fixed-model','events':[]}
    (temp/'reports/original.json').write_text(json.dumps(original),encoding='utf-8')
    args=SimpleNamespace(live=True,model='fixed-model',mode='service',output='observed.json',task_id='e'*32 if mode=='wrong_resume' else 'a'*32,resume_from='original.json',service_url='http://127.0.0.1:8774',query='unused',sources='web')
    calls=[];sleeps=[]
    def handler(request):
        calls.append((request.method,str(request.url)))
        if mode=='all_fail' or len(calls)==1:raise httpx.ConnectError('fixture unavailable',request=request)
        return httpx.Response(200,json={'status':'completed','plan_id':'b'*32,'plan_hash':'c'*64,'events':[],'sources':[]})
    def client(**kwargs):return OriginalClient(**kwargs,transport=httpx.MockTransport(handler))
    async def sleep(delay):sleeps.append(delay)
    with patch.object(module,'ROOT',temp),patch.object(httpx,'AsyncClient',side_effect=client),patch.object(asyncio,'sleep',side_effect=sleep):
        try:await module.main(args)
        except ValueError:
            assert mode=='wrong_resume' and not calls;return {'name':mode,'status':'pass','requests':0}
        except httpx.ConnectError:assert mode=='all_fail'
    data=json.loads((temp/'reports/observed.json').read_text(encoding='utf-8'))
    assert data['idempotency_key']==original['idempotency_key'] and data['plan_hash']==original['plan_hash'] and data['plan_id']==original['plan_id']
    assert all(m=='GET' and u.endswith('/api/native/tasks/'+'a'*32) for m,u in calls)
    if mode=='all_fail':
        assert len(calls)==4 and sleeps==[1,2,4] and data['status']=='running' and data['observation_status']=='interrupted'
    else:assert len(calls)==2 and data['status']=='completed' and data['observation_status']=='connected' and len(data['poll_errors'])==1
    return {'name':mode,'status':'pass','requests':len(calls),'methods':[m for m,_ in calls],'sleep_schedule':sleeps}
async def main():
    for mode in ('recover_get','all_fail','wrong_resume'):
        try:checks.append(await case(mode))
        except BaseException as e:checks.append({'name':mode,'status':'fail','error':type(e).__name__+': '+str(e)})
with deny_external_network(network):asyncio.run(main())
result={'scope':'actual observer helper with MockTransport; no actual HTTP/service calls','checks':checks,'network_attempts':network,'source_sha256':hashlib.sha256((ROOT/'scripts/verify-native-phase1.py').read_bytes()).hexdigest()}
base=ROOT/'reports/testing-phase1-observer'
base.with_suffix('.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
base.with_suffix('.html').write_text('<!doctype html><meta charset="utf-8"><h1>Observer recovery verification</h1><p>Run .venv/Scripts/python tests/testing_phase1_observer.py. Mock HTTP only; GET retries must not start another research task. Original launch intent/hash/key retained. Four observation failures do not mark research failed.</p><pre>'+html.escape(json.dumps(result,ensure_ascii=False,indent=2))+'</pre>',encoding='utf-8')
print(json.dumps(result,ensure_ascii=False));sys.exit(int(bool(network) or any(c['status']=='fail' for c in checks)))

"""API provider boundaries using HTTP MockTransport, never a real model endpoint."""
import asyncio,hashlib,html,json,sys,traceback,os,tempfile
from types import MappingProxyType
from pathlib import Path
from unittest.mock import patch
import httpx
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from offline_transport_guard import deny_external_network
from research_service.native_api import NativeAPI,api_configuration,api_status
checks=[];network=[]
SECRET='fixture-only-sensitive-sentinel-78431'
CONFIG={'base_url':'https://fixture.invalid/v1','model':'fixture-api-model','max_output_tokens':512}
async def case(mode):
    requests=[];events=[];errors=[]
    def handler(request):
        requests.append(request)
        if mode=='timeout':raise httpx.ReadTimeout(SECRET,request=request)
        if mode=='rate_limit':return httpx.Response(429,json={'error':SECRET})
        if mode=='empty':return httpx.Response(200,json={'choices':[],'secret':SECRET})
        if mode in ('null_length','missing_length','whitespace_length','partial_length','empty_stop','sensitive_finish'):
            message={'content':None if mode=='null_length' else 'UNFINISHED_REPORT_SENTINEL' if mode=='partial_length' else '   ','reasoning_content':SECRET}
            if mode=='missing_length':message.pop('content')
            reason=SECRET if mode=='sensitive_finish' else 'stop' if mode=='empty_stop' else 'length'
            return httpx.Response(200,json={'choices':[{'message':message,'finish_reason':reason}],'usage':{'prompt_tokens':10,'completion_tokens':20,'total_tokens':30}})
        content=SECRET if mode=='echo_secret' else '# Fixture report'
        return httpx.Response(200,json={'choices':[{'message':{'content':content},'finish_reason':'stop'}],'usage':{'prompt_tokens':12,'completion_tokens':4,'total_tokens':16,'untrusted':SECRET}})
    def event(name,**fields):events.append({'event':name,**fields})
    async with NativeAPI(CONFIG,SECRET,event,transport=httpx.MockTransport(handler)) as client:
        if mode in ('model_mismatch','search_forbidden'):
            try:await client.complete('other' if mode=='model_mismatch' else CONFIG['model'],'fixture',search=mode=='search_forbidden')
            except ValueError:pass
            else:raise AssertionError('invalid request dispatched')
            assert not requests
        elif mode=='success':
            assert await client.complete(CONFIG['model'],'fixture prompt')=='# Fixture report'
            assert len(requests)==1
            req=requests[0];payload=json.loads(req.content)
            assert str(req.url)=='https://fixture.invalid/v1/chat/completions'
            assert req.headers['Authorization']=='Bearer '+SECRET
            assert payload['model']==CONFIG['model'] and payload['messages']==[{'role':'user','content':'fixture prompt'}]
            assert not payload.get('tools') and payload['stream'] is False
            assert [e for e in events if e['event']=='model_usage'][0]['usage']=={'prompt_tokens':12,'completion_tokens':4,'total_tokens':16}
            assert [e['event'] for e in events].count('model_completed') == 1
            assert events[-1]['event'] == 'model_completed'
        else:
            outcomes=await asyncio.gather(client.complete(CONFIG['model'],'fixture'),client.complete(CONFIG['model'],'queued fixture'),return_exceptions=True)
            assert all(isinstance(o,BaseException) for o in outcomes),'response containing secret accepted'
            errors=[str(o) for o in outcomes]
            assert len(requests)==1,'automatic retry or queued dispatch after failure'
            assert client.failed
            assert errors[0]==errors[1],errors
            failed=[e for e in events if e['event']=='model_failed']
            assert len(failed)==1 and failed[0]['error_code']==errors[0],failed
            if mode in ('null_length','missing_length','whitespace_length','partial_length'):assert errors[0]=='api_output_limit' and failed[0]['finish_reason']=='length'
            if mode=='partial_length':assert failed[0]['content_present'] and failed[0]['content_length']==len('UNFINISHED_REPORT_SENTINEL')
            if mode=='empty_stop':assert errors[0]=='api_empty_response'
            if mode=='sensitive_finish':assert failed[0]['finish_reason']=='other'
    assert client.secret is None
    assert SECRET not in json.dumps({'events':events,'errors':errors})
    assert 'UNFINISHED_REPORT_SENTINEL' not in json.dumps({'events':events,'errors':errors})
    return {'name':mode,'status':'pass','mock_http_requests':len(requests),'event_names':[e['event'] for e in events]}
async def main():
    for mode in ('success','model_mismatch','search_forbidden','timeout','rate_limit','empty','echo_secret','null_length','missing_length','whitespace_length','partial_length','empty_stop','sensitive_finish'):
        try:checks.append(await case(mode))
        except BaseException as e:checks.append({'name':mode,'status':'fail','error':str(e).replace(SECRET,'[redacted fixture secret]'),'traceback':traceback.format_exc().replace(SECRET,'[redacted fixture secret]')[-3000:]})
    for invalid in (False,True):
        try:
            with tempfile.TemporaryDirectory() as temp:
                path=Path(temp)/'config.json'
                path.write_text(json.dumps({**CONFIG,'api_key_env':'FIXTURE_SECRET','max_output_tokens':0 if invalid else 512}),encoding='utf-8')
                frozen=MappingProxyType({**os.environ,'RESEARCH_MODEL_CONFIG':str(path),'FIXTURE_SECRET':SECRET})
                with patch.object(os,'environ',frozen):
                    if invalid:
                        try:api_configuration()
                        except Exception as e:assert SECRET not in str(e)
                        else:raise AssertionError('invalid config accepted')
                    else:
                        config,key=api_configuration();assert config==CONFIG and key==SECRET
                checks.append({'name':'config_invalid_readonly_env' if invalid else 'config_valid_readonly_env','status':'pass'})
        except BaseException as e:checks.append({'name':'config_environment','status':'fail','error':str(e).replace(SECRET,'[redacted]')})
    try:
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'config.json'
            for change in ({'model':{}},{'model':''},{'max_output_tokens':True},{'max_output_tokens':0},{'base_url':'https://user:secret@fixture.invalid'}):
                path.write_text(json.dumps({**CONFIG,'api_key_env':'FIXTURE_SECRET',**change}),encoding='utf-8')
                with patch.object(os,'environ',MappingProxyType({**os.environ,'RESEARCH_MODEL_CONFIG':str(path),'FIXTURE_SECRET':SECRET})):
                    value=api_status();assert value.get('error')=='configuration_unavailable',value
                    assert SECRET not in json.dumps(value)
            checks.append({'name':'status_invalid_fields','status':'pass','variants':5})
    except BaseException as e:checks.append({'name':'status_invalid_fields','status':'fail','error':str(e).replace(SECRET,'[redacted]')})
if __name__=='__main__':
    with deny_external_network(network),patch('asyncio.create_subprocess_exec',side_effect=AssertionError('Codex/process forbidden')):asyncio.run(main())
    result={'scope':'actual NativeAPI with MockTransport; zero real model/search calls','checks':checks,'network_attempts':network,'source_sha256':hashlib.sha256((ROOT/'research_service/native_api.py').read_bytes()).hexdigest()}
    out=ROOT/'reports/testing-phase1-api-provider'
    out.with_suffix('.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    out.with_suffix('.html').write_text('<!doctype html><meta charset="utf-8"><h1>API provider offline boundaries</h1><pre>'+html.escape(json.dumps(result,ensure_ascii=False,indent=2))+'</pre>',encoding='utf-8')
    print(json.dumps(result));sys.exit(int(bool(network) or any(c['status']=='fail' for c in checks)))

"""Actual three-mode GPTR prompts vs execution limits, both providers offline."""
import asyncio,hashlib,html,json,sys,traceback
from contextlib import nullcontext
from unittest.mock import patch
import httpx
import testing_phase1_worker as f
from offline_transport_guard import deny_external_network
ROOT=f.ROOT;ctx=f.ctx;checks=[];network=[];prompts=[];limits=[]
class Client(f.Client):
    async def complete(self,model,prompt,search=False):
        prompts.append(prompt)
        assert not search,'web search prohibited in arxiv-only plan'
        assert 'max_results' not in prompt and 'MAX_SEARCH_RESULTS_PER_QUERY' not in prompt
        assert '"report_type"' not in prompt and '\\"report_type\\"' not in prompt
        value=await super().complete(model,prompt,search)
        if 'Write a research report in ' in prompt or 'construct a detailed report on the subtopic:' in prompt:
            return '# Fixture findings\n'+'\n'.join('[Source]('+url+')' for url in dict.fromkeys(ctx['successful_urls']))
        return value
class Arxiv:
    async def request(self,params):
        limits.append(params['max_results']);assert params['max_results']==2
        ctx['arxiv'].append(params)
        docs=[]
        for index in range(2):
            url='https://arxiv.org/abs/2601.'+str(len(limits)*2+index).zfill(5)
            ctx['read_urls'].append(url);ctx['successful_urls'].append(url)
            docs.append({'url':url,'title':'Fixture materials','platform':'arxiv','read_depth':'abstract','description':'Tactile fixture abstract material comparison and reliability.'})
        return docs
async def case(provider,mode):
    ctx.clear();ctx.update(mode=mode,prompts=[],searches=[],read_urls=[],successful_urls=[],arxiv=[],unhandled=[],events=[])
    prompts.clear();limits.clear()
    plan={'query':'Tactile sensor fixture investigation','purpose':'Compare materials','outline':['Overview','Comparison'],'sources':['arxiv'],'max_results':2,'report_type':{'standard':'research_report','detailed':'detailed_report','deep':'deep'}[mode]}
    request={'plan':plan,'model':'fixture-model','provider':provider}
    def event(name,**fields):ctx['events'].append({'event':name,**fields})
    if provider=='api':
        from research_service.native_api import NativeAPI
        async def handler(req):
            payload=json.loads(req.content)
            answer=await Client(event).complete(payload['model'],payload['messages'][0]['content'])
            return httpx.Response(200,json={'choices':[{'message':{'content':answer},'finish_reason':'stop'}]})
        def factory(config,secret,event):return NativeAPI(config,secret,event,transport=httpx.MockTransport(handler))
        request.update(api_config={'base_url':'https://fixture.invalid/v1','model':'fixture-model','max_output_tokens':512},api_secret='fixture-only')
    with patch('research_service.native_api.NativeAPI',side_effect=factory) if provider=='api' else nullcontext():
        result=await f.execute(request,event,client_factory=Client,arxiv_factory=Arxiv,web_factory=lambda: (_ for _ in ()).throw(AssertionError('web forbidden')))
    assert limits and all(limit==2 for limit in limits)
    assert len(result['sources'])>2 and result['report'].count('[Source](')>2
    assert not ctx['unhandled'],ctx['unhandled']
    assert all('max_results' not in prompt for prompt in prompts)
    return {'name':provider+'_'+mode,'status':'pass','arxiv_query_limits':list(limits),'sources':len(result['sources']),'report_fixture_citations':result['report'].count('[Source]('),'model_fixture_calls':len(prompts)}
async def main():
    for provider in ('codex','api'):
        for mode in ('standard','detailed','deep'):
            try:checks.append(await asyncio.wait_for(case(provider,mode),20))
            except BaseException as e:checks.append({'name':provider+'_'+mode,'status':'fail','error':str(e),'traceback':traceback.format_exc()[-4000:]})
with deny_external_network(network),patch('asyncio.create_subprocess_exec',side_effect=AssertionError('process forbidden')):asyncio.run(main())
result={'scope':'actual native three-mode execution and generated prompts, mocked model/arxiv HTTP boundaries; does not prove live model wording','checks':checks,'network_attempts':network,'source_sha256':hashlib.sha256((ROOT/'research_service/native_worker.py').read_bytes()).hexdigest()}
out=ROOT/'reports/testing-phase1-prompt-scope'
out.with_suffix('.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
out.with_suffix('.html').write_text('<!doctype html><meta charset="utf-8"><h1>Prompt scope and query limits</h1><pre>'+html.escape(json.dumps(result,ensure_ascii=False,indent=2))+'</pre>',encoding='utf-8')
print(json.dumps(result));sys.exit(int(bool(network) or any(c['status']=='fail' for c in checks)))

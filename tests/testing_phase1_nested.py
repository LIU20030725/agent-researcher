"""Targeted actual nested GPTR ranking and cancellation, no external calls."""
import asyncio,hashlib,html,json,sys,traceback
from pathlib import Path
from unittest.mock import patch
import testing_phase1_worker as fixture
from offline_transport_guard import deny_external_network
ROOT=fixture.ROOT;ctx=fixture.ctx;checks=[];network=[];rank_calls=[];trace=set();state={}
def profile(frame,event,arg):
    if event!='call':return
    name=frame.f_code.co_name;filename=frame.f_code.co_filename
    if name=='conduct_research' and filename.endswith('gpt_researcher\\agent.py'):
        query=frame.f_locals['self'].query
        if query!='Tactile sensor fixture investigation':state['nested']=True
    if name=='rank_written_sections' and 'gpt_researcher' in filename:
        rank_calls.append({'query':frame.f_locals.get('query'),'nonempty_written_sections':bool(frame.f_locals.get('written_sections') or frame.f_locals.get('written_contents') or frame.f_locals.get('sections'))})
    if name in ('run','deep_research','_research_subtopic','get_embeddings','rank_written_sections') and ('gpt_researcher' in filename or 'native_worker.py' in filename or 'detailed_report.py' in filename):trace.add((str(Path(filename).relative_to(ROOT)),name))
class Client(fixture.Client):
    async def complete(self,model,prompt,search=False):
        if state['cancel'] and state.get('nested'):
            state['gate'].set();state['blocked']+=1
            try:await asyncio.Event().wait()
            finally:state['released']+=1
        if not search and 'Construct a list of subtopics' in prompt:
            return json.dumps({'subtopics':[{'task':'Fixture material comparison'},{'task':'Fixture material reliability'}]})
        if not search and 'construct a detailed report on the subtopic:' in prompt:
            state['writes'].append(prompt)
            return '## Fixture material section '+str(len(state['writes']))+'\nTactile material shared finding. [Source]('+ctx['successful_urls'][0]+')'
        return await super().complete(model,prompt,search)
async def case(name):
    ctx.clear();ctx.update(mode='deep' if name=='deep_cancel' else 'detailed',prompts=[],searches=[],read_urls=[],successful_urls=[],arxiv=[],unhandled=[],events=[])
    state.clear();state.update(cancel=name.endswith('cancel'),gate=asyncio.Event(),blocked=0,released=0,writes=[])
    rank_calls.clear();trace.clear()
    plan={'query':'Tactile sensor fixture investigation','outline':['Overview','Comparison'],'sources':['web'],'report_type':'deep' if name=='deep_cancel' else 'detailed_report'}
    def event(name,**fields):ctx['events'].append({'event':name,**fields})
    task=asyncio.create_task(fixture.execute({'plan':plan,'model':'fixture-model'},event,client_factory=Client,web_factory=fixture.Web,arxiv_factory=fixture.Arxiv))
    if state['cancel']:
        await asyncio.wait_for(state['gate'].wait(),15)
        task.cancel()
        try:await task
        except asyncio.CancelledError:pass
        else:raise AssertionError('cancel did not propagate')
        await asyncio.sleep(.05)
        counts=(len(ctx['prompts']),len(ctx['searches']),len(ctx['read_urls']),len(ctx['events']))
        await asyncio.sleep(.05)
        assert counts==(len(ctx['prompts']),len(ctx['searches']),len(ctx['read_urls']),len(ctx['events']))
        assert state['blocked'] and state['blocked']==state['released'],{'blocked':state['blocked'],'released':state['released'],'pending':[str(t.get_coro()) for t in asyncio.all_tasks() if t is not asyncio.current_task() and not t.done()]}
        assert not [t for t in asyncio.all_tasks() if t is not asyncio.current_task() and not t.done()]
        assert not any(e['event']=='report' for e in ctx['events'])
    else:
        result=await asyncio.wait_for(task,20)
        assert len(state['writes'])==2
        assert 'Fixture material section 1' in result['report'] and 'Fixture material section 2' in result['report']
        assert 'Fixture material section 1' in state['writes'][1]
        assert rank_calls and any(r['nonempty_written_sections'] for r in rank_calls),rank_calls
        assert any(p.endswith('native_worker.py') and n=='get_embeddings' for p,n in trace)
    assert not ctx['unhandled']
    return {'name':name,'status':'pass','native_trace':sorted(trace),'rank_calls':list(rank_calls),'blocked_calls':state['blocked'],'released_calls':state['released']}
async def main():
    for name in ('detailed_two_topics','detailed_cancel','deep_cancel'):
        try:checks.append(await case(name))
        except BaseException as e:
            checks.append({'name':name,'status':'fail','error':str(e),'traceback':traceback.format_exc()[-4000:]})
            for task in asyncio.all_tasks():
                if task is not asyncio.current_task():task.cancel()
            await asyncio.sleep(0)
with deny_external_network(network),patch('asyncio.create_subprocess_exec',side_effect=AssertionError('process forbidden')):
    sys.setprofile(profile)
    try:asyncio.run(main())
    finally:sys.setprofile(None)
result={'scope':'actual DetailedReport and DeepResearch with mocked external boundaries; in-process cancellation only, not OS child termination','checks':checks,'network_attempts':network,'source_sha256':hashlib.sha256((ROOT/'research_service/native_worker.py').read_bytes()).hexdigest()}
out=ROOT/'reports/testing-phase1-nested'
out.with_suffix('.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
out.with_suffix('.html').write_text('<!doctype html><meta charset="utf-8"><h1>Nested research targeted regression</h1><pre>'+html.escape(json.dumps(result,ensure_ascii=False,indent=2))+'</pre>',encoding='utf-8')
print(json.dumps(result,ensure_ascii=False));sys.exit(int(bool(network) or any(c['status']=='fail' for c in checks)))

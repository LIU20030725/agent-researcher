"""Real upstream GPTResearcher lifecycle, fake external Codex/Web/arXiv boundaries."""
import asyncio,hashlib,html,json,os,sys,traceback
import httpx
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'upstream'))
sys.stdout.reconfigure(encoding='utf-8');sys.stderr.reconfigure(encoding='utf-8')
from offline_transport_guard import deny_external_network
from research_service.native_worker import execute
checks=[];network=[];ctx={};traced=set()

def profile(frame,event,arg):
    if event=='call' and ('gpt_researcher' in frame.f_code.co_filename or 'detailed_report.py' in frame.f_code.co_filename):
        if frame.f_code.co_name in ('conduct_research','write_report','generate_report','plan_research','_search_relevant_source_urls','run','deep_research','_research_subtopic'):
            traced.add((str(Path(frame.f_code.co_filename).relative_to(ROOT)),frame.f_code.co_name))

def long_fixture_report(headings,url):
    heading_count=len(headings)
    evidence = '\n'.join((
        '# Evidence',
        f'- **判断** 已有记录可支持额定条件下的对比。[原文]({url})',
        '- **适用条件或缺口** 现有材料仅覆盖额定条件。',
        '- **下一步** 按目标工况重复实验。',
    ))
    for section,title in enumerate(headings):
        sentences = ''.join(
            f'记录{section * 200 + index}列出了额定负载下的测量条件、测试方法、比较结果及其适用范围。'
            for index in range(max(30, 180 // heading_count)))
        evidence += f'\n\n## {title}\n\n{sentences} [原文]({url})'
    return evidence

class Client:
    def __init__(self,event):self.event=event;self.failed=False
    async def __aenter__(self):return self
    async def __aexit__(self,*args):pass
    async def complete(self,model,prompt,search=False):
        ctx['prompts'].append(prompt)
        if search:
            ctx['searches'].append(prompt)
            if ctx['mode']=='cross_channel':
                return {'sources':[{'url':'https://arxiv.org/abs/2601.00001v2','title':'Paper','snippet':'metadata'}]}
            if ctx['mode'] in ('upgrade_content','no_downgrade'):
                urls=['https://arxiv.org/abs/2601.00001v1','https://arxiv.org/pdf/2601.00001v2.pdf']
                if ctx['mode']=='no_downgrade':urls.reverse()
                return {'sources':[{'url':u,'title':'Paper','snippet':'metadata'} for u in urls]}
            if ctx['mode']=='diverse_retry':
                urls=['https://a.example/blocked','https://a.example/good','https://b.example/blocked','https://c.example/good','https://c.example/good']
                return {'sources':[{'url':u,'title':'Fixture tactile','snippet':'fixture'} for u in urls]}
            url='https://example.org/source-'+str(len(ctx['searches']))
            return {'sources':[{'url':url,'title':'Fixture tactile evidence','snippet':'Tactile fixture metadata only'}]}
        if prompt.startswith('Convert this research question'):
            return 'all:tactile AND all:sensor'
        if prompt.startswith('Plan deep evidence follow-ups'):
            return json.dumps({'followups': [{'leaf': 1, 'query': 'deep tactile fixture calibrated load',
                                              'evidence_url': ctx['successful_urls'][0]}]})
        if '"server"' in prompt or '\\"server\\"' in prompt or 'agent_role_prompt' in prompt:
            return json.dumps({'server':'Research Agent','agent_role_prompt':'Research tactile sensors from supplied evidence.'})
        if 'search queries' in prompt.lower() or 'search_queries' in prompt.lower():
            return json.dumps(['tactile sensor fixture alpha','tactile sensor fixture beta'])
        if 'Write a research report in ' in prompt:
            ctx['write_prompt']=prompt
            url='https://arxiv.org/abs/2601.00001' if ctx['mode'] in ('cross_channel','upgrade_content','no_downgrade') else ctx['successful_urls'][0]
            if ctx['mode'] in ('detailed','deep'):
                return long_fixture_report(['Overview','Comparison'],url)
            text='# Overview\nFixture tactile evidence. [Source]('+url+')\n\n## Comparison\nFixture comparison.'
            if ctx['mode']=='unknown_citation':text+='\n[Invented](https://invented.example/not-read)'
            if ctx['mode']=='missing_citation':text='# Overview\nFixture without citations.'
            return text
        ctx['unhandled'].append(prompt[-5000:])
        raise AssertionError('unhandled fixture model prompt: '+prompt[:250])

class Web:
    def __init__(self):self.request_records=[]
    async def search(self,query,limit=3,**kwargs):
        ctx['searches'].append(query)
        return [{'url':'https://example.org/source-'+str(len(ctx['searches'])),'title':'API fixture','snippet':'metadata'}]
    async def fetch(self,url,query):
        ctx['read_urls'].append(url)
        if ctx['mode']=='read_fail':raise ValueError('fixture inaccessible')
        if ctx['mode']=='diverse_retry' and url.endswith('blocked'):
            from research_service.bilibili import SourceError
            self.request_records=[{'http_status':403,'failure_phase':'response','exception_type':'HTTPStatusError'}]
            raise SourceError('blocked','HTTP 403 fixture denied')
        ctx['successful_urls'].append(url)
        if ctx['mode'] in ('upgrade_content','no_downgrade'):
            return {'url':url,'title':'Paper','platform':'web','read_depth':'page_text' if '/abs/' in url else 'pdf_text_layer','content':'ABSTRACT_NAVIGATION ' * 200 if '/abs/' in url else 'SUBSTANTIVE_BODY methods and experiments confirm tactile material properties.'}
        content='Tactile sensor fixture evidence '+query+' supports a comparison of sensor materials.'
        if ctx['mode']=='large_context':content=(content+'\n')*80
        if ctx['mode']=='truncated_context':
            return {'url':url,'title':'Excerpt','platform':'web','read_depth':'text_excerpt','content':content,'content_truncated':True,'extracted_characters':30001,'retained_characters':30000}
        return {'url':url,'title':'Fixture tactile source','platform':'web','read_depth':'full_text','content':content,'published_at':'2026-01-01'}

class Arxiv:
    async def request(self,params):
        ctx['arxiv'].append(params)
        if ctx['mode'] in ('upgrade_content','no_downgrade'):
            return []  # Test the ranking of two public-web reads with arXiv also selected.
        url='https://arxiv.org/abs/2601.00001';ctx['read_urls'].append(url)
        ctx['successful_urls'].append(url)
        return [{'url':url,'title':'Tactile research','platform':'arxiv','read_depth':'abstract','description':'Tactile sensor fixture abstract compares sensor materials.'}]

async def case(mode):
    api=mode.startswith('api_')
    if api:mode=mode[4:]
    ctx.clear();ctx.update(mode=mode,prompts=[],searches=[],read_urls=[],successful_urls=[],arxiv=[],unhandled=[],events=[])
    plan={'query':'Tactile sensor fixture investigation','purpose':'Compare tactile sensors','outline':['Overview','Comparison'],'sources':['web','arxiv'] if mode in ('cross_channel','upgrade_content','no_downgrade') else ['arxiv'] if mode=='arxiv_only' else ['web'], 'region':'China', 'date_from':'2025-01-01','date_to':'2026-01-01','hard_conditions':['open hardware'], 'exclusions':['medical']}
    if mode in ('brief','detailed','deep'):plan['report_type']='detailed_report' if mode=='detailed' else mode
    def event(name,**fields):ctx['events'].append({'event':name,**fields})
    try:
        request={'plan':plan,'model':'fixture-model'}
        if api:
            from research_service.native_api import NativeAPI
            async def handler(req):
                body=json.loads(req.content)
                assert req.headers['Authorization']=='Bearer fixture-api-sentinel' and body['model']=='fixture-model'
                value=await Client(event).complete(body['model'],body['messages'][0]['content'])
                return httpx.Response(200,json={'choices':[{'message':{'content':value}}]})
            def factory(config,secret,event):return NativeAPI(config,secret,event,transport=httpx.MockTransport(handler))
            request.update(provider='api',api_config={'base_url':'https://fixture.invalid/v1','model':'fixture-model','max_output_tokens':512},api_secret='fixture-api-sentinel')
        with patch('research_service.native_api.NativeAPI',side_effect=factory) if api else nullcontext():
            result=await execute(request,event,client_factory=(lambda **kw: (_ for _ in ()).throw(AssertionError('Codex forbidden in API mode'))) if api else Client,web_factory=Web,arxiv_factory=Arxiv)
        if api:
            assert 'api_secret' not in request
            assert 'fixture-api-sentinel' not in json.dumps({'result':result,'events':ctx['events']})
    except ValueError as e:
        if mode=='unknown_citation':assert str(e)=='report_unknown_source_citations';return
        if mode=='missing_citation':assert str(e)=='report_missing_source_citations';return
        if mode=='read_fail':
            assert str(e)=='research_no_usable_sources'
            assert any(e['event']=='source_candidate' for e in ctx['events'])
            assert not any(e['event'] in ('source','report') for e in ctx['events'])
            return
        raise
    assert mode!='unknown_citation','unknown source accepted'
    names=[e['event'] for e in ctx['events']]
    if mode in ('detailed', 'deep'):
        expected_queries = 1 if mode == 'detailed' else 2
        leaf_ids = {e['branch_id'] for e in ctx['events'] if e.get('origin') == 'native_outline_leaf'}
        assert len(leaf_ids) == 2
        leaf_start = next(e for e in ctx['events'] if e['event'] == 'leaf_research_started')
        assert leaf_start['planned_queries_per_leaf'] == expected_queries
        assert names.index('leaf_research_completed') < names.index('gptr_write_started') < names.index('report')
        assert names.count('gptr_write_started') == 1
        assert 'Evidence for leaf 1 Overview' in ctx['write_prompt'] and 'Evidence for leaf 2 Comparison' in ctx['write_prompt']
        assert next(e for e in ctx['events'] if e['event']=='report')['quality']['prose_length']['met']
        if mode=='deep':
            assert names.index('leaf_research_completed') < names.index('leaf_followup_completed') < names.index('gptr_write_started')
            assert any('deep tactile fixture calibrated load' in query for query in ctx['searches'])
            assert 'compare material alternatives' in ctx['write_prompt']
        else:
            assert 'leaf_followup_planned' not in names
    if mode=='brief':
        planned=[event['query'] for event in ctx['events'] if event['event']=='gptr_query_planned']
        assert planned==['tactile sensor fixture alpha'],planned
        assert len(ctx['searches'])==2 and all('fixture beta' not in query for query in ctx['searches'])
        assert 'Write a decision-ready briefing' in ctx['write_prompt']
        assert any('highest-value unanswered part' in prompt for prompt in ctx['prompts'] if 'Write 1 search queries' in prompt)
    start_event, end_event = ('gptr_detailed_started','gptr_detailed_completed') if mode=='detailed' else ('gptr_conduct_started','gptr_conduct_completed')
    assert names.index(start_event)<names.index(end_event)<names.index('gptr_write_started')<names.index('report')
    assert result['sources'] and result['report']
    assert not ctx['unhandled'],ctx['unhandled']
    assert any('alpha' in p for p in ctx['searches']) if mode!='arxiv_only' else not ctx['searches']
    assert ('upstream\\gpt_researcher\\agent.py','conduct_research') in traced
    assert any('skills\\researcher.py' in p and n=='conduct_research' for p,n in traced)
    assert any('skills\\writer.py' in p for p,n in traced)
    assert ('https://arxiv.org/abs/2601.00001' if mode in ('cross_channel','upgrade_content','no_downgrade') else ctx['successful_urls'][0]) in ctx['write_prompt']
    if mode in ('upgrade_content','no_downgrade'):
        assert len(result['sources'])==1
        source=result['sources'][0]
        assert source['read_depth']=='pdf_text_layer' and source['representative_url']=='https://arxiv.org/pdf/2601.00001v2.pdf'
        assert source['content'].startswith('SUBSTANTIVE_BODY')
        assert len(source['aliases'])==2 and len(source['observations'])==2
        assert 'SUBSTANTIVE_BODY' in ctx['write_prompt'] and 'ABSTRACT_NAVIGATION' not in ctx['write_prompt']
    assert 'not model memory' in ctx['write_prompt'] and 'Label any inference explicitly' in ctx['write_prompt']
    assert 'identify its supporting passage' in ctx['write_prompt']
    assert 'Keep branches, mirrors, releases and benchmark scenarios distinct' in ctx['write_prompt']
    if mode=='truncated_context':
        assert all(s['content_truncated'] is True and s['extracted_characters']==30001 and s['retained_characters']==30000 for s in result['sources'])
        assert 'Text truncated: True' in ctx['write_prompt'] and 'not proof of complete paper reading' in ctx['write_prompt']
    if mode=='cross_channel':
        assert len(result['sources'])==1,result['sources']
        source=result['sources'][0]
        assert source['url']=='https://arxiv.org/abs/2601.00001'
        assert set(source['aliases'])=={'https://arxiv.org/abs/2601.00001v2','https://arxiv.org/abs/2601.00001'}
        assert {o['platform'] for o in source['observations']}=={'web','arxiv'}
        assert {o['read_depth'] for o in source['observations']}=={'full_text','abstract'}
        assert {e['platform'] for e in ctx['events'] if e['event']=='search_completed'}=={'web','arxiv'}
    assert 'China' in ctx['write_prompt'] and 'open hardware' in ctx['write_prompt'] and 'medical' in ctx['write_prompt'] and '2025-01-01' in ctx['write_prompt']
    if mode=='read_fail':
        assert all(s['read_depth']=='search_excerpt' for s in result['sources'])
        assert all('unverified_excerpt' in s['provenance'] for s in result['sources'])
        assert 'Content scope: search_excerpt' in ctx['write_prompt']
    if mode=='arxiv_only':assert ctx['arxiv'] and all(s['read_depth']=='abstract' for s in result['sources'])
    assert all('Confirmed research requirements:' not in p and '"hard_conditions"' not in p for p in ctx['searches'])
    if mode=='diverse_retry':
        assert ctx['read_urls']==['https://a.example/blocked','https://b.example/blocked','https://c.example/good','https://a.example/good'],ctx['read_urls']
        assert len(result['sources'])==2
        failures=[e for e in ctx['events'] if e['event']=='source_read_failed']
        assert len(failures)==2 and all(e['http_status']==403 and e['error_code']=='blocked' and e['failure_phase']=='response' for e in failures)
        assert any(e['event']=='source_read_cache_hit' and not e['success'] for e in ctx['events'])
    if mode=='arxiv_only':
        translations=[p for p in ctx['prompts'] if p.startswith('Convert this research question')]
        assert translations and all('with OR rather than requiring a paper to mention both' in p for p in translations)
        assert all('"hard_conditions"' not in p for p in translations)

async def main():
    for mode in ('web_dynamic','arxiv_only','read_fail','unknown_citation','missing_citation','large_context','diverse_retry','cross_channel','truncated_context','upgrade_content','no_downgrade','brief','detailed','deep','api_web_dynamic','api_brief','api_detailed','api_deep'):
        try:
            await asyncio.wait_for(case(mode),20)
            checks.append({'name':mode,'status':'pass','model_calls':len(ctx['prompts']),'searches':len(ctx['searches']),'reads':len(ctx['read_urls'])})
        except BaseException as e:
            checks.append({'name':mode,'status':'fail','error':str(e),'unhandled':ctx.get('unhandled',[]),'traceback':traceback.format_exc()[-6000:]})

if __name__=='__main__':
    with deny_external_network(network),patch('asyncio.create_subprocess_exec',side_effect=AssertionError('process prohibited')):
        sys.setprofile(profile)
        try:asyncio.run(main())
        finally:sys.setprofile(None)
    result={'scope':'real imported upstream agent/conductor/writer; only external transport fixtures; not live model/source or UI','checks':checks,'network_attempts':network,'native_method_trace':sorted(traced),'source_sha256':hashlib.sha256((ROOT/'research_service/native_worker.py').read_bytes()).hexdigest(), 'upstream_hashes':{p:hashlib.sha256((ROOT/'upstream/gpt_researcher'/p).read_bytes()).hexdigest() for p in ('agent.py','skills/researcher.py','skills/writer.py','utils/llm.py','utils/costs.py')}}
    out=ROOT/'reports/testing-phase1-worker'
    out.with_suffix('.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    out.with_suffix('.html').write_text('<!doctype html><meta charset="utf-8"><h1>Real GPTR offline lifecycle</h1><p>Run .venv/Scripts/python tests/testing_phase1_worker.py. Mock model outputs and source responses; actual upstream agent/conductor/writer execution recorded. No live semantics or UI acceptance.</p><pre>'+html.escape(json.dumps(result,ensure_ascii=False,indent=2))+'</pre>',encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False));sys.exit(int(bool(network) or any(c['status']=='fail' for c in checks)))

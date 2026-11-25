"""One real GPTR execution with SEC/OpenAlex/Crossref MockTransport boundaries."""
import asyncio
import copy
import json
from pathlib import Path
import sys
from urllib.parse import unquote
from unittest.mock import patch
import httpx
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from offline_transport_guard import deny_external_network
from testing_phase1_worker import Client,ctx
from research_service.native_worker import execute
from research_service.native_sec import NativeSEC
from research_service.openalex_public import OpenAlexPublic
from research_service.native_crossref import NativeCrossref
from research_service.native_context import prepare_context
from research_service.native_research import plan_hash


async def verify():
    ctx.clear();ctx.update(mode='web_dynamic',prompts=[],searches=[],read_urls=[],successful_urls=[],arxiv=[],unhandled=[],events=[])
    calls=[]
    config={'user_agent':'Local Test fixture@example.org','companies':[{'cik':'0000000123','name':'Fixture Company','queries':['tactile']}]}
    accession='0000000123-26-000001'
    submissions={'cik':'123','name':'Fixture Company','filings':{'recent':{'accessionNumber':[accession],'primaryDocument':['fixture.htm'],'form':['10-K'],'filingDate':['2026-02-01'],'reportDate':['2024-12-31']}}}
    companyfacts={'cik':123,'facts':{'us-gaap':{'Revenue':{'label':'Revenue','units':{'USD':[{'accn':accession,'val':42,'start':'2024-01-01','end':'2024-12-31','filed':'2026-02-01','form':'10-K','fy':2024,'fp':'FY'}]}}}}}
    paper_data=[('W1','2026-03-01','inside','IN_RANGE_ORIGINAL_ABSTRACT'),('W2','2024-01-01','outside','OUT_OF_RANGE_ABSTRACT'),('W3',None,'unknown','UNKNOWN_DATE_ORIGINAL_ABSTRACT')]
    def paper(identity,stamp,doi,content):
        return {'id':'https://openalex.org/'+identity,'display_name':'Original tactile paper '+doi,'publication_date':stamp,'doi':'https://doi.org/10.1234/'+doi,'abstract_inverted_index':{content:[0]},'authorships':[]}
    papers=[paper(*row) for row in paper_data]
    def sec_http(request):
        calls.append(('sec',request.url.path));assert request.headers['User-Agent']==config['user_agent']
        return httpx.Response(200,json=submissions if request.url.path.startswith('/submissions/') else companyfacts)
    def paper_http(request):
        calls.append(('openalex',request.url.path))
        if request.url.path=='/works':return httpx.Response(200,json={'results':papers})
        return httpx.Response(200,json=next(row for row in papers if row['id'].endswith('/'+request.url.path.rsplit('/',1)[-1])))
    def crossref_http(request):
        calls.append(('crossref',unquote(request.url.path)))
        doi=unquote(request.url.path).removeprefix('/works/')
        assert doi!='10.1234/outside','excluded-date DOI must not spend a metadata request'
        if doi=='10.1234/unknown':return httpx.Response(429,json={})
        return httpx.Response(200,json={'status':'ok','message-type':'work','message':{'DOI':doi,'title':['Different Crossref deposited title'],'abstract':'CROSSREF_ABSTRACT_NOT_EVIDENCE','published':{'date-parts':[[2020]]}}})
    def forbidden(*args,**kwargs):raise AssertionError('No unselected platform or fallback permitted')
    class Model(Client):
        async def complete(self,model,prompt,search=False):
            assert not search,'SEC matched API must not fall back to web search'
            if 'Write a research report in ' in prompt:
                ctx['write_prompt']=prompt
                return '# Fixture report\n[Saved paper](https://doi.org/10.1234/inside)'
            return await super().complete(model,prompt,search)
    plan={'query':'Tactile sensor fixture investigation','outline':['Overview'],'sources':['sec','openalex'],'date_from':'2025-01-01','date_to':'2026-12-31','region':'China'}
    original=copy.deepcopy(plan)
    def event(name,**fields):ctx['events'].append({'event':name,**fields})
    with patch('research_service.native_sec.configuration',return_value=config),patch('asyncio.create_subprocess_exec',side_effect=AssertionError('No child process')):
        result=await execute({'plan':plan,'model':'fixture-model'},event,client_factory=Model,web_factory=forbidden,arxiv_factory=forbidden,
            github_factory=forbidden,sec_factory=lambda:NativeSEC(httpx.MockTransport(sec_http)),
            openalex_factory=lambda:OpenAlexPublic(httpx.MockTransport(paper_http)),crossref_factory=lambda:NativeCrossref(httpx.MockTransport(crossref_http)))
    assert plan==original
    sources=result['sources'];assert len(sources)==3,[s['url'] for s in sources]
    assert not any(s['platform']=='crossref' for s in sources)
    inside=next(s for s in sources if (s.get('doi') or '').endswith('/inside'))
    unknown=next(s for s in sources if (s.get('doi') or '').endswith('/unknown'))
    sec_source=next(s for s in sources if s['platform']=='sec')
    assert inside['content']=='IN_RANGE_ORIGINAL_ABSTRACT' and inside['title']=='Original tactile paper inside'
    assert inside['published_at']=='2026-03-01' and inside['crossref_check']['status']=='metadata_mismatch'
    assert inside['scope']['date']['status']=='in_range'
    assert unknown['scope']['date']['status']=='unknown' and unknown['crossref_check']['status']=='rate_limited'
    assert sec_source['read_depth']=='data_excerpt' and sec_source['filing_date']=='2026-02-01' and sec_source['report_period']=='2024-12-31'
    assert sec_source['scope']['date']['status']=='in_range' and sec_source['scope']['region']['filter_applied'] is False
    assert sec_source['facts'][0]['unit']=='USD' and sec_source['facts'][0]['period_end']=='2024-12-31'
    assert not sec_source['full_report_read'] and sec_source['accession_number']==accession
    assert 'IN_RANGE_ORIGINAL_ABSTRACT' in ctx['write_prompt'] and 'UNKNOWN_DATE_ORIGINAL_ABSTRACT' in ctx['write_prompt']
    assert 'OUT_OF_RANGE_ABSTRACT' not in ctx['write_prompt'] and 'CROSSREF_ABSTRACT_NOT_EVIDENCE' not in ctx['write_prompt']
    assert 'Revenue' in ctx['write_prompt'] and '2024-12-31' in ctx['write_prompt']
    assert any(e['event']=='source_excluded' and e['scope']['date']['status']=='out_of_range' for e in ctx['events'])
    started=[e for e in ctx['events'] if e['event']=='source_started']
    assert len(started)==len(calls),(len(started),len(calls))
    assert sum(platform=='crossref' for platform,_ in calls)==2
    assert sum(platform=='sec' for platform,_ in calls)==2
    assert not ctx['unhandled']
    # Frozen context preserves exactly this metadata and does not promote the report to evidence.
    context={'kind':'summary','inputs':[{'node_id':'1'*32,'node_version':1,'task_id':'2'*32,'plan_id':'3'*32,'status':'completed','report':result['report'],'sources':sources}]}
    snapshot=copy.deepcopy(context)
    reused,reports,refs=prepare_context({'research_context':context,'context_hash':plan_hash(context)})
    assert context==snapshot
    assert reused[inside['url']]['crossref_check']==inside['crossref_check']
    assert reused[sec_source['url']]['facts']==sec_source['facts'] and reused[sec_source['url']]['scope']==sec_source['scope']
    assert reused[sec_source['url']]['read_depth']=='data_excerpt' and 'not an original evidence source' in reports
    return {'saved_sources':len(sources),'actual_mock_http_operations':len(calls),'crossref_metadata_requests':2,'sec_api_requests':2,'outside_date_excluded':True,'unknown_date_retained':True,'exact_scope_reusable':True}

if __name__=='__main__':
    attempts=[]
    with deny_external_network(attempts):result=asyncio.run(verify())
    assert not attempts
    print(json.dumps({'scope':'real GPTR writer; model and HTTP offline; not live availability',**result,'network_attempts':attempts},indent=2))

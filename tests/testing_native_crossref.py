"""Crossref known-DOI metadata check protocol; no live endpoint or model."""
import asyncio
import copy
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import httpx
from research_service.native_crossref import NativeCrossref,normalize_doi
from offline_transport_guard import deny_external_network


async def verify():
    calls=[];events=[]
    def handler(request):
        calls.append(request)
        assert request.method=='GET' and request.url.host=='api.crossref.org' and not request.url.query
        assert not any(k in request.headers for k in ('authorization','crossref-plus-api-token','cookie'))
        return httpx.Response(200,json={'status':'ok','message-type':'work','message':{'DOI':'10.1234/ABC','title':['A tactile sensor'],'author':[{'given':'A','family':'B'}],'container-title':['Journal'],'published-print':{'date-parts':[[2024,2]]},'published-online':{'date-parts':[[2023,12,12]]},'deposited':{'date-parts':[[2025,1,1]]},'abstract':'MUST_NOT_BECOME_BODY','link':[{'URL':'http://127.0.0.1/secret'}]}})
    adapter=NativeCrossref(httpx.MockTransport(handler),lambda **kwargs:events.append(kwargs))
    source={'doi':'https://doi.org/10.1234/ABC','title':'A tactile sensor','content':'ORIGINAL_CONTENT','published_at':'2024'};original=copy.deepcopy(source)
    result=await adapter.check(source['doi'],source)
    assert result['status']=='matched' and result['request_performed'] and len(calls)==len(events)==1
    assert result['metadata']['dates']['published-print']=={'date_parts':[2024,2],'precision':'month','value':'2024-02'}
    assert result['metadata']['dates']['deposited']['value']=='2025-01-01'
    assert not result['usable_body'] and not result['adds_evidence_source'] and 'content' not in result
    assert 'MUST_NOT_BECOME_BODY' not in str(result) and '127.0.0.1' not in str(result)
    assert source==original
    cached=await adapter.check('doi:10.1234/abc',{'title':'A different title'})
    assert cached['status']=='metadata_mismatch' and cached['cache_hit'] and not cached['request_performed'] and len(calls)==1
    assert (await adapter.check('10.1234/abc',source))['status']=='matched'  # no cache contamination
    for invalid in ['https://evil.com/10.1234/x','https://doi.org@evil.com/10.1234/x','https://doi.org/10.1234/x?secret=x','10.1/x','10.1234/x\ny','http://127.0.0.1/10.1234/x']:
        assert (await adapter.check(invalid))['status']=='invalid_doi'
    assert len(calls)==1
    for code,state in [(404,'not_found'),(401,'unconfigured'),(403,'unconfigured'),(429,'rate_limited'),(500,'failed'),(302,'failed')]:
        count=[]
        def fail(request): count.append(request);return httpx.Response(code,json={})
        a=NativeCrossref(httpx.MockTransport(fail))
        one,two=await asyncio.gather(a.check('10.1234/one'),a.check('10.1234/two'))
        assert one['status']==two['status']==state
        assert len(count)==(1 if code in (401,403,429) else 2)
        assert not (await a.check('10.1234/one'))['request_performed']
    wrong=NativeCrossref(httpx.MockTransport(lambda r:httpx.Response(200,json={'status':'ok','message-type':'work','message':{'DOI':'10.9999/wrong'}})))
    assert (await wrong.check('10.1234/right'))['status']=='failed'
    malformed=NativeCrossref(httpx.MockTransport(lambda r:httpx.Response(200,content=b'not json')))
    assert (await malformed.check('10.1234/right'))['status']=='failed'
    async_events=[]
    async def event(**kwargs):async_events.append(kwargs)
    escaped=[]
    def escaped_handler(request):escaped.append(str(request.url));return httpx.Response(404,json={})
    a=NativeCrossref(httpx.MockTransport(escaped_handler),event)
    await a.check('10.1234/abc?x#y')
    assert '%3F' in escaped[0] and '%23' in escaped[0] and len(async_events)==1
    print('PASS: known DOI binding; metadata-only/date scopes; source immutability; cache; 401/429 channel stop including concurrency; no credentials, links, retries or live requests.')

if __name__=='__main__':
    attempts=[]
    with deny_external_network(attempts):asyncio.run(verify())
    assert not attempts

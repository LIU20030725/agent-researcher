"""SEC explicit company mapping and real JSON protocol over offline transport."""
import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import httpx
from research_service.native_sec import NativeSEC,configuration_status
from research_service.bilibili import SourceError
from offline_transport_guard import deny_external_network


async def error(call,expected):
    try: await call
    except SourceError as exc: assert exc.status==expected,(exc.status,expected)
    else: raise AssertionError('Expected '+expected)

async def verify():
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'sec.json'
        config={'user_agent':'Fixture User fixture@example.org','companies':[{'cik':'0000000123','name':'Fixture Inc','queries':['fixture','合成公司']}]}
        path.write_text(json.dumps(config))
        with patch.dict(os.environ,{'RESEARCH_SEC_CONFIG':str(path)}):
            assert configuration_status()['status']=='unverified' and 'user_agent' not in str(configuration_status())
            events=[];calls=[]
            acc='0000000123-24-000001'
            submissions={'cik':'123','name':'Fixture Inc','filings':{'recent':{'accessionNumber':[acc],'primaryDocument':['fixture-10k.htm'],'filingDate':['2024-02-15'],'reportDate':['2023-12-31'],'form':['10-K']},'files':[{'name':'must-not-fetch.json'}]}}
            facts={'cik':123,'facts':{'us-gaap':{'Revenue':{'label':'Revenue','units':{'USD':[{'accn':acc,'val':100,'start':'2023-01-01','end':'2023-12-31','filed':'2024-02-15','form':'10-K','fy':2023,'fp':'FY'},{'accn':'OTHER','val':999,'end':'2025-12-31'}],'EUR':[{'accn':acc,'val':90,'start':'2023-01-01','end':'2023-12-31','filed':'2024-02-15','form':'10-K','fy':2023,'fp':'FY'}]}}}}}
            def handler(request):
                calls.append(request)
                assert request.url.host=='data.sec.gov' and request.method=='GET' and not request.url.query
                assert request.headers['user-agent']==config['user_agent'] and 'authorization' not in request.headers
                assert len(events)==len(calls)
                return httpx.Response(200,json=submissions if request.url.path.startswith('/submissions/') else facts)
            adapter=NativeSEC(httpx.MockTransport(handler),lambda **kwargs:events.append(kwargs))
            assert await adapter.search('unmapped company')==[] and not calls
            assert await adapter.search('prefixfixtureSuffix')==[] and not calls
            rows=await adapter.search('fixture annual revenue')
            assert len(rows)==1 and rows[0]['published_at']=='2024-02-15' and rows[0]['report_period']=='2023-12-31'
            doc=await adapter.fetch(rows[0]['original_id'],'fixture annual revenue')
            assert doc['read_depth']=='data_excerpt' and not doc['full_report_read']
            assert len(doc['facts'])==2 and {f['unit'] for f in doc['facts']}=={'USD','EUR'}
            assert all(f['value']!=999 and f['period_end']=='2023-12-31' and f['filed']=='2024-02-15' for f in doc['facts'])
            assert doc['url']=='https://www.sec.gov/Archives/edgar/data/123/000000012324000001/fixture-10k.htm'
            assert config['user_agent'] not in json.dumps(doc) and config['user_agent'] not in str(events)
            await adapter.fetch(rows[0]['original_id'],'fixture annual revenue')
            await adapter.search('fixture annual revenue')
            assert len(calls)==2  # single submissions+companyfacts, no pagination or repeated reads
            await error(adapter.fetch(rows[0]['original_id'],'other'),'failed')
            assert len(calls)==2
            for status,expected in [(429,'rate_limited'),(401,'unconfigured'),(403,'unconfigured')]:
                seen=[]
                def denied(request):seen.append(request);return httpx.Response(status,json={})
                a=NativeSEC(httpx.MockTransport(denied))
                await error(a.search('fixture'),expected);await error(a.search('fixture again'),expected)
                assert len(seen)==1
            for payload in ({'cik':456,'filings':{}},{'cik':123,'filings':[]}):
                a=NativeSEC(httpx.MockTransport(lambda r:httpx.Response(200,json=payload)))
                await error(a.search('fixture'),'failed')
            # No facts for this accession never turns metadata into report text.
            a=NativeSEC(httpx.MockTransport(lambda r:httpx.Response(200,json=submissions if r.url.path.startswith('/submissions/') else {'cik':123,'facts':{}})))
            row=(await a.search('fixture'))[0];await error(a.fetch(row['original_id'],'fixture'),'no_content')
            path.write_text('[]')
            assert configuration_status()['status']=='unconfigured'
            path.write_text(json.dumps({**config,'user_agent':'no contact'}))
            assert configuration_status()['status']=='unconfigured'
            path.write_text(json.dumps({**config,'companies':[{'cik':'../secret','name':'x','queries':['xx']}]}))
            assert configuration_status()['status']=='unconfigured'
    print('PASS: explicit SEC company scope; submissions/facts CIK+accession binding; unit/period/filed separation; no global/paginated discovery; no UA disclosure; cache and 401/429 stop; offline only.')

if __name__=='__main__':
    attempts=[]
    with deny_external_network(attempts):asyncio.run(verify())
    assert not attempts

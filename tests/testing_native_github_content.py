import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import httpx
from research_service.native_github_content import NativeGitHub
from research_service.bilibili import SourceError

repo={'full_name':'org/repo','html_url':'https://github.com/org/repo','private':False}
issue={'number':2,'html_url':'https://github.com/org/repo/issues/2','title':'Issue','body':'Issue body'}
release={'id':3,'html_url':'https://github.com/org/repo/releases/tag/v1','name':'Release','body':'Release notes','draft':False}
discussion={'id':'D_123','url':'https://github.com/org/repo/discussions/4','title':'Discussion','body':'Discussion body','repository':{'nameWithOwner':'org/repo','isPrivate':False}}

async def expect_error(call,status):
    try: await call
    except SourceError as e: assert e.status==status,(e.status,status)
    else: raise AssertionError('Expected '+status)

async def main():
    calls=[];events=[]
    def transport(request):
        calls.append(request)
        assert len(events)==len(calls)
        assert request.url.host=='api.github.com'
        if request.url.path=='/search/repositories': payload={'items':[repo]}
        elif request.url.path=='/search/issues': payload={'items':[issue]}
        elif request.url.path=='/repos/org/repo/releases': payload=[release]
        elif request.url.path=='/repos/org/repo/issues/2': payload=issue
        elif request.url.path=='/repos/org/repo/releases/3': payload=release
        elif request.url.path=='/graphql':
            assert request.headers['Authorization']=='Bearer synthetic-token'
            data=json.loads(request.content)
            assert 'mutation' not in data['query']
            payload={'data':{'node':discussion} if 'node(' in data['query'] else {'search':{'nodes':[discussion]}}}
        else: raise AssertionError(str(request.url))
        if request.url.path!='/graphql': assert 'Authorization' not in request.headers
        return httpx.Response(200,json=payload)
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'token';path.write_text('synthetic-token')
        with patch.dict(os.environ,{'RESEARCH_GITHUB_TOKEN_FILE':str(path)}):
            adapter=NativeGitHub(httpx.MockTransport(transport),lambda *args:events.append(args))
            rows=await adapter.search('topic',3)
            assert len(rows)==3 and {r['content_kind'] for r in rows}=={'issue','release','discussion'}
            assert len(calls)==4
            for row in rows:
                doc=await adapter.fetch(row['original_id'],'topic')
                assert doc['content'] and doc['comments_read'] is False
                assert doc['read_depth'] in ('issue_text','release_notes','discussion_text')
            before=len(calls)
            await expect_error(adapter.fetch(rows[0]['original_id'],'other'),'failed')
            await expect_error(adapter.fetch('issue:evil/repo:2','topic'),'failed')
            assert len(calls)==before
        with patch.dict(os.environ,{'RESEARCH_GITHUB_TOKEN_FILE':''}):
            calls.clear();events.clear()
            adapter=NativeGitHub(httpx.MockTransport(transport),lambda *a:events.append(a))
            rows=await adapter.search('topic',3)
            assert len(rows)==3 and adapter.last_component_states['discussions']=='unconfigured'
            assert all(r.url.path!='/graphql' for r in calls)
    for status,expected in [(401,'unconfigured'),(429,'rate_limited')]:
        count=[]
        def denied(request):
            count.append(request)
            return httpx.Response(200,json={'items':[repo]}) if request.url.path=='/search/repositories' else httpx.Response(status,json={})
        adapter=NativeGitHub(httpx.MockTransport(denied))
        await expect_error(adapter.search('topic'),expected)
        await expect_error(adapter.search('topic'),expected)
        assert len(count)==2
    adapter=NativeGitHub(httpx.MockTransport(lambda r:httpx.Response(200,json={'items':[]})))
    with patch.dict(os.environ,{'RESEARCH_GITHUB_TOKEN_FILE':''}):
        assert await adapter.search('topic')==[]
    foreign = {**issue, 'html_url': 'https://github.com/crowdmob/chef-sinatra/issues/2',
               'title': 'Sinatra deployment fails with cookbook arguments error'}
    def mixed_results(request):
        return httpx.Response(200, json={'items': [foreign] if request.url.path == '/search/issues' else []})
    adapter = NativeGitHub(httpx.MockTransport(mixed_results))
    adapter.token = None
    assert await adapter.search('Compare Nav2 AMCL and SLAM Toolbox on ROS2') == []
    assert adapter.last_component_states['issues'] == 'topic_mismatch'
    assert await adapter.search('repo:crowdmob/chef-sinatra cookbook') != []
    print('PASS: GitHub mixed scopes, exact request accounting, explicit token isolation, bindings, stop-on-auth/rate, empty results (offline).')

if __name__=='__main__': asyncio.run(main())

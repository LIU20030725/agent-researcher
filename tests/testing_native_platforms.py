"""Mock-HTTP protocol checks for free native GitHub/OpenAlex adapters."""
import asyncio
import base64
import json
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from offline_transport_guard import deny_external_network
from research_service.bilibili import SourceError


async def verify():
    from research_service.github_public import GitHubPublic
    from research_service.openalex_public import OpenAlexPublic
    checks = []
    query = 'tactile sensor'
    readme = '# Tactile\nSynthetic README evidence.'
    fixtures = [
        (GitHubPublic, 'api.github.com', {'items': [{'id': 42, 'full_name': 'fixture/tactile', 'name': 'tactile', 'html_url': 'https://github.com/fixture/tactile', 'description': 'Fixture repository', 'default_branch': 'main', 'owner': {'login': 'fixture'}}]},
         {'name': 'README.md', 'path': 'README.md', 'encoding': 'base64', 'content': base64.b64encode(readme.encode()).decode(), 'html_url': 'https://github.com/fixture/tactile/blob/main/README.md', 'download_url': 'https://raw.githubusercontent.com/fixture/tactile/main/README.md'}, readme),
        (OpenAlexPublic, 'api.openalex.org', {'results': [{'id': 'https://openalex.org/W123', 'display_name': 'Synthetic tactile paper', 'publication_date': '2025-01-02', 'doi': 'https://doi.org/10.1/fixture'}]},
         {'id': 'https://openalex.org/W123', 'display_name': 'Synthetic tactile paper', 'publication_date': '2025-01-02', 'doi': 'https://doi.org/10.1/fixture', 'abstract_inverted_index': {'Synthetic': [0], 'tactile': [1], 'evidence.': [2]}}, 'Synthetic tactile evidence.'),
    ]

    async def rejected(awaitable, status=None):
        try:
            await awaitable
        except SourceError as error:
            if status:
                assert error.status == status, (error.status, error.message)
            return error
        raise AssertionError('invalid or unavailable request was accepted')

    for adapter_type, host, search_payload, detail_payload, content in fixtures:
        requests = []

        async def handler(request):
            requests.append(request)
            assert request.url.host == host and request.method == 'GET'
            assert 'authorization' not in request.headers
            assert not any(key in request.url.params for key in ('api_key', 'access_token'))
            return httpx.Response(200, json=search_payload if len(requests) == 1 else detail_payload)

        adapter = adapter_type(transport=httpx.MockTransport(handler))
        found = await adapter.search(query, limit=1)
        assert len(found) == 1 and len(requests) == 1
        identity = found[0]['original_id']
        document = await adapter.fetch(identity, query)
        assert len(requests) == 2 and document['content'] == content
        if adapter_type is OpenAlexPublic:
            assert document['read_depth'] == 'abstract'
        else:
            assert document['read_depth']
        await rejected(adapter.fetch(identity, 'different query'))
        await rejected(adapter.fetch('https://evil.invalid/private', query))
        assert len(requests) == 2, 'binding failure must not dispatch HTTP'
        checks.append(adapter_type.__name__ + ': one HTTP per search/read, query binding, original content scope')

        for status_code, expected in ((429, 'rate_limited'), (401, 'unconfigured')):
            attempts = []

            async def error_handler(request):
                attempts.append(request)
                return httpx.Response(status_code, json={'message': 'fixture denied'})

            unavailable = adapter_type(transport=httpx.MockTransport(error_handler))
            await rejected(unavailable.search(query), expected)
            assert len(attempts) == 1, 'failure must not silently retry'
        redirect_attempts = []

        async def redirect(request):
            redirect_attempts.append(request)
            return httpx.Response(302, headers={'Location': 'https://evil.invalid/private'})

        unavailable = adapter_type(transport=httpx.MockTransport(redirect))
        await rejected(unavailable.search(query))
        assert len(redirect_attempts) == 1
        checks.append(adapter_type.__name__ + ': explicit auth/rate limit states, no retries or redirect fallback')
        if adapter_type is GitHubPublic:
            invalid_details = [({**detail_payload, 'content': 'not base64!'}, 'failed'),
                               ({**detail_payload, 'html_url': 'https://github.com/other/repository/blob/main/README.md'}, 'failed'),
                               ({**detail_payload, 'content': ''}, 'no_content')]
        else:
            invalid_details = [({**detail_payload, 'abstract_inverted_index': None}, 'no_content'),
                               ({**detail_payload, 'abstract_inverted_index': {'gap': [2]}}, 'failed'),
                               ({**detail_payload, 'abstract_inverted_index': {'a': [0], 'b': [0]}}, 'failed'),
                               ({**detail_payload, 'id': 'https://openalex.org/W999'}, 'failed')]
        for invalid_detail, expected in invalid_details:
            count = []

            async def invalid_handler(request):
                count.append(request)
                return httpx.Response(200, json=search_payload if len(count) == 1 else invalid_detail)

            malformed = adapter_type(transport=httpx.MockTransport(invalid_handler))
            selected = await malformed.search(query, limit=1)
            await rejected(malformed.fetch(selected[0]['original_id'], query), expected)
            assert len(count) == 2
        timeout_calls = []

        async def timeout_handler(request):
            timeout_calls.append(request)
            raise httpx.ConnectTimeout('fixture timeout', request=request)

        await rejected(adapter_type(transport=httpx.MockTransport(timeout_handler)).search(query), 'network_error')
        assert len(timeout_calls) == 1
        checks.append(adapter_type.__name__ + ': malformed/absent content and transport errors remain explicit')
    from research_service.native_platforms import platform_status
    inventory = platform_status()
    assert inventory['network_checked'] is False
    entries = {row['id']: row for row in inventory['platforms']}
    assert all(not row['verified'] for row in entries.values())
    assert entries['github']['capabilities']['issues'] is True and entries['openalex']['capabilities']['full_text'] is False
    assert entries['cnki']['access_mode'] == 'site_discovery' and entries['cnki']['native_search'] is False
    assert {'bilibili', 'douyin', 'xiaohongshu', 'zhihu', 'wechat', 'x', 'youtube', 'github', 'openalex', 'cnipa'} <= entries.keys()
    assert not ({'weibo', 'kuaishou', 'tieba', 'pubmed'} & entries.keys())
    checks.append('inventory retains promised scope without claiming live connectivity or unsupported capabilities')
    from testing_phase1_worker import Client, ctx
    from research_service.native_worker import execute
    from unittest.mock import patch

    class Model(Client):
        async def complete(self, model, prompt, search=False):
            assert not search, 'native platform selection must not fall back to model web search'
            if 'Write a research report in ' in prompt:
                ctx['write_prompt'] = prompt
                return '# Tactile\n[Paper](' + ('https://doi.org/10.1234/fixture' if rate_limit == 'doi' else 'https://openalex.org/W123') + ')'
            return await super().complete(model, prompt, search)

    def no_other_source():
        raise AssertionError('unselected source factory invoked')

    class FixtureCrossref:
        async def check(self, doi, existing=None):
            return {'status': 'matched', 'evidence_role': 'metadata_check_only', 'request_performed': False}

    for rate_limit in (False, True, 'doi'):
        ctx.clear()
        ctx.update(mode='web_dynamic', prompts=[], searches=[], read_urls=[], successful_urls=[], arxiv=[], unhandled=[], events=[])
        http_calls = []

        async def github_handler(request):
            http_calls.append(('github', request.url.path))
            if rate_limit is True:
                return httpx.Response(429, json={'message': 'limited'})
            return httpx.Response(200, json=fixtures[0][2] if request.url.path == '/search/repositories' else fixtures[0][3])

        async def openalex_handler(request):
            http_calls.append(('openalex', request.url.path))
            if rate_limit == 'doi':
                if request.url.path == '/works':
                    return httpx.Response(200, json={'results': [fixtures[1][2]['results'][0], {**fixtures[1][2]['results'][0], 'id': 'https://openalex.org/W456'}]})
                identity = request.url.path.rsplit('/', 1)[1]
                return httpx.Response(200, json={**fixtures[1][3], 'id': 'https://openalex.org/' + identity, 'doi': 'https://doi.org/10.1234/fixture'})
            return httpx.Response(200, json=fixtures[1][2] if request.url.path == '/works' else fixtures[1][3])

        def event(name, **fields):
            ctx['events'].append({'event': name, **fields})

        with patch('asyncio.create_subprocess_exec', side_effect=AssertionError('process forbidden')):
            result = await execute({'plan': {'query': 'Tactile sensor fixture investigation', 'outline': ['Overview'], 'sources': ['github', 'openalex', 'wipo']}, 'model': 'fixture-model'}, event,
                client_factory=Model, web_factory=no_other_source, arxiv_factory=no_other_source,
                github_factory=lambda: GitHubPublic(transport=httpx.MockTransport(github_handler)), crossref_factory=FixtureCrossref,
                openalex_factory=lambda: OpenAlexPublic(transport=httpx.MockTransport(openalex_handler)))
        started = [item for item in ctx['events'] if item['event'] == 'source_started']
        assert len(started) == len(http_calls), 'HTTP operations must match persistent source dispatch accounting'
        assert not any(item['platform'] == 'wipo' for item in started)
        assert any(item['event'] == 'platform_status' and item['platform'] == 'wipo' and item['state'] == 'unconfigured' for item in ctx['events'])
        assert 'Synthetic tactile evidence.' in ctx['write_prompt']
        assert any(source['platform'] == 'openalex' and source['read_depth'] == 'abstract' for source in result['sources'])
        if rate_limit is True:
            assert any(item['event'] == 'source_failed' and item['platform'] == 'github' and item['error_code'] == 'rate_limited' for item in ctx['events'])
            assert not any(source['platform'] == 'github' for source in result['sources'])
            assert sum(platform == 'github' for platform, _ in http_calls) == 1, 'rate-limited channel must stop for the task'
        else:
            assert 'Synthetic README evidence.' in ctx['write_prompt']
            assert any(source['platform'] == 'github' and source['content_kind'] == 'repository_readme' for source in result['sources'])
        if rate_limit == 'doi':
            papers = [source for source in result['sources'] if source['platform'] == 'openalex']
            assert len(papers) == 1 and papers[0]['url'] == 'https://doi.org/10.1234/fixture'
            assert set(papers[0]['aliases']) == {'https://openalex.org/W123', 'https://openalex.org/W456'}
        checks.append('worker ' + ('same DOI merged' if rate_limit == 'doi' else 'rate-limited' if rate_limit else 'success') + ': real adapter dispatch accounting and writer input, unsupported platform not dispatched')
    unsupported_events = []
    try:
        await execute({'plan': {'query': '未接通平台', 'outline': ['概述'], 'sources': ['wipo', 'cnipa']}, 'model': 'fixture-model'},
                      lambda name, **fields: unsupported_events.append({'event': name, **fields}),
                      client_factory=no_other_source, github_factory=no_other_source, openalex_factory=no_other_source)
    except ValueError as error:
        assert str(error) == 'selected_platforms_unavailable'
    else:
        raise AssertionError('unsupported-only selection was dispatched')
    assert {item['platform']: item['state'] for item in unsupported_events if item['event'] == 'platform_status'} == {
        'cnipa': 'not_implemented', 'wipo': 'unconfigured',
    }
    assert not any(item['event'] in ('model_started', 'source_started') for item in unsupported_events)
    checks.append('unsupported-only selection fails before any model or source dispatch')
    return checks


if __name__ == '__main__':
    attempts = []
    with deny_external_network(attempts):
        checks = asyncio.run(verify())
    assert not attempts
    print(json.dumps({'scope': 'actual adapter with HTTP MockTransport; not live platform availability', 'passed': checks, 'network_attempts': attempts}, indent=2))

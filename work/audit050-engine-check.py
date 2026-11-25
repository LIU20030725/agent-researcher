"""Offline author checks; no credentials, service, or production database."""
import asyncio
import json
import os
import sys
import tempfile
import uuid
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
import httpx
from offline_transport_guard import deny_external_network
from research_service.native_api import NativeAPI


async def api_checks():
    for reason in ('content_filter', 'tool_calls', 'function_call', 'length', 'unexpected_vendor_reason', 'stop', None):
        calls, events = [], []
        def handler(request):
            calls.append(request)
            return httpx.Response(200, json={'choices': [{'finish_reason': reason,
                'message': {'content': 'Partial or complete fixture text'}}]})
        async with NativeAPI({'base_url': 'https://api.example.invalid/v1', 'model': 'fixture',
                              'max_output_tokens': 100}, 'fixture-private-token',
                             lambda name, **fields: events.append((name, fields)),
                             transport=httpx.MockTransport(handler)) as client:
            try:
                result = await client.complete('fixture', 'fixture prompt')
            except ValueError:
                assert reason not in ('stop', None)
                assert client.failed
                try:
                    await client.complete('fixture', 'do not retry')
                except ValueError:
                    pass
                else:
                    raise AssertionError('failed transport retried')
            else:
                assert reason in ('stop', None), f'incomplete {reason} response accepted: {result}'
                assert [name for name, _ in events].count('model_completed') == 1
            assert len(calls) == 1
            assert sum(name == 'model_failed' for name, _ in events) == (reason not in ('stop', None))
    print('PASS API terminal response and no-retry checks (7 cases; missing reason retains compatibility)')


async def lifecycle_checks():
    import testing_phase1_worker as fixture
    for mode in ('web_dynamic', 'detailed', 'deep', 'api_web_dynamic', 'api_detailed', 'api_deep'):
        sys.setprofile(fixture.profile)
        try:
            await asyncio.wait_for(fixture.case(mode), 60)
        finally:
            sys.setprofile(None)
        print('PASS real GPTR / fake transport:', mode)


async def citation_checks():
    import testing_phase1_worker as f
    from research_service.native_worker import report_urls
    url = 'https://example.org/Tactile_sensor_(robotics)'
    class Model(f.Client):
        async def complete(self, model, prompt, search=False):
            if search:
                return {'sources': [{'url': url, 'title': 'Tactile sensor fixture', 'snippet': 'fixture'}]}
            if 'Write a research report in ' in prompt:
                return '# Fixture\n[Source](' + url + ')\n```research-diagram\n{"source_urls":["' + url + '"]}\n```'
            return await super().complete(model, prompt, search)
    f.ctx.clear()
    f.ctx.update(mode='web_dynamic', prompts=[], searches=[], read_urls=[], successful_urls=[], arxiv=[], unhandled=[], events=[])
    result = await f.execute({'plan': {'query': 'Tactile sensor fixture investigation', 'outline': ['Overview'], 'sources': ['web']}, 'model': 'fixture'},
                             lambda *args, **kwargs: None, client_factory=Model, web_factory=f.Web)
    assert url in result['report'] and result['sources'][0]['url'] == url
    assert report_urls('[source](' + url + ')') == {url}
    assert report_urls('[source](https://example.org/a_(b_(c)))') == {'https://example.org/a_(b_(c))'}
    assert report_urls('[a](https://example.org/A_(B_(C)))[b](https://example.net/e)') == {'https://example.org/A_(B_(C))', 'https://example.net/e'}
    assert report_urls('[fake](' + url + '/invented)') == {url + '/invented'}
    assert report_urls('```research-diagram\n{"source_urls":["https://invented.example/not-read"]}\n```') == {'https://invented.example/not-read'}
    for mode in ('unknown_citation', 'missing_citation'):
        await f.case(mode)
    print('PASS actual GPTR report accepts exact saved balanced-parenthesis source URL and diagram URL')


async def fragment_checks():
    import testing_phase1_worker as f
    from research_service.native_research import NativePlan, NativeResearch, NativeStart
    from research_service.storage import Store
    class Model(f.Client):
        async def complete(self, model, prompt, search=False):
            if 'Write the conclusion:' in prompt:
                self.failed = True
                raise ValueError('fixture_conclusion_failed')
            return await super().complete(model, prompt, search)
    f.ctx.clear()
    f.ctx.update(mode='detailed', prompts=[], searches=[], read_urls=[], successful_urls=[], arxiv=[], unhandled=[], events=[])
    events = []
    plan = {'query': 'Tactile sensor fixture investigation', 'outline': ['Overview'], 'sources': ['web'], 'report_type': 'detailed_report'}
    try:
        await f.execute({'plan': plan, 'model': 'fixture'}, lambda name, **fields: events.append({'event': name, **fields}),
                        client_factory=Model, web_factory=f.Web)
    except ValueError as exc:
        assert str(exc) == 'research_no_usable_sources'
    else:
        raise AssertionError('fixture did not fail after writing chapter')
    fragments = [e for e in events if e['event'] == 'research_branch_fragment']
    assert len(fragments) == 1, 'completed chapter lost after later conclusion failure'
    assert fragments[0]['final_report'] is False and fragments[0]['validation'] == 'pending_final_report'
    assert not any(e['event'] == 'report' for e in events)
    events.append({'event': 'failed', 'error': 'fixture_conclusion_failed'})
    class Pipe:
        def write(self, data): pass
        async def drain(self): pass
        def close(self): pass
    class Process:
        returncode = 1
        stdin = Pipe()
        def __init__(self):
            self.stdout = asyncio.StreamReader()
            self.stdout.feed_data(('\n'.join(json.dumps(e) for e in events) + '\n').encode())
            self.stdout.feed_eof()
        async def wait(self): return 1
    async def spawn(*args, **kwargs): return Process()
    with tempfile.TemporaryDirectory(prefix='audit050-fragments-') as directory:
        store = Store(Path(directory) / 'isolated.sqlite')
        native = NativeResearch(store, spawn=spawn)
        saved = native.create_plan(NativePlan.model_validate(plan))
        task = await native.start(saved['plan_id'], NativeStart(expected_hash=saved['plan_hash'], idempotency_key=uuid.uuid4().hex, model='fixture', confirmed=True))
        await native.workers[task['task_id']]
        loaded = NativeResearch(store, spawn=spawn).get(task['task_id'])
        assert loaded['status'] == 'failed' and loaded['report'] == ''
        persisted = [e for e in loaded['events'] if e['event'] == 'research_branch_fragment']
        assert persisted[0]['markdown'] == fragments[0]['markdown']
        assert persisted[0]['branch_id'] == fragments[0]['branch_id']
        store.db.close()
    class BadChapter(Model):
        async def complete(self, model, prompt, search=False):
            if 'construct a detailed report on the subtopic:' in prompt:
                return '## Unverified\n[Unknown](https://invented.example/unchecked)'
            return await super().complete(model, prompt, search)
    events.clear()
    try:
        await f.execute({'plan': plan, 'model': 'fixture'}, lambda name, **fields: events.append({'event': name, **fields}),
                        client_factory=BadChapter, web_factory=f.Web)
    except ValueError:
        pass
    assert any(e['event'] == 'research_branch_fragment_rejected' for e in events)
    assert not any(e['event'] == 'research_branch_fragment' for e in events)
    assert 'https://invented.example/unchecked' not in json.dumps(events)
    print('PASS real GPTR completed chapter survives later failure via actual NativeResearch event consumption and isolated SQLite; no final report')


async def platform_checks():
    import testing_phase1_worker as f
    from research_service.openalex_public import OpenAlexPublic
    url = 'https://openalex.org/W12345'
    class Model(f.Client):
        async def complete(self, model, prompt, search=False):
            assert not search, 'unselected public-search fallback'
            if 'Write a research report in ' in prompt:
                return '# Fixture\n[Original abstract](' + url + ')'
            return await super().complete(model, prompt, search)
    def reset():
        f.ctx.clear()
        f.ctx.update(mode='web_dynamic', prompts=[], searches=[], read_urls=[], successful_urls=[], arxiv=[], unhandled=[], events=[])
    for mode in ('mixed', 'empty', 'rate_limited', 'metadata_only'):
        reset()
        calls, events = [], []
        def handler(request):
            calls.append(request)
            assert request.url.host == 'api.openalex.org'
            assert 'api_key' not in request.url.params and 'authorization' not in request.headers
            if mode == 'rate_limited': return httpx.Response(429)
            if request.url.path == '/works':
                return httpx.Response(200, json={'results': [] if mode == 'empty' else [{'id': url, 'display_name': 'Tactile sensor abstract'}]})
            return httpx.Response(200, json={'id': url, 'abstract_inverted_index': None if mode == 'metadata_only' else {'Tactile': [0], 'sensor': [1], 'evidence': [2]}})
        selected = ['openalex', 'x', 'epo_ops', 'wipo']
        with patch.dict(os.environ, {}, clear=True):
            try:
                result = await f.execute({'plan': {'query': 'Tactile sensor fixture investigation', 'outline': ['Overview'], 'sources': selected}, 'model': 'fixture'},
                    lambda name, **fields: events.append({'event': name, **fields}), client_factory=Model,
                    openalex_factory=lambda: OpenAlexPublic(httpx.MockTransport(handler)))
            except ValueError as exc:
                assert mode != 'mixed' and str(exc) == 'research_no_usable_sources'
                assert not any(e['event'] == 'report' for e in events)
            else:
                assert mode == 'mixed' and result['sources'][0]['read_depth'] == 'abstract'
        states = {e['platform']: e['state'] for e in events if e['event'] == 'platform_status'}
        assert set(selected).issubset(states), states
        assert states['x'] == states['epo_ops'] == 'unconfigured'
        assert states['wipo'] != 'ready_unverified'
        assert all(e['platform'] == 'openalex' for e in events if e['event'] == 'source_started')
        if mode == 'rate_limited':
            assert len(calls) == 1 and states['openalex'] == 'rate_limited'
            assert any(e['event'] == 'source_skipped' for e in events)
        if mode == 'empty':
            assert all(e['count'] == 0 for e in events if e['event'] == 'search_completed')
        print('PASS real OpenAlex adapter MockTransport:', mode)
    reset()
    events = []
    class InvalidTranslation(Model):
        async def complete(self, model, prompt, search=False):
            if prompt.startswith('Convert this research question'): return 'invalid\nmultiline'
            return await super().complete(model, prompt, search)
    with patch.dict(os.environ, {}, clear=True):
        try:
            await f.execute({'plan': {'query': 'Tactile sensor fixture investigation', 'outline': ['Overview'], 'sources': ['arxiv']}, 'model': 'fixture'},
                lambda name, **fields: events.append({'event': name, **fields}), client_factory=InvalidTranslation)
        except ValueError as exc:
            assert str(exc) == 'research_no_usable_sources'
    assert not any(e['event'] == 'source_started' for e in events), 'arxiv translation rejection counted as dispatched source request'
    print('PASS invalid arXiv translation has zero dispatched source operations')
    reset()
    events, calls = [], []
    arxiv_url = 'https://arxiv.org/abs/2601.00001'
    class ArxivModel(Model):
        async def complete(self, model, prompt, search=False):
            if 'Write a research report in ' in prompt: return '# Fixture\n[Abstract](' + arxiv_url + ')'
            return await super().complete(model, prompt, search)
    def arxiv_http(request):
        calls.append(request)
        assert request.url.host == 'export.arxiv.org' and request.url.params['search_query'] == 'all:tactile AND all:sensor'
        return httpx.Response(200, text='<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>' + arxiv_url + '</id><title>Tactile sensor</title><summary>Tactile sensor material evidence fixture.</summary></entry></feed>')
    original_client = httpx.AsyncClient
    with patch.dict(os.environ, {}, clear=True), patch('httpx.AsyncClient', side_effect=lambda **kwargs: original_client(transport=httpx.MockTransport(arxiv_http), **kwargs)):
        result = await f.execute({'plan': {'query': 'Tactile sensor fixture investigation', 'outline': ['Overview'], 'sources': ['arxiv']}, 'model': 'fixture'},
            lambda name, **fields: events.append({'event': name, **fields}), client_factory=ArxivModel)
    assert calls and len(calls) == sum(e['event'] == 'source_started' for e in events)
    assert result['sources'][0]['read_depth'] == 'abstract'
    print('PASS real arXiv adapter MockTransport: valid translated queries have exactly one source operation per HTTP request')


async def context_checks():
    import testing_native_context_worker as context_fixture
    import testing_native_provided_worker as provided_fixture
    with patch.dict(os.environ, {}, clear=True):
        sys.setprofile(context_fixture.profile)
        try:
            await context_fixture.verify()
        finally:
            sys.setprofile(None)
        await provided_fixture.verify()
    print('PASS parent originals reused without refetch; prior report is context not source; unavailable selected platform provided-only has zero source operations; real Douyin official MockTransport metadata never becomes body')
    import testing_phase1_worker as f
    from research_service.native_youtube import NativeYouTube
    url = 'https://www.youtube.com/watch?v=abcdefghijk'
    calls, prompts, events = [], [], []
    async def runner(payload):
        calls.append(payload)
        row = {'id': 'abcdefghijk', 'url': url, 'title': 'Tactile fixture video', 'description': 'VIDEO_DESCRIPTION_SENTINEL tactile sensor material observations.'}
        return [row] if payload['operation'] == 'search' else row
    class Model(f.Client):
        async def complete(self, model, prompt, search=False):
            assert not search
            prompts.append(prompt)
            if 'Write a research report in ' in prompt: return '# Fixture\n[Video description](' + url + ')'
            return await super().complete(model, prompt, search)
    f.ctx.clear()
    f.ctx.update(mode='web_dynamic', prompts=[], searches=[], read_urls=[], successful_urls=[], arxiv=[], unhandled=[], events=[])
    with patch.dict(os.environ, {}, clear=True), patch('research_service.native_youtube.dependency_ready', return_value=True), patch('research_service.native_youtube.configured_proxy', return_value=None):
        result = await f.execute({'plan': {'query': 'Tactile sensor fixture investigation', 'outline': ['Overview'], 'sources': ['youtube']}, 'model': 'fixture'},
            lambda name, **fields: events.append({'event': name, **fields}), client_factory=Model, youtube_factory=lambda: NativeYouTube(runner))
    source = result['sources'][0]
    assert source['read_depth'] == 'description' and source['video_content_read'] is False and source['transcript_read'] is False
    writer = next(prompt for prompt in prompts if 'Write a research report in ' in prompt)
    assert 'VIDEO_DESCRIPTION_SENTINEL' in writer and 'no video or subtitles were read' in writer
    normalized = writer.replace('\\"', '"')
    assert '"video_content_read": false' in normalized and '"transcript_read": false' in normalized
    assert len([p for p in calls if p['operation'] == 'fetch']) == 1
    assert len(calls) == sum(e['event'] == 'source_started' for e in events)
    assert all(e['request_accounting'] == 'tool_operation_internal_http_unknown' for e in events if e['event'] == 'source_started')
    print('PASS real NativeYouTube adapter / fake tool runner: description and false video/transcript flags reach real GPTR writer; one read then cache; internal HTTP remains unknown')


if __name__ == '__main__':
    attempts = []
    with deny_external_network(attempts), patch('asyncio.create_subprocess_exec', side_effect=AssertionError('process prohibited')):
        asyncio.run(lifecycle_checks() if '--lifecycle' in sys.argv else citation_checks() if '--citations' in sys.argv else fragment_checks() if '--fragments' in sys.argv else platform_checks() if '--platforms' in sys.argv else context_checks() if '--context' in sys.argv else api_checks())
    assert not attempts

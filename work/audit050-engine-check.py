"""Offline author checks; no credentials, service, or production database."""
import asyncio
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
import httpx
from offline_transport_guard import deny_external_network
from research_service.native_api import NativeAPI


async def api_checks():
    for reason in ('content_filter', 'tool_calls', 'function_call', 'length', 'stop'):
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
                assert reason != 'stop'
                assert client.failed
                try:
                    await client.complete('fixture', 'do not retry')
                except ValueError:
                    pass
                else:
                    raise AssertionError('failed transport retried')
            else:
                assert reason == 'stop', f'incomplete {reason} response accepted: {result}'
                assert [name for name, _ in events].count('model_completed') == 1
            assert len(calls) == 1
            assert sum(name == 'model_failed' for name, _ in events) == (reason != 'stop')
    print('PASS API terminal response and no-retry checks (5 cases)')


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
    assert report_urls('[fake](' + url + '/invented)') == {url + '/invented'}
    assert report_urls('```research-diagram\n{"source_urls":["https://invented.example/not-read"]}\n```') == {'https://invented.example/not-read'}
    for mode in ('unknown_citation', 'missing_citation'):
        await f.case(mode)
    print('PASS actual GPTR report accepts exact saved balanced-parenthesis source URL and diagram URL')


if __name__ == '__main__':
    attempts = []
    with deny_external_network(attempts), patch('asyncio.create_subprocess_exec', side_effect=AssertionError('process prohibited')):
        asyncio.run(lifecycle_checks() if '--lifecycle' in sys.argv else citation_checks() if '--citations' in sys.argv else api_checks())
    assert not attempts

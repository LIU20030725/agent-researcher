"""Real upstream GPTR writer consumes frozen context; external boundaries are fake."""
import asyncio
import json
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from offline_transport_guard import deny_external_network
from testing_phase1_worker import Client, Web, Arxiv, ctx, profile, traced
from research_service.native_research import plan_hash
from research_service.native_worker import execute


async def verify():
    ctx.clear()
    ctx.update(mode='web_dynamic', prompts=[], searches=[], read_urls=[], successful_urls=[], arxiv=[], unhandled=[], events=[])
    scopes = ('text_excerpt', 'partial_text', 'pdf_text_layer')
    originals = [{
        'url': 'https://example.org/saved-' + scope,
        'title': 'Tactile sensor materials ' + scope,
        'platform': 'web', 'read_depth': scope,
        'content': 'SAVED_' + scope.upper() + ': tactile sensor fixture materials comparison evidence.',
        'content_truncated': scope != 'pdf_text_layer',
    } for scope in scopes]
    # These are discovery-only data; they must never become original read evidence.
    originals.append({'url': 'https://example.org/metadata-only', 'title': 'Metadata',
                      'read_depth': 'search_excerpt', 'content': 'UNREAD_METADATA_SENTINEL'})
    context = {'kind': 'summary', 'inputs': [{
        'node_id': '1' * 32, 'node_version': 2, 'task_id': '2' * 32, 'plan_id': '3' * 32,
        'status': 'completed', 'report': 'PRIOR_REPORT_SENTINEL: synthetic prior conclusion, not original evidence.',
        'sources': originals,
    }]}
    request = {
        'plan': {'query': 'Tactile sensor fixture investigation', 'outline': ['Overview', 'Comparison'], 'sources': ['web']},
        'model': 'fixture-model', 'research_context': context, 'context_hash': plan_hash(context),
    }

    def event(name, **fields):
        ctx['events'].append({'event': name, **fields})

    result = await execute(request, event, client_factory=Client, web_factory=Web, arxiv_factory=Arxiv)
    prompt = ctx['write_prompt']
    for original in originals[:3]:
        assert original['content'] in prompt, ('writer did not consume saved evidence', original['read_depth'])
        assert original['url'] in prompt
        saved = next(source for source in result['sources'] if source['url'] == original['url'])
        assert saved['read_depth'] == original['read_depth']
        assert saved['content_truncated'] == original['content_truncated']
        assert saved['reused_from'][0]['task_id'] == '2' * 32
        assert original['url'] not in ctx['read_urls'], 'saved source was re-fetched'
    assert 'PRIOR_REPORT_SENTINEL' in prompt and 'not an original evidence source' in prompt
    assert 'UNREAD_METADATA_SENTINEL' not in prompt
    assert all('PRIOR_REPORT_SENTINEL' not in source['content'] for source in result['sources'])
    assert not any(source['url'].endswith('metadata-only') for source in result['sources'])
    consumed = [event for event in ctx['events'] if event['event'] == 'research_context_consumed']
    assert consumed and consumed[-1]['phase'] == 'report_writing'
    assert consumed[-1]['inputs'][0]['task_id'] == '2' * 32
    assert any(Path(path).name == 'agent.py' and method == 'write_report' for path, method in traced)
    assert any('writer.py' in path for path, _ in traced)
    assert not ctx['unhandled']
    cached_url = originals[0]['url']

    class CachedClient(Client):
        async def complete(self, model, prompt, search=False):
            if search:
                ctx['searches'].append(prompt)
                return {'sources': [{'url': cached_url, 'title': 'Tactile sensor saved evidence', 'snippet': 'saved metadata'}]}
            if 'Write a research report in ' in prompt:
                ctx['write_prompt'] = prompt
                return '# Tactile comparison\n[Original](' + cached_url + ')'
            return await super().complete(model, prompt, search)

    class NoFetchWeb(Web):
        async def fetch(self, url, query):
            raise AssertionError('saved URL must not trigger another read: ' + url)

    continuation_context = {'kind': 'continuation', 'inputs': [{**context['inputs'][0], 'report': ''}]}
    request = {**request, 'research_context': continuation_context, 'context_hash': plan_hash(continuation_context)}
    ctx['read_urls'].clear()
    continued = await execute(request, event, client_factory=CachedClient, web_factory=NoFetchWeb, arxiv_factory=Arxiv)
    assert not ctx['read_urls']
    assert originals[0]['content'] in ctx['write_prompt']
    assert 'PRIOR_REPORT_SENTINEL' not in ctx['write_prompt']
    assert any(source['url'] == cached_url for source in continued['sources'])
    assert any(item['event'] == 'source_read_cache_hit' for item in ctx['events'])
    return {'scope': 'real imported upstream conduct_research/write_report and writer prompt; mock external model/source boundaries',
            'saved_scopes_consumed': list(scopes), 'prior_report_is_context_only': True,
            'saved_sources_refetched': False, 'continuation_same_url_fetch_forbidden': True, 'native_method_trace': sorted(traced)}


if __name__ == '__main__':
    attempts = []
    with deny_external_network(attempts), patch('asyncio.create_subprocess_exec', side_effect=AssertionError('process prohibited')):
        sys.setprofile(profile)
        try:
            result = asyncio.run(asyncio.wait_for(verify(), 30))
        finally:
            sys.setprofile(None)
    assert not attempts
    result['network_attempts'] = attempts
    print(json.dumps(result, ensure_ascii=False, indent=2))

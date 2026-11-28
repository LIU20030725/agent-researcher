"""Selected originals reach the actual GPTR writer without a search/model review."""
import asyncio
import copy
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from offline_transport_guard import deny_external_network
from research_service.native_recovery import pack_saved_evidence
from research_service.native_research import plan_hash


def packing():
    sources = [{'url': f'https://example.org/{index}', 'title': 'Original', 'read_depth': 'page_text',
                'content': '中文😀正文' * 2000, **({'content_truncated': flag} if flag is not None else {})}
               for index, flag in enumerate((True, False, None))]
    before = copy.deepcopy(sources)
    packed = pack_saved_evidence(sources, max_bytes=3500)
    assert packed['context_bytes'] == len(packed['text'].encode('utf-8')) <= 3500
    assert packed['context_truncated']
    assert [item['source_content_truncated'] for item in packed['inventory']] == [True, False, 'unknown']
    for item in packed['inventory']:
        assert item['has_content'] and item['context_retained_bytes'] > 0 and item['context_excerpt_truncated']
    assert '\ufffd' not in packed['text'] and sources == before
    return 'UTF-8 cap, per-source allocation and independent original/context truncation'


async def writer():
    from testing_phase1_worker import Client, Arxiv
    from research_service.native_worker import execute
    originals = [{'url': f'https://example.org/product-{index}', 'title': f'Original product {index}',
                  'platform': 'web', 'read_depth': 'page_text', 'content_truncated': index == 0,
                  'content': f'BEGIN_ORIGINAL_{index}\n' + ('exact product parameter and evidence ' * 210) + f'\nTAIL_ORIGINAL_{index}'}
                 for index in range(12)]
    originals[-1].pop('content_truncated')
    urls = [source['url'] for source in originals]
    context = {'kind': 'redo', 'retrieval': {'mode': 'reuse_first', 'source_urls': urls, 'supplemental_queries': []},
               'inputs': [{'node_id': 'n', 'node_version': 1, 'task_id': 'previous', 'plan_id': 'p',
                           'report': '', 'sources': originals, 'status': 'completed'}]}
    prompts, events = [], []
    class Writer(Client):
        async def complete(self, model, prompt, search=False):
            assert search is False and 'Write a research report in ' in prompt
            assert len(prompt.encode('utf-8')) < 400_000
            for index in range(12):
                assert f'BEGIN_ORIGINAL_{index}' in prompt and f'TAIL_ORIGINAL_{index}' in prompt
            prompts.append(prompt)
            return '# 产品调研\n[原始资料](' + urls[0] + ')'
    class NoWeb:
        async def search(self, *_a, **_k): raise AssertionError('No remote search authorized')
        async def fetch(self, *_a, **_k): raise AssertionError('No source read authorized')
    result = await execute({'model': 'fixture', 'plan': {'query': '关节电机', 'outline': ['产品调研'],
                            'sources': ['web'], 'report_type': 'deep'},
                            'research_context': context, 'context_hash': plan_hash(context)},
                           lambda event, **fields: events.append({'event': event, **fields}),
                           client_factory=Writer, web_factory=NoWeb, arxiv_factory=Arxiv)
    assert len(prompts) == 1 and result['report'] and len(result['sources']) == 12
    assert not any(item['event'] == 'source_started' for item in events)
    selections = [item for item in events if item['event'] == 'shared_evidence_selected']
    assert selections and all(item['selected_sources'] == 12 and item['context_truncated'] is False for item in selections)
    flags = [item['source_content_truncated'] for item in selections[-1]['source_inventory']]
    assert flags[0] is True and flags[-1] == 'unknown'
    return {'selected_sources': 12, 'model_calls': len(prompts), 'remote_searches': 0,
            'writer_prompt_bytes': len(prompts[0].encode('utf-8')), 'context_bytes': selections[-1]['context_bytes']}


if __name__ == '__main__':
    attempts = []
    with deny_external_network(attempts), patch('asyncio.create_subprocess_exec', side_effect=AssertionError('process prohibited')):
        check = packing()
        result = asyncio.run(writer())
    assert attempts == []
    print(json.dumps({'packing': check, 'actual_gptr_writer': result, 'network_attempts': attempts}))

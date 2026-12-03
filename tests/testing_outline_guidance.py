"""Shared outline instructions reach real planners/writers; no remote requests."""
import asyncio
import json
import sys
import tempfile
import uuid
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))
from offline_transport_guard import deny_external_network
from research_service import outline_guidance as guidance
from research_service.native_chat import NativeChat, ChatRequest
from research_service.native_drafts import NativeDrafts, CreateNativeDraft, DraftPlan
from research_service.native_research import NativeResearch
from research_service.storage import Store


async def planning(rules):
    calls = []

    class FakeAPI:
        def __init__(self, *_): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *_): pass
        async def complete(self, model, prompt, search=False):
            calls.append(prompt)
            assert rules in prompt and search is False
            assert 'Self-check within this response' in prompt
            return json.dumps({'reply': '已整理提纲', 'questions': [], 'patch': {
                'outline_tree': [{'title': '现状', 'children': [{'title': '主要方案'}]}, {'title': '比较'}]
            }}, ensure_ascii=False)

    with tempfile.TemporaryDirectory(prefix='outline-guidance-') as temporary:
        store = Store(str(Path(temporary) / 'isolated.sqlite'))
        try:
            drafts = NativeDrafts(NativeResearch(store))
            draft = drafts.create(CreateNativeDraft(plan=DraftPlan(query='用户研究问题', sources=['web'],
                report_type='deep', date_from='2025-01-01'), manual_fields=['sources', 'report_type', 'date_from']))
            chat = NativeChat(drafts, FakeAPI)
            config = {'base_url': 'https://fixture.invalid/v1', 'model': 'fixture-model', 'max_output_tokens': 512}
            with patch('research_service.native_chat.api_configuration', return_value=(config, 'fixture-only')):
                turn = chat.create(draft['draft_id'], ChatRequest(expected_version=draft['version'], expected_hash=draft['plan_hash'],
                    idempotency_key=uuid.uuid4().hex, message='请整理提纲'))
                await chat.workers[turn['turn_id']]
                assert chat.get(turn['turn_id'])['status'] == 'completed'
                latest = drafts.get(draft['draft_id'])
                assert latest['plan']['outline'] == ['现状', '比较']
                for field in draft['manual_fields']:
                    assert latest['plan'][field] == draft['plan'][field]
                assert latest['manual_fields'] == draft['manual_fields']
                assert len(calls) == 1, 'No separate model review call'
                assert latest['launch'] is None
                assert store.db.execute('SELECT COUNT(*) FROM native_tasks').fetchone()[0] == 0
                with patch.object(guidance, 'RULES_PATH', Path(temporary) / 'missing.md'):
                    failed = chat.create(draft['draft_id'], ChatRequest(expected_version=latest['version'],
                        expected_hash=latest['plan_hash'], idempotency_key=uuid.uuid4().hex, message='整理提纲'))
                    await chat.workers[failed['turn_id']]
                assert chat.get(failed['turn_id'])['status'] == 'failed'
                assert len(calls) == 1, 'Missing guidance must fail before model dispatch'
                assert drafts.get(draft['draft_id']) == latest
        finally:
            store.db.close()


async def writers(rules):
    from testing_phase1_worker import case, ctx, profile
    modes = ('web_dynamic', 'detailed', 'deep', 'api_web_dynamic', 'api_detailed', 'api_deep')
    sys.setprofile(profile)
    try:
        for mode in modes:
            await asyncio.wait_for(case(mode), 30)
            prompt = ctx['write_prompt']
            assert '不要默认附草稿、模式命中清单或自评分' in prompt, mode
            assert '中文研究报告编校规范' in prompt, mode
            assert rules in prompt, mode
            assert 'the saved user-confirmed outline takes precedence' in prompt, mode
            assert 'Do not change its titles, hierarchy or order' in prompt, mode
            assert '"outline": ["Overview", "Comparison"]' in prompt, mode
    finally:
        sys.setprofile(None)
    return list(modes)


async def verify():
    rules = guidance.RULES_PATH.read_text(encoding='utf-8').strip()
    assert rules and rules in guidance.outline_guidance()
    assert rules in guidance.outline_guidance(confirmed=True)
    from package_plugin import source_snapshot
    snapshot = source_snapshot(ROOT)
    resource = 'skills/research/references/research-outline.md'
    assert snapshot[resource] == guidance.RULES_PATH.read_bytes()
    assert b'references/research-outline.md' in snapshot['skills/research/SKILL.md']
    assert 'source/research_service/outline_guidance.py' in snapshot
    with tempfile.TemporaryDirectory(prefix='empty-outline-guidance-') as temporary:
        empty = Path(temporary) / 'empty.md'
        empty.write_text('', encoding='utf-8')
        with patch.object(guidance, 'RULES_PATH', empty):
            try:
                guidance.outline_guidance()
            except ValueError as exc:
                assert str(exc) == 'outline_guidance_missing'
            else:
                raise AssertionError('Empty guidance was silently ignored')
    await planning(rules)
    modes = await writers(rules)
    return {'packaged_reference': True, 'api_planning_prompt_and_manual_choices': True,
            'missing_or_empty_resource_fails_before_dispatch': True, 'writer_modes': modes,
            'scope': 'actual planner persistence and real upstream GPTR prompts; external model/source responses mocked, no semantic-quality claim'}


if __name__ == '__main__':
    attempts = []
    with deny_external_network(attempts), patch('asyncio.create_subprocess_exec', side_effect=AssertionError('process prohibited')):
        result = asyncio.run(verify())
    assert not attempts
    print(json.dumps({**result, 'external_network_attempts': attempts}, ensure_ascii=False, indent=2))

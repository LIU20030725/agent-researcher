"""Offline chat-turn/outline contracts: actual ASGI and isolated SQLite."""
import asyncio
import copy
import json
import os
import sys
import tempfile
import uuid
from pathlib import Path
from unittest.mock import patch

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from offline_transport_guard import deny_external_network


async def verify(a, chat_module):
    checks, calls, replies, gates = [], [], [], []

    class FakeAPI:
        def __init__(self, config, secret, event):
            self.event = event

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def complete(self, model, prompt, search=False):
            calls.append(prompt)
            self.event('model_started', model=model, provider='api')
            response = replies.pop(0)
            if gates:
                try:
                    await gates.pop(0).wait()
                except asyncio.CancelledError:
                    # Simulate a transport that returns a late answer after cancellation.
                    pass
            return response

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=a.app), base_url='http://testserver') as client:
        async def get(path):
            response = await client.get('/api/native' + path)
            assert response.status_code == 200, (path, response.status_code, response.text)
            return response.json()

        async def post(path, body, code=200):
            response = await client.post('/api/native' + path, json=body)
            assert response.status_code == code, (path, response.status_code, response.text)
            return response.json()

        async def settle(turn):
            for _ in range(200):
                current = await get('/turns/' + turn['turn_id'])
                if current['status'] not in ('queued', 'running'):
                    return current
                await asyncio.sleep(.005)
            raise AssertionError('offline turn did not finish')

        async def turn(draft, response, message='整理研究重点'):
            replies.append(response)
            body = {'expected_version': draft['version'], 'expected_hash': draft['plan_hash'], 'idempotency_key': uuid.uuid4().hex, 'message': message}
            saved = await post('/drafts/' + draft['draft_id'] + '/turns', body, 202)
            return saved, body

        flat = {'query': '触觉技术', 'outline': ['原理', '部署'], 'sources': ['arxiv']}
        draft = await post('/drafts', {'plan': flat}, 201)
        path = '/drafts/' + draft['draft_id']
        assert 'outline_tree' not in draft['plan']
        from research_service.native_research import NativePlan, plan_hash
        assert draft['plan_hash'] == plan_hash(NativePlan(**flat).model_dump())
        tree = [{'title': '技术比较', 'children': [{'title': '材料', 'children': []}]}, {'title': '部署限制', 'children': []}]
        draft = await post(path + '/update', {'expected_version': draft['version'], 'actor': 'agent', 'patch': {'outline_tree': tree}})
        assert draft['plan']['outline_tree'] == tree and draft['plan']['outline'] == ['技术比较', '部署限制']
        too_deep = {'title': '末级', 'children': []}
        for _ in range(5):
            too_deep = {'title': '上级', 'children': [too_deep]}
        await post(path + '/update', {'expected_version': draft['version'], 'actor': 'agent', 'patch': {'outline_tree': [too_deep]}}, 422)
        oversized = [{'title': str(i), 'children': [{'title': '分支' + str(j), 'children': []} for j in range(20)]} for i in range(6)]
        await post(path + '/update', {'expected_version': draft['version'], 'actor': 'agent', 'patch': {'outline_tree': oversized}}, 422)
        draft = await post(path + '/update', {'expected_version': draft['version'], 'actor': 'agent', 'patch': {'outline': ['平面兼容']}})
        assert 'outline_tree' not in draft['plan']
        draft = await post(path + '/update', {'expected_version': draft['version'], 'actor': 'user', 'patch': {'region': '中国'}})
        flat_locked = await post('/drafts', {'plan': flat}, 201)
        flat_path = '/drafts/' + flat_locked['draft_id']
        flat_locked = await post(flat_path + '/update', {'expected_version': flat_locked['version'], 'actor': 'user', 'patch': {'outline': ['用户结构']}})
        await post(flat_path + '/update', {'expected_version': flat_locked['version'], 'actor': 'agent', 'patch': {'outline': ['模型结构']}}, 409)
        assert (await get(flat_path))['plan']['outline'] == ['用户结构']
        checks.append('nested outline synchronization, bounded schema and legacy flat hash compatibility')

        config = {'base_url': 'https://fixture.invalid/v1', 'model': 'fixture-model', 'max_output_tokens': 512}
        with patch.object(chat_module, 'NativeAPI', FakeAPI), patch.object(chat_module, 'api_configuration', return_value=(config, 'fixture-secret')):
            valid = json.dumps({'reply': '已整理', 'questions': [], 'patch': {'outline_tree': tree}}, ensure_ascii=False)
            initial, body = await turn(draft, valid)
            done = await settle(initial)
            assert done['status'] == 'completed', done
            latest = await get(path)
            assert latest['plan']['outline_tree'] == tree and latest['plan']['region'] == '中国'
            assert done['applied_version'] == latest['version']
            duplicate = await post(path + '/turns', body, 202)
            assert duplicate['turn_id'] == initial['turn_id'] and len(calls) == 1
            await post(path + '/turns', {**body, 'message': 'different'}, 409)
            assert len(calls) == 1
            history = await get(path + '/turns')
            assert any(item['turn_id'] == initial['turn_id'] for item in history['turns'])
            other_draft = await post('/drafts', {'plan': flat}, 201)
            await post('/drafts/' + other_draft['draft_id'] + '/turns', body, 409)
            checks.append('durable one-call turn, model proposal applied through draft CAS, request idempotency')

            role_draft = await post('/drafts', {'plan': {'query': '调研 X 上的 AI 游戏',
                'research_role': 'market', 'outline': ['公开讨论的代表性案例'], 'sources': ['x'],
                'hard_conditions': ['保留独立开发者案例']}, 'manual_fields': ['research_role', 'sources']}, 201)
            role_path = '/drafts/' + role_draft['draft_id']
            role_proposal, _ = await turn(role_draft, json.dumps({
                'reply': '保留案例，并补充复现线索。', 'questions': [], 'user_requested_role': 'rd',
                'patch': {'outline': ['公开讨论的代表性案例', '玩法实现与复现线索']}
            }), '改用研发视角，但仍只看 X。')
            assert (await settle(role_proposal))['status'] == 'completed'
            role_saved = await get(role_path)
            assert role_saved['plan']['research_role'] == 'rd'
            assert role_saved['plan']['sources'] == ['x'] and role_saved['plan']['hard_conditions'] == ['保留独立开发者案例']
            assert role_saved['plan']['outline'] == ['公开讨论的代表性案例', '玩法实现与复现线索']
            assert not role_saved.get('role_review_pending') and role_saved['launch'] is None
            assert 'cross-role material' in calls[-1]
            checks.append('explicit conversational role selection updates the saved outline without dropping source or scope')

            for response in ('not json', json.dumps({'reply': 'malicious', 'questions': [], 'patch': {'confirmed': True}}), json.dumps({'reply': 'malicious', 'questions': [], 'patch': {'actor': 'user', 'region': '全球'}})):
                before = await get(path)
                bad, _ = await turn(before, response)
                bad = await settle(bad)
                assert bad['status'] == 'failed' and (await get(path)) == before
            before = await get(path)
            protected, _ = await turn(before, json.dumps({'reply': '越权', 'questions': [], 'patch': {'region': '全球'}}))
            protected = await settle(protected)
            assert protected['status'] == 'failed' and protected['error'] == 'invalid_model_response'
            assert (await get(path)) == before
            checks.append('invalid JSON/schema and manual-choice override cannot mutate draft')

            before = await get(path)
            gate = asyncio.Event()
            gates.append(gate)
            pending, _ = await turn(before, json.dumps({'reply': '旧结果', 'questions': [], 'patch': {'purpose': '旧模型目的'}}))
            while len(gates):
                await asyncio.sleep(.005)
            current = await post(path + '/update', {'expected_version': before['version'], 'actor': 'user', 'patch': {'purpose': '最新用户目的'}})
            gate.set()
            pending = await settle(pending)
            assert pending['status'] == 'conflict' and (await get(path))['plan']['purpose'] == '最新用户目的'
            await post('/turns/' + pending['turn_id'] + '/apply', {'expected_version': current['version'], 'expected_hash': current['plan_hash']}, 409)
            checks.append('in-flight response cannot overwrite concurrent user revision or locked choices')

            before = await get(path)
            gate = asyncio.Event()
            gates.append(gate)
            cancelled, _ = await turn(before, valid)
            while len(gates):
                await asyncio.sleep(.005)
            worker = a.native_chat.workers[cancelled['turn_id']]
            cancelled = await post('/turns/' + cancelled['turn_id'] + '/cancel', {})
            gate.set()
            await worker
            cancelled = await settle(cancelled)
            assert cancelled['status'] == 'cancelled' and (await get(path)) == before
            checks.append('cancellation prevents delayed model draft application')

            constrained = await post(path + '/update', {'expected_version': before['version'], 'actor': 'user', 'patch': {'hard_conditions': ['公开资料'], 'exclusions': ['医学']}})
            removal, _ = await turn(constrained, json.dumps({'reply': '移除约束', 'questions': [], 'patch': {'hard_conditions': [], 'exclusions': []}}))
            removal = await settle(removal)
            assert removal['status'] == 'conflict' and (await get(path))['plan']['hard_conditions'] == ['公开资料']
            assert removal['removed_constraints'] == {'hard_conditions': ['公开资料'], 'exclusions': ['医学']}
            apply_path = '/turns/' + removal['turn_id'] + '/apply'
            await post(apply_path, {'expected_version': constrained['version'], 'expected_hash': constrained['plan_hash']}, 409)
            added = await post(path + '/update', {'expected_version': constrained['version'], 'actor': 'user', 'patch': {'hard_conditions': ['公开资料', '新加条件']}})
            await post(apply_path, {'expected_version': added['version'], 'expected_hash': added['plan_hash'], 'accept_constraint_removals': True}, 409)
            restored = await post(path + '/update', {'expected_version': added['version'], 'actor': 'user', 'patch': {'hard_conditions': ['公开资料']}})
            acceptance = {'expected_version': restored['version'], 'expected_hash': restored['plan_hash'], 'accept_constraint_removals': True}
            accepted = await post(apply_path, acceptance)
            after_accept = await get(path)
            assert accepted['status'] == 'completed' and after_accept['plan']['hard_conditions'] == [] and after_accept['plan']['exclusions'] == []
            assert after_accept['plan']['region'] == '中国'
            assert (await post(apply_path, acceptance))['applied_version'] == accepted['applied_version']
            assert (await get(path))['version'] == after_accept['version']
            checks.append('model cannot silently discard existing explicit constraints')
            checks.append('explicit exact constraint removal requires current CAS, rejects new removals and applies once')

            before_recovery = len(calls)
            recovered_ids = []
            with a.store.db:
                for status in ('queued', 'running'):
                    saved = copy.deepcopy(done)
                    saved.update(turn_id=uuid.uuid4().hex, status=status, proposal=None, applied_version=None)
                    saved['request']['idempotency_key'] = uuid.uuid4().hex
                    a.store.db.execute('INSERT INTO native_chat_turns VALUES (?,?,?)', (saved['turn_id'], saved['request']['idempotency_key'], json.dumps(saved)))
                    recovered_ids.append(saved['turn_id'])
            from research_service.storage import Store
            from research_service.native_research import NativeResearch
            from research_service.native_drafts import NativeDrafts
            reopened = Store(a.store.path)
            try:
                restored = chat_module.NativeChat(NativeDrafts(NativeResearch(reopened)))
                restored.recover()
                assert all(restored.get(identity)['status'] == 'interrupted' for identity in recovered_ids)
                assert restored.get(recovered_ids[1])['outcome_unknown'] is True
                assert restored.get(done['turn_id'])['status'] == 'completed'
                assert not restored.workers and len(calls) == before_recovery
                assert len(restored.list(draft['draft_id'])['turns']) >= 2
            finally:
                reopened.db.close()
            checks.append('restart restores saved conversation and marks unfinished turns interrupted without replay')
        assert a.store.db.execute('SELECT COUNT(*) FROM native_tasks').fetchone()[0] == 0
        assert not a.native.workers
        assert 'fixture-secret' not in json.dumps(await get(path + '/turns'))
        checks.append('conversation never dispatches research or persists credentials')
    return checks


def main():
    attempts = []
    with tempfile.TemporaryDirectory(prefix='native-chat-offline-') as temporary, patch.dict(os.environ, {'RESEARCH_DB': str(Path(temporary) / 'isolated.sqlite')}), deny_external_network(attempts), patch('asyncio.create_subprocess_exec', side_effect=AssertionError('process prohibited')):
        from research_service import app as a
        from research_service import native_chat as chat_module
        assert Path(a.store.path).parent == Path(temporary)
        try:
            checks = asyncio.run(verify(a, chat_module))
            assert not attempts
            print(json.dumps({'scope': 'real ASGI/SQLite; fake API model, no browser/live model acceptance', 'passed': checks, 'network_attempts': attempts}, ensure_ascii=False, indent=2))
        finally:
            a.store.db.close()


if __name__ == '__main__':
    main()

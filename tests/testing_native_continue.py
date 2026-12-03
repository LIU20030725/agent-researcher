"""Continuation is a new confirmed run, never a replay of an uncertain request."""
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


async def verify(a):
    checks, dispatched = [], []

    async def held(task_id):
        dispatched.append(task_id)
        await asyncio.Event().wait()

    a.native.run = held
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=a.app), base_url='http://testserver') as client:
        async def post(path, body, expected=200):
            response = await client.post('/api/native' + path, json=body)
            assert response.status_code == expected, (path, response.status_code, response.text)
            return response.json()

        async def get(path):
            response = await client.get('/api/native' + path)
            assert response.status_code == 200, response.text
            return response.json()

        async def start(draft, key=None):
            return await post('/drafts/' + draft['draft_id'] + '/start', {
                'expected_version': draft['version'], 'expected_hash': draft['plan_hash'],
                'idempotency_key': key or uuid.uuid4().hex, 'model': 'fixture-model', 'confirmed': True,
            })

        plan = {'query': '触觉方案', 'outline': ['比较'], 'sources': ['web']}
        project = await post('/nodes', {'title': '继续研究测试', 'plan': plan}, 201)
        node_id = project['node']['node_id']
        original = await start(project['draft'])
        task_path = '/tasks/' + original['task_id']
        await asyncio.sleep(0)
        await post(task_path + '/continue', {'idempotency_key': uuid.uuid4().hex}, 409)
        await a.native.cancel(original['task_id'])
        original = a.native.get(original['task_id'])
        original.update(status='interrupted', report='SYNTHETIC_PARTIAL_REPORT', model_calls=7, source_calls=3,
                        error='service_restarted_no_automatic_replay', sources=[{
                            'url': 'https://example.org/original-evidence', 'title': 'Saved partial evidence',
                            'read_depth': 'partial_text', 'content': 'SYNTHETIC_ORIGINAL_CONTENT', 'content_truncated': True,
                        }])
        original['events'].append({'sequence': len(original['events']) + 1, 'event': 'model_started', 'time': original['updated_at'], 'outcome': 'unknown'})
        a.native.save(original)
        original_snapshot = copy.deepcopy(a.native.get(original['task_id']))
        before_dispatch = len(dispatched)
        key = uuid.uuid4().hex
        continuation = await post(task_path + '/continue', {'idempotency_key': key}, 201)
        assert continuation['continuation']['previous_task_id'] == original['task_id']
        assert continuation['continuation']['unknown_requests_replayed'] is False
        assert continuation['node']['node_id'] == node_id
        assert len(dispatched) == before_dispatch
        assert a.native.get(original['task_id']) == original_snapshot
        assert len((await get('/nodes/' + node_id))['versions']) == 1
        same = await post(task_path + '/continue', {'idempotency_key': key}, 201)
        assert same['draft']['draft_id'] == continuation['draft']['draft_id']
        from research_service.storage import Store
        from research_service.native_research import NativeResearch
        from research_service.native_drafts import NativeDrafts
        from research_service.native_projects import NativeProjects, ContinueInput
        reopened = Store(a.store.path)
        try:
            restored = NativeProjects(NativeDrafts(NativeResearch(reopened)))
            replay = restored.continue_task(original['task_id'], ContinueInput(idempotency_key=key))
            assert replay['draft']['draft_id'] == continuation['draft']['draft_id']
            assert not restored.native.workers
        finally:
            reopened.db.close()
        await post(task_path + '/continue', {'idempotency_key': key, 'patch': {'purpose': 'different'}}, 409)
        checks.append('continue preparation is idempotent and never dispatches or changes prior run')

        draft = continuation['draft']
        launch_key = uuid.uuid4().hex
        resumed = await start(draft, launch_key)
        await asyncio.sleep(0)
        assert resumed['task_id'] != original['task_id'] and resumed['previous_task_id'] == original['task_id']
        assert resumed['model_calls'] == resumed['source_calls'] == 0 and resumed['report'] == ''
        assert resumed['events'] == []
        assert resumed['research_context']['kind'] == 'continuation'
        inputs = resumed['research_context']['inputs']
        assert inputs[0]['task_id'] == original['task_id'] and inputs[0]['sources'] == original['sources']
        assert inputs[0]['report'] == ''
        from research_service.native_context import prepare_context
        evidence, report_context, references = prepare_context(resumed)
        assert report_context == '' and references[0]['task_id'] == original['task_id']
        reused = evidence['https://example.org/original-evidence']
        assert reused['content'] == 'SYNTHETIC_ORIGINAL_CONTENT' and reused['read_depth'] == 'partial_text'
        assert reused['reused_from'][0]['task_id'] == original['task_id']
        duplicate = await start(draft, launch_key)
        assert duplicate['task_id'] == resumed['task_id'] and len(dispatched) == before_dispatch + 1
        versions = (await get('/nodes/' + node_id))['versions']
        assert len(versions) == 2 and versions[0]['task_id'] == original['task_id'] and versions[1]['task_id'] == resumed['task_id']
        assert a.native.get(original['task_id']) == original_snapshot
        checks.append('confirmed continuation creates independent node version with immutable source provenance')

        standalone = await post('/drafts', {'plan': plan}, 201)
        old = await start(standalone)
        await asyncio.sleep(0)
        await a.native.cancel(old['task_id'])
        await post('/tasks/' + old['task_id'] + '/continue', {'idempotency_key': key}, 409)
        unowned = await post('/tasks/' + old['task_id'] + '/continue', {'idempotency_key': uuid.uuid4().hex}, 201)
        assert unowned['node'] is None
        assert not unowned['draft'].get('node')
        unowned_run = await start(unowned['draft'])
        assert unowned_run['previous_task_id'] == old['task_id'] and not unowned_run.get('node_id')
        assert unowned_run['research_context']['inputs'][0]['node_id'] is None
        failed = a.native.get(old['task_id'])
        failed['status'] = 'failed'
        failed['provider'] = 'api'
        failed['model'] = 'saved-api-model'
        a.native.save(failed)
        api_continuation = await post('/tasks/' + old['task_id'] + '/continue', {'idempotency_key': uuid.uuid4().hex}, 201)
        assert api_continuation['continuation']['provider'] == 'api' and api_continuation['continuation']['model'] == 'saved-api-model'
        recovered_draft = await get('/drafts/' + api_continuation['draft']['draft_id'])
        assert recovered_draft['continuation']['provider'] == 'api' and recovered_draft['continuation']['model'] == 'saved-api-model'
        failed['status'] = 'completed'
        a.native.save(failed)
        await post('/tasks/' + old['task_id'] + '/continue', {'idempotency_key': uuid.uuid4().hex}, 409)
        checks.append('cancelled and failed standalone tasks stay unowned; completed tasks cannot continue')
        for task_id in list(a.native.workers):
            await a.native.cancel(task_id)
    return checks


def main():
    attempts = []
    with tempfile.TemporaryDirectory(prefix='native-continue-offline-') as temporary, patch.dict(os.environ, {'RESEARCH_DB': str(Path(temporary) / 'isolated.sqlite')}), deny_external_network(attempts), patch('asyncio.create_subprocess_exec', side_effect=AssertionError('process prohibited')):
        from research_service import app as a
        try:
            assert Path(a.store.path).resolve() == (Path(temporary) / 'isolated.sqlite').resolve()
            checks = asyncio.run(verify(a))
            assert not attempts
            print(json.dumps({'scope': 'real ASGI/SQLite; held new workers; synthetic existing evidence, no live research', 'passed': checks, 'network_attempts': attempts}, indent=2))
        finally:
            a.store.db.close()


if __name__ == '__main__':
    main()

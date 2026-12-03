"""Offline native drafts contract: real ASGI/SQLite, held execution, no models."""
import asyncio
import json
import logging
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from offline_transport_guard import deny_external_network


async def verify(a):
    dispatches = []
    checks = []

    async def held(task_id):
        dispatches.append(task_id)
        await asyncio.Event().wait()

    a.native.run = held
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=a.app), base_url='http://testserver') as client:
        async def post(path, body, status=200):
            response = await client.post(path, json=body)
            assert response.status_code == status, (path, response.status_code, response.text)
            return response.json()

        async def get(path, status=200):
            response = await client.get(path)
            assert response.status_code == status, (path, response.status_code, response.text)
            return response.json()

        empty = await post('/api/native/drafts', {'plan': {}}, 201)
        assert not empty['ready'] and empty['missing_fields']
        assert not dispatches and a.store.db.execute('SELECT COUNT(*) FROM native_tasks').fetchone()[0] == 0
        checks.append('incomplete draft saves without dispatch')

        plan = {'query': '离线触觉方案', 'outline': ['比较原理', '部署限制'], 'sources': ['arxiv']}
        draft = await post('/api/native/drafts', {'plan': plan}, 201)
        path = '/api/native/drafts/' + draft['draft_id']
        original = await get(path)
        assert original == {**draft, 'launch': None} and draft['ready']
        assert {item['draft_id'] for item in (await get('/api/native/drafts'))['drafts']} == {empty['draft_id'], draft['draft_id']}
        await post(path + '/update', {'expected_version': draft['version'], 'actor': 'agent', 'patch': {'date_from': '2026-02-30'}}, 422)
        assert await get(path) == original
        edited = await post(path + '/update', {'expected_version': draft['version'], 'actor': 'user', 'patch': {'region': '中国', 'report_type': 'detailed_report'}})
        assert edited['version'] == draft['version'] + 1
        assert {'region', 'report_type'} <= set(edited['manual_fields'])
        await post(path + '/update', {'expected_version': draft['version'], 'actor': 'agent', 'patch': {'purpose': 'stale'}}, 409)
        assert (await get(path)) == {**edited, 'launch': None}
        await post(path + '/update', {'expected_version': edited['version'], 'actor': 'agent', 'patch': {'region': '全球'}}, 409)
        await post(path + '/update', {'expected_version': edited['version'], 'actor': 'agent', 'patch': {}, 'release_fields': ['region']}, 409)
        assert (await get(path)) == {**edited, 'launch': None}
        checks.append('CAS and manual selection protection reject without mutation')

        from research_service import mcp_server
        from mcp.server.fastmcp.exceptions import ToolError
        logging.getLogger('httpx').setLevel(logging.WARNING)
        tool = mcp_server.mcp._tool_manager.get_tool('update_native_draft')
        arguments = {'draft_id': draft['draft_id'], 'update': {'expected_version': edited['version'], 'patch': {'region': '全球'}}}
        with patch.object(mcp_server, 'request', return_value={'captured': True}) as transport:
            for extra in ({'actor': 'user'}, {'release_fields': ['region']}):
                try:
                    await tool.run({**arguments, 'update': {**arguments['update'], **extra}})
                except ToolError as error:
                    assert 'Extra inputs are not permitted' in str(error)
                else:
                    raise AssertionError('MCP accepted forged user authority')
            try:
                await tool.run({**arguments, 'actor': 'user'})
            except ToolError as error:
                assert 'Extra inputs are not permitted' in str(error)
            else:
                raise AssertionError('MCP accepted forged top-level authority')
            transport.assert_not_called()
            await tool.run(arguments)
            sent_path, sent_body = transport.call_args.args
            assert sent_path == path + '/update' and sent_body['actor'] == 'agent'
            assert not sent_body.get('release_fields')
        await post(sent_path, sent_body, 409)
        assert (await get(path)) == {**edited, 'launch': None}
        checks.append('actual MCP argument validation forbids impersonating user or releasing choices')

        revised = await post(path + '/update', {'expected_version': edited['version'], 'actor': 'agent', 'patch': {'outline': ['比较原理', '部署限制', '证据不足'], 'region': '中国'}})
        assert revised['plan']['region'] == '中国' and revised['plan']['report_type'] == 'detailed_report'
        released = await post(path + '/update', {'expected_version': revised['version'], 'actor': 'user', 'patch': {}, 'release_fields': ['region']})
        assert 'region' not in released['manual_fields']
        ready = await post(path + '/update', {'expected_version': released['version'], 'actor': 'agent', 'patch': {'region': '全球'}})
        assert ready['plan']['region'] == '全球'
        assert await get(path + '?version=' + str(draft['version'])) == original
        checks.append('agent outline revision, explicit unlock, immutable history')

        launch = {'expected_version': ready['version'], 'expected_hash': ready['plan_hash'], 'idempotency_key': 'a' * 32, 'model': 'offline-fixture', 'provider': 'codex', 'confirmed': True}
        await post(path + '/start', {**launch, 'expected_version': draft['version']}, 409)
        await post(path + '/start', {**launch, 'expected_hash': '0' * 64}, 409)
        await post(path + '/start', {**launch, 'confirmed': False}, 422)
        await post('/api/native/drafts/' + empty['draft_id'] + '/start', {**launch, 'expected_version': empty['version'], 'expected_hash': empty['plan_hash']}, 422)
        assert not dispatches
        task = await post(path + '/start', launch)
        await asyncio.sleep(0)
        again = await post(path + '/start', launch)
        assert again['task_id'] == task['task_id'] and dispatches == [task['task_id']]
        await post(path + '/start', {**launch, 'idempotency_key': 'b' * 32}, 409)
        await post(path + '/start', {**launch, 'model': 'different-model'}, 409)
        assert dispatches == [task['task_id']], 'second browser confirmation must not dispatch twice'
        other = await post('/api/native/drafts', {'plan': {**plan, 'query': '另一个独立调研'}}, 201)
        other_path = '/api/native/drafts/' + other['draft_id']
        await post(other_path + '/start', {**launch, 'expected_version': other['version'], 'expected_hash': other['plan_hash']}, 409)
        other_launch = (await get(other_path))['launch']
        assert other_launch is None or other_launch['task_id'] is None, 'conflicting key linked another draft task'
        assert dispatches == [task['task_id']]
        checks.append('cross-draft key conflict never links or dispatches another draft task')
        assert task['draft_id'] == draft['draft_id'] and task['draft_version'] == ready['version']
        assert (await get(path))['launch']['task_id'] == task['task_id']
        frozen = await get('/api/native/plans/' + task['plan_id'])
        assert frozen['plan'] == ready['plan'] and frozen['plan_hash'] == ready['plan_hash']
        checks.append('confirmed fixed version and one dispatch per launch')

        newer = await post(path + '/update', {'expected_version': ready['version'], 'actor': 'agent', 'patch': {'purpose': '新的目的'}})
        assert newer['version'] > ready['version']
        assert await get('/api/native/plans/' + task['plan_id']) == frozen
        assert (await get('/api/native/tasks/' + task['task_id']))['plan'] == frozen['plan']
        assert (await post(path + '/start', launch))['task_id'] == task['task_id']
        assert len(dispatches) == 1
        checks.append('editing started draft never mutates frozen plan or task')

        await a.native.cancel(task['task_id'])
        # Re-open the actual database through fresh service objects. Reads/recovery cannot dispatch.
        from research_service.storage import Store
        from research_service.native_research import NativeResearch
        from research_service.native_drafts import NativeDrafts
        reopened = Store(a.store.path)
        try:
            native2 = NativeResearch(reopened)
            drafts2 = NativeDrafts(native2)
            assert drafts2.get(draft['draft_id'])['plan'] == newer['plan']
            assert drafts2.get(draft['draft_id'], draft['version']) == original
            restored_launch = drafts2.get(draft['draft_id'], ready['version'])['launch']
            assert restored_launch['task_id'] == task['task_id'] and restored_launch['status'] == 'cancelled'
            native2.recover()
            assert not native2.workers and len(dispatches) == 1
        finally:
            reopened.db.close()
        checks.append('SQLite restart restores drafts and history without execution')

        legacy = await post('/api/native/plans', plan)
        old_task = await post('/api/native/plans/' + legacy['plan_id'] + '/start', {k: v for k, v in {**launch, 'expected_hash': legacy['plan_hash'], 'idempotency_key': 'c' * 32}.items() if k != 'expected_version'})
        await asyncio.sleep(0)
        assert old_task['plan_hash'] == legacy['plan_hash'] and len(dispatches) == 2
        await a.native.cancel(old_task['task_id'])
        await get('/api/native/drafts/' + 'f' * 32, 404)
        checks.append('legacy native plan/start remains compatible')

        for mode, key in (('brief', 'd'), ('deep', 'e')):
            mode_draft = await post('/api/native/drafts', {'plan': plan}, 201)
            mode_path = '/api/native/drafts/' + mode_draft['draft_id']
            selected = await post(mode_path + '/update', {
                'actor': 'user', 'expected_version': mode_draft['version'], 'patch': {'report_type': mode},
            })
            mode_task = await post(mode_path + '/start', {
                **launch, 'expected_version': selected['version'], 'expected_hash': selected['plan_hash'],
                'idempotency_key': key * 32,
            })
            assert mode_task['plan']['report_type'] == mode
            assert (await get('/api/native/plans/' + mode_task['plan_id']))['plan_hash'] == selected['plan_hash']
            await a.native.cancel(mode_task['task_id'])
        checks.append('brief and deep user selections persist through draft confirmation')

        mixed = await post('/api/native/drafts', {'plan': {**plan, 'report_type': 'deep'}}, 201)
        mixed_path = '/api/native/drafts/' + mixed['draft_id']
        model_pool = ['fixture-luna', 'fixture-terra']
        mixed_request = {**launch, 'expected_version': mixed['version'], 'expected_hash': mixed['plan_hash'],
                         'idempotency_key': 'f' * 32, 'leaf_models': model_pool}
        await post(mixed_path + '/start', {**mixed_request, 'provider': 'api'}, 422)
        await post(mixed_path + '/start', {**mixed_request, 'leaf_models': [model_pool[0]] * 2}, 422)
        assert (await get(mixed_path))['launch'] is None
        mixed_task = await post(mixed_path + '/start', mixed_request)
        assert mixed_task['model'] == launch['model'] and mixed_task['leaf_models'] == model_pool
        assert (await get(mixed_path))['launch']['request']['leaf_models'] == model_pool
        assert (await post(mixed_path + '/start', mixed_request))['task_id'] == mixed_task['task_id']
        await post(mixed_path + '/start', {**mixed_request, 'leaf_models': model_pool[:1]}, 409)
        await a.native.cancel(mixed_task['task_id'])
        checks.append('confirmed Codex leaf pool survives persistence and idempotent replay')
    return checks


def main():
    attempts = []
    with tempfile.TemporaryDirectory(prefix='native-drafts-offline-') as temporary, patch.dict(os.environ, {'RESEARCH_DB': str(Path(temporary) / 'isolated.sqlite')}), deny_external_network(attempts), patch('asyncio.create_subprocess_exec', side_effect=AssertionError('process prohibited')):
        from research_service import app as a
        try:
            assert Path(a.store.path).resolve() == (Path(temporary) / 'isolated.sqlite').resolve()
            checks = asyncio.run(verify(a))
            assert not attempts
            print(json.dumps({'scope': 'actual ASGI/SQLite; execution held; not browser/model acceptance', 'passed': checks, 'network_attempts': attempts}, ensure_ascii=False, indent=2))
        finally:
            a.store.db.close()


if __name__ == '__main__':
    main()

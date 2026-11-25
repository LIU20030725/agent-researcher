"""Offline research library integration; fixture reports are explicitly synthetic."""
import asyncio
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
        async def get(path):
            response = await client.get('/api/native' + path)
            assert response.status_code == 200, (path, response.status_code, response.text)
            return response.json()

        async def post(path, body, expected=(200, 201)):
            response = await client.post('/api/native' + path, json=body)
            assert response.status_code in expected, (path, response.status_code, response.text)
            return response.json()

        async def start(draft, expected=(200, 201)):
            return await post('/drafts/' + draft['draft_id'] + '/start', {
                'expected_version': draft['version'], 'expected_hash': draft['plan_hash'],
                'idempotency_key': uuid.uuid4().hex, 'model': 'offline-fixture', 'confirmed': True,
            }, expected)

        async def finish(task, report):
            await asyncio.sleep(0)
            await a.native.cancel(task['task_id'])
            saved = a.native.get(task['task_id'])
            saved.update(status='completed', report=report, sources=[{
                'url': 'https://example.org/offline-evidence', 'title': 'Synthetic original evidence',
                'content': 'Synthetic test content; never fetched.', 'read_depth': 'abstract',
            }])
            a.native.save(saved)
            return saved

        category = await post('/categories', {'title': '触觉技术'})
        plan = {'query': '触觉方案', 'outline': ['总体比较'], 'sources': ['arxiv'],
                'report_type': 'detailed_report', 'region': '中国', 'date_from': '2025-01-01', 'date_to': '2026-01-01'}
        root = await post('/nodes', {'title': '灵巧手', 'category_id': category['category_id'], 'plan': plan})
        root_id = root['node']['node_id']
        root['draft'] = await post('/drafts/' + root['draft']['draft_id'] + '/update', {
            'expected_version': root['draft']['version'], 'actor': 'user',
            'patch': {'region': '中国', 'query': plan['query']},
        })
        parent_task = await finish(await start(root['draft']), '# Synthetic parent\nOriginal parent report.')
        parent_snapshot = a.native.get(parent_task['task_id'])
        child = await post('/nodes', {'title': '磁性传感', 'parent_id': root_id, 'base_task_id': parent_task['task_id']})
        child_id = child['node']['node_id']
        assert 'region' in child['draft']['manual_fields'] and 'query' not in child['draft']['manual_fields']
        await post('/drafts/' + child['draft']['draft_id'] + '/update', {
            'expected_version': child['draft']['version'], 'actor': 'agent', 'patch': {'region': '全球'},
        }, (409,))
        await post('/nodes/' + child_id + '/update', {'category_id': category['category_id']}, (409, 422))
        assert child['draft']['plan']['query'] == '' and child['draft']['plan']['outline'] == []
        for key in ('sources', 'report_type', 'region', 'date_from', 'date_to', 'language'):
            assert child['draft']['plan'][key] == parent_task['plan'][key]
        draft = await post('/drafts/' + child['draft']['draft_id'] + '/update', {
            'expected_version': child['draft']['version'], 'actor': 'agent',
            'patch': {'query': '磁性传感原理', 'outline': ['信号与干扰']},
        })
        child_task = await finish(await start(draft), '# Synthetic child\nChild result with original evidence.')
        grandchild = await post('/nodes', {'title': '封装可靠性', 'parent_id': child_id})
        grandchild_id = grandchild['node']['node_id']
        library = await get('/library')
        assert next(c for c in library['categories'] if c['category_id'] == category['category_id'])['root_count'] == 1
        assert [n['node_id'] for n in library['nodes']] == [root_id]
        assert [n['title'] for n in grandchild['node']['path']] == ['灵巧手', '磁性传感', '封装可靠性']
        matches = (await get('/library?q=封装'))['nodes']
        assert [n['node_id'] for n in matches] == [grandchild_id]
        assert [p['title'] for p in matches[0]['path']] == ['灵巧手', '磁性传感', '封装可靠性']
        tree = await get('/nodes/' + root_id + '/tree')
        assert {n['node_id'] for n in tree['nodes']} == {root_id, child_id, grandchild_id}
        checks.append('root-only category counts and full descendant search paths')

        await post('/nodes/' + child_id + '/update', {'favorite': True})
        assert [n['node_id'] for n in (await get('/library?favorites=true'))['nodes']] == [child_id]
        await post('/nodes/' + grandchild_id + '/open', {})
        assert (await get('/library?recent=true'))['nodes'][0]['node_id'] == grandchild_id
        checks.append('favorite and recent descendants remain discoverable')

        await post('/nodes', {'title': '错误继承', 'parent_id': root_id, 'base_task_id': child_task['task_id']}, (409, 422))
        repeated = await post('/nodes/' + child_id + '/drafts', {'base_task_id': child_task['task_id']})
        repeated_draft = repeated.get('draft', repeated)
        assert repeated_draft['plan']['query'] == child_task['plan']['query']
        assert 'region' in repeated_draft['manual_fields']
        inflight = await start(repeated_draft)
        view = await get('/nodes/' + child_id)
        assert len(view['versions']) == 2
        assert view['node']['latest_readable']['task_id'] == child_task['task_id']
        assert [v['task_id'] for v in view['node']['inflight']] == [inflight['task_id']]
        assert a.native.get(parent_task['task_id']) == parent_snapshot
        assert len((await get('/nodes/' + root_id))['versions']) == 1
        checks.append('new node versions preserve prior readable report and parent report')

        await post('/plans/' + child_task['plan_id'] + '/start', {
            'expected_hash': child_task['plan_hash'], 'idempotency_key': uuid.uuid4().hex,
            'model': 'offline-fixture', 'confirmed': True,
        }, (409,))
        # Simulate a legacy persisted duplicate, which new starts now reject.
        duplicate_plan_task = {**child_task, 'task_id': uuid.uuid4().hex}
        with a.store.db:
            a.store.db.execute('INSERT INTO native_tasks VALUES (?,?,?)', (
                duplicate_plan_task['task_id'], uuid.uuid4().hex, json.dumps(duplicate_plan_task),
            ))
        stable_view = await get('/nodes/' + child_id)
        assert stable_view['versions'][0]['task_id'] == child_task['task_id']
        assert 'node' not in await get('/tasks/' + duplicate_plan_task['task_id'])
        changed = await post('/nodes/' + child_id + '/drafts', {'base_task_id': child_task['task_id']})
        changed = await post('/drafts/' + changed['draft']['draft_id'] + '/update', {
            'expected_version': changed['draft']['version'], 'actor': 'agent', 'patch': {'query': '完全不同的新问题'},
        })
        await start(changed, (409,))
        assert len((await get('/nodes/' + child_id))['versions']) == 2
        checks.append('exact task version binding and redo question boundary survive alternate endpoints')

        summary = await post('/nodes/' + root_id + '/summaries', {
            'children': [{'node_id': child_id, 'task_id': child_task['task_id']}], 'confirmed': True,
        })
        summary_draft = summary.get('draft', summary)
        assert summary_draft['draft_id'] != root['draft']['draft_id']
        assert 'region' in summary_draft['manual_fields'] and 'query' not in summary_draft['manual_fields']
        snapshots = summary['summary']['context']['inputs']
        assert len(snapshots) == 1
        assert snapshots[0]['task_id'] == child_task['task_id']
        assert snapshots[0]['plan_id'] == child_task['plan_id']
        assert snapshots[0]['report'] == child_task['report']
        assert snapshots[0]['sources'] == child_task['sources']
        assert a.native.get(parent_task['task_id']) == parent_snapshot
        summary_task = await start(summary_draft)
        assert summary_task['research_context']['inputs'] == snapshots
        from research_service.native_context import prepare_context
        evidence, reports, references = prepare_context(summary_task)
        assert set(evidence) == {'https://example.org/offline-evidence'}
        reused = evidence['https://example.org/offline-evidence']
        assert reused['content'] == child_task['sources'][0]['content'] and reused['read_depth'] == 'abstract'
        assert reused['reused_from'][0]['task_id'] == child_task['task_id']
        assert 'not an original evidence source' in reports and child_task['report'] in reports
        assert references[0]['task_id'] == child_task['task_id']
        try:
            prepare_context({**summary_task, 'context_hash': '0' * 64})
        except ValueError as error:
            assert str(error) == 'research_context_hash_mismatch'
        else:
            raise AssertionError('modified summary evidence accepted')
        assert a.native.get(parent_task['task_id']) == parent_snapshot
        checks.append('confirmed summary carries immutable original evidence and treats reports only as context')
        await post('/nodes/' + root_id + '/summaries', {
            'children': [{'node_id': child_id, 'task_id': parent_task['task_id']}], 'confirmed': True,
        }, (409, 422))
        await post('/nodes/' + root_id + '/summaries', {
            'children': [{'node_id': child_id, 'task_id': inflight['task_id']}], 'confirmed': True,
        }, (409, 422))
        await post('/nodes/' + root_id + '/summaries', {
            'children': [{'node_id': root_id, 'task_id': parent_task['task_id']}], 'confirmed': True,
        }, (409, 422))
        checks.append('explicit summary binds readable child task and rejects mismatched or in-flight task')

        unowned = await post('/plans', {'query': '旧独立任务', 'outline': ['内容'], 'sources': ['web']})
        unowned_task = await post('/plans/' + unowned['plan_id'] + '/start', {
            'expected_hash': unowned['plan_hash'], 'idempotency_key': uuid.uuid4().hex,
            'model': 'offline-fixture', 'confirmed': True,
        })
        assert not (await get('/library?q=旧独立任务'))['nodes']
        assert 'node_id' not in unowned_task
        checks.append('legacy standalone tasks never gain guessed ownership')
        for task_id in list(a.native.workers):
            await a.native.cancel(task_id)
    return checks


def main():
    attempts = []
    with tempfile.TemporaryDirectory(prefix='native-library-offline-') as temporary, patch.dict(os.environ, {'RESEARCH_DB': str(Path(temporary) / 'isolated.sqlite')}), deny_external_network(attempts), patch('asyncio.create_subprocess_exec', side_effect=AssertionError('process prohibited')):
        from research_service import app as a
        assert Path(a.store.path).parent == Path(temporary)
        try:
            checks = asyncio.run(verify(a))
            assert not attempts
            print(json.dumps({'scope': 'ASGI and isolated SQLite; synthetic reports; no real research or browser acceptance', 'passed': checks, 'network_attempts': attempts}, ensure_ascii=False, indent=2))
        finally:
            a.store.db.close()


if __name__ == '__main__':
    main()

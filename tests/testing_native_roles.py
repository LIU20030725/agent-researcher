"""Offline Web/MCP role parity, revision CAS, and immutable task snapshots."""
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from offline_transport_guard import deny_external_network


def proposal(row, role, focus=None, **kwargs):
    return {'expected_version': row['version'], 'expected_hash': row['plan_hash'],
            'research_role': role, 'role_focus': focus, **kwargs}


async def verify(a):
    from research_service import mcp_server
    from research_service.native_research import NativePlan, plan_hash

    dispatches = []

    async def held(task_id):
        dispatches.append(task_id)
        await asyncio.Event().wait()

    a.native.run = held
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=a.app), base_url='http://testserver') as client:
        async def request(path, body=None, status=200):
            response = await client.request('GET' if body is None else 'POST', path, json=body)
            assert response.status_code == status, (response.status_code, response.text)
            return response.json()

        roles = await request('/api/native/research-roles')
        assert [item['id'] for item in roles['roles']] == ['general', 'rd', 'procurement', 'product', 'market', 'patent']
        plan = {'query': '对比七轴机械臂的技术路线、工况与价格', 'outline': ['候选方案清单'],
                'hard_conditions': ['保留具体工况和带币种价格'], 'region': '中国', 'date_from': '2024-01-01',
                'report_type': 'detailed_report'}
        created = await request('/api/native/nodes', {'title': '七轴机械臂', 'plan': plan}, 201)
        row = created['draft']
        path = '/api/native/drafts/' + row['draft_id']
        historical = await request(path)
        assert 'research_role' not in row['plan'] and 'role_focus' not in row['plan']
        assert row['plan_hash'] == plan_hash(row['plan'])
        omitted = NativePlan.model_validate({**row['plan'], 'research_role': None, 'role_focus': None})
        assert plan_hash(omitted.model_dump()) == row['plan_hash']
        assert 'sources' in row['missing_fields']

        candidates = {}
        for role in ('rd', 'procurement', 'product', 'market', 'patent'):
            body = proposal(row, role)
            preview = await request(path + '/role-preview', body)
            candidates[role] = preview
            titles = [item['title'] for item in preview['outline']['after']]
            assert titles == ['候选方案清单'] and not preview['outline']['added']
            assert preview['platforms']['after'] == []
            assert preview['recommendations'] and not preview['already_confirmed']
        patent_preparation = {item['id'] for item in candidates['patent']['preparation']}
        assert {'google_patents', 'epo_ops', 'espacenet', 'wipo', 'cnipa'} <= patent_preparation
        assert patent_preparation.isdisjoint(candidates['patent']['platforms']['after'])
        assert await request(path) == historical
        english = await request('/api/native/drafts', {'plan': {'query': 'Compare robot arm price and technical metrics',
                                                               'language': 'english'}}, 201)
        english_path = '/api/native/drafts/' + english['draft_id']
        english_preview = await request(english_path + '/role-preview', proposal(english, 'product'))
        assert english_preview['outline']['after'] == []
        selected = await request(english_path + '/update', {'expected_version': english['version'],
            'expected_hash': english['plan_hash'], 'actor': 'user', 'patch': {'research_role': 'rd'}})
        assert selected['plan']['outline'] == selected['plan']['sources'] == []
        assert not selected.get('role_review_pending') and not selected['ready']

        from research_service.native_drafts import _role_basis
        saved_legacy = dict(row)
        saved_legacy['role_planning'] = {'basis_hash': _role_basis(row['plan']), 'generated_outline': [
            plan_hash({'title': '候选方案清单', 'children': []})],
            'recommendations': [], 'preparation': [], 'gaps': []}
        with a.store.lock, a.store.db:
            a.store.db.execute('UPDATE native_draft_versions SET data=? WHERE id=? AND version=1',
                               (json.dumps(saved_legacy, ensure_ascii=False), row['draft_id']))
        historical = await request(path)
        assert historical['role_review_pending'] and historical['plan_hash'] == row['plan_hash']
        assert historical['plan']['outline'] == ['候选方案清单']

        native_tool = mcp_server.mcp._tool_manager.get_tool('preview_native_draft_role')
        assert native_tool.annotations.readOnlyHint is True
        with patch.object(mcp_server, 'request', return_value=candidates['rd']) as bridge:
            result = await native_tool.run({'draft_id': row['draft_id'], 'preview': proposal(row, 'rd')})
            assert result == candidates['rd']
            bridge.assert_called_once_with(path + '/role-preview', proposal(row, 'rd'))

        stale_offer = candidates['rd']
        invalid = {**proposal(row, 'rd'), 'preview_hash': '0' * 64}
        await request(path + '/role-apply', invalid, 409)
        edited = await request(path + '/update', {'expected_version': row['version'], 'expected_hash': row['plan_hash'],
                                                 'actor': 'user', 'patch': {'purpose': '比较同配置报价、交付和总成本'}})
        await request(path + '/role-apply', {**proposal(row, 'rd'), 'preview_hash': stale_offer['preview_hash']}, 409)
        await request(path + '/update', {'expected_version': edited['version'], 'actor': 'user', 'patch': {'research_role': 'rd'}}, 409)
        update = {'expected_version': edited['version'], 'expected_hash': edited['plan_hash'],
                  'actor': 'user', 'patch': {'research_role': 'rd'}}
        role_selected = await request(path + '/update', update)
        assert role_selected['plan'] == {**edited['plan'], 'research_role': 'rd'}
        assert role_selected['role_review_pending'] and 'sources' in role_selected['missing_fields']
        await request(path + '/update', update, 409)
        await request(path + '/update', {**update, 'expected_version': role_selected['version'],
            'expected_hash': role_selected['plan_hash'], 'actor': 'agent', 'patch': {'research_role': 'market'}}, 409)
        before_switch = await request(path + '/update', {'expected_version': role_selected['version'], 'actor': 'user', 'patch': {'purpose': '现有供应商替换和接口迁移'}})
        switch_body = proposal(before_switch, 'procurement', ['样机验收与二供', '售后响应'])
        switch = await request(path + '/role-preview', switch_body)
        assert switch['outline']['before'] == switch['outline']['after']
        assert switch['platforms']['before'] == switch['platforms']['after']
        row = await request(path + '/role-apply', {**switch_body, 'preview_hash': switch['preview_hash']})
        assert row['plan']['research_role'] == 'procurement' and row['plan']['role_focus'] == switch_body['role_focus']
        assert {key: row['plan'][key] for key in ('region', 'date_from', 'report_type', 'hard_conditions')} == {
            key: plan[key] for key in ('region', 'date_from', 'report_type', 'hard_conditions')}
        assert row['version'] == before_switch['version'] + 1 and row['launch'] is None
        assert await request(path + '?version=1') == historical
        assert not dispatches and a.store.db.execute('SELECT COUNT(*) FROM native_plans').fetchone()[0] == 0

        # A manually added platform stays even if the next role does not recommend
        # it; a manually removed common recommendation is never silently restored.
        row = await request(path + '/update', {'expected_version': row['version'], 'actor': 'user', 'patch': {'sources': ['arxiv']}})
        role_body = proposal(row, 'rd')
        preview = await request(path + '/role-preview', role_body)
        assert preview['role_focus'] == switch_body['role_focus']
        cleared_focus = await request(path + '/role-preview', proposal(row, 'rd', []))
        assert not cleared_focus['role_focus']
        assert preview['sources_locked'] and preview['platforms']['after'] == ['arxiv']
        row = await request(path + '/role-apply', {**role_body, 'preview_hash': preview['preview_hash']})
        assert row['plan']['role_focus'] == switch_body['role_focus']
        row = await request(path + '/update', {'expected_version': row['version'], 'actor': 'user',
                                               'patch': {'sources': ['github', 'openalex']}})
        role_body = proposal(row, 'rd')
        preview = await request(path + '/role-preview', role_body)
        assert preview['sources_locked'] and preview['platforms']['after'] == ['github', 'openalex']
        assert preview['platforms']['added'] == []
        row = await request(path + '/role-apply', {**role_body, 'preview_hash': preview['preview_hash']})
        assert row['plan']['sources'] == ['github', 'openalex']
        row = await request(path + '/update', {'expected_version': row['version'], 'actor': 'user', 'patch': {'sources': []}})
        role_body = proposal(row, 'product')
        preview = await request(path + '/role-preview', role_body)
        assert preview['explicit_empty'] and preview['recommendations'] and not preview['platforms']['after']
        row = await request(path + '/role-apply', {**role_body, 'preview_hash': preview['preview_hash']})
        assert row['plan']['sources'] == [] and (await request(path))['role_source_preferences']['explicit_empty']
        restore = proposal(row, 'product', restore_recommendations=True)
        preview = await request(path + '/role-preview', restore)
        assert preview['platforms']['added'] and not preview['explicit_empty']
        assert preview['outline']['before'] == preview['outline']['after']
        assert (await request(path))['plan']['sources'] == []
        row = await request(path + '/role-apply', {**restore, 'preview_hash': preview['preview_hash']})
        row = await request(path + '/update', {'expected_version': row['version'], 'expected_hash': row['plan_hash'],
            'actor': 'agent', 'patch': {'outline': ['候选方案清单', '技术适配与供应风险']}})
        assert not row.get('role_review_pending') and '技术适配与供应风险' in row['plan']['outline']

        # A launch is separately authorized. Its plan and associated task are
        # untouched by a later role revision for the same project draft.
        task = await request(path + '/start', {'expected_version': row['version'], 'expected_hash': row['plan_hash'],
                             'provider': 'codex', 'model': 'fixture', 'idempotency_key': 'a' * 32, 'confirmed': True})
        await asyncio.sleep(0)
        frozen = a.native.get_plan(task['plan_id'])
        assert dispatches == [task['task_id']]
        assert frozen['plan'] == row['plan'] and frozen['plan']['research_role'] == 'product'
        revised_body = proposal(row, 'patent')
        revised_preview = await request(path + '/role-preview', revised_body)
        assert revised_preview['already_confirmed']
        revised = await request(path + '/role-apply', {**revised_body, 'preview_hash': revised_preview['preview_hash']})
        assert revised['version'] == row['version'] + 1 and not revised['launch']
        assert (await request(path + '?version=' + str(row['version'])))['launch']['task_id'] == task['task_id']
        assert a.native.get_plan(task['plan_id']) == frozen and dispatches == [task['task_id']]
        await a.native.cancel(task['task_id'])

        # The old role remains visible on historical drafts. Changing purpose or
        # region invalidates old suggestions but does not replace selected sources.
        moved = await request(path + '/update', {'expected_version': revised['version'], 'actor': 'user',
                                                 'patch': {'purpose': '社媒传播获客，再查询盘到成交', 'region': '欧盟'}})
        assert moved['role_planning']['stale'] and moved['plan']['sources'] == revised['plan']['sources']
        market = await request(path + '/role-preview', proposal(moved, 'market'))
        assert market['outline']['before'] == market['outline']['after']
        assert market['platforms']['before'] == market['platforms']['after']
        assert any(item['id'] == 'wechat' for item in market['recommendations']) and any('CRM' in gap for gap in market['gaps'])


if __name__ == '__main__':
    attempts = []
    with tempfile.TemporaryDirectory(prefix='native-role-offline-') as work, patch.dict(os.environ, {
            'RESEARCH_DB': str(Path(work) / 'isolated.sqlite'), 'PATENTS_PUBLIC_ENABLED': '0'
    }), deny_external_network(attempts), patch('asyncio.create_subprocess_exec', side_effect=AssertionError('process prohibited')):
        from research_service import app as a
        try:
            assert Path(a.store.path).resolve() == (Path(work) / 'isolated.sqlite').resolve()
            asyncio.run(verify(a))
            assert not attempts
            print(json.dumps({'scope': 'ASGI/SQLite and MCP tool bridge; one held launch', 'network_attempts': attempts}))
        finally:
            a.store.db.close()

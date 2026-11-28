"""Read-only MCP stdio -> deployed loopback service smoke test.

This script never sends ui/message, starts research, or writes the project DB.
It proves the standalone MCP server can serve the built App and read its data.
"""
import asyncio
from datetime import timedelta
import hashlib
import json
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


ROOT = Path(__file__).resolve().parents[1]
DRAFT_ID = 'd763b847aa814452ba4bc6a895b98296'
ROOT_ID = '8310156e7e0747c9abf42e29de4ef00e'
HASH = '1917b0f45b57069acac8340ad8a17bb24f9931f312ab510d580b2c3685447b14'
URI = 'ui://agent-researcher/research-app-v6'


def value(result):
    if result.isError:
        raise AssertionError('MCP tool returned an error')
    structured = getattr(result, 'structuredContent', None)
    if structured:
        return structured
    for block in result.content:
        if block.type == 'text':
            return json.loads(block.text)
    raise AssertionError('Missing JSON tool result')


async def main():
    checks = {}
    parameters = StdioServerParameters(
        command=sys.executable,
        args=['-I', '-m', 'research_service.native_handoff_bridge'],
        cwd=ROOT,
        env={'RESEARCH_SERVICE_URL': 'http://127.0.0.1:8774',
             'RESEARCH_DB': str(ROOT / 'state' / 'canvas-045-live.sqlite3'),
             'PYTHONUTF8': '1'},
    )
    async with stdio_client(parameters) as (reader, writer):
        async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=20)) as session:
            initialized = await session.initialize()
            checks['mcp_initialized'] = bool(initialized.serverInfo.name)
            listing = await session.list_tools()
            tools = {tool.name: tool for tool in listing.tools}
            for name in ('research_ui_read', 'prepare_research_handoff'):
                checks[name + '_app_only'] = tools[name].model_extra['_meta']['ui']['visibility'] == ['app']
                checks[name + '_read_only'] = tools[name].annotations.readOnlyHint is True
            checks['home_resource_bound'] = tools['open_research_home'].model_extra['_meta']['ui']['resourceUri'] == URI

            home = value(await session.call_tool('open_research_home', {}))
            checks['home_routes_to_existing_library'] = home.get('route') == '/native/projects' and home.get('ui_revision') == 6
            resource = await session.read_resource(URI)
            html = resource.contents[0].text
            manifest = json.loads((ROOT / 'frontend' / 'mcp-app' / 'dist' / 'build.json').read_text(encoding='utf-8'))
            resource_hash = hashlib.sha256(html.encode('utf-8')).hexdigest()
            checks['resource_hash_matches_build'] = resource_hash == manifest['sha256']
            checks['resource_bytes_match_build'] = len(html.encode('utf-8')) == manifest['bytes']

            library_response = value(await session.call_tool('research_ui_read', {'path': '/api/native/library'}))
            assert library_response['status'] == 200
            library = library_response['body']
            checks['existing_joint_motor_project_found'] = any(node.get('node_id') == ROOT_ID for node in library['nodes'])

            draft_response = value(await session.call_tool('research_ui_read', {'path': '/api/native/drafts/' + DRAFT_ID}))
            assert draft_response['status'] == 200
            draft = draft_response['body']
            plan = draft['plan']
            checks.update({
                'draft_version_32': draft['version'] == 32,
                'draft_hash_preserved': draft['plan_hash'] == HASH,
                'question_preserved': plan['query'] == '帮我调研一下关节电机',
                'sources_33_preserved': len(plan['sources']) == 33,
                'depth_preserved': plan['report_type'] == 'deep',
                'dates_preserved': plan['date_from'] == '2021-11-27' and plan['date_to'] == '2026-11-27',
                'region_preserved': plan['region'] == '',
                'empty_outline_preserved': plan['outline'] == [],
                'research_not_launched': draft['launch'] is None,
            })
            prepared = value(await session.call_tool('prepare_research_handoff', {
                'draft_id': DRAFT_ID, 'version': 32, 'expected_hash': HASH,
            }))
            checks['cas_prepared_same_saved_reference'] = (
                prepared['draft_id'] == DRAFT_ID and prepared['version'] == 32 and prepared['hash'] == HASH)
            checks['message_keeps_research_pending'] = '不启动调研' in prepared['message']
            checks['message_contains_saved_question'] = plan['query'] in prepared['message']

    print(json.dumps({'scope': 'real local stdio and read-only deployed backend; no host UI or message sending',
                      'resource_sha256': resource_hash, 'resource_bytes': manifest['bytes'],
                      'checks': checks, 'passed': sum(checks.values()), 'total': len(checks)},
                     ensure_ascii=False, indent=2))
    if not all(checks.values()):
        raise SystemExit(1)


if __name__ == '__main__':
    asyncio.run(main())

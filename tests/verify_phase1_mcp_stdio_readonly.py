"""ROOT-OPERATED live read-only MCP probe; writing this file does not run it.

Starts only the existing Python MCP launcher. Its explicit URL mode must reuse
the healthy isolated backend and must not start a fallback backend. This is an
independent MCP client, NOT proof that Codex Desktop has activated its tools.
"""
import argparse
import asyncio
from datetime import timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from unittest.mock import patch

import anyio
from mcp import ClientSession, StdioServerParameters
import mcp.client.stdio as stdio

ROOT = Path(__file__).resolve().parents[1]
SERVICE = 'http://127.0.0.1:8774'
DATABASE = ROOT / 'state/phase1-044-isolated.sqlite3'
NATIVE_TOOLS = ('prepare_native_research', 'start_native_research',
                'get_native_research', 'cancel_native_research')


def decode_task(result):
    if result.isError:
        raise RuntimeError('mcp_read_tool_error')
    value = getattr(result, 'structuredContent', None)
    if isinstance(value, dict) and isinstance(value.get('result'), dict):
        value = value['result']
    if isinstance(value, dict) and 'task_id' in value:
        return value
    for content in result.content:
        if getattr(content, 'type', None) == 'text':
            try:
                value = json.loads(content.text)
            except (ValueError, TypeError):
                continue
            if isinstance(value, dict) and isinstance(value.get('result'), dict):
                value = value['result']
            if isinstance(value, dict) and 'task_id' in value:
                return value
    raise RuntimeError('mcp_task_shape_unrecognized')


async def probe(task_id):
    processes = []
    actual_create = stdio._create_platform_compatible_process

    async def observe_create(*args, **kwargs):
        process = await actual_create(*args, **kwargs)
        processes.append(process)
        return process

    record = {
        'scope': 'Independent MCP stdio client; not Codex Desktop tool activation',
        'service_url': SERVICE, 'database': str(DATABASE),
        'operations': ['initialize', 'list_tools', 'get_native_research'],
        'mutating_tools_called': [], 'requested_task_id': task_id,
        'status': 'failed', 'desktop_tools_activated': 'not_tested',
        'launcher_sha256': hashlib.sha256((ROOT / 'research_service/launcher.py').read_bytes()).hexdigest(),
        'mcp_server_sha256': hashlib.sha256((ROOT / 'research_service/mcp_server.py').read_bytes()).hexdigest(),
    }
    parameters = StdioServerParameters(
        command=sys.executable, args=['-m', 'research_service.launcher'], cwd=str(ROOT),
        env={'RESEARCH_SERVICE_URL': SERVICE, 'RESEARCH_DB': str(DATABASE),
             'PYTHONIOENCODING': 'utf-8'},
    )
    try:
        # Observe SDK-owned child handle only; all startup/cleanup remains SDK code.
        with patch.object(stdio, '_create_platform_compatible_process', side_effect=observe_create), open(os.devnull, 'w', encoding='utf-8') as errlog:
            with anyio.fail_after(45):
                async with stdio.stdio_client(parameters, errlog=errlog) as (read, write):
                    async with ClientSession(read, write, read_timeout_seconds=timedelta(seconds=20)) as session:
                        initialized = await session.initialize()
                        record['protocol_version'] = initialized.protocolVersion
                        record['server_name'] = initialized.serverInfo.name
                        tools = []
                        cursor = None
                        while True:
                            listed = await session.list_tools(cursor=cursor)
                            tools.extend(listed.tools)
                            cursor = listed.nextCursor
                            if not cursor:
                                break
                        by_name = {tool.name: tool for tool in tools}
                        record['tool_count'] = len(tools)
                        record['native_tools_visible'] = {name: name in by_name for name in NATIVE_TOOLS}
                        if not all(record['native_tools_visible'].values()):
                            raise RuntimeError('native_tools_missing')
                        record['native_tool_schemas'] = {name: by_name[name].inputSchema for name in NATIVE_TOOLS}
                        value = decode_task(await session.call_tool('get_native_research', {'task_id': task_id}))
                        if value.get('task_id') != task_id:
                            raise RuntimeError('returned_task_id_mismatch')
                        sources = value.get('sources') or []
                        record['task'] = {
                            'task_id': value['task_id'], 'status': value.get('status'),
                            'provider': value.get('provider', 'codex'),
                            'source_count': len(sources),
                            'source_platforms': sorted({str(s.get('platform')) for s in sources}),
                            'source_read_depths': sorted({str(s.get('read_depth')) for s in sources}),
                            'report_characters': len(value.get('report') or ''),
                            'event_count': len(value.get('events') or []),
                        }
                        # No report text, source body, raw tool response or key is logged.
                        record['status'] = 'passed'
    except BaseException as error:
        # Exception messages may contain transport data; record type only.
        record['error_type'] = type(error).__name__
        record['status'] = 'failed'
    finally:
        record['stdio_processes'] = [{'pid': p.pid, 'returncode': p.returncode} for p in processes]
        record['stdio_cleanup_complete'] = bool(processes) and all(p.returncode is not None for p in processes)
        if not record['stdio_cleanup_complete']:
            record['status'] = 'failed'
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--task-id', required=True)
    parser.add_argument('--output', type=Path, default=ROOT / 'reports/testing-phase1-mcp-stdio-readonly.json')
    args = parser.parse_args()
    if re.fullmatch(r'[a-f0-9]{32}', args.task_id) is None:
        parser.error('--task-id must be 32 lowercase hexadecimal characters')
    result = asyncio.run(probe(args.task_id))
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({key: result.get(key) for key in ('status', 'task', 'native_tools_visible', 'stdio_cleanup_complete', 'error_type')}, ensure_ascii=True))
    return int(result['status'] != 'passed')


if __name__ == '__main__':
    raise SystemExit(main())

"""Root-operated opt-in MCP write/read verification. Never run automatically.

Independent protocol client, not proof of Codex Desktop tool activation.
An uncertain start is NEVER repeated. Resume with --task-id only after the
existing task is identified, preserving the original launch-intent JSON.
"""
import argparse
import asyncio
from datetime import timedelta
import hashlib
import html
import json
import os
import re
import sys
import uuid
from pathlib import Path
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
import mcp.client.stdio as stdio
from verify_phase1_mcp_stdio_readonly import ROOT, SERVICE, DATABASE, NATIVE_TOOLS, decode_task


def object_result(response):
    if response.isError:
        raise RuntimeError('mcp_tool_error')
    value = getattr(response, 'structuredContent', None)
    if isinstance(value, dict):
        return value.get('result', value)
    for item in response.content:
        if getattr(item, 'type', None) == 'text':
            try:
                value = json.loads(item.text)
            except (ValueError, TypeError):
                continue
            if isinstance(value, dict):
                return value.get('result', value)
    raise RuntimeError('mcp_result_shape_unrecognized')


def report_path(name):
    path = ROOT / 'reports' / name
    if path.parent.resolve() != (ROOT / 'reports').resolve() or path.suffix != '.json':
        raise ValueError('Use a JSON filename directly inside reports/')
    return path


async def run(args):
    if not args.live:
        print('No calls made. Root must explicitly pass --live.')
        return 0
    output = report_path(args.output)
    if args.task_id:
        if re.fullmatch(r'[a-f0-9]{32}', args.task_id) is None:
            raise ValueError('Invalid task ID; no calls made')
        prior = report_path(args.resume_from or args.output)
        result = json.loads(prior.read_text(encoding='utf-8'))
        if result.get('task_id') not in (None, args.task_id):
            raise ValueError('Resume task does not match launch record')
        result.update(task_id=args.task_id, resumed_from=prior.name)
    else:
        if output.exists():
            raise ValueError('Output exists; use --task-id to observe, never duplicate start')
        if not args.query or not args.model:
            raise ValueError('--query and --model are required before launch')
        sources = args.sources.split(',')
        if not sources or any(source not in ('web', 'arxiv') for source in sources):
            raise ValueError('Only web and arxiv are supported')
        result = {'mode': 'mcp_service', 'provider': 'codex', 'model': args.model,
                  'report_type': args.report_type, 'status': 'not_started',
                  'query': args.query, 'sources': sources, 'events': [],
                  'scope': 'Independent MCP client; not Desktop tool activation',
                  'service_url': SERVICE, 'database': str(DATABASE),
                  'source_hashes': {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                    for p in (ROOT / 'research_service').glob('native_*.py')}}

    def persist():
        # Same plan/hash/key/task structure as scripts/verify-native-phase1.py.
        payload = json.dumps(result, ensure_ascii=False, indent=2)
        temporary = output.with_suffix('.json.tmp')
        temporary.write_text(payload, encoding='utf-8')
        temporary.replace(output)
        output.with_suffix('.html').write_text('<!doctype html><meta charset="utf-8"><h1>MCP protocol verification</h1><pre>' + html.escape(payload) + '</pre>', encoding='utf-8')

    processes = []
    create = stdio._create_platform_compatible_process

    async def observed_create(*a, **kw):
        process = await create(*a, **kw)
        processes.append(process)
        return process

    params = StdioServerParameters(command=sys.executable, args=['-m', 'research_service.launcher'],
        cwd=str(ROOT), env={'RESEARCH_SERVICE_URL': SERVICE, 'RESEARCH_DB': str(DATABASE), 'PYTHONIOENCODING': 'utf-8'})
    persist()
    for attempt in range(4):
        try:
            with patch.object(stdio, '_create_platform_compatible_process', side_effect=observed_create), open(os.devnull, 'w', encoding='utf-8') as errlog:
                async with stdio.stdio_client(params, errlog=errlog) as (read, write):
                    async with ClientSession(read, write, read_timeout_seconds=timedelta(seconds=30)) as session:
                        initialized = await session.initialize()
                        result['protocol_version'] = initialized.protocolVersion
                        listing = await session.list_tools()
                        visible = {tool.name for tool in listing.tools}
                        if not set(NATIVE_TOOLS).issubset(visible):
                            raise RuntimeError('native_tools_missing')
                        result['native_tools_visible'] = sorted(set(NATIVE_TOOLS) & visible)
                        if not result.get('task_id'):
                            if result.get('start_attempted'):
                                raise RuntimeError('start_uncertain_no_repeat')
                            plan = object_result(await session.call_tool('prepare_native_research', {
                                'query': args.query, 'purpose': '简短回答并保留真实出处',
                                'outline': ['核心结论', '方案与依据', '局限与来源'],
                                'sources': result['sources'], 'report_type': args.report_type, 'max_results': 2}))
                            result.update(plan_id=plan['plan_id'], plan_hash=plan['plan_hash'],
                                          idempotency_key=uuid.uuid4().hex, start_attempted=True,
                                          observation_status='start_pending', status='launch_unconfirmed')
                            persist()  # Exact confirmed intent survives an uncertain start response.
                            task = object_result(await session.call_tool('start_native_research', {
                                'plan_id': result['plan_id'], 'expected_hash': result['plan_hash'],
                                'idempotency_key': result['idempotency_key'], 'model': args.model,
                                'provider': 'codex', 'confirmed': True}))
                            result['task_id'] = task['task_id']
                            persist()
                        while True:
                            task = decode_task(await session.call_tool('get_native_research', {'task_id': result['task_id']}))
                            if task['task_id'] != result['task_id']:
                                raise RuntimeError('task_id_mismatch')
                            result.update(task=task, status=task['status'], observation_status='connected')
                            persist()
                            print(json.dumps({'task_id': task['task_id'], 'status': task['status'],
                                'events': len(task.get('events', [])), 'sources': len(task.get('sources', []))}), flush=True)
                            if task['status'] not in ('queued', 'running'):
                                break
                            await asyncio.sleep(5)
            break
        except Exception as error:
            result.setdefault('poll_errors', []).append({'type': type(error).__name__, 'attempt': attempt + 1,
                                                         'task_id': result.get('task_id')})
            result['observation_status'] = 'interrupted'
            persist()
            # Reconnect only after a task ID exists: subsequent sessions call GET only.
            if not result.get('task_id') or attempt == 3:
                break
            await asyncio.sleep(2 ** attempt)
        finally:
            result['stdio_processes'] = [{'pid': p.pid, 'returncode': p.returncode} for p in processes]
            result['stdio_cleanup_complete'] = bool(processes) and all(p.returncode is not None for p in processes)
            persist()
    print(json.dumps({'task_id': result.get('task_id'), 'status': result.get('status'),
                      'observation_status': result.get('observation_status'), 'output': str(output)}), flush=True)
    return int(result.get('status') != 'completed' or not result.get('stdio_cleanup_complete'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--query')
    parser.add_argument('--model')
    parser.add_argument('--report-type', choices=['research_report', 'detailed_report', 'deep'], default='deep')
    parser.add_argument('--sources', default='web,arxiv')
    parser.add_argument('--task-id')
    parser.add_argument('--resume-from')
    parser.add_argument('--output', default='leader-native-phase1-mcp-live.json')
    raise SystemExit(asyncio.run(run(parser.parse_args())))

"""Root-run real installed Codex Job compatibility; never starts a model turn.

Default: no subprocess/network activity. --live permits NativeCodex's existing
version/initialize/config/account handshake only, followed by normal cleanup.
"""
import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


async def run(output):
    from research_service.native_codex import NativeCodex
    client = NativeCodex()
    process = None
    job = None
    calls = []
    original_rpc = client.rpc

    async def handshake_only(method, params):
        if method not in ('initialize', 'config/read', 'account/read'):
            raise RuntimeError('probe_non_handshake_rpc_blocked')
        calls.append(method)
        return await original_rpc(method, params)

    client.rpc = handshake_only
    result = {
        'scope': 'Real installed Codex NativeCodex handshake and owned Job cleanup only; no model turn or search',
        'status': 'failed', 'model_turns_requested': 0, 'searches_requested': 0,
        'source_hashes': {name: hashlib.sha256((ROOT / 'research_service' / name).read_bytes()).hexdigest()
                          for name in ('native_codex.py', 'owned_job.py', 'codex_bridge.py')},
    }
    try:
        async with asyncio.timeout(45):
            async with client:
                process = client.process
                job = client.owned_job
                result['handshake_completed'] = True
                result['process_pid'] = process.pid
                result['job_attached'] = job is not None and bool(job.handle)
                if not result['job_attached']:
                    raise RuntimeError('probe_windows_job_not_attached')
        result['status'] = 'passed'
    except BaseException as error:
        # Do not serialize exception strings, config, account or raw responses.
        result['error_type'] = type(error).__name__
    finally:
        process = process or client.process
        result['rpc_methods'] = calls
        result['process_returncode'] = process.returncode if process else None
        result['process_exited'] = process is not None and process.returncode is not None
        result['job_closed'] = job is not None and not job.handle and client.owned_job is None
        result['temporary_directory_removed'] = bool(client.directory) and not Path(client.directory.name).exists()
        if not all(result.get(name) for name in ('handshake_completed', 'process_exited', 'job_closed', 'temporary_directory_removed')):
            result['status'] = 'failed'
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({name: result.get(name) for name in ('status', 'handshake_completed', 'job_attached',
        'process_exited', 'job_closed', 'temporary_directory_removed', 'error_type')}))
    return int(result['status'] != 'passed')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--output', default='leader-native-phase1-codex-job-handshake.json')
    args = parser.parse_args()
    if not args.live:
        print('No calls made. Pass --live only for root-coordinated handshake verification; no model turn will be sent.')
        raise SystemExit(0)
    output = ROOT / 'reports' / args.output
    if output.parent.resolve() != (ROOT / 'reports').resolve() or output.suffix != '.json':
        parser.error('Output must be a JSON filename directly inside reports/')
    if output.exists():
        parser.error('Output exists; choose a new filename to preserve evidence')
    raise SystemExit(asyncio.run(run(output)))

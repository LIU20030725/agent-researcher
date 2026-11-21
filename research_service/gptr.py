"""Isolated pinned GPTR integration, enabled only by explicit local model config."""
import asyncio
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit
from .bilibili import SourceError

LEDGERS = Path(__file__).resolve().parents[1] / 'state/model-ledgers'


def ledger_path(task):
    import re
    if not re.fullmatch(r'[a-f0-9]{32}', task['task_id']):
        raise ValueError('Invalid task identifier')
    return LEDGERS / f"{task['task_id']}-{int(task['revision_id'])}.jsonl"


def read_ledger(task):
    path = ledger_path(task)
    records = {}
    if path.exists():
        for line in path.read_text(encoding='utf-8').splitlines():
            try:
                item = json.loads(line)
                records[item['index']] = item
            except (ValueError, KeyError):
                continue  # A truncated final line cannot erase earlier unknown reservations.
    return list(records.values())


def model_config():
    path = os.environ.get('RESEARCH_MODEL_CONFIG')
    if not path:
        raise SourceError('unconfigured', 'Set an explicitly authorized RESEARCH_MODEL_CONFIG file before model research.')
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8-sig'))
        required = ('base_url', 'model', 'api_key_env', 'max_model_calls', 'max_output_tokens', 'max_total_input_bytes')
        if not isinstance(data, dict) or any(k not in data for k in required):
            raise ValueError()
        url = urlsplit(data['base_url'])
        if url.scheme != 'https' or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError()
        if not isinstance(data['model'], str) or not data['model'].strip():
            raise ValueError()
        for key, maximum in [('max_model_calls', 10), ('max_output_tokens', 8192), ('max_total_input_bytes', 500000)]:
            if type(data[key]) is not int or not 1 <= data[key] <= maximum:
                raise ValueError()
        secret = os.environ.get(data['api_key_env'])
        if not secret:
            raise SourceError('unconfigured', 'Explicit model key environment variable is not configured.')
    except SourceError:
        raise
    except Exception:
        raise SourceError('unconfigured', 'Invalid explicit model configuration; values withheld.') from None
    return {k: data[k] for k in required}, secret


async def synthesize(task, configured=None):
    config, key = configured or model_config()
    path = ledger_path(task)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise SourceError('failed', 'Existing model dispatch journal requires review; refusing automatic repeated spend.')
    env = {k: v for k, v in os.environ.items() if k.upper() in ('PATH', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'NO_PROXY')}
    env.update(PYTHONIOENCODING='utf-8', PYTHONUTF8='1', RESEARCH_WORKER_KEY=key)
    brief = {k: v for k, v in task['brief'].items() if k != 'local_files'}
    documents = [{k: d[k] for k in ('document_id', 'platform', 'original_id', 'url', 'title', 'description', 'read_depth', 'evidence_ids') if k in d} for d in task['documents']]
    payload = json.dumps({'brief': brief, 'documents': documents, 'model': config, 'ledger_path': str(path)}, ensure_ascii=False).encode('utf-8')
    process = await asyncio.create_subprocess_exec(sys.executable, '-m', 'research_service.gptr_worker', stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, env=env)
    try:
        stdout, _ = await asyncio.wait_for(process.communicate(payload), timeout=240)
    except (asyncio.TimeoutError, asyncio.CancelledError) as exc:
        if process.returncode is None:
            process.kill()
        await process.communicate()
        if isinstance(exc, asyncio.CancelledError):
            raise
        raise SourceError('network_error', 'Model worker timed out; dispatched outcome unknown. No automatic retry.') from None
    try:
        result = json.loads(stdout.decode('utf-8'))
    except (ValueError, UnicodeError):
        raise SourceError('failed', 'GPTR worker failed; diagnostics withheld.') from None
    if not isinstance(result, dict):
        raise SourceError('failed', 'Invalid GPTR worker result.')
    return result

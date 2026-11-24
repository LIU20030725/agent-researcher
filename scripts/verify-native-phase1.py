"""Explicit live verification helper; no dispatch without --live. Root-run only."""
import argparse
import asyncio
import hashlib
import html
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


async def main(args):
    if not args.live:
        print('No calls made. Use --live only for a root-coordinated existing-Codex/free-source verification.')
        return
    if not args.model:
        raise ValueError('--model is required for live verification')
    output = ROOT / 'reports' / args.output
    if output.parent.resolve() != (ROOT / 'reports').resolve() or output.suffix != '.json':
        raise ValueError('Output must be a JSON filename inside reports/')
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT / 'research_service').glob('native_*.py')}
    hashes['owned_job.py'] = hashlib.sha256((ROOT / 'research_service/owned_job.py').read_bytes()).hexdigest()
    provider = getattr(args, 'provider', 'codex')
    report_type = getattr(args, 'report_type', 'research_report')
    result = {'mode': args.mode, 'model': args.model, 'provider': provider, 'report_type': report_type,
              'source_hashes': hashes, 'events': [], 'status': 'started'}
    if args.task_id:
        resume_path = ROOT / 'reports' / args.resume_from if args.resume_from else output
        if resume_path.parent.resolve() != (ROOT / 'reports').resolve() or resume_path.suffix != '.json':
            raise ValueError('Resume input must be a JSON filename inside reports/')
        if resume_path.exists():
            previous = json.loads(resume_path.read_text(encoding='utf-8'))
            if previous.get('task_id') != args.task_id:
                raise ValueError('Resume record belongs to another task; no requests sent.')
            result = previous
            result['observer_source_hashes'] = hashes
            result['resumed_from'] = resume_path.name
        elif args.resume_from:
            raise ValueError('Resume record not found; no requests sent.')
    def persist():
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        output.with_suffix('.html').write_text('<!doctype html><meta charset="utf-8"><title>Native phase 1 verification</title><h1>Native phase 1 verification</h1><pre>' + html.escape(json.dumps(result, ensure_ascii=False, indent=2)) + '</pre>', encoding='utf-8')
    if args.mode == 'transport':
        if provider != 'codex':
            raise ValueError('Native web search transport verification is Codex-only; use service mode for API.')
        from research_service.native_codex import NativeCodex
        def event(name, **fields):
            result['events'].append({'event': name, **fields})
            persist()
        persist()
        try:
            async with NativeCodex(event=event) as client:
                result['result'] = await client.complete(args.model, 'Use web search to find two original public sources for: ' + args.query + '. Return exact URL, title and brief snippet.', search=True)
            result['status'] = 'completed'
        except Exception as exc:
            result['status'] = 'failed'
            result['error'] = str(exc)
        persist()
        print(json.dumps({'status': result['status'], 'output': str(output)}))
        return
    import httpx
    parsed = urlsplit(args.service_url)
    if parsed.scheme != 'http' or parsed.hostname not in ('localhost', '127.0.0.1') or parsed.username or parsed.password or parsed.path not in ('', '/') or parsed.query or parsed.fragment:
        raise ValueError('service URL must be HTTP loopback')
    async with httpx.AsyncClient(base_url=args.service_url, trust_env=False, timeout=30) as client:
        if args.task_id:
            task_id = args.task_id
        else:
            if output.exists():
                raise ValueError('Output already exists; use its task_id with --task-id, never duplicate a launch.')
            if provider == 'api':
                configuration = await client.get('/api/native/api-status')
                configuration.raise_for_status()
                config = configuration.json()
                if not config.get('credential_present') or config.get('model') != args.model:
                    raise ValueError('API configuration unavailable or model mismatch; no research launched.')
                snapshot = {key: config[key] for key in ('base_url', 'model', 'max_output_tokens')}
                result['api_config'] = snapshot
                result['api_config_hash'] = hashlib.sha256(json.dumps(snapshot, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
            plan_response = await client.post('/api/native/plans', json={'query': args.query, 'purpose': '第一阶段真实闭环验证，简短回答且保留出处',
                'outline': ['核心结论', '方案与依据', '局限与来源'], 'sources': args.sources.split(','), 'max_results': 2,
                'report_type': report_type})
            plan_response.raise_for_status()
            plan = plan_response.json()
            result.update(plan_id=plan['plan_id'], plan_hash=plan['plan_hash'], idempotency_key=uuid.uuid4().hex)
            persist()  # preserve intent before dispatch, including uncertain response
            start = await client.post('/api/native/plans/' + plan['plan_id'] + '/start', json={'expected_hash': plan['plan_hash'],
                'idempotency_key': result['idempotency_key'], 'model': args.model, 'confirmed': True, 'provider': provider})
            start.raise_for_status()
            task_id = start.json()['task_id']
        result['task_id'] = task_id
        persist()
        while True:
            # GET is observational: retry only this same task, never plan/start.
            for attempt in range(4):
                try:
                    response = await client.get('/api/native/tasks/' + task_id)
                    response.raise_for_status()
                    break
                except (httpx.TransportError, httpx.HTTPStatusError) as exc:
                    status = getattr(getattr(exc, 'response', None), 'status_code', None)
                    retryable = isinstance(exc, httpx.TransportError) or status in (429, 500, 502, 503, 504)
                    result.setdefault('poll_errors', []).append({'type': type(exc).__name__, 'http_status': status,
                        'attempt': attempt + 1, 'task_id': task_id})
                    result['observation_status'] = 'retrying' if retryable and attempt < 3 else 'interrupted'
                    persist()
                    if not retryable or attempt == 3:
                        print(json.dumps({'task_id': task_id, 'observation_status': 'interrupted',
                            'research_status': result.get('status'), 'output': str(output)}), flush=True)
                        raise
                    await asyncio.sleep(2 ** attempt)
            task = response.json()
            result.update(status=task['status'], task=task, observation_status='connected',
                plan_id=task['plan_id'], plan_hash=task['plan_hash'])
            persist()
            print(json.dumps({'task_id': task_id, 'status': task['status'], 'events': len(task['events']), 'sources': len(task['sources'])}), flush=True)
            if task['status'] not in ('queued', 'running'):
                break
            await asyncio.sleep(5)


parser = argparse.ArgumentParser()
parser.add_argument('--live', action='store_true')
parser.add_argument('--mode', choices=['transport', 'service'], default='service')
parser.add_argument('--model')
parser.add_argument('--provider', choices=['codex', 'api'], default='codex')
parser.add_argument('--report-type', choices=['research_report', 'detailed_report', 'deep'], default='research_report')
parser.add_argument('--service-url', default='http://127.0.0.1:8774')
parser.add_argument('--query', default='What are the main tactile sensing approaches for robotic hands?')
parser.add_argument('--sources', default='web,arxiv')
parser.add_argument('--task-id')
parser.add_argument('--resume-from', help='Original JSON filename in reports; preserves launch intent and idempotency key when observing an existing task.')
parser.add_argument('--output', default='leader-native-phase1-live.json')
if __name__ == '__main__':
    asyncio.run(main(parser.parse_args()))

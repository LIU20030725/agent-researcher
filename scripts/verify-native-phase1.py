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
    result = {'mode': args.mode, 'model': args.model, 'source_hashes': hashes, 'events': [], 'status': 'started'}
    def persist():
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        output.with_suffix('.html').write_text('<!doctype html><meta charset="utf-8"><title>Native phase 1 verification</title><h1>Native phase 1 verification</h1><pre>' + html.escape(json.dumps(result, ensure_ascii=False, indent=2)) + '</pre>', encoding='utf-8')
    if args.mode == 'transport':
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
            plan_response = await client.post('/api/native/plans', json={'query': args.query, 'purpose': '第一阶段真实闭环验证，简短回答且保留出处',
                'outline': ['核心结论', '方案与依据', '局限与来源'], 'sources': args.sources.split(','), 'max_results': 2})
            plan_response.raise_for_status()
            plan = plan_response.json()
            result.update(plan_id=plan['plan_id'], plan_hash=plan['plan_hash'], idempotency_key=uuid.uuid4().hex)
            persist()  # preserve intent before dispatch, including uncertain response
            start = await client.post('/api/native/plans/' + plan['plan_id'] + '/start', json={'expected_hash': plan['plan_hash'],
                'idempotency_key': result['idempotency_key'], 'model': args.model, 'confirmed': True})
            start.raise_for_status()
            task_id = start.json()['task_id']
        result['task_id'] = task_id
        persist()
        while True:
            response = await client.get('/api/native/tasks/' + task_id)
            response.raise_for_status()
            task = response.json()
            result.update(status=task['status'], task=task)
            persist()
            print(json.dumps({'task_id': task_id, 'status': task['status'], 'events': len(task['events']), 'sources': len(task['sources'])}), flush=True)
            if task['status'] not in ('queued', 'running'):
                break
            await asyncio.sleep(5)


parser = argparse.ArgumentParser()
parser.add_argument('--live', action='store_true')
parser.add_argument('--mode', choices=['transport', 'service'], default='service')
parser.add_argument('--model')
parser.add_argument('--service-url', default='http://127.0.0.1:8774')
parser.add_argument('--query', default='What are the main tactile sensing approaches for robotic hands?')
parser.add_argument('--sources', default='web,arxiv')
parser.add_argument('--task-id')
parser.add_argument('--output', default='leader-native-phase1-live.json')
if __name__ == '__main__':
    asyncio.run(main(parser.parse_args()))

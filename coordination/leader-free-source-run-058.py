"""Frozen isolated integration probe; default offline preflight, explicit live opt-in.

No main-service mutation. Every output is exclusive-created before dispatch so
an interrupted attempt cannot accidentally be retried under the same run name.
"""
import argparse
import asyncio
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tarfile
import uuid

ROOT = Path(__file__).resolve().parents[1]
COMMIT = 'bac462006c067d647c85884cbe259733e71e4932'
p = argparse.ArgumentParser()
p.add_argument('--source', choices=['youtube', 'patents'], required=True)
p.add_argument('--live', action='store_true')
p.add_argument('--proxy', default=None)
p.add_argument('--attempt', choices=['1', '2'], default='1')
p.add_argument('--scenario', choices=['baseline', 'technical'], default='baseline')
args = p.parse_args()
if args.live and args.proxy != 'http://127.0.0.1:4780':
    p.error('Live probe uses only the existing explicitly selected local proxy.')
mode = 'live' if args.live else 'preflight'
suffix = '' if args.attempt == '1' else '-attempt2'
prefix = 'leader-free-source-058' if args.scenario == 'baseline' else 'leader-technical-source-060'
out = ROOT / 'reports' / f'{prefix}-{args.source}-{mode}{suffix}.json'
record = dict(commit=COMMIT, source=args.source, mode=mode,
              model_enabled=False, max_source_calls=2 if args.live else 0,
              scope='isolated full service worker; no model report or quality claim',
              started=True, finished=False)
with out.open('x', encoding='utf-8') as f:
    json.dump(record, f, ensure_ascii=False, indent=2)
work = ROOT / 'work' / ('leader-source-058-' + uuid.uuid4().hex[:10])
snapshot = work / 'snapshot'
snapshot.mkdir(parents=True)
raw = subprocess.check_output(['git', '-C', str(ROOT), 'archive', COMMIT, 'research_service'])
with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
    archive.extractall(snapshot, filter='data')
for key in list(os.environ):
    if key.upper() not in ('PATH', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'PYTHONIOENCODING'):
        del os.environ[key]
os.environ['PATENTS_PUBLIC_ENABLED'] = '1'
if args.live:
    os.environ['YOUTUBE_PUBLIC_PROXY'] = args.proxy
    os.environ['PATENTS_PUBLIC_PROXY'] = args.proxy
sys.path.insert(0, str(snapshot))
from research_service.models import ResearchBrief
from research_service.service import ResearchService
from research_service.storage import Store

attempts = []
original_connect = socket.socket.connect
def restricted_connect(sock, address):
    # Permit only local IPC in preflight; live transport may reach only the
    # already-selected proxy, never an ambient/direct external fallback.
    if isinstance(address, tuple):
        local = address[0] in ('127.0.0.1', '::1', 'localhost')
        allowed = local and (not args.live or address[1] == 4780)
        if not allowed:
            attempts.append('blocked unexpected connection')
            raise RuntimeError('Unexpected network destination')
    return original_connect(sock, address)

async def main():
    # Install after Windows creates its asyncio loopback socketpair.
    socket.socket.connect = restricted_connect
    db = work / 'isolated.sqlite3'
    store = Store(str(db))
    service = ResearchService(store)
    queries = {'baseline': {'youtube': 'GPT Researcher', 'patents': 'machine learning'},
               'technical': {'youtube': 'industrial visual inspection', 'patents': 'metal surface defect detection'}}
    brief = ResearchBrief(query=queries[args.scenario][args.source],
                          sources=[args.source], max_results=1,
                          max_source_calls=record['max_source_calls'], generate_report=False,
                          **{args.source + '_backend': 'public'})
    task = service.create(brief)
    record.update(task_id=task['task_id'], database=str(db), brief=brief.model_dump())
    out.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
    worker = service.workers[task['task_id']]
    try:
        await asyncio.wait_for(worker, timeout=35)
        final = store.get(task['task_id'])
        record['final'] = final
        record['checks'] = {
            'public_backend_retained': final['brief'][args.source + '_backend'] == 'public',
            'within_two_call_ceiling': final['calls_reserved'] <= record['max_source_calls'],
            'no_model_run': not final.get('model_run'),
            'terminal': final['status'] not in ('queued', 'running'),
            'network_guard_clean': not attempts,
        }
        if not args.live:
            record['checks']['zero_source_calls'] = final['calls_reserved'] == 0
            record['checks']['quota_gap_visible'] = any(r['status'] == 'quota_exhausted' for r in final['source_runs'])
        store.db.close()
        reopened = Store(str(db))
        record['checks']['reopened_task_equal'] = reopened.get(task['task_id']) == final
        reopened.db.close()
        record['finished'] = True
    finally:
        record['network_guard_attempts'] = attempts
        out.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: record.get(k) for k in ('source', 'mode', 'task_id', 'checks', 'finished')}))
try:
    asyncio.run(main())
finally:
    socket.socket.connect = original_connect

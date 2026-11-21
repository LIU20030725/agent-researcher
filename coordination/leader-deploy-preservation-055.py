"""Read-only, selected task snapshot around an explicitly coordinated deployment."""
import argparse
import hashlib
import json
from pathlib import Path
from urllib.request import build_opener, ProxyHandler

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'reports/leader-deploy-preservation-055.json'
TASKS = ['26b66aa8c37b419a92b70957492f4d25',
         '7ed4b164080c405cbd1ac386b2ff082b',
         'b976dc623c0f48128a02e0c227ace904']
parser = argparse.ArgumentParser()
parser.add_argument('phase', choices=['before', 'after'])
phase = parser.parse_args().phase
opener = build_opener(ProxyHandler({}))
def get(path):
    with opener.open('http://127.0.0.1:8765' + path, timeout=5) as response:
        return json.load(response)
def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(',', ':')).encode()).hexdigest()
record = json.loads(OUT.read_text(encoding='utf-8')) if OUT.exists() else {}
if phase in record:
    raise SystemExit('Snapshot already exists; not overwriting evidence')
if phase == 'after' and 'before' not in record:
    raise SystemExit('Missing before snapshot')
snapshot = {'health': get('/health'), 'selected_tasks': []}
for task_id in TASKS:
    task = get('/api/research/' + task_id)
    if task['status'] in ('queued', 'running'):
        raise SystemExit('Selected task active; no stable snapshot claimed')
    snapshot['selected_tasks'].append({
        'task_id': task_id, 'status': task['status'], 'revision_id': task['revision_id'],
        'full_response_sha256': digest(task), 'calls_reserved': task['calls_reserved'],
        'document_count': len(task['documents']), 'evidence_count': len(task['evidence']),
    })
record[phase] = snapshot
record['scope'] = 'Selected public/synthetic stopped tasks only; not all database state or active-task migration'
if phase == 'after':
    record['selected_tasks_unchanged'] = record['before']['selected_tasks'] == snapshot['selected_tasks']
OUT.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps({'phase': phase, 'tasks': len(snapshot['selected_tasks']),
                  'unchanged': record.get('selected_tasks_unchanged')}, ensure_ascii=False))

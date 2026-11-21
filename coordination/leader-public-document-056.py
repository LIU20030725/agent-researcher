"""One selected public immutable README fetch, no search or model."""
import hashlib
import json
import subprocess
import time
from pathlib import Path
from urllib.request import build_opener, ProxyHandler, Request

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'reports/leader-public-document-056.json'
if OUT.exists():
    raise SystemExit('Existing probe; never automatically submit another task')
opener = build_opener(ProxyHandler({}))
def api(path, data=None):
    request = Request('http://127.0.0.1:8765' + path,
                      data=None if data is None else json.dumps(data).encode(),
                      headers={'Content-Type': 'application/json'})
    with opener.open(request, timeout=10) as response:
        return json.load(response)
url = 'https://raw.githubusercontent.com/assafelovic/gpt-researcher/ddd4db36208d9c8e49f3b2436efda97baecb5433/README.md'
brief = {'query': 'Verify the pinned GPT Researcher README installation Python version.',
         'sources': ['web'], 'web_backend': 'public', 'source_urls': [url],
         'query_domains': ['raw.githubusercontent.com'], 'max_source_calls': 1,
         'max_results': 1, 'generate_report': False,
         'hard_conditions': ['Use only the specified pinned public README.'], 'exclusions': []}
record = {'scope': 'Selected URL actual public fetch; NOT web search or model research',
          'request': brief, 'health_before': api('/health')}
def save():
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
save()
task = api('/api/research', brief)
record['initial'] = task
save()
deadline = time.monotonic() + 45
while task['status'] in ('queued', 'running') and time.monotonic() < deadline:
    time.sleep(1)
    task = api('/api/research/' + task['task_id'])
record['final'] = task
local = (ROOT / 'upstream/README.md').read_bytes()
blob = subprocess.check_output(['git', '-C', str(ROOT / 'upstream'), 'show',
                                'ddd4db36208d9c8e49f3b2436efda97baecb5433:README.md'])
docs = task['documents']
record['checks'] = {
    'single_reserved_source_call': task['calls_reserved'] == 1,
    'only_explicit_fetch': bool(task['source_runs']) and all(r['operation'] == 'fetch' for r in task['source_runs']),
    'no_model_run': not task.get('model_run'),
    'one_document': len(docs) == 1,
    'public_bytes_match_local_pinned_file': len(docs) == 1 and docs[0].get('raw', {}).get('response_sha256') == hashlib.sha256(local).hexdigest(),
    'public_bytes_match_pinned_git_blob': len(docs) == 1 and docs[0].get('raw', {}).get('response_sha256') == hashlib.sha256(blob).hexdigest(),
    'technical_body_present': len(docs) == 1 and 'Install Python 3.12 or later.' in docs[0].get('content', ''),
}
record['body_fact_present_in_evidence'] = any('Install Python 3.12 or later.' in e.get('quote', '') for e in task['evidence'])
record['health_after'] = api('/health')
save()
print(json.dumps({'task_id': task['task_id'], 'status': task['status'], 'checks': record['checks'],
                  'body_fact_in_evidence': record['body_fact_present_in_evidence']}, ensure_ascii=False))

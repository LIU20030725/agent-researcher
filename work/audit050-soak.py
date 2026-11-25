"""Read-only loopback preview stability; never starts or repairs a service."""
import argparse
import datetime as dt
import json
import re
import time
import urllib.request
from pathlib import Path

TZ = dt.timezone(dt.timedelta(hours=8))
parser = argparse.ArgumentParser()
parser.add_argument('--until', default='2026-11-26T04:00:00+08:00')
parser.add_argument('--output', default='work/audit050-soak.jsonl')
def safe_build_id(value):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', value):
        raise argparse.ArgumentTypeError('manifest build ID must contain only 1-128 ASCII letters, digits, underscore or hyphen')
    return value
parser.add_argument('--manifest-build', type=safe_build_id, default='r5twq5ByXuir5lOezCBlr')
args = parser.parse_args()
deadline = dt.datetime.fromisoformat(args.until)
output = Path(args.output)
output.parent.mkdir(parents=True, exist_ok=True)
targets = {
    'health': 'http://127.0.0.1:8774/health',
    'draft': 'http://127.0.0.1:8774/api/native/drafts/6fc2f7d592db4d06bd713f78c1c54350',
    'manifest': f'http://127.0.0.1:3100/_next/static/{args.manifest_build}/_buildManifest.js',
}
# No redirects/proxy fallback: every request remains an explicit loopback GET.
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **kw): return None
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
stats = {key: {'requests': 0, 'failures': 0, 'latency_ms_total': 0, 'latency_ms_max': 0} for key in targets}
epoch = None
epoch_number = 0
epoch_stats = None
last_summary = 0
samples = 0

def emit(row):
    row['at'] = dt.datetime.now(TZ).isoformat()
    with output.open('a', encoding='utf-8') as stream:
        stream.write(json.dumps(row, ensure_ascii=False) + '\n')
    print(json.dumps(row, ensure_ascii=False), flush=True)

emit({'event': 'start', 'until': args.until, 'scope': 'loopback GET preview stability only; no research stability claim', 'targets': targets})
while True:
    sample = {}
    for name, url in targets.items():
        started = time.monotonic()
        try:
            with opener.open(urllib.request.Request(url, method='GET'), timeout=5) as response:
                raw = response.read(2_000_001)
                if len(raw) > 2_000_000: raise ValueError('response_too_large')
                item = {'ok': response.status == 200, 'status': response.status}
                if name != 'manifest':
                    body = json.loads(raw)
                    if name == 'health':
                        item.update({k: body.get(k) for k in ('status', 'build_hash')})
                    else:
                        item.update({k: body.get(k) for k in ('version', 'plan_hash', 'launch')})
                else:
                    item['expected_build'] = args.manifest_build
                    item['ok'] = item['ok'] and b'__BUILD_MANIFEST' in raw
        except Exception as exc:
            item = {'ok': False, 'error': type(exc).__name__ + ': ' + str(exc)[:250]}
        elapsed = round((time.monotonic() - started) * 1000, 1)
        item['latency_ms'] = elapsed
        stat = stats[name]
        stat['requests'] += 1
        stat['failures'] += not item['ok']
        stat['latency_ms_total'] += elapsed
        stat['latency_ms_max'] = max(stat['latency_ms_max'], elapsed)
        sample[name] = item
    samples += 1
    signature = (sample['health'].get('build_hash'), sample['manifest'].get('ok'))
    if signature != epoch:
        epoch_number += 1
        epoch = signature
        epoch_stats = {key: {'requests': 0, 'failures': 0, 'latency_ms_total': 0, 'latency_ms_max': 0} for key in targets}
        emit({'event': 'epoch', 'epoch': epoch_number, 'signature': signature, 'sample': sample})
    for name, item in sample.items():
        stat = epoch_stats[name]
        stat['requests'] += 1
        stat['failures'] += not item['ok']
        stat['latency_ms_total'] += item['latency_ms']
        stat['latency_ms_max'] = max(stat['latency_ms_max'], item['latency_ms'])
    stamp = time.monotonic()
    final = dt.datetime.now(TZ) >= deadline
    row = {'event': 'final' if final else 'summary' if samples == 1 or stamp - last_summary >= 300 else 'sample', 'epoch': epoch_number, 'samples': samples, 'sample': sample}
    if row['event'] != 'sample':
        row['epoch_statistics'] = epoch_stats
        row['overall_statistics'] = stats
        last_summary = stamp
        emit(row)
    else:
        row['at'] = dt.datetime.now(TZ).isoformat()
        with output.open('a', encoding='utf-8') as stream: stream.write(json.dumps(row, ensure_ascii=False) + '\n')
        if not all(item['ok'] for item in sample.values()): print(json.dumps(row, ensure_ascii=False), flush=True)
    if final: break
    time.sleep(min(30, max(0, (deadline - dt.datetime.now(TZ)).total_seconds())))

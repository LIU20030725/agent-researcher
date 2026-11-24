"""Root-run free web probe: one search, at most two reads, no model dispatch."""
import argparse
import asyncio
import hashlib
import html
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def public_url(value):
    parts = urlsplit(value)
    return urlunsplit((parts.scheme, parts.hostname or '', parts.path, '', ''))


def safe_record(record):
    allowed = ('operation', 'hop', 'status', 'http_status', 'retries', 'started_at',
               'finished_at', 'error', 'failure_phase', 'exception_type')
    result = {key: record[key] for key in allowed if key in record}
    result.update(url=public_url(record['url']), url_sha256=hashlib.sha256(record['url'].encode()).hexdigest())
    return result


async def main(args):
    if not args.live:
        print('Offline default: no source or model calls. Root must pass --live to probe free public web.')
        return 0
    if not args.query.strip() or len(args.query) > 300:
        raise ValueError('Query must contain 1-300 characters.')
    output = ROOT / 'reports' / args.output
    if output.parent.resolve() != (ROOT / 'reports').resolve() or output.suffix != '.json':
        raise ValueError('Output must be a JSON filename inside reports/.')
    if output.exists() or output.with_suffix('.html').exists():
        raise ValueError('Output exists; inspect the prior run or choose a new filename. No calls made.')
    from research_service.web import Web, PublicNetworkBackend
    from research_service.bilibili import SourceError
    from research_service.storage import now
    backend = PublicNetworkBackend(proxy_url=args.proxy)
    if args.trusted_search_hostname and not args.proxy:
        raise ValueError('Trusted fixed search hostname requires an explicit loopback proxy.')
    if args.proxy:
        backend._proxy_address()  # Validate credential-free loopback before any request.
    report = {'started_at': now(), 'query': args.query, 'status': 'started',
              'proxy': args.proxy, 'proxy_destination_policy': ('fixed_ddg_search_hostname_tls_verified; fetch_public_ip_pinning'
                  if args.trusted_search_hostname else 'public_ip_pinning_no_hostname_fallback'),
              'provider': 'duckduckgo_html_and_public_http', 'model_calls': 0,
              'paid_service_calls': 0, 'scope': 'one search; at most two result reads; zero retries or redirects',
              'source_hashes': {name: hashlib.sha256((ROOT / 'research_service' / name).read_bytes()).hexdigest()
                                for name in ('web.py', 'native_worker.py')},
              'request_intents': [], 'requests': [], 'results': [], 'reads': []}

    def persist():
        text = json.dumps(report, ensure_ascii=False, indent=2)
        output.write_text(text, encoding='utf-8')
        output.with_suffix('.html').write_text('<!doctype html><meta charset="utf-8"><title>免费网页接入探测</title>'
            '<h1>免费网页接入探测</h1><p>仅检查现有来源适配器，不代表模型 API 或完整调研通过。</p><pre>'
            + html.escape(text) + '</pre>', encoding='utf-8')

    async def reserve(record):
        operations = [item['operation'] for item in report['request_intents']]
        if (record['operation'] == 'search' and 'search' in operations) or operations.count('fetch') >= 2 or len(operations) >= 3:
            raise ValueError('probe_request_limit')
        report['request_intents'].append(safe_record(record))
        persist()  # Record intent before any HTTP dispatch.

    def failure(exc):
        code = exc.status if isinstance(exc, SourceError) else 'probe_failed'
        return {'status': 'failed', 'error_code': code if re.fullmatch(r'[a-z_]+', code) else 'source_failed',
                'error_type': type(exc).__name__}

    adapter = Web(before_request=reserve, network_backend=backend, trusted_search_hostname=args.trusted_search_hostname)
    persist()
    try:
        rows = await adapter.search(args.query, limit=2)
        report['results'] = [{'title': row['title'][:500], 'url': public_url(row['url']),
                              'url_sha256': hashlib.sha256(row['url'].encode()).hexdigest()} for row in rows]
        report['search_status'] = 'success' if rows else 'empty'
        persist()
        for row in rows[:2]:
            read = {'url': public_url(row['url']), 'url_sha256': hashlib.sha256(row['url'].encode()).hexdigest()}
            try:
                doc = await adapter.fetch(row['url'], args.query)
                content = doc.get('content') or ''
                read.update(status='success', title=doc.get('title', '')[:500],
                            read_depth=doc.get('read_depth'), content_truncated=doc.get('content_truncated'),
                            extracted_characters=doc.get('extracted_characters'), retained_characters=len(content),
                            content_sha256=hashlib.sha256(content.encode()).hexdigest())
            except Exception as exc:
                read.update(failure(exc))
            report['reads'].append(read)
            persist()
        report['status'] = 'success' if any(read['status'] == 'success' for read in report['reads']) else 'no_readable_result'
    except Exception as exc:
        report.update(failure(exc))
    finally:
        report['requests'] = [safe_record(record) for record in adapter.request_records]
        report['finished_at'] = now()
        persist()
    print(json.dumps({'status': report['status'], 'requests': len(report['requests']), 'output': str(output)}))
    return 0 if report['status'] == 'success' else 1


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--query', default='GelSight optical tactile sensing')
    parser.add_argument('--proxy', help='Optional existing credential-free HTTP loopback proxy; public-IP pinning remains enabled.')
    parser.add_argument('--trusted-search-hostname', action='store_true',
                        help='Explicit fixed DuckDuckGo search-only proxy DNS exception; fetch IP checks remain unchanged.')
    parser.add_argument('--output', default='leader-native-api-web-probe.json')
    raise SystemExit(asyncio.run(main(parser.parse_args())))

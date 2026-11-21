"""One explicit public search over the existing local proxy. Never automatic retry."""
import asyncio
from datetime import datetime, timezone
import hashlib
import html
import json
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from research_service.web import Web, PublicNetworkBackend
from research_service.bilibili import SourceError

async def main():
    if sys.argv[1:] not in ([], ['--trusted-search-hostname']):
        raise RuntimeError('Unsupported probe option')
    trusted=sys.argv[1:]==['--trusted-search-hostname']
    stem='leader-web-hostname-019' if trusted else 'leader-web-proxy-016'
    path=ROOT/'reports'/f'{stem}.json'
    if path.exists():
        raise RuntimeError('Probe already recorded. Do not repeat a live query automatically.')
    source=ROOT/'research_service/web.py'
    record=dict(started_at=datetime.now(timezone.utc).isoformat(),query='GPT Researcher GitHub',proxy='http://127.0.0.1:4780',source_before=hashlib.sha256(source.read_bytes()).hexdigest(),budget=1,reservations=[],model_calls=0,paid_fallback=False)
    record['trusted_search_hostname']=trusted
    def save(): path.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
    async def reserve(operation):
        if len(record['reservations'])>=1:
            raise SourceError('quota_exhausted','One-request probe exhausted.')
        record['reservations'].append(operation)
        save()
    adapter=Web(before_request=reserve,network_backend=PublicNetworkBackend(proxy_url=record['proxy']),trusted_search_hostname=trusted)
    start=time.monotonic()
    save()
    try:
        record['documents']=await adapter.search(record['query'],limit=2)
        record['outcome']='results' if record['documents'] else 'explicit_empty'
    except SourceError as exc:
        record.update(outcome=exc.status,message=exc.message)
    except Exception as exc:
        record.update(outcome='unexpected_error',exception_type=type(exc).__name__)
    finally:
        record.update(elapsed_seconds=round(time.monotonic()-start,3),requests=adapter.request_records,source_after=hashlib.sha256(source.read_bytes()).hexdigest())
        save()
        route='仅固定HTTPS搜索域名交由既有代理解析，严格域名/路径白名单；这一路不声称远端IP固定，任意网页抓取仍使用公网IP校验。' if trusted else '连接目标经公网IP校验并固定到已检验地址。'
        page='<!doctype html><meta charset="utf-8"><title>网页受控代理真实探针</title><style>body{font:16px/1.7 system-ui;max-width:1000px;margin:40px auto}pre{white-space:pre-wrap}</style><h1>免费网页搜索：现有代理的真实单请求验证</h1><p>仅一次搜索操作，最多一个搜索GET，使用既有loopback代理。'+route+'TLS仍验证原hostname；无Cookie、无重试、无重定向跟随、无付费兜底、无模型调用。CONNECT隧道建立与目标搜索GET分别属于传输与内容请求，不把它描述为只有一个网络报文。</p><p>结果仅证明本次查询和当前网络状态，未验证详情读取或完整调研；遇挑战保留失败，不绕过。</p><pre>'+html.escape(json.dumps(record,ensure_ascii=False,indent=2))+'</pre>'
        (ROOT/'reports'/f'{stem}.html').write_text(page,encoding='utf-8')
        print(json.dumps(record,ensure_ascii=False))

asyncio.run(main())

"""One public detail request for a previously collected video, no cookies."""
import asyncio
from datetime import datetime, timezone
import hashlib
import html
import json
from pathlib import Path
import sys
import time
import httpx

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from research_service.bilibili_raw import BilibiliRaw
from research_service.bilibili import SourceError

async def main():
    path=ROOT/'reports/leader-bilibili-017.json'
    if path.exists(): raise RuntimeError('Already attempted; no automatic live rerun.')
    source=ROOT/'research_service/bilibili_raw.py'
    record=dict(started_at=datetime.now(timezone.utc).isoformat(),bvid='BV1yS3M6cEmo',source_before=hashlib.sha256(source.read_bytes()).hexdigest(),requests=[],model_calls=0,cookies_used=False,subtitles_requested=False)
    def save():path.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
    class CountedTransport(httpx.AsyncBaseTransport):
        def __init__(self):self.inner=httpx.AsyncHTTPTransport(retries=0)
        async def handle_async_request(self,request):
            if record['requests']: raise RuntimeError('Single request budget exhausted')
            if request.headers.get('cookie') or request.headers.get('authorization'): raise RuntimeError('Unexpected credential header')
            entry=dict(method=request.method,url=str(request.url),status='reserved')
            record['requests'].append(entry);save()
            response=await self.inner.handle_async_request(request)
            entry.update(status='response',http_status=response.status_code);save()
            return response
        async def aclose(self):await self.inner.aclose()
    save();start=time.monotonic()
    try:
        record['document']=await BilibiliRaw(transport=CountedTransport()).fetch(record['bvid'],'industrial vision')
        record['outcome']='success'
    except SourceError as exc:record.update(outcome=exc.status,message=exc.message)
    except Exception as exc:record.update(outcome='unexpected_error',exception_type=type(exc).__name__)
    finally:
        record.update(elapsed_seconds=round(time.monotonic()-start,3),source_after=hashlib.sha256(source.read_bytes()).hexdigest());save()
        page='<!doctype html><meta charset="utf-8"><title>B站原始详情真实验证</title><style>body{font:16px/1.7 system-ui;max-width:1000px;margin:40px auto}pre{white-space:pre-wrap}</style><h1>B站已知视频：原始字段单请求验证</h1><p>复用之前已有BV号，仅一次公开详情GET；传输层计数，无浏览器Cookie/认证头，无重试、搜索、字幕、视频下载或模型调用。结果仅证明当前视频详情字段，不代表新搜索、其他视频或字幕已通过。</p><pre>'+html.escape(json.dumps(record,ensure_ascii=False,indent=2))+'</pre>'
        (ROOT/'reports/leader-bilibili-017.html').write_text(page,encoding='utf-8')
        print(json.dumps({k:v for k,v in record.items() if k!='document'},ensure_ascii=False))
        if 'document' in record:print(json.dumps({k:record['document'].get(k) for k in ('title','published_at','duration_seconds','duration','read_depth','raw')},ensure_ascii=False))
asyncio.run(main())

"""Bounded live WBI search: public nav plus one signed search, no retry."""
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
    path=ROOT/'reports/leader-bilibili-search-018.json'
    if path.exists():raise RuntimeError('Probe already attempted; no automatic rerun.')
    source=ROOT/'research_service/bilibili_raw.py'
    record=dict(started_at=datetime.now(timezone.utc).isoformat(),query='工业视觉',budget=2,requests=[],source_before=hashlib.sha256(source.read_bytes()).hexdigest(),model_calls=0,credentials_used=False)
    def save():path.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
    class CountedTransport(httpx.AsyncBaseTransport):
        def __init__(self):self.inner=None
        async def handle_async_request(self,request):
            if len(record['requests'])>=2:raise RuntimeError('Two-request budget exhausted')
            if request.headers.get('cookie') or request.headers.get('authorization'):raise RuntimeError('Unexpected credential header')
            item=dict(method=request.method,host=request.url.host,path=request.url.path,status='reserved')
            record['requests'].append(item);save()
            self.inner=httpx.AsyncHTTPTransport(retries=0)
            response=await self.inner.handle_async_request(request)
            item.update(status='response',http_status=response.status_code);save()
            return response
        async def aclose(self):
            if self.inner:await self.inner.aclose()
    adapter=BilibiliRaw(signer_python='C:/Users/liuchengji/AppData/Local/pipx/pipx/venvs/bilibili-cli/Scripts/python.exe',transport=CountedTransport())
    save();started=time.monotonic()
    try:
        record['prepared']=await adapter.prepare_search()
        record['documents']=await adapter.search(record['query'],limit=2)
        record['outcome']='results' if record['documents'] else 'empty'
    except SourceError as exc:record.update(outcome=exc.status,message=exc.message)
    except Exception as exc:record.update(outcome='unexpected_error',exception_type=type(exc).__name__)
    finally:
        record.update(elapsed_seconds=round(time.monotonic()-started,3),source_after=hashlib.sha256(source.read_bytes()).hexdigest());save()
        page='<!doctype html><meta charset="utf-8"><title>B站有界搜索真实验证</title><style>body{font:16px/1.7 system-ui;max-width:1050px;margin:40px auto}pre{white-space:pre-wrap}</style><h1>B站公开签名搜索：真实两步验证</h1><p>仅nav准备加一次关键词搜索，最多两次HTTP请求，纯签名子进程断网；没有Cookie、认证头、自动buvid激活、重试、详情补取、字幕、视频下载或模型调用。签名参数不写日志。仅验证本次查询和当前环境，失败不等于无资料。</p><pre>'+html.escape(json.dumps(record,ensure_ascii=False,indent=2))+'</pre>'
        (ROOT/'reports/leader-bilibili-search-018.html').write_text(page,encoding='utf-8')
        print(json.dumps({k:v for k,v in record.items() if k!='documents'},ensure_ascii=True))
        print(json.dumps([dict(title=d.get('title'),original_id=d.get('original_id'),published_at=d.get('published_at'),duration_seconds=d.get('duration_seconds'),read_depth=d.get('read_depth')) for d in record.get('documents',[])],ensure_ascii=True))
asyncio.run(main())

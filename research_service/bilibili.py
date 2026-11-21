import asyncio
import html
import json
import os
import re
import shutil
from .storage import now

BACKEND_VERSION = 'bilibili-cli 0.6.2'


class SourceError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message
        super().__init__(message)


def duration_seconds(value):
    if isinstance(value, (int, float)):
        return max(0, int(value))
    parts = str(value).split(':')
    if not 1 <= len(parts) <= 3 or not all(p.isdigit() for p in parts):
        return None
    result = 0
    for part in parts:
        result = result * 60 + int(part)
    return result


def normalize(item, query, detail=False):
    if not isinstance(item, dict):
        return None
    bvid = item.get('bvid', '')
    if not isinstance(bvid, str) or not re.fullmatch(r'BV[0-9A-Za-z]{10}', bvid):
        return None
    owner = item.get('owner') if isinstance(item.get('owner'), dict) else {}
    return dict(document_id='bilibili:' + bvid, platform='bilibili', original_id=bvid,
                url='https://www.bilibili.com/video/' + bvid,
                title=html.unescape(re.sub('<[^>]*>', '', str(item.get('title') or ''))),
                author=item.get('author') or owner.get('name'), query=query,
                published_at=item.get('pubdate') or item.get('published_at'), fetched_at=now(),
                duration_seconds=duration_seconds(item.get('duration_seconds', item.get('duration'))),
                description=item.get('description', ''), read_depth='description' if detail else 'metadata',
                subtitle_status='not_requested', backend_version=BACKEND_VERSION, raw=item)


class Bilibili:
    def __init__(self):
        self.verified_executable = None

    async def verify_version(self, executable, env):
        if self.verified_executable == executable:
            return
        process = await asyncio.create_subprocess_exec(executable, '--version', stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, env=env)
        try:
            stdout, _ = await asyncio.wait_for(process.communicate(), timeout=10)
        except (asyncio.TimeoutError, asyncio.CancelledError) as exc:
            if process.returncode is None:
                process.kill()
            await process.communicate()
            if isinstance(exc, asyncio.CancelledError):
                raise
            raise SourceError('unconfigured', 'CLI version verification timed out.') from None
        if process.returncode or stdout.decode('utf-8').strip() != 'bili, version 0.6.2':
            raise SourceError('unconfigured', 'Expected pinned bilibili-cli 0.6.2; no network request sent.')
        self.verified_executable = executable

    async def call(self, *args):
        executable = shutil.which('bili')
        if not executable:
            raise SourceError('unconfigured', 'Install pinned bilibili-cli 0.6.2 first.')
        env = {**os.environ, 'PYTHONIOENCODING': 'utf-8', 'PYTHONUTF8': '1'}
        await self.verify_version(executable, env)
        process = await asyncio.create_subprocess_exec(executable, *args, '--json', stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, env=env)
        try:
            stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=45)
        except (asyncio.TimeoutError, asyncio.CancelledError) as exc:
            if process.returncode is None:
                process.kill()
            await process.communicate()
            if isinstance(exc, asyncio.CancelledError):
                raise
            raise SourceError('network_error', 'CLI timed out; request outcome unknown; no retry.') from None
        try:
            payload = json.loads(stdout.decode('utf-8'))
        except (ValueError, UnicodeError):
            raise SourceError('failed', 'CLI returned invalid JSON; diagnostic text withheld.') from None
        if not isinstance(payload, dict):
            raise SourceError('failed', 'Expected a CLI response object.')
        if process.returncode or payload.get('ok') is not True:
            # Never return raw stderr, which could contain local configuration or credentials.
            error = str(payload.get('error', '')).lower()
            status = 'auth_required' if any(s in error for s in ('401', 'login', '登录')) else 'rate_limited' if any(s in error for s in ('429', '-412', '风控')) else 'failed'
            raise SourceError(status, 'Read-only CLI request failed; no automatic retry.')
        if payload.get('schema_version') != '1':
            raise SourceError('failed', 'Unsupported CLI schema version.')
        if 'data' not in payload:
            raise SourceError('failed', 'CLI response is missing data.')
        return payload['data']

    async def search(self, query, limit=2, page=1):
        data = await self.call('search', query, '--type', 'video', '--page', str(page), '-n', str(limit))
        if not isinstance(data, list):
            raise SourceError('failed', 'Unexpected search result shape.')
        return [doc for item in data if (doc := normalize(item, query))]

    async def fetch(self, bvid, query):
        if not re.fullmatch(r'BV[0-9A-Za-z]{10}', bvid):
            raise ValueError('Invalid BV identifier')
        data = await self.call('video', bvid)
        if not isinstance(data, dict) or not isinstance(data.get('video'), dict):
            raise SourceError('failed', 'Unexpected video detail shape.')
        doc = normalize(data['video'], query, detail=True)
        if doc is None:
            raise SourceError('failed', 'Detail response has invalid BV identifier.')
        return doc

"""Bounded public Bilibili metadata, preserving fields discarded by bili CLI.

Network budget contract: prepare_search(), search(), fetch() each make at most
one HTTP request. No auto-bootstrap, buvid activation, credential lookup, retry,
caption request or media download. The installed library is used ONLY for pure
WBI signing in a version-checked, network-disabled subprocess.
"""
import asyncio
from datetime import datetime, timezone
import html
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

import httpx
from .bilibili import SourceError
from .storage import now

BACKEND_VERSION = 'bilibili-public-raw-v1'
SIGNER_VERSION = '17.4.2'
URLS = {
    'prepare_search': 'https://api.bilibili.com/x/web-interface/nav',
    'search': 'https://api.bilibili.com/x/web-interface/wbi/search/type',
    'fetch': 'https://api.bilibili.com/x/web-interface/view',
}
OPERATION_HTTP_LIMITS = {'prepare_search': 1, 'search': 1, 'fetch': 1}
MAX_BYTES = 2_000_000
BV = re.compile(r'BV[0-9A-Za-z]{10}')

# No copied library implementation: import the installed GPL-3.0-or-later
# package's pure signing helper. This is a process dependency, not a claim
# about redistribution licensing. Library code is not vendored here.
SIGNER_SCRIPT = r'''
import hashlib, importlib.metadata, json, socket, sys
def blocked(*args, **kwargs):
    raise RuntimeError('Signer networking is disabled')
socket.socket.connect = blocked
socket.socket.connect_ex = blocked
socket.create_connection = blocked
socket.getaddrinfo = blocked
try:
    if importlib.metadata.version('bilibili-api-python') != '17.4.2':
        raise ValueError('version')
    from bilibili_api.utils.network import OE, _enc_wbi
    data = json.loads(sys.stdin.buffer.read(16385))
    combined = data['img_key'] + data['sub_key']
    mixin = ''.join(combined[index] for index in OE)[:32]
    params = _enc_wbi(data['params'], mixin)
    sys.stdout.buffer.write(json.dumps({'ok': True, 'params': params, 'version': '17.4.2'}).encode('utf-8'))
except Exception:
    sys.stdout.buffer.write(b'{"ok":false}')
    sys.exit(1)
'''


def _publication(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, str) and value.isdigit():
        value = int(value)
    if not isinstance(value, (int, float)) or not 0 < value < 253402300800:
        return None
    try:
        return datetime.fromtimestamp(value, timezone.utc).isoformat().replace('+00:00', 'Z')
    except (ValueError, OverflowError, OSError):
        return None


def _duration(value, detail):
    if detail:
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            return value, 'seconds'
        return None, 'unknown'
    if not isinstance(value, str):
        return None, 'unknown'
    match = re.fullmatch(r'(\d+):([0-5]\d)', value)
    if match:
        return int(match[1]) * 60 + int(match[2]), 'minutes:seconds'
    match = re.fullmatch(r'(\d+):([0-5]\d):([0-5]\d)', value)
    if match:
        return int(match[1]) * 3600 + int(match[2]) * 60 + int(match[3]), 'hours:minutes:seconds'
    return None, 'unknown'


def normalize(item, query='', detail=False):
    if not isinstance(item, dict) or not isinstance(item.get('bvid'), str) or not BV.fullmatch(item['bvid']):
        return None
    title = item.get('title') if isinstance(item.get('title'), str) else ''
    description = item.get('desc' if detail else 'description')
    description = description if isinstance(description, str) else ''
    owner = item.get('owner') if isinstance(item.get('owner'), dict) else {}
    author = owner.get('name') if detail else item.get('author')
    seconds, unit = _duration(item.get('duration'), detail)
    image = item.get('pic')
    thumbnail = None
    if isinstance(image, str):
        image = 'https:' + image if image.startswith('//') else image
        try:
            parsed = urlsplit(image)
            if parsed.scheme == 'https' and parsed.hostname and (parsed.hostname == 'hdslb.com' or parsed.hostname.endswith('.hdslb.com')) and not parsed.username:
                thumbnail = image
        except ValueError:
            pass
    aid = item.get('aid') if detail else item.get('aid', item.get('id'))
    return dict(document_id='bilibili:' + item['bvid'], platform='bilibili', original_id=item['bvid'],
                url='https://www.bilibili.com/video/' + item['bvid'], aid=aid if isinstance(aid, int) and not isinstance(aid, bool) else None,
                title=html.unescape(re.sub(r'<[^>]*>', '', title)), description=description,
                author=author if isinstance(author, str) else None, query=query,
                published_at=_publication(item.get('pubdate')), published_at_source='pubdate' if _publication(item.get('pubdate')) else None,
                fetched_at=now(), duration_seconds=seconds, source_duration_unit=unit,
                thumbnail_url=thumbnail, read_depth='description' if detail and description else 'metadata',
                subtitle_status='not_requested', backend_version=BACKEND_VERSION,
                raw=item.copy())


class BilibiliRaw:
    def __init__(self, *, signer_python=None, transport=None):
        self.signer_python = str(signer_python) if signer_python else None
        self._transport = transport
        self._keys = None

    @classmethod
    def from_env(cls):
        return cls(signer_python=os.environ.get('BILIBILI_RAW_PYTHON'))

    def search_ready(self):
        return self._keys is not None and self.signer_python is not None and Path(self.signer_python).is_file()

    async def _request(self, operation, params=None):
        if operation not in URLS:
            raise ValueError('Unsupported Bilibili operation')
        try:
            # Fresh client deliberately has no browser or saved-cookie state.
            async with httpx.AsyncClient(timeout=25, follow_redirects=False, transport=self._transport) as client:
                async with client.stream('GET', URLS[operation], params=params, headers={'User-Agent': 'Mozilla/5.0', 'Referer': 'https://www.bilibili.com/'}) as response:
                    data = bytearray()
                    async for chunk in response.aiter_bytes():
                        data.extend(chunk)
                        if len(data) > MAX_BYTES:
                            raise SourceError('failed', 'Bilibili response exceeded the byte limit.')
                    status = response.status_code
        except httpx.RequestError:
            raise SourceError('network_error', 'Bilibili request failed; remote outcome unknown; no retry.') from None
        if status in (412, 429):
            raise SourceError('rate_limited', 'Bilibili rate or risk control rejected the request; stop without retry.')
        if status == 401:
            raise SourceError('auth_required', 'Bilibili requires authorization; no credentials were retrieved.')
        if status != 200:
            raise SourceError('failed', f'Bilibili returned HTTP {status}; no fallback.')
        try:
            payload = json.loads(data)
        except (ValueError, UnicodeError):
            raise SourceError('failed', 'Bilibili returned invalid JSON.') from None
        if not isinstance(payload, dict) or not isinstance(payload.get('code'), int) or isinstance(payload['code'], bool):
            raise SourceError('failed', 'Bilibili returned an invalid API envelope.')
        code = payload['code']
        if code in (-412, -352):
            raise SourceError('rate_limited', 'Bilibili risk control rejected the request; no activation or retry.')
        # nav can return logged-out -101 plus public WBI image names; the
        # installed library likewise reads data without authenticating a user.
        if code == -101 and operation != 'prepare_search':
            raise SourceError('auth_required', 'Bilibili requires authorization; no credentials were retrieved.')
        if code == -403:
            raise SourceError('signature_rejected', 'Bilibili rejected the signed request; no automatic refresh or retry.')
        if code == -404:
            raise SourceError('not_found', 'Bilibili record is unavailable.')
        if code != 0 and not (operation == 'prepare_search' and code == -101):
            raise SourceError('failed', 'Bilibili API rejected the request; diagnostic payload withheld.')
        if not isinstance(payload.get('data'), dict):
            raise SourceError('failed', 'Bilibili returned missing or invalid data.')
        return payload['data']

    async def prepare_search(self):
        """ONE nav request. Caller must budget it separately; no image downloads."""
        if not self.signer_python or not Path(self.signer_python).is_file():
            raise SourceError('unconfigured', 'Configure the Python executable containing bilibili-api-python 17.4.2 before preparing search.')
        self._keys = None
        data = await self._request('prepare_search')
        images = data.get('wbi_img')
        if not isinstance(images, dict):
            raise SourceError('unconfigured', 'Bilibili public search preparation is unavailable; no login attempted.')
        keys = []
        for field in ('img_url', 'sub_url'):
            value = images.get(field)
            if not isinstance(value, str):
                raise SourceError('failed', 'Bilibili returned invalid public signing metadata.')
            try:
                name = Path(urlsplit(value).path).stem
            except ValueError:
                name = ''
            if not re.fullmatch(r'[0-9a-fA-F]{32}', name):
                raise SourceError('failed', 'Bilibili returned invalid public signing metadata.')
            keys.append(name)
        self._keys = tuple(keys)
        return {'status': 'prepared', 'http_requests': 1, 'signer_version_required': SIGNER_VERSION, 'credentials_used': False}

    async def _sign(self, params):
        if not self.search_ready():
            raise SourceError('unconfigured', 'Explicitly prepare Bilibili search first; no automatic network bootstrap.')
        body = json.dumps({'img_key': self._keys[0], 'sub_key': self._keys[1], 'params': params}).encode('utf-8')
        # No auth/proxy/PYTHONPATH environment reaches the pure helper. -I also
        # removes cwd/user-site imports; pipx's selected venv remains usable.
        helper_env = {key: value for key, value in os.environ.items() if key.upper() in {'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'SYSTEMDRIVE', 'PATH'}}
        try:
            process = await asyncio.create_subprocess_exec(self.signer_python, '-I', '-c', SIGNER_SCRIPT, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, env=helper_env)
        except OSError:
            raise SourceError('unconfigured', 'Bilibili pure-signing helper could not start.') from None
        try:
            stdout, _ = await asyncio.wait_for(process.communicate(body), 15)
        except (asyncio.TimeoutError, asyncio.CancelledError) as exc:
            if process.returncode is None:
                process.kill()
            await process.communicate()
            if isinstance(exc, asyncio.CancelledError):
                raise
            raise SourceError('unconfigured', 'Bilibili pure-signing helper timed out; no search request sent.') from None
        try:
            result = json.loads(stdout) if len(stdout) <= 16384 else None
        except (ValueError, UnicodeError):
            result = None
        if process.returncode or not isinstance(result, dict) or result.get('ok') is not True or result.get('version') != SIGNER_VERSION:
            raise SourceError('unconfigured', 'Expected pinned bilibili-api-python 17.4.2 pure signer; no search request sent.')
        signed = result.get('params')
        if not isinstance(signed, dict) or any(signed.get(key) != value for key, value in params.items()) or set(signed) != set(params) | {'wts', 'web_location', 'w_rid'} or not isinstance(signed.get('w_rid'), str) or not re.fullmatch(r'[0-9a-f]{32}', signed['w_rid']) or not isinstance(signed.get('wts'), int) or signed.get('web_location') != 1550101:
            raise SourceError('failed', 'Bilibili pure signer returned an invalid result.')
        return signed

    async def search_page(self, query, limit=2, page=1, order='totalrank'):
        """ONE search HTTP request after explicit preparation; zero auto detail calls."""
        if not isinstance(query, str) or not query.strip() or len(query) > 512:
            raise ValueError('Provide a Bilibili query of 1 to 512 characters')
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 50 or isinstance(page, bool) or not isinstance(page, int) or not 1 <= page <= 100:
            raise ValueError('Bilibili limit must be 1–50 and page 1–100')
        if order not in ('totalrank', 'pubdate'):
            raise ValueError('Supported Bilibili ordering: totalrank, pubdate')
        params = {'keyword': query, 'page': page, 'page_size': limit, 'search_type': 'video', 'duration': 0, 'order': order}
        signed = await self._sign(params)
        data = await self._request('search', signed)
        items = data.get('result')
        if not isinstance(items, list):
            raise SourceError('failed', 'Bilibili returned an invalid search result list.')
        docs = [doc for item in items[:limit] if (doc := normalize(item, query)) is not None]
        total_pages = data.get('numPages')
        next_page = page + 1 if isinstance(total_pages, int) and not isinstance(total_pages, bool) and page < min(total_pages, 100) else None
        return {'documents': docs, 'page': page, 'next_page': next_page, 'http_requests': 1}

    async def search(self, query, limit=2, page=1, order='totalrank'):
        return (await self.search_page(query, limit, page, order))['documents']

    async def fetch(self, bvid, query=''):
        """ONE unsigned public view request; no signing/bootstrap dependency."""
        if not isinstance(bvid, str) or not BV.fullmatch(bvid):
            raise ValueError('Invalid BV identifier')
        data = await self._request('fetch', {'bvid': bvid})
        doc = normalize(data, query, detail=True)
        if doc is None or doc['original_id'] != bvid:
            raise SourceError('failed', 'Bilibili returned an invalid or mismatched video identifier.')
        return doc

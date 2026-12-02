"""Bounded optional social tools; credentials and library logs stay in an owned child.

Pinned APIs: twscrape 0.21.1; yt-dlp 2026.11.23.
https://github.com/vladkens/twscrape/blob/main/twscrape/api.py
https://github.com/yt-dlp/yt-dlp#embedding-yt-dlp
No shell, automatic login, browser profile scanning, telemetry, media
download, subtitle/comment extraction, or default proxy/config discovery.
"""
import asyncio
import importlib.metadata
import json
import os
import re
import sqlite3
import subprocess
import sys
from contextlib import closing, redirect_stdout, redirect_stderr
from pathlib import Path
from urllib.parse import urlsplit

from .bilibili import SourceError

PINS = {'twscrape': '0.21.1', 'yt-dlp': '2026.11.23'}
ACCOUNTING = 'tool_operation_internal_http_unknown'
ROOT = Path(__file__).resolve().parents[1]


def dependency_ready(package):
    try:
        return importlib.metadata.version(package) == PINS[package]
    except importlib.metadata.PackageNotFoundError:
        return False


def configured_proxy(platform):
    value = os.environ.get('RESEARCH_' + platform.upper() + '_PROXY', '').strip()
    if not value:
        return None
    parsed = urlsplit(value)
    import ipaddress
    try:
        valid = (parsed.scheme == 'http' and ipaddress.ip_address(parsed.hostname).is_loopback
                 and parsed.port and not parsed.username and not parsed.password
                 and parsed.path in ('', '/') and not parsed.query and not parsed.fragment)
    except (ValueError, TypeError):
        valid = False
    if not valid:
        raise SourceError('unconfigured', 'Social proxy must be an explicitly selected credential-free HTTP loopback endpoint.')
    return value


def x_database():
    value = os.environ.get('RESEARCH_X_ACCOUNTS_DB', '').strip()
    path = Path(value)
    if not value or not path.is_absolute() or not path.is_file():
        raise SourceError('unconfigured', 'Select an existing local twscrape account database explicitly.')
    # Read only the selected database; do not discover accounts or expose cookies.
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=1)) as db:
            active = db.execute('SELECT 1 FROM accounts WHERE active=1 LIMIT 1').fetchone()
        if not active:
            raise ValueError()
    except (sqlite3.Error, ValueError):
        raise SourceError('unconfigured', 'The selected X account database has no active authorized session.') from None
    return str(path.resolve())


def safe_text(value, limit):
    return value[:limit] if isinstance(value, str) else ''


def failure_status(exc):
    if isinstance(exc, SourceError):
        return exc.status
    value = str(exc).lower()  # classify locally; never return the raw library error
    if '429' in value or 'rate limit' in value or 'too many requests' in value:
        return 'rate_limited'
    if any(word in value for word in ('sign in', 'login', '401', '403', 'authentication', 'no account')):
        return 'unconfigured'
    if any(word in value for word in ('timed out', 'timeout', 'connection', 'network', 'dns')):
        return 'network_error'
    if any(word in value for word in ('not available', 'unavailable', 'removed', 'private video', '404')):
        return 'no_content'
    return 'failed'


async def run_social_tool(payload, timeout=60):
    """Child receives input only after job ownership is established."""
    process, job = None, None
    env = {key: value for key, value in os.environ.items() if key.upper() in {
        'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'PATH', 'USERPROFILE', 'LOCALAPPDATA', 'APPDATA', 'SYSTEMDRIVE',
    }}
    env.update(PYTHONUTF8='1', PYTHONIOENCODING='utf-8', TWS_TELEMETRY='0', DO_NOT_TRACK='1')
    try:
        kwargs = {'creationflags': subprocess.CREATE_NO_WINDOW} if os.name == 'nt' else {}
        process = await asyncio.create_subprocess_exec(sys.executable, '-m', 'research_service.native_social_tools',
            cwd=str(ROOT), env=env, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, **kwargs)
        if os.name == 'nt':
            from .owned_job import OwnedJob
            job = OwnedJob()
            job.attach(process)
        async with asyncio.timeout(timeout):
            process.stdin.write(json.dumps(payload, ensure_ascii=False).encode() + b'\n')
            await process.stdin.drain()
            process.stdin.close()
            body = bytearray()
            while chunk := await process.stdout.read(65536):
                body.extend(chunk)
                if len(body) > 1_000_000:
                    raise SourceError('failed', 'Social metadata exceeds its bounded response size.')
            await process.wait()
        result = json.loads(body)
        if process.returncode != 0 or not isinstance(result, dict):
            raise SourceError('failed', 'Social metadata tool did not complete.')
        if not result.get('ok'):
            status = result.get('status')
            if status not in ('unconfigured', 'rate_limited', 'blocked', 'network_error', 'no_content', 'failed'):
                status = 'failed'
            raise SourceError(status, 'Social metadata request did not complete; no login, retry or paid fallback.')
        if not isinstance(result.get('result'), (list, dict)):
            raise SourceError('failed', 'Social metadata has an invalid result shape.')
        return result['result']
    except asyncio.CancelledError:
        raise
    except TimeoutError:
        raise SourceError('network_error', 'Social metadata operation timed out; no automatic replay.') from None
    except SourceError:
        raise
    except Exception:
        raise SourceError('failed', 'Social metadata tool failed; diagnostic details withheld.') from None
    finally:
        if job:
            job.close()
        if process and process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            await process.wait()


def youtube_options(proxy=None):
    return {
        'quiet': True, 'no_warnings': True, 'noprogress': True,
        'skip_download': True, 'simulate': True, 'noplaylist': True,
        'writesubtitles': False, 'writeautomaticsub': False, 'writeinfojson': False,
        'writethumbnail': False, 'getcomments': False, 'postprocessors': [],
        'cookiefile': None, 'cookiesfrombrowser': None, 'usenetrc': False,
        'cachedir': False, 'proxy': proxy or '', 'geo_bypass': False,
        'retries': 0, 'extractor_retries': 0, 'fragment_retries': 0, 'file_access_retries': 0,
        'socket_timeout': 15, 'playlistend': 5, 'lazy_playlist': True,
        'js_runtimes': {}, 'remote_components': [],
        'extractor_args': {'youtube': {'skip': ['hls', 'dash', 'translated_subs'], 'player_skip': ['js', 'configs'], 'player_client': ['web'], 'max_comments': ['0']}},
    }


def _video_record(info):
    if not isinstance(info, dict) or not re.fullmatch(r'[A-Za-z0-9_-]{11}', str(info.get('id', ''))):
        raise SourceError('failed', 'YouTube returned an invalid video identity.')
    identity = info['id']
    # Return only basic metadata. Never pass formats, subtitle URLs, comments or cookies upstream.
    thumbnail = info.get('thumbnail')
    if not thumbnail:
        thumbnail = next((item.get('url') for item in reversed(info.get('thumbnails') or []) if isinstance(item, dict)), None)
    try:
        parsed = urlsplit(thumbnail or '')
        if parsed.scheme != 'https' or parsed.hostname not in ('i.ytimg.com', 'i9.ytimg.com', 'img.youtube.com') or parsed.username or parsed.password:
            thumbnail = None
    except ValueError:
        thumbnail = None
    return {'id': identity, 'url': 'https://www.youtube.com/watch?v=' + identity,
            'title': safe_text(info.get('title'), 1000), 'description': safe_text(info.get('description'), 30000),
            'description_characters': len(info['description']) if isinstance(info.get('description'), str) else 0,
            'author': safe_text(info.get('channel') or info.get('uploader'), 300),
            'upload_date': info.get('upload_date') if isinstance(info.get('upload_date'), str) and re.fullmatch(r'\d{8}', info['upload_date']) else None,
            'thumbnail_url': thumbnail, 'duration_seconds': info.get('duration') if type(info.get('duration')) in (int, float) and 0 <= info['duration'] <= 864000 else None}


def run_youtube(payload, ydl_factory=None):
    query, limit = payload.get('query'), payload.get('limit')
    if (payload.get('operation') != 'search' or not isinstance(query, str) or not query.strip()
            or len(query) > 500 or type(limit) is not int or not 1 <= limit <= 5):
        raise SourceError('failed', 'Invalid YouTube search request.')
    if ydl_factory is None:
        if not dependency_ready('yt-dlp'):
            raise SourceError('unconfigured', 'Install the pinned local yt-dlp optional dependency.')
        import yt_dlp
        from yt_dlp.globals import plugin_dirs
        plugin_dirs.value = []  # child-local; no user plugin discovery or execution
        ydl_factory = yt_dlp.YoutubeDL
    options = youtube_options(payload.get('proxy'))
    options.update(extract_flat=True, playlistend=limit)
    with ydl_factory(options) as ydl:
        info = ydl.extract_info(f'ytsearch{limit}:{query}', download=False, process=False)
        entries = info.get('entries') if isinstance(info, dict) else None
        if entries is None:
            raise SourceError('failed', 'YouTube search did not return a result list.')
        import itertools
        return [_video_record(item) for item in itertools.islice(entries, limit) if item]


async def read_youtube_description(payload, transport=None):
    from .youtube_public import YouTubePublic
    adapter = YouTubePublic(proxy_url=payload.get('proxy'), transport=transport)
    try:
        details = await adapter.watch_metadata(payload.get('id'))
    except SourceError as exc:
        status = {'auth_required': 'blocked', 'challenge_required': 'blocked', 'not_found': 'no_content',
                  'timeout': 'network_error', 'unavailable': 'failed'}.get(exc.status, exc.status)
        if status == exc.status:
            raise
        raise SourceError(status, 'YouTube watch metadata request did not complete.') from None
    return _video_record(details)


class _XHTTP:
    """Single-attempt HTTP for twscrape signing resources and one GQL response."""
    def __init__(self, account, proxy=None, transport=None):
        import httpx
        cookies = httpx.Cookies()
        for key in ('auth_token', 'ct0'):
            cookies.set(key, account.cookies[key], domain='.x.com', path='/')
        self.http = httpx.AsyncClient(cookies=cookies, timeout=15, follow_redirects=False,
            trust_env=False, proxy=proxy, transport=transport)
        self.account = account
        self.count = 0
        self.bytes = 0
        self.failure = None

    async def get(self, url, **kwargs):
        import httpx
        from twscrape.account import TOKEN
        from twscrape.http import Response
        parsed = urlsplit(url)
        if (parsed.scheme != 'https' or parsed.hostname not in ('x.com', 'abs.twimg.com')
                or parsed.username or parsed.password or parsed.port not in (None, 443) or parsed.fragment):
            raise SourceError('blocked', 'X signing resource is outside the fixed public hosts.')
        if self.failure:
            raise self.failure
        self.count += 1
        if self.count > 16:
            raise SourceError('blocked', 'X signing resource request bound reached.')
        headers = {'User-Agent': 'Mozilla/5.0', 'Accept': '*/*'}
        if parsed.hostname == 'x.com' and parsed.path.startswith('/i/api/graphql/'):
            headers.update(authorization=TOKEN, **{'x-csrf-token': self.account.cookies['ct0'], 'x-twitter-active-user': 'yes', 'x-twitter-client-language': 'en'})
        headers.update(kwargs.pop('headers', {}))
        try:
            async with self.http.stream('GET', url, headers=headers, **kwargs) as raw:
                if raw.status_code == 429:
                    raise SourceError('rate_limited', 'X rate limit reached; no account rotation or retry.')
                if raw.status_code in (401, 403):
                    raise SourceError('unconfigured', 'X session was rejected; login is never refreshed automatically.')
                if 300 <= raw.status_code < 400:
                    raise SourceError('blocked', 'X redirect was not followed.')
                if raw.status_code != 200:
                    raise SourceError('no_content' if raw.status_code == 404 else 'failed', 'X response was not accepted; no retry.')
                body = bytearray()
                async for chunk in raw.aiter_bytes():
                    body.extend(chunk)
                    self.bytes += len(chunk)
                    if len(body) > 2_000_000 or self.bytes > 8_000_000:
                        raise SourceError('blocked', 'X response size bound reached.')
                # aiter_bytes already decoded Content-Encoding; do not decode twice.
                decoded_headers = {key: value for key, value in raw.headers.items()
                                   if key.lower() not in ('content-encoding', 'content-length')}
                return Response(httpx.Response(raw.status_code, headers=decoded_headers, content=bytes(body), request=raw.request))
        except httpx.RequestError:
            self.failure = SourceError('network_error', 'X request failed; no retry.')
            raise self.failure from None
        except SourceError as exc:
            self.failure = exc
            raise

    async def post(self, *args, **kwargs):
        raise SourceError('blocked', 'X login/migration writes are disabled.')

    async def aclose(self):
        await self.http.aclose()


async def run_x(payload):
    if not dependency_ready('twscrape'):
        raise SourceError('unconfigured', 'Install the pinned local twscrape optional dependency.')
    from twscrape import API, AccountsPool
    from twscrape.account import has_required_cookies
    from twscrape.api import GQL_FEATURES, GQL_URL
    from twscrape.models import Tweet, to_old_rep
    from twscrape.utils import encode_params
    from twscrape.xclid import XClIdGen, load_keys
    from bs4 import BeautifulSoup

    # Avoid QueueClient: its default account rotation, request retries and telemetry
    # are not part of this explicitly bounded adapter. Reuse raw API/query/parser.
    query = payload.get('query', '')
    operation = payload.get('operation')
    if operation == 'search':
        if not isinstance(query, str) or not query.strip() or len(query) > 500 or type(payload.get('limit')) is not int or not 1 <= payload['limit'] <= 5:
            raise SourceError('failed', 'Invalid X search request.')
        queue = 'SearchTimeline'
    elif operation == 'fetch' and re.fullmatch(r'[0-9]{1,25}', str(payload.get('id', ''))):
        queue = 'TweetDetail'
    else:
        raise SourceError('failed', 'Invalid X operation.')
    database = payload.get('accounts_db')
    entered_session = payload.get('cookies')
    if entered_session:
        from types import SimpleNamespace
        if not isinstance(entered_session, dict) or set(entered_session) != {'auth_token', 'ct0'}:
            raise SourceError('unconfigured', 'Invalid explicitly provided X session.')
        account = SimpleNamespace(cookies=entered_session)
        pool = AccountsPool(':memory:')
    else:
        if not isinstance(database, str) or not Path(database).is_absolute() or not Path(database).is_file():
            raise SourceError('unconfigured', 'An explicit existing X database is required.')
        pool = AccountsPool(database, raise_when_no_account=True, wait_timeout=0)
        account = await pool.get_for_queue(queue)
        if account is None:
            status = 'rate_limited' if await pool.next_available_at(queue) else 'unconfigured'
            raise SourceError(status, 'No authorized X account is currently available; no waiting or login.')
    client = None
    requests = 0
    blocked_until = None
    try:
        if not has_required_cookies(account.cookies):
            raise SourceError('unconfigured', 'Selected X account needs a manually authorized session.')
        client = _XHTTP(account, payload.get('proxy'))
        page = await client.get('https://x.com/tesla')
        try:
            keys, animation = await load_keys(BeautifulSoup(page.text, 'html.parser'), client)
        except Exception:
            if client.failure:
                raise client.failure
            raise SourceError('blocked', 'X signing resources changed or require login; no refresh or fallback.') from None
        signer = XClIdGen(keys, animation)

        class BoundedAPI(API):
            async def _gql_item(self, op, kv, ft=None, toggles=None):
                nonlocal requests
                if requests:
                    raise SourceError('blocked', 'Only one X GraphQL page per tool operation is allowed.')
                requests += 1
                url = GQL_URL + '/' + op
                params = {'variables': kv, 'features': {**GQL_FEATURES, **(ft or {})}}
                if toggles:
                    params['fieldToggles'] = toggles
                response = await client.get(url, params=encode_params(params), headers={'x-client-transaction-id': signer.calc('GET', urlsplit(url).path)})
                body = response.json()
                codes = {item.get('code') for item in body.get('errors', []) if isinstance(item, dict)}
                if 88 in codes:
                    raise SourceError('rate_limited', 'X rate limit reached; no retry.')
                if codes & {32, 64, 326}:
                    raise SourceError('unconfigured', 'X session was rejected; no automatic login.')
                if body.get('errors') and not body.get('data'):
                    raise SourceError('failed', 'X returned a query error; no feature repair or retry.')
                return response

            async def _gql_items(self, op, kv, ft=None, limit=-1, cursor_type='Bottom', toggles=None):
                yield await self._gql_item(op, kv, ft, toggles)  # no cursor pagination

        api = BoundedAPI(pool=pool)
        if operation == 'search':
            generator = api.search_raw(query, limit=payload['limit'], kv={'count': payload['limit']})
            try:
                response = await anext(generator)
            finally:
                await generator.aclose()
        else:
            response = await api.tweet_details_raw(int(payload['id']))
        # Use pure twscrape parsing, bypass _parse_items/parse_tweet dump-on-error.
        parsed = to_old_rep(response.json())
        rows = []
        for identity, data in parsed['tweets'].items():
            if operation == 'fetch' and identity != payload['id']:
                continue
            if identity in parsed.get('retweeted_ids', set()) or identity in parsed.get('quoted_ids', set()):
                continue
            tweet = Tweet.parse(data, parsed)
            rows.append({'id': str(tweet.id), 'url': tweet.url, 'text': safe_text(tweet.rawContent, 30000),
                         'text_characters': len(tweet.rawContent), 'author': safe_text(tweet.user.username, 100),
                         'published_at': tweet.date.isoformat() if tweet.date else None})
            if len(rows) >= payload.get('limit', 1):
                break
        if operation == 'fetch':
            if not rows:
                raise SourceError('no_content', 'Requested X post was not available in the response.')
            return rows[0]
        return rows
    except SourceError as exc:
        if exc.status == 'rate_limited':
            import time
            blocked_until = int(time.time()) + 900
        raise
    finally:
        if client:
            await client.aclose()
        try:
            if not entered_session:
                if blocked_until:
                    await asyncio.wait_for(pool.lock_until(account.username, queue, blocked_until, requests), 3)
                else:
                    await asyncio.wait_for(pool.unlock(account.username, queue, requests), 3)
        except Exception:
            pass  # Do not disclose account names/database errors; existing lock expires.


def main():
    output = sys.stdout
    try:
        payload = json.loads(sys.stdin.readline(32768))
        # Libraries may print URLs/account details; never relay raw stderr to the host.
        with open(os.devnull, 'w', encoding='utf-8') as sink, redirect_stdout(sink), redirect_stderr(sink):
            if payload.get('platform') == 'youtube':
                if payload.get('operation') == 'fetch':
                    result = asyncio.run(read_youtube_description(payload))
                else:
                    result = run_youtube(payload)
            elif payload.get('platform') == 'x':
                result = asyncio.run(run_x(payload))
            else:
                raise SourceError('failed', 'Unknown social tool.')
        data = {'ok': True, 'result': result}
    except Exception as exc:
        data = {'ok': False, 'status': failure_status(exc)}
    output.write(json.dumps(data, ensure_ascii=False) + '\n')
    output.flush()


if __name__ == '__main__':
    main()

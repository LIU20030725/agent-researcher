"""Optional social adapters, actual pinned parsers/config; all network/tool boundaries fake."""
import asyncio
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from offline_transport_guard import deny_external_network
from research_service.bilibili import SourceError
from research_service import native_social_tools as tools
from research_service.native_x import NativeX, configuration_status as x_status
from research_service.native_youtube import NativeYouTube, configuration_status as youtube_status


async def rejects(awaitable, status):
    try:
        await awaitable
    except SourceError as error:
        assert error.status == status, (error.status, error.message)
        return
    raise AssertionError('Expected controlled source error: ' + status)


async def verify(database):
    checks = []
    with patch.dict(os.environ, {'RESEARCH_X_ACCOUNTS_DB': '', 'RESEARCH_X_PROXY': '', 'RESEARCH_YOUTUBE_PROXY': ''}):
        assert x_status()['status'] == 'unconfigured'
        assert youtube_status()['status'] == 'unverified'
        await rejects(NativeX().search('fixture'), 'unconfigured')
    with patch.dict(os.environ, {'RESEARCH_X_ACCOUNTS_DB': str(database), 'RESEARCH_X_PROXY': '', 'RESEARCH_YOUTUBE_PROXY': ''}):
        x_calls, youtube_calls = [], []
        tweet = {'id': '12345', 'url': 'https://x.com/fixture/status/12345', 'text': 'Synthetic post text', 'text_characters': 19, 'author': 'fixture', 'published_at': '2026-01-01T00:00:00+00:00'}
        video = {'id': 'AbCdEf12345', 'url': 'https://www.youtube.com/watch?v=AbCdEf12345', 'title': 'Synthetic video', 'description': 'Basic video description', 'description_characters': 23, 'author': 'Fixture', 'upload_date': '20250102', 'duration_seconds': 42, 'thumbnail_url': 'https://i.ytimg.com/vi/AbCdEf12345/default.jpg'}

        async def x_runner(payload):
            x_calls.append(payload)
            return [tweet] if payload['operation'] == 'search' else tweet

        async def youtube_runner(payload):
            youtube_calls.append(payload)
            return [video] if payload['operation'] == 'search' else video

        for adapter, calls, scope in ((NativeX(x_runner), x_calls, 'post_text'), (NativeYouTube(youtube_runner), youtube_calls, 'description')):
            rows = await adapter.search('fixture', 1)
            assert len(rows) == 1 and rows[0]['read_depth'] == 'metadata' and 'content' not in rows[0]
            document = await adapter.fetch(rows[0]['original_id'], 'fixture')
            assert document['read_depth'] == scope and document['content']
            assert document['request_accounting'] == tools.ACCOUNTING
            await rejects(adapter.fetch(rows[0]['original_id'], 'other query'), 'failed')
            await rejects(adapter.fetch('https://evil.invalid/', 'fixture'), 'failed')
            assert len(calls) == 2
            if scope == 'description':
                assert document['content_kind'] == 'video_metadata' and document['video_content_read'] is False and document['transcript_read'] is False
                assert document['published_at'] == '2025-01-02'
        assert x_status()['status'] == 'unverified'
        assert str(database) not in json.dumps(x_status())
        checks.append('explicit X configuration, strict search/read identity binding, honest post/video metadata scope')

        import yt_dlp
        ydl_calls = []

        def fake_extract(self, target, download=True, process=True, **kwargs):
            ydl_calls.append(target)
            params = self.params
            assert download is False and process is False
            assert params['skip_download'] is True and params['simulate'] is True
            assert all(params[key] is False for key in ('getcomments', 'writesubtitles', 'writeautomaticsub', 'usenetrc'))
            assert params['cookiesfrombrowser'] is None and params['cookiefile'] is None
            assert params['retries'] == params['extractor_retries'] == 0
            assert params['remote_components'] == set() and params['js_runtimes'] == {}
            assert params['cachedir'] is False and params['proxy'] == ''
            info = {'id': video['id'], 'title': video['title'], 'description': video['description'], 'upload_date': video['upload_date'],
                    'channel': 'Fixture', 'thumbnail': video['thumbnail_url'], 'duration': 42,
                    'subtitles': {'en': [{'url': 'https://secret.invalid/subtitles'}]}, 'formats': [{'url': 'https://secret.invalid/video'}], 'cookies': 'COOKIE_SECRET_SENTINEL', 'comments': [{'text': 'not requested'}]}
            return {'entries': iter([info])} if target.startswith('ytsearch') else info

        with patch.object(yt_dlp.YoutubeDL, 'extract_info', fake_extract), patch('subprocess.Popen', side_effect=AssertionError('metadata fixture must not launch FFmpeg or JS runtime')):
            search = tools.run_youtube({'operation': 'search', 'query': 'fixture --write-subs', 'limit': 1})
        assert ydl_calls == ['ytsearch1:fixture --write-subs']
        assert search[0]['id'] == video['id']
        assert all(marker not in json.dumps(search) for marker in ('COOKIE_SECRET', 'subtitles', 'formats', 'comments', 'secret.invalid'))
        assert tools.failure_status(Exception('HTTP Error 429: too many requests')) == 'rate_limited'
        assert tools.failure_status(Exception('Sign in to confirm')) == 'unconfigured'
        checks.append('actual yt-dlp initialization uses metadata-only options and strips formats/captions/comments/credentials')

        player = {
            'playabilityStatus': {'status': 'OK'},
            'videoDetails': {'videoId': video['id'], 'title': video['title'], 'author': video['author'],
                             'shortDescription': video['description'], 'lengthSeconds': '42',
                             'thumbnail': {'thumbnails': [{'url': video['thumbnail_url']}]}},
            'microformat': {'playerMicroformatRenderer': {'uploadDate': '2025-01-02'}},
            'streamingData': {'formats': [{'url': 'https://secret.invalid/media'}]},
        }
        watch_requests = []

        def watch_response(request):
            watch_requests.append(request)
            assert request.method == 'GET' and str(request.url) == video['url']
            assert 'cookie' not in request.headers and 'authorization' not in request.headers
            return httpx.Response(200, headers={'content-type': 'text/html; charset=utf-8'},
                                  text='<script>var ytInitialPlayerResponse = ' + json.dumps(player) + ';</script>')

        transport = httpx.MockTransport(watch_response)
        fetch = {'operation': 'fetch', 'id': video['id']}
        detail = await tools.read_youtube_description(fetch, transport)
        assert len(watch_requests) == 1
        assert detail['id'] == video['id'] and detail['description'] == video['description']
        assert detail['duration_seconds'] == 42 and detail['upload_date'] == video['upload_date']
        assert 'secret.invalid' not in json.dumps(detail)
        player['videoDetails']['videoId'] = 'abcdefghijk'
        await rejects(tools.read_youtube_description(fetch, transport), 'failed')
        player['videoDetails']['videoId'] = video['id']
        player['playabilityStatus']['status'] = 'LOGIN_REQUIRED'
        await rejects(tools.read_youtube_description(fetch, transport), 'blocked')
        player['playabilityStatus']['status'] = 'OK'
        player['videoDetails']['shortDescription'] = ' '
        await rejects(tools.read_youtube_description(fetch, transport), 'no_content')
        assert len(watch_requests) == 4
        checks.append('public watch description uses one exact video GET and rejects gated, mismatched or blank metadata')

        # Real twscrape raw API and Tweet parser, with only signing/network/account boundaries replaced.
        import twscrape
        import twscrape.xclid
        raw = {'data': {'item': {'__typename': 'Tweet', 'rest_id': '12345', 'legacy': {
            'id_str': '12345', 'user_id_str': '99', 'created_at': 'Thu Jan 01 00:00:00 +0000 2026', 'lang': 'en',
            'full_text': 'Synthetic parsed post', 'reply_count': 0, 'retweet_count': 0, 'favorite_count': 0,
            'quote_count': 0, 'conversation_id_str': '12345', 'entities': {}},
            'core': {'user_results': {'result': {'__typename': 'User', 'rest_id': '99', 'core': {'screen_name': 'fixture', 'name': 'Fixture'}}}}}}}
        pool_calls, x_http_calls = [], []

        class Pool:
            def __init__(self, path, **kwargs):
                if path == ':memory:':
                    assert not kwargs
                else:
                    assert path == str(database) and kwargs == {'raise_when_no_account': True, 'wait_timeout': 0}

            async def get_for_queue(self, queue):
                pool_calls.append(('acquire', queue))
                return SimpleNamespace(username='fixture-account', cookies={'auth_token': 'AUTH_SECRET_SENTINEL', 'ct0': 'CSRF_SECRET_SENTINEL'})

            async def unlock(self, username, queue, count):
                pool_calls.append(('unlock', queue, count))

            async def lock_until(self, *args):
                pool_calls.append(('rate_lock',))

        class XHTTP:
            failure = None

            def __init__(self, account, proxy):
                assert account.cookies['auth_token'] == 'AUTH_SECRET_SENTINEL' and proxy is None

            async def get(self, url, **kwargs):
                x_http_calls.append((url, kwargs))
                return SimpleNamespace(text='<html></html>', json=lambda: raw)

            async def aclose(self):
                pass

        async def signing(soup, client):
            return list(range(16)), 'fixture-animation'

        with patch.object(twscrape, 'AccountsPool', Pool), patch.object(tools, '_XHTTP', XHTTP), patch.object(twscrape.xclid, 'load_keys', signing), patch('twscrape.telemetry.capture', side_effect=AssertionError('telemetry forbidden')):
            search = await tools.run_x({'operation': 'search', 'query': 'fixture', 'limit': 1, 'accounts_db': str(database)})
            detail = await tools.run_x({'operation': 'fetch', 'id': '12345', 'accounts_db': str(database)})
            pasted = await tools.run_x({'operation': 'search', 'query': 'fixture', 'limit': 1,
                                        'cookies': {'auth_token': 'AUTH_SECRET_SENTINEL', 'ct0': 'CSRF_SECRET_SENTINEL'}})
        assert search[0]['text'] == detail['text'] == 'Synthetic parsed post'
        assert search[0]['url'] == tweet['url'] and detail['author'] == 'fixture'
        assert pasted == search
        assert len(x_http_calls) == 6 and sum('/i/api/graphql/' in url for url, _ in x_http_calls) == 3
        assert sum(item[0] == 'acquire' for item in pool_calls) == 2
        assert 'SECRET_SENTINEL' not in json.dumps([search, detail, pasted])
        checks.append('real twscrape raw query/parser follows one GQL page without login rotation or leaked session data')

        network_requests = []

        async def transport(request):
            network_requests.append(request)
            if request.url.host == 'abs.twimg.com':
                assert 'cookie' not in request.headers and 'authorization' not in request.headers and 'x-csrf-token' not in request.headers
            return httpx.Response(429 if request.url.path.endswith('/limited') else 200, text='fixture')

        account = SimpleNamespace(cookies={'auth_token': 'AUTH_SECRET_SENTINEL', 'ct0': 'CSRF_SECRET_SENTINEL'})
        safe = tools._XHTTP(account, transport=httpx.MockTransport(transport))
        try:
            await safe.get('https://abs.twimg.com/responsive-web/client-web/fixture.js')
            await rejects(safe.get('https://evil.invalid/steal'), 'blocked')
            await rejects(safe.get('https://x.com/limited'), 'rate_limited')
            await rejects(safe.get('https://x.com/another'), 'rate_limited')
            assert len(network_requests) == 2
            await rejects(safe.post('https://x.com/x/migrate'), 'blocked')
        finally:
            await safe.aclose()
        checks.append('X HTTP guards fixed hosts, no credential transmission to assets, no retries after rate limit or writes')
        # Actual owned child protocol, invalid operation exits before any library/network work.
        await rejects(tools.run_social_tool({'platform': 'invalid-fixture', 'secret': 'SECRET_SENTINEL'}), 'failed')
        checks.append('actual owned child returns only controlled error for invalid protocol without source dispatch')
    return checks


def main():
    attempts = []
    with tempfile.TemporaryDirectory(prefix='native-social-fixture-') as temporary, deny_external_network(attempts):
        database = Path(temporary) / 'explicit-fixture.sqlite'
        with sqlite3.connect(database) as db:
            db.execute('CREATE TABLE accounts(active INTEGER)')
            db.execute('INSERT INTO accounts VALUES (1)')
        db.close()
        checks = asyncio.run(verify(database))
        assert not attempts
    print(json.dumps({'scope': 'actual pinned library configuration/raw parser; mocked external tool/network/account boundaries; no live platform authentication', 'passed': checks, 'network_attempts': attempts}, indent=2))


if __name__ == '__main__':
    main()

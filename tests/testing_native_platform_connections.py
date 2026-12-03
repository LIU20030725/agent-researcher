"""Offline platform route, lifecycle and worker-binding regression tests."""
import asyncio
import base64
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi import FastAPI
import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from offline_transport_guard import deny_external_network
from research_service.bilibili import SourceError
from research_service import native_douyin_connection as douyin_connection
from research_service.native_douyin_browser import _browser_command, run_search
from research_service.native_platform_checks import MEDIA_SEARCH_PROBE_VERSION
from research_service.native_platform_connections import ConnectionError
from research_service.native_platform_config import use_platform_configurations
from research_service.native_mediacrawler import configuration as media_configuration
from research_service.native_platform_routes import platform_router
from research_service.native_platforms import platform_status
from research_service.native_patents import NativeGooglePatents
from research_service.native_github_content import configuration_status as github_status
from research_service.native_research import NativePlan, NativeResearch, NativeStart
from research_service.native_ui_api import validate_ui_request
from research_service.storage import Store, now
from testing_native_patents import HTML, SEARCH, XML


class Connections(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.env = patch.dict(os.environ, {key: '' for key in (
            'RESEARCH_GITHUB_TOKEN_FILE', 'RESEARCH_DOUYIN_OFFICIAL_CONFIG', 'RESEARCH_EPO_OPS_CONFIG',
            'RESEARCH_MEDIACRAWLER_CONFIG', 'RESEARCH_X_ACCOUNTS_DB', 'RESEARCH_X_PROXY',
            'PATENTS_PUBLIC_ENABLED', 'PATENTS_PUBLIC_PROXY',
        )} | {'RESEARCH_DB': str(self.root / 'native.sqlite')})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.attempts = []
        guard = deny_external_network(self.attempts)
        guard.__enter__()
        self.addCleanup(guard.__exit__, None, None, None)
        self.native = NativeResearch(Store(str(self.root / 'native.sqlite')))
        self.manager = self.native.platform_connections
        app = FastAPI()
        app.include_router(platform_router(self.native))
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://testserver/api/native/platforms/')

    async def asyncTearDown(self):
        await self.manager.close()
        await self.client.aclose()
        self.native.store.db.close()
        self.assertFalse(self.attempts)

    async def _run_check(self, platform, version):
        response = await self.client.post(f'{platform}/checks', json={'version': version, 'confirmed': True})
        self.assertEqual(response.status_code, 202, response.text)
        check_id = response.json()['id']
        worker = self.manager.workers.get((platform, check_id))
        if worker:
            await worker
        return (await self.client.get(f'{platform}/checks/{check_id}')).json()

    @unittest.skipUnless(sys.platform == 'win32', 'Windows DPAPI')
    async def test_x_and_zhihu_manual_sessions_restore_from_disk(self):
        headers = {'X-Research-Local-Authorization': '1'}
        x_cookies = {'auth_token': 'fixture-x-token', 'ct0': 'fixture-x-csrf'}
        zhihu_cookies = {'z_c0': 'fixture-zhihu-token', 'd_c0': 'fixture-zhihu-device'}
        runtime = {'python': 'fixture-python', 'checkout': 'fixture-checkout', 'commit': 'a' * 40}

        async def verify_zhihu(payload):
            self.assertEqual(payload['platform'], 'zhihu')
            self.assertEqual(payload['configuration']['session_state']['cookies'], zhihu_cookies)
            return True

        async def search_x(payload):
            self.assertEqual(payload['cookies'], x_cookies)
            self.assertEqual(payload['limit'], 1)
            self.assertNotIn('accounts_db', payload)
            return [{'id': '123', 'url': 'https://x.com/nasa/status/123', 'text': 'Fixture'}]

        with patch('research_service.native_mediacrawler.runtime_configuration', return_value=(runtime, None)), \
             patch('research_service.native_mediacrawler.run_mediacrawler', side_effect=verify_zhihu), \
             patch('research_service.native_x.dependency_ready', return_value=True), \
             patch('research_service.native_x.run_social_tool', side_effect=search_x):
            x = await self.client.post('x/credentials', json={'version': 0, 'fields': x_cookies}, headers=headers)
            self.assertEqual(x.status_code, 200, x.text)
            check = await self._run_check('x', 1)
            self.assertEqual(check['authorization_state'], 'authorized')
            zhihu = await self.client.post('zhihu/session-import', headers=headers, json={
                'version': 0, 'session': {'cookies': zhihu_cookies}, 'verify_first': True})
            self.assertEqual(zhihu.status_code, 200, zhihu.text)
            with self.assertRaises(ValueError):
                validate_ui_request('POST', '/api/native/platforms/x/credentials', {})

            reopened = NativeResearch(Store(self.native.store.path))
            try:
                for platform in ('x', 'zhihu'):
                    detail = reopened.platform_connections.detail(platform)
                    self.assertEqual(detail['connection']['version'], 1)
                    self.assertEqual(detail['platform']['authorization_state'], 'authorized')
                    self.assertNotIn('fixture-', json.dumps(detail))
                self.assertNotIn('fixture-', '\n'.join(reopened.store.db.iterdump()))
            finally:
                reopened.store.db.close()

    async def test_public_settings_and_probe_persist_without_secrets(self):
        calls = []

        def handler(request):
            calls.append(request.url.host)
            self.assertNotIn('authorization', request.headers)
            return httpx.Response(200, json=SEARCH) if request.url.path == '/xhr/query' else httpx.Response(200, content=HTML)

        self.manager.transport = httpx.MockTransport(handler)
        self.assertEqual(self.manager.detail('google_patents')['platform']['configuration_state'], 'unconfigured')
        refused = await self.client.post('google_patents/checks', json={'version': 0, 'confirmed': False})
        self.assertEqual(refused.status_code, 400)
        rejected = await self.client.post('google_patents/connection', json={'version': 0, 'token': 'sensitive-request-sentinel'})
        self.assertEqual(rejected.status_code, 400)
        self.assertNotIn('sensitive-request-sentinel', rejected.text)
        saved = (await self.client.post('google_patents/connection', json={'version': 0})).json()
        self.assertEqual(saved['connection']['version'], 1)
        self.assertEqual(saved['platform']['check_state'], 'unverified')
        self.assertFalse(calls)
        check = await self._run_check('google_patents', 1)
        self.assertEqual(calls, ['patents.google.com'] * 2)
        self.assertEqual(check['budget']['operations'], ['search', 'read'])
        self.assertEqual({item['state'] for item in check['capabilities'].values()}, {'available'})
        inventory = platform_status(connections=self.manager)
        self.assertFalse(inventory['network_checked'])
        self.assertTrue(next(row for row in inventory['platforms'] if row['id'] == 'google_patents')['verified'])
        self.assertFalse(next(row for row in inventory['platforms'] if row['id'] == 'bilibili')['verified'])
        persisted = NativeResearch(self.native.store).platform_connections.detail('google_patents')
        self.assertEqual(persisted['recent_checks'][0]['id'], check['id'])
        hidden = await self.client.get(f'x/checks/{check["id"]}')
        self.assertEqual(hidden.status_code, 404)
        self.assertEqual((await self.client.post('google_patents/connection', json={'version': 0})).status_code, 409)

    @unittest.skipUnless(sys.platform == 'win32', 'Windows DPAPI')
    async def test_local_authorization_form_and_probe(self):
        token = 'github_pat_fixture_only_redaction'
        path = 'github/credentials'
        body = {'version': 0, 'fields': {'token': token}}
        with self.assertRaises(ValueError):
            validate_ui_request('POST', '/api/native/platforms/' + path, body)
        refused = await self.client.post(path, json=body)
        self.assertEqual(refused.status_code, 403)
        headers = {'X-Research-Local-Authorization': '1'}
        invalid = await self.client.post(path, json={'version': 0, 'fields': {'extra': token}}, headers=headers)
        self.assertEqual(invalid.status_code, 400)
        self.assertNotIn(token, invalid.text)
        saved = await self.client.post(path, json=body, headers=headers)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertNotIn(token, saved.text)
        self.assertEqual(saved.json()['platform']['authorization_state'], 'unverified')
        blob, = self.native.store.db.execute('SELECT protected FROM native_platform_credentials').fetchone()
        self.assertNotIn(token.encode(), blob)
        self.assertEqual((await self.client.post(path, json=body, headers=headers)).status_code, 409)
        reloaded = NativeResearch(self.native.store).platform_connections
        self.assertEqual(reloaded.launch(['github'])[1]['github'], token)

        def reply(request):
            if request.url.path == '/search/repositories':
                self.assertNotIn('authorization', request.headers)
                return httpx.Response(200, json={'items': []})
            self.assertEqual(request.url.path, '/graphql')
            self.assertEqual(request.headers['authorization'], 'Bearer ' + token)
            return httpx.Response(200, json={'data': {'search': {'nodes': []}}})

        self.manager.transport = httpx.MockTransport(reply)
        check = await self._run_check('github', 1)
        self.assertEqual(check['authorization_state'], 'authorized')
        self.assertEqual(self.manager.detail('github')['platform']['authorization_state'], 'authorized')
        self.assertNotIn(token, json.dumps(check))
        self.manager.disconnect('github', 1)
        self.assertIsNone(self.native.store.db.execute('SELECT protected FROM native_platform_credentials').fetchone())
        self.assertIsNone(self.manager.launch(['github'])[1]['github'])

    @unittest.skipUnless(sys.platform == 'win32', 'Windows DPAPI')
    async def test_mediacrawler_session_import_and_check(self):
        runtime = {'python': 'fixture-python', 'checkout': 'fixture-checkout', 'commit': 'a' * 40}
        session = {'cookies': {'SESSDATA': 'fixture-only-media-session'}}
        body = {'version': 0, 'session': session}
        headers = {'X-Research-Local-Authorization': '1'}
        path = 'bilibili/session-import'
        with self.assertRaises(ValueError):
            validate_ui_request('POST', '/api/native/platforms/' + path, body)
        self.assertEqual((await self.client.post(path, json=body)).status_code, 403)
        wrong_site = await self.client.post('xiaohongshu/session-import', json=body, headers=headers)
        self.assertEqual(wrong_site.status_code, 400)
        self.assertNotIn('fixture-only-media-session', wrong_site.text)

        async def probe(payload):
            if payload['operation'] == 'search':
                return []
            self.assertEqual(payload['operation'], 'authorize')
            self.assertEqual(payload['configuration']['session_state']['cookies'], session['cookies'])
            return True

        with patch('research_service.native_mediacrawler.runtime_configuration', return_value=(runtime, None)), \
             patch('research_service.native_mediacrawler.run_mediacrawler', side_effect=probe):
            result = await self.client.post(path, json=body, headers=headers)
            self.assertEqual(result.status_code, 200, result.text)
            self.assertNotIn('fixture-only-media-session', result.text)
            saved = result.json()
            self.assertTrue(saved['connection']['session_import']['runtime_ready'])
            self.assertEqual(saved['platform']['authorization_state'], 'unverified')
            self.assertEqual((await self.client.post(path, json=body, headers=headers)).status_code, 409)
            result = await self._run_check('bilibili', 1)
            self.assertEqual(result['authorization_state'], 'authorized')
            self.assertEqual(result['budget']['used'], 2)
            self.assertEqual(result['capabilities']['search']['state'], 'limited')
            previous = self.manager._latest('bilibili', 'check')
            previous['adapter_version'] = MEDIA_SEARCH_PROBE_VERSION
            previous['capabilities'].pop('description')
            self.manager._write_job(previous)
            earlier = self.manager.detail('bilibili')['platform']
            self.assertEqual(earlier['authorization_state'], 'authorized')
            self.assertEqual(earlier['capability_states']['search']['state'], 'limited')
            self.assertEqual(earlier['capability_states']['description']['state'], 'unverified')
            replacement = {'version': 1, 'session': session, 'verify_first': True}
            with patch('research_service.native_mediacrawler.run_mediacrawler', return_value=False):
                denied = await self.client.post(path, json=replacement, headers=headers)
            self.assertEqual(denied.json(), {'error': 'authorization_or_permission_denied'})
            self.assertEqual(self.manager.detail('bilibili')['connection']['version'], 1)
            result = await self.client.post(path, json=replacement, headers=headers)
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual(result.json()['platform']['authorization_state'], 'authorized')
            self.assertEqual(result.json()['recent_checks'][0]['budget']['operations'], ['authorize'])
            self.assertNotIn('fixture-only-media-session', result.text)
            binding, configs = self.manager.launch(['bilibili'])
            self.assertEqual(binding['bilibili']['route'], 'mediacrawler_session')
            with use_platform_configurations(configs):
                self.assertEqual(media_configuration('bilibili')['session_state']['cookies'], session['cookies'])
            self.assertNotIn('fixture-only-media-session', '\n'.join(self.native.store.db.iterdump()))
            self.manager.disconnect('bilibili', 2)
            self.assertIsNone(self.manager.launch(['bilibili'])[1]['bilibili'])

    @unittest.skipUnless(sys.platform == 'win32', 'Windows DPAPI')
    async def test_browser_login_verifies_before_replacing_session(self):
        runtime = {'python': 'fixture-python', 'checkout': 'fixture-checkout', 'commit': 'a' * 40}
        login = SimpleNamespace(id='a' * 32, version=0, capture_lock=asyncio.Lock(), public=lambda: {'id': 'a' * 32})
        headers = {'X-Research-Local-Authorization': '1'}
        path = 'xiaohongshu/browser-login/'
        secret = 'browser-session-fixture'
        session = {'cookies': {'web_session': secret, 'a1': 'fixture-a1'}}
        finish = {'version': 0, 'id': login.id}
        self.assertEqual((await self.client.post(path + 'open', json={'version': 0})).status_code, 403)
        with self.assertRaises(ValueError):
            validate_ui_request('POST', '/api/native/platforms/' + path + 'finish', finish)
        with patch('research_service.native_mediacrawler.runtime_configuration', return_value=(runtime, None)), \
             patch('research_service.native_mediacrawler.run_mediacrawler', side_effect=[False, True]) as verify, \
             patch.object(self.manager.media_windows, 'open', return_value=login.public()) as opened, \
             patch.object(self.manager.media_windows, 'get', return_value=login), \
             patch.object(self.manager.media_windows, 'capture', return_value=session) as captured, \
             patch.object(self.manager.media_windows, 'close') as closed:
            self.assertEqual((await self.client.post(path + 'open', json={'version': 0}, headers=headers)).json(), login.public())
            opened.assert_awaited_once_with('xiaohongshu', 0, 'fixture-python', None)
            edge = await self.client.post(path + 'open', json={'version': 0, 'browser': 'msedge'}, headers=headers)
            self.assertEqual(edge.json(), login.public())
            opened.assert_awaited_with('xiaohongshu', 0, 'fixture-python', 'msedge')
            invalid = await self.client.post(path + 'open', json={'version': 0, 'browser': 'unrecognized'}, headers=headers)
            self.assertEqual(invalid.status_code, 400)
            self.assertEqual(opened.await_count, 2)
            stale = await self.client.post(path + 'finish', json={**finish, 'id': 'b' * 32}, headers=headers)
            self.assertEqual(stale.status_code, 409)
            captured.assert_not_awaited()
            rejected = await self.client.post(path + 'finish', json=finish, headers=headers)
            self.assertEqual(rejected.json(), {'error': 'authorization_or_permission_denied'})
            self.assertEqual(self.manager.detail('xiaohongshu')['connection']['version'], 0)
            closed.assert_not_awaited()
            accepted = await self.client.post(path + 'finish', json=finish, headers=headers)
            self.assertEqual(accepted.status_code, 200, accepted.text)
            self.assertEqual(accepted.json()['platform']['authorization_state'], 'authorized')
            self.assertEqual(accepted.json()['recent_checks'][0]['budget']['operations'], ['authorize'])
            self.assertNotIn(secret, accepted.text)
            self.assertNotIn(secret, '\n'.join(self.native.store.db.iterdump()))
            self.assertEqual(verify.await_count, 2)
            closed.assert_awaited_once_with('xiaohongshu', login.id)

    async def test_official_guidance_and_fixed_authenticated_probe(self):
        secret = 'fixture-only-github-token'
        passphrase = 'second-fixture-only-github-token'
        token_path = self.root / 'platform-token.txt'
        token_path.write_text(secret, encoding='utf-8')
        os.environ['RESEARCH_GITHUB_TOKEN_FILE'] = str(token_path)
        config = self.manager.configure('github', 0, False)
        version = config['connection']['version']
        login = (await self.client.post('github/login', json={'version': version})).json()
        self.assertTrue(login['official_url'].startswith('https://docs.github.com/'))
        self.assertEqual(login['state'], 'waiting_user')
        self.assertEqual(self.manager.login('github', login['id'])['state'], 'waiting_user')
        self.assertFalse(self.manager.detail('github')['platform']['verified'])
        self.assertEqual((await self.client.post('bilibili/login', json={'version': 0})).status_code, 400)
        discussion = {'id': 'D_fixture', 'url': 'https://github.com/vercel/next.js/discussions/12', 'title': 'Public test fixture',
                      'repository': {'nameWithOwner': 'vercel/next.js', 'isPrivate': False}}
        requests = []

        def handler(request):
            requests.append((request.method, request.url.path))
            self.assertEqual(request.url.host, 'api.github.com')
            if request.url.path == '/search/repositories':
                self.assertNotIn('authorization', request.headers)
                return httpx.Response(200, json={'items': [{'full_name': 'facebook/react', 'html_url': 'https://github.com/facebook/react'}]})
            if request.url.path.endswith('/readme'):
                return httpx.Response(200, json={'encoding': 'base64', 'content': base64.b64encode(b'Synthetic README').decode(),
                                                'html_url': 'https://github.com/facebook/react/blob/main/README.md'})
            self.assertEqual(request.headers['authorization'], 'Bearer ' + secret)
            variables = json.loads(request.content)['variables']
            if 'q' in variables:
                self.assertIn('is:public', variables['q'])
                return httpx.Response(200, json={'data': {'search': {'nodes': [discussion]}}})
            return httpx.Response(200, json={'data': {'node': {**discussion, 'body': 'Synthetic Discussion evidence'}}})

        self.manager.transport = httpx.MockTransport(handler)
        check = await self._run_check('github', version)
        self.assertEqual(check['authorization_state'], 'authorized')
        self.assertEqual(check['capabilities']['discussion_text']['state'], 'available')
        self.assertEqual(len(requests), 4)
        self.assertEqual(self.manager.login('github', login['id'])['state'], 'verified')
        self.assertEqual(self.manager.detail('github')['platform']['authorization_state'], 'authorized')
        self.assertNotIn(secret, json.dumps(check))
        self.assertNotIn(str(token_path), json.dumps(self.manager.detail('github')))
        self.assertNotIn(secret, '\n'.join(self.native.store.db.iterdump()))
        token_path.write_text(passphrase, encoding='utf-8')
        self.assertEqual(self.manager.detail('github')['platform']['check_state'], 'unverified')
        self.assertEqual(self.manager.login('github', login['id'])['state'], 'waiting_user')
        disconnected = self.manager.disconnect('github', version)
        self.assertEqual(disconnected['connection']['enabled'], False)
        bindings, frozen = self.manager.launch(['github'])
        self.assertEqual(bindings['github']['route'], 'anonymous_rest')
        self.assertIsNone(frozen['github'])
        self.assertEqual(token_path.read_text(), passphrase)
        with use_platform_configurations(frozen):
            self.assertEqual(github_status()['components']['discussions'], 'unconfigured')

    async def test_denial_expiry_and_auth_only_capability(self):
        ops_config = self.root / 'ops.json'
        ops_config.write_text(json.dumps({'enabled': True, 'free_only': True, 'free_account_confirmed': True,
                                         'consumer_key': 'fixture-only-consumer-key', 'consumer_secret': 'fixture-only-consumer-secret'}))
        os.environ['RESEARCH_EPO_OPS_CONFIG'] = str(ops_config)
        self.assertEqual((await self.client.post('epo_ops/connection', json={'version': 0})).status_code, 400)
        self.manager.configure('epo_ops', 0, True)
        self.manager.transport = httpx.MockTransport(lambda service_request: httpx.Response(403))
        failed = await self._run_check('epo_ops', 1)
        self.assertEqual(failed['authorization_state'], 'denied')
        self.assertEqual(failed['budget']['used'], 1)
        self.assertEqual(self.manager.detail('epo_ops')['platform']['state'], 'login_required')
        self.assertEqual(self.manager.launch(['epo_ops'])[1]['epo_ops'], {})

        def reply(request):
            if request.url.path.endswith('/accesstoken'):
                return httpx.Response(200, json={'access_token': 'fixture-only-epo-access-token', 'expires_in': 1000})
            return httpx.Response(200, content=XML)

        self.manager.transport = httpx.MockTransport(reply)
        passed = await self._run_check('epo_ops', 1)
        self.assertEqual(passed['budget']['used'], 4)
        self.assertEqual(passed['capabilities']['abstract']['state'], 'available')
        self.assertEqual(passed['capabilities']['claims']['state'], 'limited')
        self.assertEqual(self.manager.detail('epo_ops')['platform']['authorization_state'], 'authorized')
        self.assertTrue(self.manager.launch(['epo_ops'])[1]['epo_ops']['enabled'])

        douyin = self.root / 'douyin.json'
        token = self.root / 'douyin-token.txt'
        token.write_text('fixture-only-douyin-token')
        os.environ['RESEARCH_DOUYIN_OFFICIAL_CONFIG'] = str(douyin)
        document = {'enabled': True, 'app_id': 'fixture-app', 'approved_scopes': ['aweme.dy.video_search'],
                    'client_token_file': str(token), 'device_id': '123456789', 'free_quota_confirmed': True, 'no_automatic_billing': True}
        douyin.write_text(json.dumps({**document, 'expires_at': (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()}))
        self.manager.configure('douyin', 0, True)
        with patch('research_service.native_douyin_browser.opencli_command', return_value=None):
            self.assertEqual(self.manager.detail('douyin')['platform']['authorization_state'], 'expired')
        with patch('research_service.native_douyin_browser.opencli_command', return_value=('fixture',)):
            self.assertEqual(self.manager.detail('douyin')['platform']['access_mode'], 'browser_search')
            self.assertEqual(self.manager.detail('douyin')['platform']['authorization_state'], 'unverified')
        douyin.write_text(json.dumps({**document, 'expires_at': (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()}))
        self.manager.transport = httpx.MockTransport(lambda service_request: httpx.Response(200, json={
            'err_no': 0, 'data': {'data': {'video_list': [{'item_id': '123456789', 'title': 'Fixture title'}]}},
        }))
        verified = await self._run_check('douyin', 1)
        self.assertEqual(verified['budget']['used'], 1)
        self.assertEqual(verified['capabilities']['metadata']['state'], 'available')
        scope = self.manager.detail('douyin')['platform']['capability_states']
        self.assertEqual(scope['original_images']['state'], 'unsupported')
        self.assertEqual(scope['subtitles']['state'], 'unsupported')
        self.assertEqual(scope['full_text']['state'], 'unsupported')

    async def test_browser_douyin_probe_works_without_developer_configuration(self):
        async def disconnected(query, limit):
            raise SourceError('browser_bridge_unavailable', 'Fixture browser is disconnected.')

        async def search(query, limit):
            self.assertEqual(limit, 1)
            return [{'url': 'https://www.douyin.com/video/7123456789012345678', 'content': 'Search card text'}]

        with patch('research_service.native_douyin_browser.opencli_command', return_value=('fixture',)), patch(
                'research_service.native_platform_checks.NativeDouyinBrowser', side_effect=[
                    SimpleNamespace(search=disconnected), SimpleNamespace(search=search)]):
            self.assertEqual(self.manager.launch(['douyin'])[0]['douyin']['route'], 'browser_search')
            blocked = await self._run_check('douyin', 0)
            self.assertEqual(blocked['capabilities']['search']['reason'], 'browser_bridge_unavailable')
            self.assertFalse(self.manager.detail('douyin')['platform']['verified'])
            verified = await self._run_check('douyin', 0)
            self.assertEqual(verified['budget']['accounting'], 'tool_operations')
            self.assertEqual(verified['budget']['used'], 1)
            self.assertEqual(verified['capabilities']['search_excerpt']['state'], 'available')
            self.assertTrue(self.manager.detail('douyin')['platform']['verified'])

    async def test_douyin_reports_browser_navigation_and_attach_failures(self):
        async def wait():
            return 1

        for message in (b'Navigation rejected.', b'attach failed: Cannot access a chrome-extension:// URL'):
            with self.subTest(message=message):
                stdout, stderr = asyncio.StreamReader(), asyncio.StreamReader()
                stderr.feed_data(b'COMMAND_EXEC: ' + message + b' fixture-private-detail')
                stdout.feed_eof()
                stderr.feed_eof()
                process = SimpleNamespace(stdout=stdout, stderr=stderr, returncode=1, wait=wait)
                with patch('research_service.native_douyin_browser.opencli_command', return_value=('fixture',)), patch(
                        'research_service.native_douyin_browser.asyncio.create_subprocess_exec', return_value=process):
                    with self.assertRaises(SourceError) as result:
                        await run_search('robot', 1)
                self.assertEqual(result.exception.status, 'browser_tab_unavailable')
                self.assertNotIn('fixture-private-detail', str(result.exception))

    async def test_douyin_reports_disconnected_selected_profile_as_bridge_failure(self):
        async def wait():
            return 1

        stdout, stderr = asyncio.StreamReader(), asyncio.StreamReader()
        stderr.feed_data(b'COMMAND_EXEC: Browser profile "fixture-private-profile" is not connected.')
        stdout.feed_eof()
        stderr.feed_eof()
        process = SimpleNamespace(stdout=stdout, stderr=stderr, returncode=1, wait=wait)
        with patch('research_service.native_douyin_browser.asyncio.create_subprocess_exec', return_value=process):
            with self.assertRaises(SourceError) as result:
                await _browser_command(('fixture',), ('tab', 'new'), {})
        self.assertEqual(result.exception.status, 'browser_bridge_unavailable')
        self.assertNotIn('fixture-private-profile', str(result.exception))

    async def test_douyin_strictly_targets_the_selected_opencli_profile(self):
        (self.root / 'browser-profiles.json').write_text(json.dumps({
            'defaultContextId': 'research', 'aliases': {'research': 'profile-demo'},
        }), encoding='utf-8')
        with patch.dict(os.environ, {'OPENCLI_CONFIG_DIR': str(self.root), 'OPENCLI_PROFILE': ''}), patch(
                'research_service.native_douyin_browser.opencli_command', return_value=('fixture',)), patch(
                'research_service.native_douyin_browser._browser_command', side_effect=[
                    {'page': 'owned-tab'}, {'page': 'owned-tab'},
                    {'state': 'rendered', 'cards': [{'url': 'https://www.douyin.com/video/12345', 'desc': 'Robots'}]},
                    None,
                ]) as invoke:
            self.assertEqual(await run_search('a/b', 1), [{'url': 'https://www.douyin.com/video/12345', 'desc': 'Robots'}])
        calls = [call.args[1] for call in invoke.await_args_list]
        session = calls[0][:4]
        self.assertEqual(session[:3], ('--profile', 'profile-demo', 'browser'))
        self.assertTrue(all(call[:4] == session for call in calls))
        self.assertEqual(calls[0][4:], ('tab', 'new'))
        self.assertEqual(calls[1][4:], ('open', 'https://www.douyin.com/search/a%2Fb?type=video', '--tab', 'owned-tab'))
        self.assertEqual((calls[2][4], *calls[2][-2:]), ('eval', '--tab', 'owned-tab'))
        self.assertEqual(calls[3][4:], ('close',))
        self.assertFalse(invoke.await_args_list[3].kwargs['json_result'])

    async def test_douyin_differentiates_unloaded_cards_from_no_matches(self):
        for state in ('empty', 'unrendered', 'login', 'blocked'):
            result = [{'page': 'owned-tab'}, {'page': 'owned-tab'}, {'state': state}, None]
            attempts = 2 if state == 'unrendered' else 1
            with self.subTest(state=state), patch(
                    'research_service.native_douyin_browser.opencli_command', return_value=('fixture',)), patch(
                    'research_service.native_douyin_browser._browser_command', side_effect=result * attempts) as invoke:
                if state == 'empty':
                    self.assertEqual(await run_search('robot', 1), [])
                else:
                    with self.assertRaises(SourceError) as error:
                        await run_search('robot', 1)
                    self.assertEqual(error.exception.status, {
                        'unrendered': 'browser_results_unavailable', 'login': 'login_required', 'blocked': 'blocked',
                    }[state])
                self.assertEqual(invoke.await_args.args[1][-1], 'close')
                commands = [call.args[1] for call in invoke.await_args_list]
                self.assertEqual(len(commands), 4 * attempts)
                if attempts == 2:
                    self.assertNotEqual(commands[0][-3], commands[4][-3])

    async def test_active_research_binding_and_disconnect(self):
        self.manager.configure('google_patents', 0, False)
        plan = self.native.create_plan(NativePlan(query='Robotics', outline=['Coverage'], sources=['google_patents']))
        started = asyncio.Event()
        release = asyncio.Event()
        observed = []

        async def fake_run(task_id):
            started.set()
            await release.wait()
            task = self.native.get(task_id)
            with use_platform_configurations(self.native._platform_configurations[task_id]):
                observed.append(NativeGooglePatents().configuration_status()['status'])
            task['status'] = 'completed'
            self.native.save(task)

        request = NativeStart(expected_hash=plan['plan_hash'], idempotency_key='a' * 32, model='fixture', confirmed=True)
        with patch.object(self.native, 'run', fake_run):
            task = await self.native.start(plan['plan_id'], request)
            await started.wait()
            with self.assertRaisesRegex(ConnectionError, 'platform_in_use'):
                self.manager.disconnect('google_patents', 1)
            worker = self.native.workers[task['task_id']]
            release.set()
            await worker
        self.assertEqual(observed, ['unverified'])
        self.assertEqual(task['source_bindings']['google_patents']['version'], 1)
        self.assertNotIn('platform_configurations', task)
        self.manager.disconnect('google_patents', 1)
        _, frozen = self.manager.launch(['google_patents'])
        with use_platform_configurations(frozen):
            self.assertEqual(NativeGooglePatents().configuration_status()['status'], 'unconfigured')

    async def test_cancel_and_duplicate_budget(self):
        self.manager.configure('google_patents', 0, False)
        working = asyncio.Event()

        async def pause(request):
            working.set()
            await asyncio.Event().wait()

        self.manager.transport = httpx.MockTransport(pause)
        job = self.manager.start_check('google_patents', 1)
        await working.wait()
        duplicate = await self.client.post('google_patents/checks', json={'version': 1, 'confirmed': True})
        self.assertEqual(duplicate.status_code, 409)
        result = await self.client.post(f'google_patents/checks/{job["id"]}/cancel', json={})
        self.assertEqual(result.json()['state'], 'cancelled')
        self.assertEqual(result.json()['budget']['used'], 1)
        self.assertFalse(self.manager.detail('google_patents')['platform']['verified'])

    async def test_anonymous_abstract_and_tool_operation_accounting(self):
        def openalex(request):
            self.assertEqual(request.url.host, 'api.openalex.org')
            self.assertNotIn('authorization', request.headers)
            if request.url.path == '/works':
                return httpx.Response(200, json={'results': [{'id': 'https://openalex.org/W123'}]})
            return httpx.Response(200, json={'id': 'https://openalex.org/W123', 'abstract_inverted_index': {'Synthetic': [0], 'abstract': [1]}})

        self.manager.transport = httpx.MockTransport(openalex)
        abstract = await self._run_check('openalex', 0)
        self.assertEqual(abstract['budget']['used'], 2)
        self.assertEqual(abstract['capabilities']['abstract']['state'], 'available')
        self.assertEqual(self.manager.detail('openalex')['platform']['capability_states']['full_text']['state'], 'unsupported')

        calls = []
        row = {'id': 'abcdefghijk', 'url': 'https://www.youtube.com/watch?v=abcdefghijk', 'title': 'Fixture video'}
        async def youtube(payload):
            calls.append(payload['operation'])
            return [row] if payload['operation'] == 'search' else {**row, 'description': 'Fixture video description.'}

        self.manager.youtube_runner = youtube
        with patch('research_service.native_youtube.dependency_ready', return_value=True):
            video = await self._run_check('youtube', 0)
            self.assertEqual(self.manager.detail('youtube')['platform']['capability_states']['subtitles']['state'], 'unsupported')
        self.assertEqual(video['budget']['accounting'], 'tool_operations')
        self.assertEqual(video['budget']['used'], 2)
        self.assertEqual(calls, ['search', 'fetch'])
        self.assertEqual(video['capabilities']['description']['state'], 'available')


    async def test_douyin_pairing_requires_matching_window_and_real_search(self):
        launched = []

        async def probe(profile, marker):
            self.assertEqual(launched[-1], marker)
            return profile == 'dedicated'

        with patch.object(douyin_connection, '_require_browser', return_value=self.root), \
                patch.object(douyin_connection, 'daemon_profiles', return_value=('personal', 'dedicated')), \
                patch.object(douyin_connection, '_open_browser', side_effect=lambda _, url: launched.append(url)), \
                patch.object(douyin_connection, '_matches_marker', side_effect=probe), \
                patch('research_service.native_douyin_browser.run_search', return_value=[]) as search:
            rejected = await self.client.post('douyin/browser-connection/pair', json={'auto_start': True})
            self.assertEqual(rejected.status_code, 403)
            headers = {'X-Research-Local-Authorization': '1'}
            missing = await self.client.post('douyin/browser-connection/pair', json={'auto_start': True}, headers=headers)
            self.assertEqual(missing.json()['error'], 'browser_results_unavailable')
            self.assertIsNone(douyin_connection.read_binding())
            search.return_value = [{'url': 'https://www.douyin.com/video/12345', 'desc': 'Fixture'}]
            paired = await self.client.post('douyin/browser-connection/pair', json={'auto_start': True}, headers=headers)
            self.assertEqual(paired.status_code, 200)
            self.assertEqual(paired.json()['state'], 'connected')
            self.assertNotIn('context_id', paired.json())
            self.assertEqual(douyin_connection.read_binding()['context_id'], 'dedicated')
            search.assert_awaited_with('机器人', 1, paired_profile='dedicated')
            with patch('research_service.native_douyin_browser.opencli_command', return_value=('node', 'opencli')), \
                    patch.object(douyin_connection, 'warmup') as warmup:
                self.assertTrue(self.manager.detail('douyin')['platform']['verified'])
                self.assertTrue((await self.client.post('douyin/browser-connection/warmup', json={})).json()['scheduled'])
                await self.native.douyin_warmup
                warmup.assert_awaited_once()
            disabled = await self.client.post('douyin/browser-connection/preference', json={'auto_start': False}, headers=headers)
            self.assertFalse(disabled.json()['auto_start'])
            self.assertFalse((await self.client.post('douyin/browser-connection/warmup', json={})).json()['scheduled'])

    async def test_douyin_cold_recovery_shares_launch_and_pins_research_profile(self):
        launched = []

        async def profiles():
            return ('personal', 'dedicated') if launched else ('personal',)

        with patch.object(douyin_connection, '_require_browser', return_value=self.root), \
                patch.object(douyin_connection, 'daemon_profiles', side_effect=profiles), \
                patch.object(douyin_connection, '_open_browser', side_effect=lambda _, url: launched.append(url)), \
                patch('research_service.native_douyin_browser.opencli_command', return_value=('node', 'opencli')), \
                patch('research_service.native_douyin_browser._search_in_tab', return_value=[]) as search:
            binding = {'context_id': 'dedicated', 'auto_start': True, 'verified_at': now()}
            douyin_connection.save_binding(binding)
            await asyncio.gather(douyin_connection.warmup(), run_search('机器人', 1), run_search('设备', 1))
            self.assertEqual(launched, ['about:blank'])
            self.assertEqual([call.args[1] for call in search.await_args_list], [('--profile', 'dedicated')] * 2)

    async def test_douyin_disconnected_profile_never_searches_personal_profile(self):
        douyin_connection.save_binding({'context_id': 'dedicated', 'auto_start': False, 'verified_at': now()})
        with patch.object(douyin_connection, '_START_TIMEOUT', 0.05), \
                patch.object(douyin_connection, '_require_browser', return_value=self.root), \
                patch.object(douyin_connection, 'daemon_profiles', return_value=('personal',)), \
                patch.object(douyin_connection, '_open_browser') as launch, \
                patch('research_service.native_douyin_browser.opencli_command', return_value=('node', 'opencli')), \
                patch('research_service.native_douyin_browser._search_in_tab') as search:
            await douyin_connection.warmup()
            launch.assert_not_called()
            with self.assertRaises(SourceError) as error:
                await run_search('机器人', 1)
            self.assertEqual(error.exception.status, 'browser_bridge_unavailable')
            launch.assert_called_once()
            search.assert_not_called()


if __name__ == '__main__':
    unittest.main()

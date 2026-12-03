"""Independent in-process API bridge checks. No backend, database or host calls."""
import io
import json
import hashlib
import re
import socket
import sys
import types
import unittest
from unittest.mock import patch
from html.parser import HTMLParser

from research_service import native_ui_api as api
from research_service import native_handoff_bridge as bridge


NODE = 'a' * 32
ASSET = 'b' * 64


class Response(io.BytesIO):
    def __init__(self, data=b'{}', status=200, content_type='application/json'):
        super().__init__(data)
        self.code = status
        self.headers = {'Content-Type': content_type}


class UiApiTests(unittest.TestCase):
    def setUp(self):
        self.guards = [patch.object(socket, 'socket', side_effect=AssertionError('network forbidden')),
                       patch.object(socket, 'getaddrinfo', side_effect=AssertionError('DNS forbidden'))]
        for guard in self.guards:
            guard.start()
            self.addCleanup(guard.stop)

    def test_existing_library_plan_report_and_image_reads(self):
        paths = ['/api/native/library?q=%E7%94%B5%E6%9C%BA', '/api/native/drafts',
                 f'/api/native/drafts/{NODE}', f'/api/native/nodes/{NODE}/tree',
                 f'/api/native/tasks/{NODE}', f'/api/native/images/{NODE}/content',
                 f'/api/research/{NODE}/images/{ASSET}']
        for path in paths:
            with self.subTest(path=path):
                route, body = api.validate_ui_request('GET', path, None)
                self.assertEqual(route, path.partition('?')[0])
                self.assertIsNone(body)

    def test_saved_option_write_preserves_body(self):
        body = {'expected_version': 32, 'expected_hash': 'c' * 64,
                'sources': ['arxiv', 'cnki', 'bilibili'], 'report_type': 'deep',
                'date_from': '2021-11-27', 'date_to': '2026-11-27', 'region': '全球'}
        _, payload = api.validate_ui_request('POST', f'/api/native/drafts/{NODE}/update', body)
        self.assertEqual(json.loads(payload), body)

    def test_forbidden_url_route_and_method_inputs(self):
        paths = ['https://example.com/api/native/library', '//example.com/api/native/library',
                 '/api/native/library#hidden', '/api/native/../library',
                 '/api/native/%2e%2e/library', '/api/native%2flibrary',
                 '/api/native\\library', '/api/native/library\r\nInjected: x',
                 '/api/native/relay/create', '/api/native/relay/poll', '/not-an-api']
        for path in paths:
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    api.validate_ui_request('GET', path, None)
        for method, path in [('DELETE', '/api/native/library'),
                             ('POST', '/api/native/library'),
                             ('GET', f'/api/native/drafts/{NODE}/start')]:
            with self.subTest(method=method, path=path):
                with self.assertRaises(ValueError):
                    api.validate_ui_request(method, path, None)

    def test_invalid_and_oversize_bodies_rejected(self):
        for body in ([], 'text', False):
            with self.assertRaises(ValueError):
                api.validate_ui_request('POST', '/api/native/drafts', body)
        with self.assertRaises(ValueError):
            api.validate_ui_request('GET', '/api/native/drafts', {})
        with self.assertRaises(ValueError):
            api.validate_ui_request('POST', '/api/native/drafts', {'a': float('nan')})
        with patch.object(api, 'MAX_BODY_BYTES', 16):
            with self.assertRaises(ValueError):
                api.validate_ui_request('POST', '/api/native/drafts', {'a': 'x' * 17})
        with patch.object(api, 'MAX_PATH_BYTES', 8):
            with self.assertRaises(ValueError):
                api.validate_ui_request('GET', '/api/native/library', None)

    def test_response_status_json_text_binary_and_limits(self):
        self.assertEqual(api._response(Response(b'{"detail":"stale"}', 409)),
                         {'status': 409, 'content_type': 'application/json', 'body': {'detail': 'stale'}})
        self.assertEqual(api._response(Response('中文'.encode(), content_type='text/plain'))['body'], '中文')
        value = api._response(Response(b'%PDF-', content_type='application/pdf'))
        self.assertEqual(value['encoding'], 'base64')
        self.assertEqual(value['body'], 'JVBERi0=')
        with self.assertRaises(ValueError):
            api._response(Response(b'unsafe', content_type='application/octet-stream'))
        with patch.object(api, 'MAX_RESPONSE_BYTES', 2):
            with self.assertRaises(ValueError):
                api._response(Response(b'123'))

    def test_single_loopback_forward_no_redirect_or_proxy(self):
        sent = []
        opener = types.SimpleNamespace(open=lambda request, timeout: (
            sent.append((request, timeout)) or Response(b'{"nodes":[]}')))
        module = types.ModuleType('research_service.mcp_server')
        module.service_base = lambda: 'http://127.0.0.1:8774'
        with patch.dict(sys.modules, {'research_service.mcp_server': module}), \
                patch.object(api, 'build_opener', return_value=opener) as factory:
            value = api.ui_request('GET', '/api/native/library?q=joint%20motor')
        self.assertEqual(value['body'], {'nodes': []})
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0][0].full_url, 'http://127.0.0.1:8774/api/native/library?q=joint%20motor')
        self.assertEqual(sent[0][0].get_method(), 'GET')
        self.assertIsNone(sent[0][0].data)
        self.assertEqual(sent[0][1], 15)
        handlers = factory.call_args.args
        self.assertTrue(any(isinstance(h, api.NoRedirect) for h in handlers))
        self.assertTrue(any(isinstance(h, api.ProxyHandler) and h.proxies == {} for h in handlers))

    def test_saved_pdf_export_uses_extended_transport_limit(self):
        module = types.ModuleType('research_service.mcp_server')
        module.service_base = lambda: 'http://127.0.0.1:8774'
        payload = b'%PDF-' + b'0' * (32 * 1024 * 1024)
        opener = types.SimpleNamespace(open=lambda request, timeout: Response(payload, content_type='application/pdf'))
        with patch.dict(sys.modules, {'research_service.mcp_server': module}), \
                patch.object(api, 'build_opener', return_value=opener):
            result = api.ui_request('POST', f'/api/native/tasks/{NODE}/pdf', {})
            self.assertEqual(len(result['body']), 4 * ((len(payload) + 2) // 3))

    def test_unavailable_returns_error_without_retry(self):
        module = types.ModuleType('research_service.mcp_server')
        module.service_base = lambda: 'http://127.0.0.1:8774'
        opener = types.SimpleNamespace(open=lambda *args, **kwargs: (_ for _ in ()).throw(api.URLError('offline')))
        with patch.dict(sys.modules, {'research_service.mcp_server': module}), \
                patch.object(api, 'build_opener', return_value=opener) as factory:
            value = api.ui_request('GET', '/api/native/drafts')
        self.assertEqual(value['status'], 503)
        self.assertEqual(factory.call_count, 1)

    def test_app_only_metadata_strict_schemas_and_current_resource(self):
        tools = bridge.mcp._tool_manager.list_tools()
        published = [bridge.types.Tool(name=tool.name, description=tool.description,
                                      inputSchema=tool.parameters,
                                      annotations=tool.annotations) for tool in tools]
        metadata = {tool.name: tool for tool in bridge.apply_tool_metadata(published)}
        for name in ('research_ui_read', 'research_ui_request', 'prepare_research_handoff'):
            tool = metadata[name]
            self.assertEqual(tool.model_extra['_meta']['ui']['visibility'], ['app'])
            self.assertEqual(tool.inputSchema.get('additionalProperties'), False)
        self.assertTrue(metadata['research_ui_read'].annotations.readOnlyHint)
        self.assertFalse(metadata['research_ui_request'].annotations.readOnlyHint)
        self.assertEqual(metadata['open_research_home'].model_extra['_meta']['ui']['resourceUri'], bridge.URI)
        home = bridge.open_research_home(None)
        self.assertEqual(home['route'], '/native/projects')
        self.assertEqual(home['ui_revision'], 6)
        self.assertRegex(home['binding_id'], r'^[a-f0-9]{32}$')

    def test_cas_handoff_uses_latest_saved_reference_and_no_outline_requirement(self):
        plan = {'query': '关节电机', 'outline': [], 'sources': ['arxiv', 'cnki'],
                'report_type': 'deep', 'date_from': '2021-11-27', 'date_to': '2026-11-27', 'region': ''}
        saved = {'version': 32, 'plan_hash': 'c' * 64, 'plan': plan}
        with patch.object(bridge, 'request', return_value=saved) as reader:
            result = bridge.prepare_payload(NODE, 32, 'c' * 64)
            self.assertEqual(result['version'], 32)
            self.assertEqual(result['hash'], 'c' * 64)
            self.assertIn('不启动调研', result['message'])
            self.assertIn('关节电机', result['message'])
            self.assertEqual(reader.call_args.args, ('/api/native/drafts/' + NODE,))
            with self.assertRaises(ValueError):
                bridge.prepare_payload(NODE, 31, 'c' * 64)
            with self.assertRaises(ValueError):
                bridge.prepare_payload(NODE, 32, 'd' * 64)
        self.assertEqual(saved['plan'], plan)

    def test_built_resource_is_self_contained_and_hash_matches(self):
        html = bridge.plan_resource()
        manifest = json.loads(bridge.APP_FILE.with_name('build.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['ui_revision'], 6)
        self.assertEqual(hashlib.sha256(html.encode('utf-8')).hexdigest(), manifest['sha256'])
        self.assertEqual(len(html.encode('utf-8')), manifest['bytes'])

        class Elements(HTMLParser):
            def __init__(self):
                super().__init__()
                self.tags = []
                self.styles = []
                self.in_style = False

            def handle_starttag(self, tag, attrs):
                self.tags.append((tag, dict(attrs)))
                self.in_style = tag == 'style'

            def handle_endtag(self, tag):
                if tag == 'style':
                    self.in_style = False

            def handle_data(self, value):
                if self.in_style:
                    self.styles.append(value)

        elements = Elements()
        elements.feed(html)
        self.assertFalse(any(tag == 'iframe' for tag, _ in elements.tags))
        scripts = [attrs for tag, attrs in elements.tags if tag == 'script']
        self.assertEqual(len(scripts), 1)
        self.assertNotIn('src', scripts[0])
        self.assertFalse(any(tag == 'link' and attrs.get('href') for tag, attrs in elements.tags))
        urls = re.findall(r'url\(["\']?([^\)]+)', ''.join(elements.styles))
        self.assertTrue(urls, 'Existing fonts and logo should be bundled')
        self.assertTrue(all(url.startswith(('data:', '#')) for url in urls))


if __name__ == '__main__':
    unittest.main(verbosity=2)

"""Offline report visual ledger, candidate discovery and real export integration."""
import asyncio
import copy
import hashlib
import io
import json
import os
import sys
import tempfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from offline_transport_guard import deny_external_network


async def verify():
    from PIL import Image
    from bs4 import BeautifulSoup
    from research_service.storage import Store
    from research_service.native_research import NativeResearch, NativeConflict
    from research_service.native_images import NativeImages, FetchNativeImage, DiscoverNativeImages
    from research_service.native_report_visuals import NativeReportVisuals, SaveReportVisuals, report_digest
    from research_service.native_project_storage import render_html, snapshot
    from research_service.native_pdf_export import render_native_pdf
    from research_service.native_ui_api import validate_ui_request
    from research_service.source_images import raster
    from research_service.source_images import candidates

    wix = BeautifulSoup('<article><img src="https://example.com/small.jpg" srcset="https://example.com/v1/fill/w_80,h_80/a.jpg 1x, https://example.com/v1/fill/w_800,h_800/a.jpg 2x"></article>', 'html.parser')
    chosen = candidates(wix, 'https://example.com/source', 'web:'+hashlib.sha256(b'https://example.com/source').hexdigest())
    assert chosen[0]['url'] == 'https://example.com/v1/fill/w_800,h_800/a.jpg'
    rendered_source = BeautifulSoup('<article><img src="/device.png" alt="Generic"><figure><img data-actualsrc="/device.png"><figcaption>Device assembly</figcaption></figure></article>', 'html.parser')
    chosen = candidates(rendered_source, 'https://example.com/source', 'web:document')
    assert [(item['url'], item['caption']) for item in chosen] == [('https://example.com/device.png', 'Device assembly')]

    transparent = io.BytesIO()
    Image.new('RGBA', (80, 80), (200, 20, 10, 0)).save(transparent, format='PNG')
    clean, _, _ = raster(transparent.getvalue(), 'image/png')
    with Image.open(io.BytesIO(clean)) as decoded:
        assert decoded.mode == 'RGBA' and decoded.getpixel((0, 0))[3] == 0

    page = 'https://example.com/source'
    photo = 'https://example.com/figure.png'
    image = io.BytesIO()
    Image.new('RGB', (160, 120), 'tan').save(image, format='PNG')
    png = image.getvalue()
    requests = []
    class FakeWeb:
        async def _single(self, url):
            requests.append(url)
            if url == page:
                return 200, {'content-type': 'text/html'}, b'<header><img src="logo.png"></header><article><figure><img data-original="figure.png"><figcaption>Device structure</figcaption></figure></article>'
            assert url == photo
            return 200, {'content-type': 'image/png'}, png

    with tempfile.TemporaryDirectory(prefix='visual-backend-') as temp:
        store = Store(str(Path(temp) / 'isolated.sqlite'))
        try:
            native = NativeResearch(store)
            native.images = NativeImages(native, FakeWeb)
            native.visuals = NativeReportVisuals(native, native.images)
            identity = uuid.uuid4().hex
            report = '# Overview\n\nBody [source](' + page + ').\n\n# Comparison\n\nComparison text.\n'
            task = {'task_id': identity, 'plan_hash': 'a'*64, 'status': 'completed', 'report': report,
                    'plan': {'query': 'Fixture report'}, 'model_calls': 0, 'source_calls': 0,
                    'sources': [{'url': page, 'title': 'Device', 'platform': 'web',
                                 'document_id': 'web:'+hashlib.sha256(page.encode()).hexdigest(),
                                 'content': 'Price $100.00; Rated Torque (N.m): 9; Peak Torque (N.m): 22',
                                 'read_depth': 'page_text'}]}
            with store.db:
                store.db.execute('INSERT INTO native_tasks VALUES (?,?,?)', (identity, uuid.uuid4().hex, json.dumps(task)))
            discovery = DiscoverNativeImages(expected_plan_hash='a'*64, idempotency_key=uuid.uuid4().hex, confirmed=True, source_url=page)
            result = await native.images.discover(identity, discovery)
            assert result['status'] == 'completed' and result['source_html_sha256']
            assert requests == [page] and native.get(identity) == task
            assert await native.images.discover(identity, discovery) == result and requests == [page]
            candidate = native.images.list(identity)['candidates'][0]
            saved = native.images.start(identity, candidate['asset_id'], FetchNativeImage(expected_plan_hash='a'*64, idempotency_key=uuid.uuid4().hex, confirmed=True))
            await native.images.workers[saved['image_request_id']]
            assert native.images.get(saved['image_request_id'])['status'] == 'cached'
            data = {'expected_plan_hash': 'a'*64, 'expected_report_hash': report_digest(report), 'expected_revision': 0,
                    'idempotency_key': uuid.uuid4().hex, 'confirmed': True, 'items': [
                        {'kind': 'image', 'heading': 'Overview', 'position': 'after_intro', 'title': 'Structure',
                         'caption': '<script>not markup</script> ![external](https://evil.example/x.png)',
                         'source_urls': [page], 'image_request_id': saved['image_request_id'], 'crop': [10, 10, 100, 80]},
                        {'kind': 'bar', 'heading': 'Comparison', 'position': 'section_end', 'title': 'Price comparison',
                         'caption': 'Displayed price', 'source_urls': [page], 'measure': 'Price', 'unit': '$',
                         'comparability_note': 'Same display-price currency; no tax assumption.',
                         'rows': [{'label': 'Device A', 'value': 100.0, 'source_url': page, 'evidence_text': 'Price $100.00'}]}
                    ]}
            manifest = native.visuals.save(identity, SaveReportVisuals(**data))
            assert manifest['revision'] == 1 and len(manifest['items']) == 2
            assert native.images.list(identity)['report_visuals']['revision'] == 1
            assert manifest['items'][0]['compat_content_path'] == '/api/native/images/' + manifest['items'][0]['visual_id'] + '/content'
            assert native.visuals.content_by_id(manifest['items'][0]['visual_id']) == native.visuals.content(identity, manifest['items'][0]['visual_id'])
            assert native.visuals.save(identity, SaveReportVisuals(**data)) == manifest
            assert requests == [page, photo] and native.get(identity) == task
            bundle = native.visuals.bundle(identity)
            html = render_html(report, 'Report', task['sources'], [], visuals=bundle)
            soup = BeautifulSoup(html, 'html.parser')
            assert len(soup.select('figure[data-report-visual]')) == 2
            assert soup.select('figure')[0].find_previous_sibling().get_text() == 'Body source.'
            assert soup.select('figure')[0].find_previous('h1')['data-native-heading-raw'] == 'Overview'
            assert soup.select('figure')[1].find_previous('h1')['data-native-heading-raw'] == 'Comparison'
            assert not soup.select('script') and '.native-citation' in html and soup.select('a.native-citation')
            assert all(img['src'].startswith('data:image/png;base64,') for img in soup.select('img'))
            pdf = render_native_pdf(report, 'Report', task['sources'], visuals=bundle)
            assert pdf.startswith(b'%PDF-')
            import pymupdf
            with pymupdf.open(stream=pdf, filetype='pdf') as document:
                assert sum(len(page.get_image_info()) for page in document) == 2
                pdf_text = ''.join(page.get_text() for page in document)
            assert pdf_text.index('Body source.') < pdf_text.index('Structure') < pdf_text.index('Comparison')
            target = Path(temp) / 'exports'
            target.mkdir()
            folder = Path(snapshot(native, {'node_id': 'b'*32, 'title': 'Report'}, task, str(target)))
            exported = (folder/'report.md').read_text(encoding='utf-8')
            assert exported.count('![Structure]') == 1 and exported.count('![Price comparison]') == 1
            assert exported.index('Body [source]') < exported.index('![Structure]') < exported.index('Comparison text.')
            assert len(list(folder.glob('visual-*.png'))) == 2
            assert len(json.loads((folder/'visuals.json').read_text(encoding='utf-8'))) == 2
            first_id = manifest['items'][0]['visual_id']
            second = copy.deepcopy(data)
            second.update(expected_revision=1, idempotency_key=uuid.uuid4().hex, items=[])
            native.visuals.save(identity, SaveReportVisuals(**second))
            assert native.visuals.content(identity, first_id).startswith(b'\x89PNG')
            assert native.visuals.content_by_id(first_id).startswith(b'\x89PNG')
            bad = copy.deepcopy(data)
            bad.update(expected_revision=2, idempotency_key=uuid.uuid4().hex)
            bad['items'] = [copy.deepcopy(data['items'][1])]
            bad['items'][0].update(measure='Peak Torque', unit='N.m')
            try:
                native.visuals.save(identity, SaveReportVisuals(**bad))
            except NativeConflict:
                pass
            else:
                raise AssertionError('Currency quote was accepted as torque')
            for method, route in [('GET', '/api/native/tasks/'+identity+'/visuals'), ('GET', '/api/native/tasks/'+identity+'/visuals/'+first_id+'/content'), ('POST', '/api/native/tasks/'+identity+'/visuals'), ('POST', '/api/native/tasks/'+identity+'/images/discover')]:
                validate_ui_request(method, route, {} if method == 'POST' else None)
            assert native.get(identity) == task
            return {'candidate_refresh_gets': 1, 'image_gets': 1, 'model_calls': 0, 'body_unchanged': True,
                    'visual_manifest_history': True, 'inline_html_pdf_project_exports': True,
                    'unit_mismatch_rejected': True, 'safe_markdown_captions': True}
        finally:
            store.db.close()


if __name__ == '__main__':
    attempts = []
    with deny_external_network(attempts):
        result = asyncio.run(verify())
    assert not attempts
    print(json.dumps({**result, 'network_attempts': attempts}, ensure_ascii=False, indent=2))

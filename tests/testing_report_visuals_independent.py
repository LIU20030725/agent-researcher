"""Isolated visual-edition acceptance: real API/cache/export, fake remote boundary."""
import asyncio
import base64
import copy
import hashlib
import io
import json
import os
import re
import sys
import subprocess
import tempfile
import uuid
import types
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

import httpx
from bs4 import BeautifulSoup
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from offline_transport_guard import deny_external_network


async def verify(a):
    from research_service.native_research import NativePlan, NativeStart
    from research_service.source_images import candidates
    from research_service.native_report_visuals import report_digest
    from research_service.native_project_storage import render_html
    from research_service.native_ui_api import validate_ui_request
    from research_service.native_pdf_export import render_native_pdf

    checks, calls = [], []
    source_url = 'https://visual-fixture.example/source'
    source_text = 'Rated torque: 9 N.m. Peak torque: 22 N.m. Price: 100 USD.'
    image_bytes = io.BytesIO()
    fixture = Image.new('RGBA', (96, 80), (30, 50, 90, 0))
    fixture.putpixel((20, 20), (255, 100, 50, 128))
    fixture.save(image_bytes, format='PNG')
    raster = image_bytes.getvalue()
    document_id = 'web:' + hashlib.sha256(source_url.encode()).hexdigest()
    found = candidates(BeautifulSoup('<main><figure><img src="/product.png"><figcaption>Source product</figcaption></figure></main>', 'html.parser'), source_url, document_id)
    wix = 'https://static.wixstatic.com/media/product.png/v1/fill/w_1600,h_1600,al_c/product.png'
    srcset = '<main><img alt="Product structure" src="/placeholder.png" srcset="https://static.wixstatic.com/media/product.png/v1/fill/w_800,h_800,al_c/product.png 1x, ' + wix + ' 2x"></main>'
    selected = candidates(BeautifulSoup(srcset, 'html.parser'), source_url, document_id)
    assert len(selected) == 1 and selected[0]['url'] == wix

    class FakeWeb:
        async def _single(self, url):
            calls.append(url)
            if url == source_url:
                return 200, {'content-type': 'text/html'}, b'<main><figure><img src="/refresh.png"><figcaption>Refreshed source figure</figcaption></figure></main>'
            return 200, {'content-type': 'image/png'}, raster

        async def fetch(self, url, query):
            calls.append(url)
            html = '<main><figure><img src="/refresh.png"><figcaption>Refreshed source figure</figcaption></figure></main>'
            return {'image_candidates': candidates(BeautifulSoup(html, 'html.parser'), url, document_id)}

    a.native_images.web_factory = FakeWeb

    async def held(_):
        await asyncio.Event().wait()

    a.native.run = held

    async def task():
        plan = a.native.create_plan(NativePlan(query='Visual report fixture', outline=['Overview', 'Methods'], sources=['web']))
        row = await a.native.start(plan['plan_id'], NativeStart(expected_hash=plan['plan_hash'], idempotency_key=uuid.uuid4().hex, model='fixture', confirmed=True))
        await a.native.cancel(row['task_id'])
        row = a.native.get(row['task_id'])
        row.update(status='completed', report='# Overview\n\nIntro.\n\n## Detail\n\nMeasured data.\n\n# Methods\n\n[Source](' + source_url + ')\n\n[Help](https://visual-fixture.example/help)\n', sources=[{'url': source_url, 'title': 'Source product', 'document_id': document_id, 'platform': 'web', 'read_depth': 'page_text', 'content': source_text, 'image_candidates': found}])
        a.native.save(row)
        return row

    row, other = await task(), await task()
    before = copy.deepcopy(a.native.get(row['task_id']))
    endpoint = '/api/native/tasks/' + row['task_id']
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=a.app), base_url='http://testserver') as client:
        async def get(path, code=200):
            response = await client.get(path)
            assert response.status_code == code, (path, response.status_code, response.text[:300])
            return response

        async def post(path, body, code=200):
            response = await client.post(path, json=body)
            assert response.status_code == code, (path, response.status_code, response.text[:300])
            return response.json()

        async def image(task_row):
            record = await post('/api/native/tasks/' + task_row['task_id'] + '/images/' + found[0]['asset_id'] + '/fetch', {'expected_plan_hash': task_row['plan_hash'], 'idempotency_key': uuid.uuid4().hex, 'confirmed': True}, 202)
            for _ in range(200):
                current = (await get('/api/native/images/' + record['image_request_id'])).json()
                if current['status'] not in ('queued', 'running'):
                    assert current['status'] == 'cached', current
                    return current
                await asyncio.sleep(.005)
            raise AssertionError('Fake image cache did not settle')

        empty = (await get(endpoint + '/visuals')).json()
        assert empty['revision'] == 0 and not empty['items'] and not calls
        for method, path in [('GET', endpoint + '/visuals'), ('POST', endpoint + '/visuals'), ('GET', endpoint + '/visuals/' + 'a'*32 + '/content'), ('POST', endpoint + '/images/discover')]:
            validate_ui_request(method, path, {} if method == 'POST' else None)
        for method, path in [('GET', endpoint + '/visuals/../secret'), ('POST', 'https://evil.invalid/visuals')]:
            try:
                validate_ui_request(method, path, {} if method == 'POST' else None)
            except ValueError:
                pass
            else:
                raise AssertionError('Unrestricted App transport path')
        checks.append('read-only empty edition and exact MCP App route allowlist')

        cached, foreign = await image(row), await image(other)
        assert len(calls) == 2
        with Image.open(io.BytesIO((await get(cached['content_path'])).content)) as decoded:
            assert decoded.mode == 'RGBA'
            assert decoded.getpixel((0, 0))[3] == 0 and decoded.getpixel((20, 20))[3] == 128
        common = {'expected_plan_hash': row['plan_hash'], 'expected_report_hash': report_digest(row['report']), 'expected_revision': 0, 'idempotency_key': uuid.uuid4().hex, 'confirmed': True}
        picture = {'kind': 'image', 'heading': 'Overview', 'position': 'after_heading', 'title': 'Product image', 'caption': 'From the saved source', 'source_urls': [source_url], 'image_request_id': cached['image_request_id'], 'crop': [8, 8, 64, 64]}
        chart = {'kind': 'bar', 'heading': 'Detail', 'position': 'section_end', 'title': 'Torque comparison', 'caption': 'Manufacturer specifications', 'source_urls': [source_url], 'measure': 'Torque', 'unit': 'N·m', 'comparability_note': 'Rated and peak values are labelled separately; duration remains unverified.', 'rows': [{'label': 'Product A', 'series': 'Rated', 'value': 9.0, 'source_url': source_url, 'evidence_text': 'Rated torque: 9 N.m.'}, {'label': 'Product A', 'series': 'Peak', 'value': 22.0, 'source_url': source_url, 'evidence_text': 'Peak torque: 22 N.m.'}]}
        body = {**common, 'items': [picture, chart]}

        variants = []
        v = copy.deepcopy(body); v['items'][0]['image_request_id'] = foreign['image_request_id']; variants.append(v)
        v = copy.deepcopy(body); v['items'][0]['heading'] = 'Missing heading'; variants.append(v)
        v = copy.deepcopy(body); v['items'][0]['crop'] = [0, 0, 999, 999]; variants.append(v)
        v = copy.deepcopy(body); v['items'][1]['rows'][0]['value'] = 12345.0; variants.append(v)
        v = copy.deepcopy(body); v['items'][1]['rows'][0]['source_url'] = 'https://unread.invalid/source'; variants.append(v)
        v = copy.deepcopy(body); v['items'][1]['rows'][0].update(value=100.0, evidence_text='Price: 100 USD.'); variants.append(v)
        v = copy.deepcopy(body); v['items'][1]['rows'][1].update(value=9.0, evidence_text='Rated torque: 9 N.m.'); variants.append(v)
        v = copy.deepcopy(body); v['expected_plan_hash'] = '0'*64; variants.append(v)
        v = copy.deepcopy(body); v['expected_report_hash'] = '0'*64; variants.append(v)
        for v in variants:
            v['idempotency_key'] = uuid.uuid4().hex
            await post(endpoint + '/visuals', v, 409)
        v = copy.deepcopy(body); v['confirmed'] = False
        await post(endpoint + '/visuals', v, 422)
        v = copy.deepcopy(body); v['items'][1]['rows'][0]['value'] = None
        await post(endpoint + '/visuals', v, 422)
        assert (await get(endpoint + '/visuals')).json()['revision'] == 0
        assert len(calls) == 2
        checks.append('cross-task, unknown heading/crop/source/value, unit/series conflicts and missing values reject before publication')

        saved = await post(endpoint + '/visuals', body)
        assert saved['revision'] == 1 and len(saved['items']) == 2
        assert (await post(endpoint + '/visuals', body))['revision'] == 1
        altered = copy.deepcopy(body); altered['items'][0]['caption'] = 'Changed payload'
        await post(endpoint + '/visuals', altered, 409)
        assert len(calls) == 2 and a.native.get(row['task_id']) == before
        for item in saved['items']:
            response = await get(item['content_path'])
            assert response.headers['content-type'] == 'image/png'
            assert response.content.startswith(b'\x89PNG')
            assert hashlib.sha256(response.content).hexdigest() == item['sha256']
            other_path = item['content_path'].replace(row['task_id'], other['task_id'])
            await get(other_path, 404)
        checks.append('source-bound cached crops/charts, immutable task body, idempotent local publication')

        bundle = a.native_visuals.bundle(row['task_id'])
        html = render_html(row['report'], 'Visual report fixture', row['sources'], [], visuals=bundle)
        soup = BeautifulSoup(html, 'html.parser')
        figures = soup.select('figure[data-report-visual]')
        assert len(figures) == 2
        assert soup.find('h1').find_next_sibling()['data-report-visual'] == saved['items'][0]['visual_id']
        detail = soup.find('h2', attrs={'data-native-heading-raw': 'Detail'})
        assert detail is not None
        assert detail.find_next('figure')['data-report-visual'] == saved['items'][1]['visual_id']
        assert all(img['src'].startswith('data:image/png;base64,') for img in soup.select('img'))
        assert all(a.get('href') == source_url for f in figures for a in f.select('figcaption a'))
        assert all(soup.find(id=a['href'][1:]) for a in soup.select('nav a[href^="#"]'))
        assert len(soup.select('img')) == 2, 'No duplicate appendix gallery'
        css = soup.find('style').get_text()
        assert re.search(r'figcaption[^{}]*\{[^}]*font-size:\s*\.875em[^}]*color:\s*#6f665d', css)
        assert re.search(r'\.native-citation\s*\{[^}]*font-size:\s*\.875em[^}]*color:\s*#6f665d', css)
        source_link = soup.find('a', string='Source')
        help_link = soup.find('a', string='Help')
        assert 'native-citation' in source_link.get('class', []) and 'native-citation' not in help_link.get('class', [])
        assert all('native-citation' not in a.get('class', []) for a in soup.select('nav a'))
        pdf = render_native_pdf(row['report'], 'Visual report fixture', row['sources'], [], visuals=bundle)
        assert pdf.startswith(b'%PDF')
        import pymupdf
        with pymupdf.open(stream=pdf, filetype='pdf') as document:
            text = ''.join(page.get_text() for page in document)
            assert 'Product image' in text and 'Torque comparison' in text
            assert sum(len(page.get_images()) for page in document) >= 2
            spans = [span for page in document for block in page.get_text('dict')['blocks'] for line in block.get('lines', []) for span in line['spans']]
            note = next(span for span in spans if 'From the saved source' in span['text'])
            main = next(span for span in spans if span['text'] == 'Intro.')
            assert note['size'] < main['size'] and note['color'] == int('6f665d', 16)
        from research_service.native_visual_render import markdown_with_visuals
        import markdown
        hostile = copy.deepcopy(bundle)
        hostile[0]['caption'] = '![injected](https://evil.invalid/image.png)<script>bad</script>'
        md = markdown_with_visuals(row['report'], hostile, lambda item: 'local-' + item['visual_id'] + '.png')
        md_soup = BeautifulSoup(markdown.markdown(md), 'html.parser')
        assert len(md_soup.select('img')) == 2 and all(img['src'].startswith('local-') for img in md_soup.select('img'))
        assert not md_soup.select('script,iframe')
        from research_service.native_project_storage import snapshot
        destination = Path(a.store.path).parent / 'export'
        destination.mkdir()
        archived = Path(snapshot(a.native, {'title': 'Visual report fixture', 'node_id': 'c'*32}, row, str(destination)))
        assert archived.resolve().is_relative_to(destination.resolve())
        exported = json.loads((archived / 'visuals.json').read_text(encoding='utf-8'))
        assert len(exported) == 2
        archived_html = BeautifulSoup((archived / 'report.html').read_text(encoding='utf-8'), 'html.parser')
        assert len(archived_html.select('figure[data-report-visual]')) == 2
        archived_md = BeautifulSoup(markdown.markdown((archived / 'report.md').read_text(encoding='utf-8')), 'html.parser')
        for img in archived_md.select('img'):
            path = (archived / img['src']).resolve()
            assert path.is_relative_to(archived.resolve()) and path.read_bytes().startswith(b'\x89PNG')
        assert len(archived_md.select('img')) == 2
        assert len(calls) == 2
        checks.append('chapter placement, small gray captions/citations, normal controls, anchors and safe HTML/MD/PDF/project archive without remote reads')

        next_body = {**body, 'expected_revision': 1, 'idempotency_key': uuid.uuid4().hex}
        second = await post(endpoint + '/visuals', next_body)
        assert second['revision'] == 2
        for old in saved['items']:
            await get(old['content_path'])
        await post(endpoint + '/visuals', {**body, 'idempotency_key': uuid.uuid4().hex}, 409)
        checks.append('visual revision CAS and old content remain readable')

        legacy_source = subprocess.check_output(['git', 'show', 'cf647e2:research_service/native_ui_api.py'], cwd=ROOT).decode('utf-8')
        legacy = types.ModuleType('research_service._frozen_visual_legacy_api')
        legacy.__package__ = 'research_service'
        exec(compile(legacy_source, 'cf647e2/native_ui_api.py', 'exec'), legacy.__dict__)
        for path in [endpoint + '/visuals', endpoint + '/images/discover']:
            try:
                legacy.validate_ui_request('POST', path, {})
            except ValueError:
                pass
            else:
                raise AssertionError('Legacy bridge gained unsupported write access')

        loop = asyncio.get_running_loop()
        legacy_calls = []

        class SavedResponse:
            def __init__(self, response):
                self.code, self.headers = response.status_code, response.headers
                self.body = io.BytesIO(response.content)
            def __enter__(self): return self
            def __exit__(self, *_): pass
            def read(self, count=-1): return self.body.read(count)

        class LocalASGIOpener:
            def open(self, request, timeout):
                assert request.get_method() == 'GET'
                path = urlsplit(request.full_url).path
                legacy_calls.append(path)
                response = asyncio.run_coroutine_threadsafe(client.get(path), loop).result(timeout)
                return SavedResponse(response)

        with patch.object(legacy, 'build_opener', return_value=LocalASGIOpener()):
            payload = await asyncio.to_thread(legacy.ui_request, 'GET', endpoint + '/images')
            old_manifest = payload['body']['report_visuals']
            assert payload['status'] == 200 and old_manifest['revision'] == 2
            assert old_manifest['task_id'] == row['task_id'] and old_manifest['plan_hash'] == row['plan_hash']
            assert old_manifest['report_hash'] == report_digest(row['report'])
            for item in old_manifest['items']:
                path = item['compat_content_path']
                assert path == '/api/native/images/' + item['visual_id'] + '/content'
                response = await asyncio.to_thread(legacy.ui_request, 'GET', path)
                assert response['status'] == 200 and response['encoding'] == 'base64'
                png = base64.b64decode(response['body'], validate=True)
                assert png.startswith(b'\x89PNG') and hashlib.sha256(png).hexdigest() == item['sha256']
        assert len(legacy_calls) == 3 and len(calls) == 2
        checks.append('actual frozen old MCP ui_request reads new inventory and local visual PNG via old GET routes; new writes stay blocked')

        discover = {'source_url': source_url, 'expected_plan_hash': row['plan_hash'], 'idempotency_key': uuid.uuid4().hex, 'confirmed': True}
        await post(endpoint + '/images/discover', {**discover, 'source_url': 'https://unread.invalid/page'}, 409)
        refreshed = await post(endpoint + '/images/discover', discover)
        assert refreshed['status'] == 'completed' and len(calls) == 3
        assert (await post(endpoint + '/images/discover', discover))['status'] == 'completed' and len(calls) == 3
        listing = (await get(endpoint + '/images')).json()
        assert len(listing['candidates']) == 2
        assert a.native.get(row['task_id']) == before
        assert before['model_calls'] == before['source_calls'] == 0
        checks.append('explicit source-only discovery, one fake request, unchanged research and no automatic downloads')
    return checks


def main():
    attempts = []
    with tempfile.TemporaryDirectory(prefix='report-visuals-independent-') as temporary, patch.dict(os.environ, {'RESEARCH_DB': str(Path(temporary) / 'isolated.sqlite')}), deny_external_network(attempts), patch('asyncio.create_subprocess_exec', side_effect=AssertionError('external process prohibited')):
        from research_service import app as a
        try:
            assert Path(a.store.path).parent == Path(temporary)
            checks = asyncio.run(verify(a))
            assert not attempts
            print(json.dumps({'passed': checks, 'network_attempts': attempts, 'scope': 'real isolated ASGI/SQLite/cache/local PNG + HTML/PDF; fake source transport, no live/browser/model acceptance'}, ensure_ascii=False, indent=2))
        finally:
            a.store.db.close()


if __name__ == '__main__':
    main()

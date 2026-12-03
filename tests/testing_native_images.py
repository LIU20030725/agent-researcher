"""Source-bound native image requests: ASGI/SQLite/raster with fake network boundary."""
import asyncio
import copy
import hashlib
import io
import json
import os
import socket
import sys
import tempfile
import uuid
from pathlib import Path
from unittest.mock import patch

import httpx
from PIL import Image, PngImagePlugin
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from offline_transport_guard import deny_external_network


async def verify(a, images):
    checks, calls = [], []
    payload = io.BytesIO()
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text('fixture-private-metadata', 'METADATA_SECRET_SENTINEL')
    Image.new('RGB', (64, 64), 'red').save(payload, format='PNG', pnginfo=metadata)
    response_body, response_type, response_status = payload.getvalue(), 'image/png', 200

    class FakeWeb:
        async def _single(self, url):
            calls.append(url)
            return response_status, {'content-type': response_type}, response_body

    a.native_images.web_factory = FakeWeb

    async def held(task_id):
        await asyncio.Event().wait()

    a.native.run = held
    from research_service.native_research import NativePlan, NativeStart
    from research_service.source_images import candidates, cache_dir, image_candidate
    from research_service.native_images import NativeImages
    plan = a.native.create_plan(NativePlan(query='图片离线测试', outline=['图片出处'], sources=['web']))
    task = await a.native.start(plan['plan_id'], NativeStart(expected_hash=plan['plan_hash'], idempotency_key=uuid.uuid4().hex, model='fixture', confirmed=True))
    await a.native.cancel(task['task_id'])
    task = a.native.get(task['task_id'])
    source_url = 'https://example.org/source'
    document_id = 'web:' + hashlib.sha256(source_url.encode()).hexdigest()
    discovered = candidates(BeautifulSoup('<main><figure><img src="/photo.png"><figcaption>真实来源图说明</figcaption></figure></main>', 'html.parser'), source_url, document_id)
    template = BeautifulSoup('<main><img data-src="/hero_{width}x.jpg"><img data-src="/hero_%7Bwidth%7Dx.jpg">'
                             '<img data-src="/kit_{width}x.jpg" srcset="/kit_800x.jpg 800w"></main>', 'html.parser')
    assert [asset['url'] for asset in candidates(template, source_url, document_id)] == ['https://example.org/kit_800x.jpg']
    chrome = BeautifulSoup('<main><img src="/jiucuo.png"><div class="site-logo"><img src="/unlabelled.png"></div>'
                           '<figure><img src="/silicone.png" alt="silicone pad"></figure></main>', 'html.parser')
    assert [asset['url'] for asset in candidates(chrome, source_url, document_id)] == ['https://example.org/silicone.png']
    stale = image_candidate(document_id, source_url, 'https://example.org/jiucuo.png', 'page_figure')
    bili = {'platform': 'bilibili', 'original_id': 'BV1234567890', 'content': 'saved description',
            'url': 'https://www.bilibili.com/video/BV1234567890', 'thumbnail_url': 'http://i0.hdslb.com/bfs/archive/cover.jpg'}
    saved_sources = [{'url': source_url, 'document_id': document_id, 'platform': 'web', 'content': 'saved page', 'image_candidates': [stale]},
                     bili, {**bili, 'thumbnail_url': 'https://i0.hdslb.com.example.org/untrusted.jpg'},
                     {**bili, 'url': 'https://www.bilibili.com/video/BV0987654321'}]
    observed = NativeImages.candidates({'sources': saved_sources})
    assert [(asset['url'], asset['kind'], asset['visual_analysis']) for asset in observed] == [
        ('https://i0.hdslb.com/bfs/archive/cover.jpg', 'video_cover', False)]
    task.update(status='completed', report='UNCHANGED_REPORT', sources=[{'url': source_url, 'representative_url': source_url, 'document_id': document_id, 'platform': 'web', 'read_depth': 'page_text', 'content': 'saved evidence', 'image_candidates': discovered}])
    a.native.save(task)
    original = copy.deepcopy(a.native.get(task['task_id']))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=a.app), base_url='http://testserver') as client:
        async def get(path, code=200):
            response = await client.get(path)
            assert response.status_code == code, (path, response.status_code, response.text)
            return response

        async def post(path, body, code=202):
            response = await client.post(path, json=body)
            assert response.status_code == code, (path, response.status_code, response.text)
            return response.json()

        async def settled(record):
            for _ in range(200):
                current = (await get('/api/native/images/' + record['image_request_id'])).json()
                if current['status'] not in ('queued', 'running'):
                    return current
                await asyncio.sleep(.005)
            raise AssertionError('image worker did not finish')

        endpoint = '/api/native/tasks/' + task['task_id'] + '/images'
        listing = (await get(endpoint)).json()
        assert len(listing['candidates']) == 1 and not calls
        asset = discovered[0]['asset_id']
        body = {'expected_plan_hash': task['plan_hash'], 'idempotency_key': uuid.uuid4().hex, 'confirmed': True}
        await post(endpoint + '/' + asset + '/fetch', {**body, 'url': 'https://evil.invalid/'}, 422)
        await post(endpoint + '/' + asset + '/fetch', {**body, 'confirmed': False}, 422)
        await post(endpoint + '/' + asset + '/fetch', {**body, 'expected_plan_hash': '0' * 64}, 409)
        await post(endpoint + '/' + 'f' * 64 + '/fetch', body, 404)
        assert not calls
        requested = await post(endpoint + '/' + asset + '/fetch', body)
        cached = await settled(requested)
        assert cached['status'] == 'cached' and len(calls) == 1
        content = await get(cached['content_path'])
        assert content.headers['content-type'] == 'image/png' and content.headers['x-content-type-options'] == 'nosniff'
        assert content.content.startswith(b'\x89PNG') and b'METADATA_SECRET_SENTINEL' not in content.content
        assert Image.open(io.BytesIO(content.content)).size == (64, 64)
        repeat = await post(endpoint + '/' + asset + '/fetch', body)
        assert repeat['image_request_id'] == requested['image_request_id'] and len(calls) == 1
        assert a.native.get(task['task_id']) == original
        checks.append('explicit candidate-bound fetch, safe raster cache, idempotency and unchanged research')

        cache_path = cache_dir(a.store) / (hashlib.sha256(content.content).hexdigest() + '.png')
        assert cache_path.exists()
        cache_path.write_bytes(b'corrupt')
        await get(cached['content_path'], 404)
        checks.append('tampered cached bytes are not served')

        bad_task = copy.deepcopy(original)
        bad_task['sources'][0]['image_candidates'][0]['source_url'] = 'https://unrelated.example/'
        a.native.save(bad_task)
        assert not (await get(endpoint)).json()['candidates']
        await post(endpoint + '/' + asset + '/fetch', {**body, 'idempotency_key': uuid.uuid4().hex}, 404)
        assert len(calls) == 1
        # A syntactically valid saved candidate must still reject private destinations.
        private = copy.deepcopy(original)
        candidate = private['sources'][0]['image_candidates'][0]
        candidate['url'] = 'http://127.0.0.1/private'
        candidate['asset_id'] = hashlib.sha256((document_id + '\n' + candidate['url']).encode()).hexdigest()
        a.native.save(private)
        assert not (await get(endpoint)).json()['candidates']
        assert len(calls) == 1
        checks.append('foreign source binding and private image URLs are not eligible candidates')
        a.native.save(original)

        tiny = io.BytesIO()
        Image.new('RGB', (16, 16), 'red').save(tiny, format='PNG')
        invalid_responses = [(200, 'image/svg+xml', b'<svg onload="alert(1)"></svg>'), (200, 'image/png', b'broken'),
                             (200, 'image/jpeg', payload.getvalue()), (200, 'image/png', tiny.getvalue()), (302, 'image/png', payload.getvalue())]
        for index, (status, mime, data) in enumerate(invalid_responses):
            response_body, response_type, response_status = data, mime, status
            modified = copy.deepcopy(original)
            selected = candidates(BeautifulSoup(f'<main><img src="/invalid-{index}.png"></main>', 'html.parser'), source_url, document_id)
            modified['sources'][0]['image_candidates'] = selected
            a.native.save(modified)
            request = await post(endpoint + '/' + selected[0]['asset_id'] + '/fetch', {**body, 'idempotency_key': uuid.uuid4().hex})
            failed = await settled(request)
            assert failed['status'] == 'failed' and not failed.get('content_path')
            assert failed['request_attempts'] == 1
        checks.append('SVG malformed raster MIME mismatch small dimensions and redirects never become cached content')

    from research_service.web import PublicNetworkBackend
    from research_service.bilibili import SourceError

    class ForbiddenDelegate:
        async def connect_tcp(self, *args, **kwargs):
            raise AssertionError('private DNS must be rejected before connection')

    async def resolver(host, port, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.1', port))]

    try:
        await PublicNetworkBackend(resolver=resolver, delegate=ForbiddenDelegate()).connect_tcp('public-looking.example', 443)
    except SourceError as error:
        assert error.status == 'blocked_url'
    else:
        raise AssertionError('private DNS destination accepted')
    checks.append('real public network backend rejects private DNS before socket connect')
    return checks


def main():
    attempts = []
    with tempfile.TemporaryDirectory(prefix='native-images-offline-') as temporary, patch.dict(os.environ, {'RESEARCH_DB': str(Path(temporary) / 'isolated.sqlite')}), deny_external_network(attempts), patch('asyncio.create_subprocess_exec', side_effect=AssertionError('process prohibited')):
        from research_service import app as a
        from research_service import native_images as images
        assert Path(a.store.path).parent == Path(temporary)
        try:
            checks = asyncio.run(verify(a, images))
            assert not attempts
            print(json.dumps({'scope': 'real ASGI/SQLite/raster; fake image transport and fake DNS; no live image fetch', 'passed': checks, 'network_attempts': attempts}, indent=2))
        finally:
            a.store.db.close()


if __name__ == '__main__':
    main()

"""Offline Unicode URL transport preserves candidate identity and existing guards."""
import asyncio
import hashlib
import io
import json
import sys
import uuid
from types import SimpleNamespace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT/'tests'))
from offline_transport_guard import deny_external_network
from research_service.native_images import NativeImages, image_wire_url
from research_service.bilibili import SourceError


async def verify():
    from PIL import Image
    from tempfile import TemporaryDirectory
    import httpcore
    original = 'https://www.nationstech.com/uploads/News/2026/guanjie/双核任务分工架构.jpg?说明=双核&raw=%E6%B5%8B'
    wire = image_wire_url(original)
    wire.encode('ascii')
    assert '%E5%8F%8C%E6%A0%B8' in wire and '%25E6' not in wire
    assert str(httpcore.URL(wire))
    already = 'https://example.com/%E5%8F%8C%E6%A0%B8.jpg?x=%E6%B5%8B&a=1'
    assert image_wire_url(already) == already
    assert image_wire_url('https://例子.com/图片.png').startswith('https://xn--fsqu00a.com/')
    for blocked in ('https://127.0.0.1/图片.png', 'https://192.168.1.2/图片.png', 'https://example.com/图\n片.png', 'https://user:password@example.com/图片.png'):
        try:
            image_wire_url(blocked)
        except SourceError as exc:
            assert exc.status == 'blocked_url'
        else:
            raise AssertionError('Unsafe URL was accepted')
    calls = []
    buffer = io.BytesIO()
    Image.new('RGBA', (64, 64), (200, 100, 50, 128)).save(buffer, format='PNG')
    class FakeWeb:
        async def _single(self, url):
            calls.append(url)
            url.encode('ascii')
            httpcore.URL(url)
            return 200, {'content-type':'image/png'}, buffer.getvalue()
    with TemporaryDirectory(prefix='image-wire-') as temporary:
        identity = uuid.uuid4().hex
        asset = hashlib.sha256(original.encode()).hexdigest()
        record = {'image_request_id':identity, 'status':'queued', 'candidate':{'url':original,'asset_id':asset},
                  'request_attempts':0, 'content_path':None}
        instance = NativeImages.__new__(NativeImages)
        instance.web_factory = FakeWeb
        instance.store = SimpleNamespace(path=str(Path(temporary)/'fixture.sqlite'))
        instance.slots = asyncio.Semaphore(1)
        instance.workers = {identity:None}
        instance.get = lambda key: dict(record)
        instance.save = lambda value: record.update(value)
        await instance.run(identity)
        assert calls == [wire] and record['status'] == 'cached'
        assert record['candidate']['url'] == original and record['candidate']['asset_id'] == asset
        assert record['request_attempts'] == 1 and identity not in instance.workers
        assert instance.content(identity).startswith(b'\x89PNG')
    return {'unicode_path_query_ascii_transport':True,'percent_encoding_preserved':True,
            'idna_and_private_host_guards':True,'candidate_identity_unchanged':True,'single_fake_get':len(calls)}


if __name__ == '__main__':
    attempts=[]
    with deny_external_network(attempts):
        result=asyncio.run(verify())
    assert not attempts
    print(json.dumps({**result,'network_attempts':attempts},ensure_ascii=False,indent=2))

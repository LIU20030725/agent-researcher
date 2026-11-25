"""Explicit native source-image reads with safe local raster caching."""
import asyncio
import hashlib
import json
import os
import re
import uuid

from pydantic import BaseModel, ConfigDict, Field
from typing import Literal
from .bilibili import SourceError
from .native_research import NativeConflict
from .source_images import raster, cache_dir
from .storage import now
from .web import Web, validate_url, MAX_BYTES


class FetchNativeImage(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    expected_plan_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    idempotency_key: str = Field(pattern=r'^[a-f0-9]{32}$')
    confirmed: Literal[True]


class NativeImages:
    def __init__(self, native, web_factory=None):
        self.native, self.store = native, native.store
        self.web_factory = web_factory
        self.workers = {}
        self.slots = asyncio.Semaphore(2)
        with self.store.lock:
            self.store.db.execute('CREATE TABLE IF NOT EXISTS native_image_requests (id TEXT PRIMARY KEY, request_key TEXT UNIQUE NOT NULL, task_id TEXT NOT NULL, asset_id TEXT NOT NULL, data TEXT NOT NULL)')
            self.store.db.commit()

    @staticmethod
    def candidates(task):
        found = {}
        for source in task['sources']:
            if (source.get('platform') != 'web' and source.get('extraction_backend') != 'web') or not source.get('content'):
                continue
            allowed = {source['url'], source.get('representative_url'), *source.get('aliases', [])}
            for candidate in source.get('image_candidates') or []:
                if not isinstance(candidate, dict) or candidate.get('source_url') not in allowed or candidate.get('document_id') != source.get('document_id'):
                    continue
                try:
                    source_url = validate_url(candidate['source_url'])
                    url = validate_url(candidate['url'])
                except (KeyError, SourceError):
                    continue
                document_id = 'web:' + hashlib.sha256(source_url.encode()).hexdigest()
                identity = hashlib.sha256((document_id + '\n' + url).encode()).hexdigest()
                if candidate.get('document_id') != document_id or candidate.get('asset_id') != identity:
                    continue
                found[identity] = {**candidate, 'url': url, 'source_url': source_url, 'status': 'discovered', 'visual_analysis': False}
        return list(found.values())

    def get(self, identity):
        with self.store.lock:
            row = self.store.db.execute('SELECT data FROM native_image_requests WHERE id=?', (identity,)).fetchone()
        if not row:
            raise KeyError(identity)
        return json.loads(row[0])

    def save(self, record):
        record['updated_at'] = now()
        with self.store.lock, self.store.db:
            self.store.db.execute('UPDATE native_image_requests SET data=? WHERE id=?', (json.dumps(record, ensure_ascii=False), record['image_request_id']))
        return record

    def list(self, task_id):
        task = self.native.get(task_id)
        with self.store.lock:
            rows = self.store.db.execute('SELECT data FROM native_image_requests WHERE task_id=?', (task_id,)).fetchall()
        return {'candidates': self.candidates(task), 'requests': sorted((json.loads(row[0]) for row in rows), key=lambda record: record['created_at'])}

    def start(self, task_id, asset_id, request: FetchNativeImage):
        signature = {'task_id': task_id, 'asset_id': asset_id, **request.model_dump()}
        with self.store.lock, self.store.db:
            existing = self.store.db.execute('SELECT data FROM native_image_requests WHERE request_key=?', (request.idempotency_key,)).fetchone()
            if existing:
                record = json.loads(existing[0])
                if record['request'] != signature:
                    raise NativeConflict('Image request key belongs to another request.')
                return record
            task = self.native.get(task_id)
            if task['plan_hash'] != request.expected_plan_hash:
                raise NativeConflict('Research plan changed; reload before reading an image.')
            candidate = next((candidate for candidate in self.candidates(task) if candidate['asset_id'] == asset_id), None)
            if not candidate:
                raise KeyError(asset_id)
            prior = [json.loads(row[0]) for row in self.store.db.execute('SELECT data FROM native_image_requests WHERE task_id=? AND asset_id=?', (task_id, asset_id))]
            for cached in (row for row in prior if row['status'] == 'cached'):
                try:
                    self.content(cached['image_request_id'])
                except KeyError:
                    continue  # An explicit new request may restore missing/tampered local cache.
                return cached
            if any(row['status'] in ('queued', 'running') for row in prior):
                raise NativeConflict('This image already has an active request.')
            record = {'image_request_id': uuid.uuid4().hex, 'task_id': task_id, 'asset_id': asset_id,
                      'request': signature, 'candidate': candidate, 'caption': candidate.get('caption', ''),
                      'source_url': candidate['source_url'], 'status': 'queued', 'created_at': now(), 'updated_at': now(),
                      'visual_analysis': False, 'content_path': None, 'error': None, 'request_attempts': 0,
                      'request_accounting': 'one_explicit_GET_attempt_no_redirect_no_retry', 'outcome_unknown': False}
            self.store.db.execute('INSERT INTO native_image_requests VALUES (?,?,?,?,?)',
                                  (record['image_request_id'], request.idempotency_key, task_id, asset_id, json.dumps(record, ensure_ascii=False)))
        self.workers[record['image_request_id']] = asyncio.create_task(self.run(record['image_request_id']))
        return record

    async def run(self, identity):
        temp = None
        response_received = False
        try:
            async with self.slots:
                record = self.get(identity)
                if record['status'] != 'queued':
                    return
                url = validate_url(record['candidate']['url'])
                record.update(status='running', request_attempts=1)
                self.save(record)
                client = (self.web_factory or Web)()
                async with asyncio.timeout(25):
                    status, headers, body = await client._single(url)
                response_received = True
                if status == 429:
                    raise SourceError('rate_limited', 'Image source rate limited this request; no retry.')
                if status != 200:
                    raise SourceError('redirect_required' if 300 <= status < 400 else 'http_error', 'Image response not accepted; no redirect or retry.')
                clean, width, height = raster(body, headers.get('content-type', ''))
                record = self.get(identity)
                if record['status'] != 'running':
                    return
                digest = hashlib.sha256(clean).hexdigest()
                directory = cache_dir(self.store)
                directory.mkdir(parents=True, exist_ok=True)
                temp = directory / (digest + '.' + uuid.uuid4().hex + '.tmp')
                temp.write_bytes(clean)
                os.replace(temp, directory / (digest + '.png'))
                record.update(status='cached', sha256=digest, width=width, height=height, mime_type='image/png', bytes=len(clean),
                              content_path='/api/native/images/' + identity + '/content')
                self.save(record)
        except asyncio.CancelledError:
            record = self.get(identity)
            if record['status'] in ('queued', 'running'):
                record.update(status='cancelled', error='cancelled', outcome_unknown=record['request_attempts'] > 0)
                self.save(record)
        except Exception as exc:
            record = self.get(identity)
            if record['status'] in ('queued', 'running'):
                known_local = isinstance(exc, SourceError) and exc.status in ('blocked_url', 'unconfigured', 'unsupported_content', 'content_too_large')
                record.update(status='failed', error=exc.status if isinstance(exc, SourceError) else 'image_read_failed',
                              outcome_unknown=record['request_attempts'] > 0 and not response_received and not known_local)
                self.save(record)
        finally:
            if temp and temp.is_file():
                temp.unlink()
            self.workers.pop(identity, None)

    async def cancel(self, identity):
        record = self.get(identity)
        if record['status'] in ('queued', 'running'):
            record.update(status='cancelled', error='cancelled', outcome_unknown=record['request_attempts'] > 0)
            self.save(record)
            worker = self.workers.pop(identity, None)
            if worker:
                worker.cancel()
        return self.get(identity)

    def content(self, identity):
        record = self.get(identity)
        digest = record.get('sha256', '')
        if record['status'] != 'cached' or not re.fullmatch(r'[a-f0-9]{64}', digest):
            raise KeyError(identity)
        path = cache_dir(self.store) / (digest + '.png')
        if not path.is_file() or path.stat().st_size > MAX_BYTES:
            raise KeyError(identity)
        data = path.read_bytes()
        if len(data) > MAX_BYTES or hashlib.sha256(data).hexdigest() != digest:
            raise KeyError(identity)
        return data

    def recover(self):
        with self.store.lock:
            rows = self.store.db.execute('SELECT data FROM native_image_requests').fetchall()
            for row in rows:
                record = json.loads(row[0])
                if record['status'] in ('queued', 'running'):
                    record.update(status='interrupted', error='service_restarted', outcome_unknown=record['request_attempts'] > 0)
                    self.save(record)

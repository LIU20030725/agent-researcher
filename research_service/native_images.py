"""Explicit native source-image reads with safe local raster caching."""
import asyncio
import hashlib
import json
import os
import re
import uuid
from urllib.parse import quote, urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, Field
from typing import Literal
from .bilibili import SourceError
from .native_research import NativeConflict
from .source_images import raster, cache_dir, is_image_chrome, social_image_candidate
from .storage import now
from .web import Web, validate_url, MAX_BYTES


def image_wire_url(value):
    """Encode a validated URL for httpcore without changing its asset identity."""
    checked = urlsplit(validate_url(value))
    path = quote(checked.path, safe="/%:@!$&'()*+,;=-._~")
    query = quote(checked.query, safe="/?%:@!$&'()*+,;=-._~")
    return validate_url(urlunsplit((checked.scheme, checked.netloc, path, query, '')))


def automatic_image_url(value):
    """Resolve known GitHub raw links without spending a request on a redirect."""
    parsed = urlsplit(value)
    if parsed.netloc == 'github.com':
        match = re.fullmatch(r'/([\w.-]+)/([\w.-]+)/raw/(?:refs/(?:heads|tags)/)?(.+)', parsed.path)
        if not match:
            return value
        owner, repo, asset = match.groups()
        parsed = parsed._replace(netloc='raw.githubusercontent.com', path=f'/{owner}/{repo}/{asset}')
    if parsed.netloc != 'raw.githubusercontent.com':
        return value
    path = '/' + '/'.join(part for part in parsed.path.split('/') if part and part != '.')
    return urlunsplit(parsed._replace(scheme='https', path=path, query='' if parsed.query == 'raw=true' else parsed.query))


class FetchNativeImage(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    expected_plan_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    idempotency_key: str = Field(pattern=r'^[a-f0-9]{32}$')
    confirmed: Literal[True]


class DiscoverNativeImages(FetchNativeImage):
    source_url: str = Field(min_length=1, max_length=2000)


class NativeImages:
    def __init__(self, native, web_factory=None):
        self.native, self.store = native, native.store
        self.web_factory = web_factory
        self.workers = {}
        self.slots = asyncio.Semaphore(2)
        with self.store.lock:
            self.store.db.execute('CREATE TABLE IF NOT EXISTS native_image_requests (id TEXT PRIMARY KEY, request_key TEXT UNIQUE NOT NULL, task_id TEXT NOT NULL, asset_id TEXT NOT NULL, data TEXT NOT NULL)')
            self.store.db.execute('CREATE TABLE IF NOT EXISTS native_image_discoveries (id TEXT PRIMARY KEY, request_key TEXT UNIQUE NOT NULL, task_id TEXT NOT NULL, data TEXT NOT NULL)')
            self.store.db.commit()

    @staticmethod
    def candidates(task):
        found = {}
        for source in task['sources']:
            if not source.get('content'):
                continue
            allowed = {source['url'], source.get('representative_url'), *source.get('aliases', [])}
            platform = source.get('platform')
            if platform == 'bilibili':
                cover = social_image_candidate(platform, source.get('representative_url') or source['url'],
                                               source.get('original_id'), source.get('thumbnail_url'), 'video_cover')
                if cover:
                    found[cover['asset_id']] = cover
            for candidate in source.get('image_candidates') or []:
                if not isinstance(candidate, dict) or candidate.get('source_url') not in allowed:
                    continue
                if platform == 'xiaohongshu' and candidate.get('kind') in ('post_image', 'video_cover'):
                    verified = social_image_candidate(platform, candidate['source_url'], source.get('original_id'),
                                                      candidate.get('url'), candidate['kind'])
                    if verified and candidate.get('asset_id') == verified['asset_id']:
                        found[verified['asset_id']] = verified
                    continue
                if (platform != 'web' and source.get('extraction_backend') != 'web') or candidate.get('document_id') != source.get('document_id'):
                    continue
                try:
                    source_url = validate_url(candidate['source_url'])
                    url = validate_url(candidate['url'])
                except (KeyError, SourceError):
                    continue
                if is_image_chrome(url, str(candidate.get('caption') or '')):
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
            discoveries = [json.loads(row[0]) for row in self.store.db.execute('SELECT data FROM native_image_discoveries WHERE task_id=?', (task_id,))]
        original = self.candidates(task)
        # Reuse the same source/document/asset validation for refreshed candidates.
        for discovery in discoveries:
            if discovery.get('status') != 'completed' or discovery['request']['expected_plan_hash'] != task['plan_hash']:
                continue
            source = next((source for source in task['sources'] if source['url'] == discovery['source_url']), None)
            if source:
                merged = dict(source, image_candidates=discovery['candidates'])
                original.extend(self.candidates({'sources': [merged]}))
        combined = {candidate['asset_id']: candidate for candidate in original}
        result = {'candidates': list(combined.values()), 'requests': sorted((json.loads(row[0]) for row in rows), key=lambda record: record['created_at']), 'discoveries': discoveries}
        visuals = getattr(self.native, 'visuals', None)
        if visuals is not None:
            result['report_visuals'] = visuals.get(task_id)
        return result

    async def discover(self, task_id, request: DiscoverNativeImages):
        signature = {'task_id': task_id, **request.model_dump()}
        with self.store.lock, self.store.db:
            prior = self.store.db.execute('SELECT data FROM native_image_discoveries WHERE request_key=?', (request.idempotency_key,)).fetchone()
            if prior:
                saved = json.loads(prior[0])
                if saved['request'] != signature:
                    raise NativeConflict('Image discovery key belongs to another request.')
                return saved
            task = self.native.get(task_id)
            if task['plan_hash'] != request.expected_plan_hash:
                raise NativeConflict('Research plan changed; reload before image discovery.')
            source = next((source for source in task['sources'] if source['url'] == request.source_url and source.get('content')), None)
            if not source or (source.get('platform') != 'web' and source.get('extraction_backend') != 'web'):
                raise NativeConflict('Image discovery requires an existing saved web source.')
            identity = uuid.uuid4().hex
            saved = {'discovery_id': identity, 'task_id': task_id, 'source_url': request.source_url,
                     'request': signature, 'status': 'running', 'created_at': now(), 'request_attempts': 1,
                     'request_accounting': 'one_explicit_GET_attempt_no_redirect_no_retry', 'candidates': [], 'error': None,
                     'outcome_unknown': False}
            self.store.db.execute('INSERT INTO native_image_discoveries VALUES (?,?,?,?)', (identity, request.idempotency_key, task_id, json.dumps(saved, ensure_ascii=False)))
        received = False
        try:
            from bs4 import BeautifulSoup
            from .source_images import candidates
            async with asyncio.timeout(25):
                status, headers, body = await (self.web_factory or Web)()._single(image_wire_url(request.source_url))
            received = True
            if status != 200 or 'html' not in headers.get('content-type', '').lower() or len(body) > MAX_BYTES:
                raise SourceError('image_discovery_unavailable', 'Source page was not accepted; no redirect or retry.')
            document_id = 'web:' + hashlib.sha256(request.source_url.encode()).hexdigest()
            saved.update(status='completed', candidates=candidates(BeautifulSoup(body, 'html.parser'), request.source_url, document_id),
                         source_html_sha256=hashlib.sha256(body).hexdigest(), fetched_at=now())
        except asyncio.CancelledError:
            saved.update(status='cancelled', error='cancelled', outcome_unknown=not received)
            raise
        except Exception as exc:
            saved.update(status='failed', error=exc.status if isinstance(exc, SourceError) else 'image_discovery_failed', outcome_unknown=not received)
        finally:
            saved['updated_at'] = now()
            with self.store.lock, self.store.db:
                self.store.db.execute('UPDATE native_image_discoveries SET data=? WHERE id=?', (json.dumps(saved, ensure_ascii=False), identity))
        return saved

    def start(self, task_id, asset_id, request: FetchNativeImage):
        return self._start(task_id, asset_id, request)

    def start_automatic(self, task_id, asset_id, request: FetchNativeImage):
        return self._start(task_id, asset_id, request, automatic=True)

    def _start(self, task_id, asset_id, request: FetchNativeImage, *, automatic=False):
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
            candidate = next((candidate for candidate in self.list(task_id)['candidates'] if candidate['asset_id'] == asset_id), None)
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
            if automatic:
                record['origin'] = 'report_automatic'
                record['request_accounting'] = 'one_automatic_GET_attempt_no_redirect_no_retry'
                record['fetch_url'] = automatic_image_url(candidate['url'])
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
                url = image_wire_url(record.get('fetch_url') or record['candidate']['url'])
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
            for identity, data in self.store.db.execute('SELECT id,data FROM native_image_discoveries').fetchall():
                record = json.loads(data)
                if record['status'] == 'running':
                    record.update(status='interrupted', error='service_restarted', outcome_unknown=True, updated_at=now())
                    self.store.db.execute('UPDATE native_image_discoveries SET data=? WHERE id=?', (json.dumps(record, ensure_ascii=False), identity))
            self.store.db.commit()

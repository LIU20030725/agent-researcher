"""Optional keyless YouTube discovery, oEmbed and watch-page metadata.

Each search/fetch sends <=1 fixed-origin GET. No cookies, redirects, retries,
environment proxies, media, subtitles, yt-dlp or paid fallback. Reserve each call
in the shared service ledger. Relative dates/durations stay raw display strings.
"""
import asyncio
import copy
import hashlib
import json
import os
import re
from urllib.parse import urlsplit

import httpx
from .bilibili import SourceError
from .storage import now

BACKEND_VERSION = 'youtube-public-html-oembed-v1'
VIDEO_ID = re.compile(r'[A-Za-z0-9_-]{11}')
MAX_BYTES = 2_000_000
SEARCH_URL = 'https://www.youtube.com/results'
OEMBED_URL = 'https://www.youtube.com/oembed'
WATCH_URL = 'https://www.youtube.com/watch'


_DIAGNOSTIC_MIMES = {'text/html', 'text/plain', 'application/json', 'application/octet-stream', 'application/javascript', 'text/javascript', 'other'}
_DIAGNOSTIC_MARKERS = ('has_initial_data_assignment', 'has_video_renderer', 'has_consent_marker', 'has_captcha_marker')


def safe_diagnostics(value):
    """Copy only bounded primitive diagnostics; never headers, URLs or page text."""
    if not isinstance(value, dict):
        return {}
    result = {}
    status = value.get('http_status')
    if status is None or type(status) is int and 100 <= status <= 599:
        result['http_status'] = status
    mime = value.get('content_type')
    if mime is None or isinstance(mime, str) and mime in _DIAGNOSTIC_MIMES:
        result['content_type'] = mime
    count = value.get('body_bytes_read')
    if type(count) is int and 0 <= count <= MAX_BYTES + 65536:
        result['body_bytes_read'] = count
    digest = value.get('body_sha256')
    if digest is None or isinstance(digest, str) and re.fullmatch(r'[0-9a-f]{64}', digest):
        result['body_sha256'] = digest
    for key in ('body_complete',) + _DIAGNOSTIC_MARKERS:
        if type(value.get(key)) is bool:
            result[key] = value[key]
    return result


def _text(value):
    if not isinstance(value, dict):
        return ''
    if isinstance(value.get('simpleText'), str):
        return value['simpleText']
    runs = value.get('runs')
    if not isinstance(runs, list):
        return ''
    return ''.join(r.get('text', '') for r in runs
                   if isinstance(r, dict) and isinstance(r.get('text'), str))


def _hash(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def _thumbnail(url):
    if not isinstance(url, str):
        return None
    try:
        p = urlsplit(url)
        if p.scheme == 'https' and p.hostname in ('i.ytimg.com', 'i1.ytimg.com', 'i2.ytimg.com', 'i3.ytimg.com', 'i4.ytimg.com') and not p.username and not p.password and p.port in (None,443):
            return url
    except ValueError:
        pass
    return None


def parse_search(html, query, limit):
    """Parse only actual videoRenderer records from the returned initial JSON."""
    match = re.search(r'(?:var\s+)?ytInitialData\s*=\s*', html)
    if not match:
        # Absence is not a verified empty search result.
        raise SourceError('unavailable', 'YouTube page lacks expected initial search data.')
    try:
        data, _ = json.JSONDecoder().raw_decode(html[match.end():])
    except (ValueError, RecursionError):
        raise SourceError('unavailable', 'YouTube initial search data is invalid.') from None
    if not isinstance(data, dict) or not isinstance(data.get('contents'), dict):
        raise SourceError('unavailable', 'YouTube search response lacks content structure.')
    stack, renderers, visited = [data['contents']], [], 0
    while stack:
        node = stack.pop()
        visited += 1
        if visited > 50000:
            raise SourceError('unavailable', 'YouTube search structure exceeds limits.')
        if isinstance(node, dict):
            if isinstance(node.get('videoRenderer'), dict):
                renderers.append(node['videoRenderer'])
            else:
                stack.extend(reversed(list(node.values())))
        elif isinstance(node, list):
            stack.extend(reversed(node))
    docs, seen = [], set()
    for r in renderers:
        identifier = r.get('videoId')
        if not isinstance(identifier, str) or not VIDEO_ID.fullmatch(identifier) or identifier in seen:
            continue
        seen.add(identifier)
        owner = r.get('ownerText') or r.get('longBylineText')
        title, author = _text(r.get('title')), _text(owner)
        thumbnails = r.get('thumbnail', {}).get('thumbnails', []) if isinstance(r.get('thumbnail'), dict) else []
        thumbnails = thumbnails if isinstance(thumbnails,list) else []
        thumbnail = next((_thumbnail(t.get('url')) for t in reversed(thumbnails) if isinstance(t,dict) and _thumbnail(t.get('url'))), None)
        raw = {'videoId':identifier,'title':title,'author':author,
               'lengthText':_text(r.get('lengthText')),'publishedTimeText':_text(r.get('publishedTimeText')),
               'thumbnail_url':thumbnail}
        docs.append(dict(document_id='youtube:'+identifier, platform='youtube', original_id=identifier,
            url='https://www.youtube.com/watch?v='+identifier, title=title, description='', author=author,
            published_at=None, duration_seconds=None, thumbnail_url=thumbnail, query=query, fetched_at=now(),
            read_depth='metadata', subtitle_status='not_requested', media_status='not_read',
            backend_version=BACKEND_VERSION, raw={'search':raw}, field_sha256=_hash({'search':raw})))
        if len(docs) >= limit:
            break
    return docs


def parse_watch_metadata(html, video_id):
    match = re.search(r'\bytInitialPlayerResponse\s*=\s*(?=\{)', html)
    if not match:
        raise SourceError('failed', 'YouTube watch page has no player metadata.')
    try:
        player, _ = json.JSONDecoder().raw_decode(html[match.end():])
    except (ValueError, RecursionError):
        raise SourceError('failed', 'Invalid YouTube watch metadata.') from None
    if not isinstance(player, dict):
        raise SourceError('failed', 'Invalid YouTube watch metadata.')
    playability = player.get('playabilityStatus')
    status = playability.get('status') if isinstance(playability, dict) else None
    if status in ('LOGIN_REQUIRED', 'AGE_CHECK_REQUIRED', 'CONTENT_CHECK_REQUIRED', 'AGE_VERIFICATION_REQUIRED'):
        raise SourceError('blocked', 'YouTube requires additional access verification.')
    if status != 'OK':
        raise SourceError('no_content' if status in ('ERROR', 'UNPLAYABLE') else 'failed',
                          'YouTube watch metadata is unavailable.')
    details = player.get('videoDetails')
    if not isinstance(details, dict) or details.get('videoId') != video_id:
        raise SourceError('failed', 'YouTube watch metadata does not match the requested video.')
    description = details.get('shortDescription')
    if not isinstance(description, str) or not description.strip():
        raise SourceError('no_content', 'The video has no public description.')
    thumbnail = details.get('thumbnail')
    thumbnails = thumbnail.get('thumbnails') if isinstance(thumbnail, dict) else None
    thumbnails = thumbnails if isinstance(thumbnails, list) else []
    microformat = player.get('microformat')
    renderer = microformat.get('playerMicroformatRenderer') if isinstance(microformat, dict) else None
    date = renderer.get('uploadDate') if isinstance(renderer, dict) else None
    duration = details.get('lengthSeconds')
    return {
        'id': video_id, 'title': details.get('title'), 'description': description, 'author': details.get('author'),
        'upload_date': date[:10].replace('-', '') if isinstance(date, str) and re.match(r'^\d{4}-\d{2}-\d{2}(?:$|T)', date) else None,
        'duration': int(duration) if isinstance(duration, str) and re.fullmatch(r'[0-9]{1,6}', duration) else None,
        'thumbnail': next((_thumbnail(item.get('url')) for item in reversed(thumbnails)
                           if isinstance(item, dict) and _thumbnail(item.get('url'))), None),
    }


class YouTubePublic:
    def __init__(self, *, proxy_url=None, transport=None):
        if proxy_url is not None:
            if not isinstance(proxy_url, str):
                raise SourceError('unconfigured', 'Provide an explicit HTTP(S) proxy address without credentials or path.')
            try:
                p = urlsplit(proxy_url)
                valid = p.scheme in ('http','https') and p.hostname and not p.username and not p.password and p.path in ('','/') and not p.query and not p.fragment
                p.port  # Force validation without displaying configuration.
            except (TypeError, ValueError):
                valid = False
            if not valid:
                raise SourceError('unconfigured', 'Provide an explicit HTTP(S) proxy address without credentials or path.')
        self._proxy_url, self._transport = proxy_url, transport
        self._known = {}
        self._last_diagnostics = None

    @classmethod
    def from_env(cls):
        # Opt-in configuration only; never use ambient HTTP_PROXY/HTTPS_PROXY.
        return cls(proxy_url=os.environ.get('YOUTUBE_PUBLIC_PROXY') or None)

    async def _request(self, endpoint, params):
        if endpoint not in (SEARCH_URL, OEMBED_URL, WATCH_URL):
            raise SourceError('failed', 'Unexpected YouTube endpoint.')
        self._last_diagnostics = None
        body = bytearray(); digest = hashlib.sha256(); count = 0
        status = None; mime = None; complete = False; caught = None
        try:
            async with asyncio.timeout(10):
                async with httpx.AsyncClient(proxy=None if self._transport is not None else self._proxy_url, transport=self._transport,
                        trust_env=False, follow_redirects=False, timeout=8) as client:
                    headers = {'Accept-Language': 'en-US,en;q=0.9'} if endpoint == WATCH_URL else None
                    async with client.stream('GET', endpoint, params=params, headers=headers) as response:
                        status = response.status_code
                        candidate = response.headers.get('content-type', '').split(';', 1)[0].strip().lower()[:64]
                        mime = candidate if candidate in _DIAGNOSTIC_MIMES else 'other'
                        if 300 <= status < 400:
                            target = response.headers.get('location', '')
                            code = 'challenge_required' if 'consent.youtube.com' in target or 'accounts.google.com' in target else 'blocked'
                            raise SourceError(code, 'YouTube redirected; no redirect or login attempted.')
                        if status != 200:
                            code = {401:'auth_required',403:'blocked',429:'rate_limited',404:'not_found'}.get(status,'unavailable')
                            raise SourceError(code, 'YouTube metadata unavailable (HTTP %d).' % status)
                        if endpoint == WATCH_URL and mime != 'text/html':
                            raise SourceError('failed', 'YouTube watch page did not return HTML.')
                        async for chunk in response.aiter_bytes(chunk_size=65536):
                            count += len(chunk); digest.update(chunk)
                            if len(body)+len(chunk)>MAX_BYTES:
                                body.extend(chunk[:MAX_BYTES-len(body)])
                                raise SourceError('unavailable', 'YouTube metadata response exceeds size limit.')
                            body.extend(chunk)
                        complete = True
                        text = bytes(body).decode('utf-8',errors='replace')
                        if re.search(r'<form[^>]+(?:consent\.youtube\.com|/sorry/)|id=["\']captcha|class=["\']g-recaptcha', text, re.I):
                            raise SourceError('challenge_required', 'YouTube challenge detected; no challenge handling attempted.')
                        return text
        except (SourceError, asyncio.CancelledError) as exc:
            caught = exc
            raise
        except (TimeoutError,httpx.TimeoutException):
            caught = SourceError('timeout', 'YouTube metadata request timed out.')
            raise caught from None
        except httpx.HTTPError:
            caught = SourceError('network_error', 'YouTube metadata request failed.')
            raise caught from None
        finally:
            # Markers inspect only the bounded retained prefix. False is not a
            # proof of absence, especially when body_complete is false.
            observed = bytes(body).decode('utf-8', errors='replace')
            self._last_diagnostics = safe_diagnostics({
                'http_status': status, 'content_type': mime, 'body_bytes_read': count,
                'body_sha256': digest.hexdigest() if status is not None else None, 'body_complete': complete,
                'has_initial_data_assignment': bool(re.search(r'(?:var\s+)?ytInitialData\s*=\s*', observed)),
                'has_video_renderer': 'videoRenderer' in observed,
                'has_consent_marker': bool(re.search(r'consent\.youtube\.com|consent\.google\.com', observed, re.I)),
                'has_captcha_marker': bool(re.search(r'/sorry/|captcha|g-recaptcha', observed, re.I))})
            if caught is not None:
                caught.diagnostics = dict(self._last_diagnostics)

    async def search_page(self, query, limit=5):
        if not isinstance(query,str) or not query.strip() or len(query)>500 or type(limit) is not int or not 1<=limit<=20:
            raise SourceError('failed', 'Provide a YouTube query and integer result limit 1–20.')
        text = await self._request(SEARCH_URL, {'search_query':query})
        try:
            docs = parse_search(text,query,limit)
        except SourceError as exc:
            exc.diagnostics = safe_diagnostics(self._last_diagnostics)
            raise
        for doc in docs:
            self._known[doc['original_id']] = copy.deepcopy(doc)
        while len(self._known)>100:
            self._known.pop(next(iter(self._known)))
        return {'documents':docs,'status':'success' if docs else 'empty','http_requests':1,'next_cursor':None}

    async def search(self, query, limit=5):
        return (await self.search_page(query,limit))['documents']

    async def watch_metadata(self, video_id):
        if not isinstance(video_id, str) or not VIDEO_ID.fullmatch(video_id):
            raise SourceError('failed', 'Invalid YouTube video ID.')
        html = await self._request(WATCH_URL, {'v': video_id})
        return parse_watch_metadata(html, video_id)

    async def fetch(self, video_id, query=''):
        if not isinstance(video_id,str) or not VIDEO_ID.fullmatch(video_id):
            raise SourceError('failed', 'Invalid YouTube video ID.')
        if video_id not in self._known:
            raise SourceError('unconfigured', 'Public metadata fetch requires an ID returned by this adapter search.')
        saved = self._known[video_id]
        if query and query != saved['query']:
            raise SourceError('failed', 'YouTube fetch query differs from its source search.')
        text = await self._request(OEMBED_URL, {'url':saved['url'],'format':'json'})
        try:
            data = json.loads(text)
            if not isinstance(data,dict) or data.get('type')!='video' or data.get('provider_name')!='YouTube' or not isinstance(data.get('title'),str):
                raise ValueError()
        except (ValueError,RecursionError):
            exc = SourceError('unavailable', 'YouTube oEmbed response lacks expected video metadata.')
            exc.diagnostics = safe_diagnostics(self._last_diagnostics)
            raise exc from None
        raw = {k:data[k] for k in ('title','author_name','author_url','thumbnail_url','type','provider_name') if isinstance(data.get(k),str)}
        doc = copy.deepcopy(saved)
        doc.update(title=data['title'],author=raw.get('author_name',saved['author']),
                   thumbnail_url=_thumbnail(raw.get('thumbnail_url')) or saved['thumbnail_url'],fetched_at=now())
        doc['raw']['oembed'] = raw
        doc['field_sha256'] = _hash(doc['raw'])
        return doc

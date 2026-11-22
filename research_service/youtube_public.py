"""Optional keyless YouTube discovery and oEmbed metadata, never video content.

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

    @classmethod
    def from_env(cls):
        # Opt-in configuration only; never use ambient HTTP_PROXY/HTTPS_PROXY.
        return cls(proxy_url=os.environ.get('YOUTUBE_PUBLIC_PROXY') or None)

    async def _request(self, endpoint, params):
        if endpoint not in (SEARCH_URL, OEMBED_URL):
            raise SourceError('failed', 'Unexpected YouTube endpoint.')
        try:
            async with asyncio.timeout(10):
                async with httpx.AsyncClient(proxy=None if self._transport is not None else self._proxy_url, transport=self._transport,
                        trust_env=False, follow_redirects=False, timeout=8) as client:
                    async with client.stream('GET', endpoint, params=params) as response:
                        status = response.status_code
                        if 300 <= status < 400:
                            target = response.headers.get('location', '')
                            code = 'challenge_required' if 'consent.youtube.com' in target or 'accounts.google.com' in target else 'blocked'
                            raise SourceError(code, 'YouTube redirected; no redirect or login attempted.')
                        if status != 200:
                            code = {401:'auth_required',403:'blocked',429:'rate_limited',404:'not_found'}.get(status,'unavailable')
                            raise SourceError(code, 'YouTube metadata unavailable (HTTP %d).' % status)
                        body = bytearray()
                        async for chunk in response.aiter_bytes(chunk_size=65536):
                            if len(body)+len(chunk)>MAX_BYTES:
                                raise SourceError('unavailable', 'YouTube metadata response exceeds size limit.')
                            body.extend(chunk)
                        text = bytes(body).decode('utf-8',errors='replace')
                        if re.search(r'<form[^>]+(?:consent\.youtube\.com|/sorry/)|id=["\']captcha|class=["\']g-recaptcha', text, re.I):
                            raise SourceError('challenge_required', 'YouTube challenge detected; no challenge handling attempted.')
                        return text
        except SourceError:
            raise
        except (TimeoutError,httpx.TimeoutException):
            raise SourceError('timeout', 'YouTube metadata request timed out.') from None
        except httpx.HTTPError:
            raise SourceError('network_error', 'YouTube metadata request failed.') from None

    async def search_page(self, query, limit=5):
        if not isinstance(query,str) or not query.strip() or len(query)>500 or type(limit) is not int or not 1<=limit<=20:
            raise SourceError('failed', 'Provide a YouTube query and integer result limit 1–20.')
        text = await self._request(SEARCH_URL, {'search_query':query})
        docs = parse_search(text,query,limit)
        for doc in docs:
            self._known[doc['original_id']] = copy.deepcopy(doc)
        while len(self._known)>100:
            self._known.pop(next(iter(self._known)))
        return {'documents':docs,'status':'success' if docs else 'empty','http_requests':1,'next_cursor':None}

    async def search(self, query, limit=5):
        return (await self.search_page(query,limit))['documents']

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
            raise SourceError('unavailable', 'YouTube oEmbed response lacks expected video metadata.') from None
        raw = {k:data[k] for k in ('title','author_name','author_url','thumbnail_url','type','provider_name') if isinstance(data.get(k),str)}
        doc = copy.deepcopy(saved)
        doc.update(title=data['title'],author=raw.get('author_name',saved['author']),
                   thumbnail_url=_thumbnail(raw.get('thumbnail_url')) or saved['thumbnail_url'],fetched_at=now())
        doc['raw']['oembed'] = raw
        doc['field_sha256'] = _hash(doc['raw'])
        return doc

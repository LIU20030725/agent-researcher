"""Bounded YouTube Data API reads. No captions, media download or paid fallback.

Every search/search_page/fetch/fetch_many performs at most ONE remote request.
The calling service must reserve the relevant shared daily bucket before dispatch.
No credentials are read unless explicitly supplied or from_env() is called.
"""
import html
import json
import os
import re
from datetime import date, datetime, timezone
from urllib.parse import urlsplit

import httpx
from .bilibili import SourceError
from .storage import now

BASE = 'https://www.googleapis.com/youtube/v3/'
BACKEND_VERSION = 'youtube-data-v3'
MAX_BYTES = 2_000_000
VIDEO_ID = re.compile(r'[A-Za-z0-9_-]{11}')
# Verified 2026-11-21 against the official quota calculator. Limits are project
# allocations, NOT a balance assertion. Invalid requests also consume quota.
QUOTA_POLICY = {
    'search': {'bucket': 'search_queries', 'units': 1, 'default_daily_limit': 100},
    'fetch': {'bucket': 'general', 'units': 1, 'default_daily_limit': 10000},
    'reset_timezone': 'America/Los_Angeles',
    'verified_on': '2026-11-21',
    'source': 'https://developers.google.com/youtube/data/determine_quota_cost',
}


def duration_seconds(value):
    """Parse fixed-length ISO 8601 durations; unknown/month/year values stay None."""
    if not isinstance(value, str):
        return None
    week = re.fullmatch(r'P(\d+)W', value)
    if week:
        return int(week[1]) * 604800
    match = re.fullmatch(r'P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?', value)
    if not match or not any(v is not None for v in match.groups()) or value.endswith('T'):
        return None
    days, hours, minutes, seconds = match.groups()
    result = int(days or 0) * 86400 + int(hours or 0) * 3600 + int(minutes or 0) * 60 + float(seconds or 0)
    return int(result) if result.is_integer() else result


def _timestamp(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})', value):
        return None
    try:
        return datetime.fromisoformat(value.replace('Z', '+00:00')).astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')
    except ValueError:
        return None


def brief_date_filters(brief):
    """Inclusive calendar dates -> inclusive UTC API bounds, at Python microsecond precision.

    search.list documents both bounds as inclusive. Keep the existing result
    date filter as defense in depth; do not follow pages or alter ordering.
    """
    filters = {}
    for field, parameter, clock in (
        ('date_from', 'published_after', 'T00:00:00Z'),
        ('date_to', 'published_before', 'T23:59:59.999999Z'),
    ):
        value = brief.get(field)
        if value is not None:
            day = date.fromisoformat(value)
            if day.isoformat() != value:
                raise ValueError('Research dates must use YYYY-MM-DD')
            filters[parameter] = day.isoformat() + clock
    return filters


def _text(value):
    return html.unescape(value) if isinstance(value, str) else ''


def normalize(item, query, detail=False):
    if not isinstance(item, dict):
        return None
    identifier = item.get('id')
    identifier = identifier.get('videoId') if isinstance(identifier, dict) else identifier
    if not isinstance(identifier, str) or not VIDEO_ID.fullmatch(identifier):
        return None
    snippet = item.get('snippet') if isinstance(item.get('snippet'), dict) else {}
    details = item.get('contentDetails') if isinstance(item.get('contentDetails'), dict) else {}
    thumbnails = snippet.get('thumbnails') if isinstance(snippet.get('thumbnails'), dict) else {}
    thumbnail = None
    for size in ('maxres', 'standard', 'high', 'medium', 'default'):
        image = thumbnails.get(size)
        candidate = image.get('url') if isinstance(image, dict) else None
        if not isinstance(candidate, str):
            continue
        try:
            parsed = urlsplit(candidate)
            if parsed.scheme == 'https' and parsed.hostname and (parsed.hostname == 'ytimg.com' or parsed.hostname.endswith('.ytimg.com')) and not parsed.username:
                thumbnail = candidate
                break
        except ValueError:
            continue
    description = _text(snippet.get('description'))
    return dict(document_id='youtube:' + identifier, platform='youtube', original_id=identifier,
                url='https://www.youtube.com/watch?v=' + identifier,
                title=_text(snippet.get('title')), description=description,
                author=_text(snippet.get('channelTitle')), channel_id=_text(snippet.get('channelId')),
                published_at=_timestamp(snippet.get('publishedAt')), fetched_at=now(),
                duration_seconds=duration_seconds(details.get('duration')) if detail else None,
                thumbnail_url=thumbnail, query=query,
                read_depth='description' if detail and description else 'metadata',
                subtitle_status='not_requested', backend_version=BACKEND_VERSION,
                raw={'id': identifier, 'snippet': {k: snippet[k] for k in ('title', 'description', 'channelId', 'channelTitle', 'publishedAt') if k in snippet},
                     'contentDetails': {k: details[k] for k in ('duration', 'caption') if k in details}})


class YouTube:
    def __init__(self, api_key=None, *, free_only=False, transport=None):
        self._api_key = api_key
        self.free_only = free_only is True
        self._transport = transport  # Dependency injection for offline tests only.

    @classmethod
    def from_env(cls):
        return cls(os.environ.get('YOUTUBE_API_KEY'), free_only=os.environ.get('YOUTUBE_FREE_ONLY', '').lower() == 'true')

    def configured(self):
        return self.free_only and isinstance(self._api_key, str) and bool(self._api_key.strip())

    def require_configured(self):
        if not self.configured():
            raise SourceError('unconfigured', 'YouTube requires an explicitly configured API key and free-only mode; no request sent.')

    async def _request(self, endpoint, params):
        self.require_configured()
        if endpoint not in ('search', 'videos'):
            raise ValueError('Unsupported YouTube read operation')
        try:
            async with httpx.AsyncClient(timeout=25, follow_redirects=False, transport=self._transport) as client:
                # Header avoids putting credentials in httpx URL logs. This is
                # Google's documented REST API-key transport; never retry in URL.
                async with client.stream('GET', BASE + endpoint, params=params, headers={'X-Goog-Api-Key': self._api_key}) as response:
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > MAX_BYTES:
                            raise SourceError('failed', 'YouTube response exceeds the size limit.')
                    status = response.status_code
        except httpx.RequestError:
            # Never surface request URLs, response error messages or exception chains.
            raise SourceError('network_error', 'YouTube network request failed; outcome unknown; no retry.') from None
        try:
            payload = json.loads(body)
        except (ValueError, UnicodeError):
            payload = None
        error = payload.get('error') if isinstance(payload, dict) else None
        errors = error.get('errors', []) if isinstance(error, dict) else []
        reasons = {e.get('reason') for e in errors if isinstance(e, dict) and isinstance(e.get('reason'), str)} if isinstance(errors, list) else set()
        details = error.get('details', []) if isinstance(error, dict) else []
        if isinstance(details, list):
            reasons.update(e['reason'] for e in details if isinstance(e, dict) and isinstance(e.get('reason'), str))
        if reasons & {'quotaExceeded', 'dailyLimitExceeded', 'dailyLimitExceededUnreg'}:
            raise SourceError('quota_exhausted', 'YouTube project quota exhausted; no fallback or retry.')
        if status == 429 or reasons & {'rateLimitExceeded', 'userRateLimitExceeded'}:
            raise SourceError('rate_limited', 'YouTube rate limited; no retry.')
        if status == 401 or reasons & {'keyInvalid', 'authError', 'required', 'ipRefererBlocked', 'API_KEY_INVALID', 'API_KEY_SERVICE_BLOCKED', 'API_KEY_HTTP_REFERRER_BLOCKED', 'API_KEY_IP_ADDRESS_BLOCKED', 'API_KEY_ANDROID_APP_BLOCKED', 'API_KEY_IOS_APP_BLOCKED'}:
            raise SourceError('auth_required', 'YouTube API authentication or key restrictions rejected the request.')
        if reasons & {'accessNotConfigured', 'serviceDisabled'}:
            raise SourceError('unconfigured', 'YouTube Data API is not enabled for the configured project.')
        if status != 200 or error is not None:
            raise SourceError('failed', f'YouTube request rejected (HTTP {status}); diagnostic payload withheld.')
        if not isinstance(payload, dict) or not isinstance(payload.get('items'), list):
            raise SourceError('failed', 'YouTube returned an invalid response shape.')
        return payload

    async def search_page(self, query, limit=2, *, published_after=None, published_before=None, page_token=None, order='relevance'):
        if not isinstance(query, str) or not query.strip() or len(query) > 2000:
            raise ValueError('Provide a nonempty YouTube query up to 2000 characters')
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 50:
            raise ValueError('YouTube result limit must be between 1 and 50')
        if order not in ('relevance', 'date'):
            raise ValueError('Supported YouTube ordering: relevance, date')
        params = {'part': 'snippet', 'type': 'video', 'q': query, 'maxResults': limit, 'order': order}
        dates = {}
        for parameter, value in (('publishedAfter', published_after), ('publishedBefore', published_before)):
            if value is not None:
                parsed = _timestamp(value)
                if parsed is None:
                    raise ValueError('YouTube date filters require RFC3339 timestamps with timezone')
                params[parameter] = parsed
                dates[parameter] = datetime.fromisoformat(parsed.replace('Z', '+00:00'))
        if len(dates) == 2 and dates['publishedAfter'] >= dates['publishedBefore']:
            raise ValueError('YouTube start time must precede end time')
        if page_token is not None:
            if not isinstance(page_token, str) or not re.fullmatch(r'[A-Za-z0-9_=-]{1,1024}', page_token):
                raise ValueError('Invalid YouTube page token')
            params['pageToken'] = page_token
        payload = await self._request('search', params)
        docs = [doc for item in payload['items'][:limit] if (doc := normalize(item, query)) is not None]
        token = payload.get('nextPageToken')
        if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9_=-]{1,1024}', token):
            token = None
        return {'documents': docs, 'next_page_token': token, 'quota_bucket': 'search_queries', 'quota_units': 1}

    async def search(self, query, limit=2, **kwargs):
        return (await self.search_page(query, limit, **kwargs))['documents']

    async def fetch_many(self, video_ids, query=''):
        if not isinstance(video_ids, (list, tuple)) or not 1 <= len(video_ids) <= 50 or any(not isinstance(v, str) or not VIDEO_ID.fullmatch(v) for v in video_ids):
            raise ValueError('Provide 1 to 50 valid YouTube video IDs')
        ids = list(dict.fromkeys(video_ids))
        payload = await self._request('videos', {'part': 'snippet,contentDetails', 'id': ','.join(ids)})
        return [doc for item in payload['items'] if (doc := normalize(item, query, detail=True)) is not None and doc['original_id'] in ids]

    async def fetch(self, video_id, query=''):
        docs = await self.fetch_many([video_id], query)
        if not docs:
            raise SourceError('not_found', 'YouTube video is not publicly available; deletion/private status not determined.')
        return docs[0]

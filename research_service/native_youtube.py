"""yt-dlp search and public watch-page metadata for YouTube videos."""
import re
from datetime import datetime
from urllib.parse import urlsplit
from .bilibili import SourceError
from .storage import now
from .native_social_tools import ACCOUNTING, configured_proxy, dependency_ready, run_social_tool, safe_text

DETAIL_VERSION = 'youtube-watch-description-v1'


def configuration_status():
    try:
        configured_proxy('youtube')
        status = 'unverified' if dependency_ready('yt-dlp') else 'unconfigured'
    except SourceError:
        status = 'unconfigured'
    return {'status': status, 'verified': False, 'network_checked': False,
            'capabilities': {'search': True, 'video_metadata': True, 'video_download': False, 'subtitles': False, 'comments': False},
            'request_accounting': ACCOUNTING}


class NativeYouTube:
    configuration_status = staticmethod(configuration_status)

    def __init__(self, runner=None):
        self.runner = runner or run_social_tool
        self.candidates = {}

    async def _run(self, operation, **fields):
        if not dependency_ready('yt-dlp'):
            raise SourceError('unconfigured', 'Pinned local yt-dlp dependency is unavailable.')
        return await self.runner({'platform': 'youtube', 'operation': operation,
                                  'proxy': configured_proxy('youtube'), **fields})

    @staticmethod
    def _record(row, query, read=False):
        if not isinstance(row, dict) or not re.fullmatch(r'[A-Za-z0-9_-]{11}', str(row.get('id', ''))):
            raise SourceError('failed', 'Invalid YouTube video identity.')
        identity = row['id']
        url = 'https://www.youtube.com/watch?v=' + identity
        if row.get('url') != url:
            raise SourceError('failed', 'YouTube result URL identity mismatch.')
        date = None
        if row.get('upload_date'):
            try:
                date = datetime.strptime(row['upload_date'], '%Y%m%d').date().isoformat()
            except (TypeError, ValueError):
                pass
        title, description = safe_text(row.get('title'), 1000), safe_text(row.get('description'), 30000)
        thumbnail = row.get('thumbnail_url')
        try:
            image_url = urlsplit(thumbnail or '')
            if image_url.scheme != 'https' or image_url.hostname not in ('i.ytimg.com', 'i9.ytimg.com', 'img.youtube.com') or image_url.username or image_url.password:
                thumbnail = None
        except (ValueError, TypeError):
            thumbnail = None
        result = {'platform': 'youtube', 'original_id': identity, 'document_id': 'youtube:' + identity,
                  'url': url, 'title': title or identity, 'author': safe_text(row.get('author'), 300),
                  'published_at': date, 'fetched_at': now(), 'read_depth': 'description' if read else 'metadata',
                  'provenance': 'youtube_public_watch_page' if read else 'yt_dlp_basic_metadata_no_media_or_captions',
                  'content_kind': 'video_metadata', 'query': query, 'request_accounting': ACCOUNTING,
                  'backend_version': DETAIL_VERSION if read else 'yt-dlp-2026.11.23',
                  'thumbnail_url': thumbnail, 'duration_seconds': row.get('duration_seconds')}
        if read:
            if not description.strip():
                raise SourceError('no_content', 'YouTube returned no public description.')
            content = ('视频标题：' + title + '\n视频简介：' + description).strip()
            length = row.get('description_characters') if type(row.get('description_characters')) is int else len(description)
            result.update(content=content, description=description, content_truncated=length > len(description),
                          extracted_characters=length, retained_characters=len(description),
                          video_content_read=False, transcript_read=False)
        return result

    async def search(self, query, limit=3):
        if not isinstance(query, str) or not query.strip() or len(query) > 500 or type(limit) is not int or not 1 <= limit <= 5:
            raise SourceError('failed', 'YouTube requires a bounded query and 1–5 results.')
        rows = await self._run('search', query=query, limit=limit)
        if not isinstance(rows, list) or len(rows) > limit:
            raise SourceError('failed', 'YouTube returned an invalid bounded result list.')
        results = [self._record(row, query) for row in rows]
        for row in results:
            self.candidates[(row['original_id'], query)] = row
        return results

    async def fetch(self, original_id, query):
        if (original_id, query) not in self.candidates:
            raise SourceError('failed', 'YouTube read must match this instance’s previous search result and query.')
        row = await self._run('fetch', id=original_id)
        result = self._record(row, query, True)
        if result['original_id'] != original_id:
            raise SourceError('failed', 'YouTube detail identity differs from the selected result.')
        return result

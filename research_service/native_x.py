"""Explicit local twscrape session, one bounded tool operation per search/read."""
import re
from urllib.parse import urlsplit
from .bilibili import SourceError
from .native_platform_config import UNBOUND, bound_configuration
from .storage import now
from .native_social_tools import ACCOUNTING, configured_proxy, dependency_ready, run_social_tool, safe_text, x_database


def session_configuration():
    config = bound_configuration('x')
    if config is UNBOUND:
        config = {'accounts_db': x_database()}
    if not config:
        raise SourceError('unconfigured', 'An X session is required.')
    return config


def configuration_status():
    try:
        if not dependency_ready('twscrape'):
            raise SourceError('unconfigured', 'Pinned twscrape dependency is missing.')
        session_configuration()
        configured_proxy('x')
        status = 'unverified'
    except SourceError:
        status = 'unconfigured'
    return {'status': status, 'verified': False, 'network_checked': False,
            'capabilities': {'search': True, 'post_text': True, 'comments': False, 'automatic_login': False},
            'request_accounting': ACCOUNTING}


class NativeX:
    configuration_status = staticmethod(configuration_status)

    def __init__(self, runner=None):
        self.runner = runner or run_social_tool
        self.candidates = {}

    async def _run(self, operation, **fields):
        if not dependency_ready('twscrape'):
            raise SourceError('unconfigured', 'Pinned local twscrape dependency is unavailable.')
        return await self.runner({'platform': 'x', 'operation': operation, **session_configuration(),
                                  'proxy': configured_proxy('x'), **fields})

    @staticmethod
    def _record(row, query, read=False):
        if not isinstance(row, dict) or not re.fullmatch(r'[0-9]{1,25}', str(row.get('id', ''))):
            raise SourceError('failed', 'Invalid X post identity.')
        identity = str(row['id'])
        parsed = urlsplit(row.get('url', ''))
        if parsed.scheme != 'https' or parsed.netloc not in ('x.com', 'twitter.com') or not re.fullmatch(r'/[A-Za-z0-9_]{1,15}/status/' + identity, parsed.path) or parsed.query or parsed.fragment:
            raise SourceError('failed', 'X post URL does not match the returned identity.')
        text = safe_text(row.get('text'), 30000)
        if read and not text.strip():
            raise SourceError('no_content', 'X post has no returned text.')
        result = {'platform': 'x', 'original_id': identity, 'document_id': 'x:' + identity,
                  'url': row['url'], 'title': text[:180] or 'X post ' + identity,
                  'author': safe_text(row.get('author'), 100), 'published_at': row.get('published_at'),
                  'fetched_at': now(), 'read_depth': 'post_text' if read else 'metadata',
                  'provenance': 'twscrape_explicit_local_session_single_page', 'content_kind': 'social_post',
                  'query': query, 'request_accounting': ACCOUNTING, 'backend_version': 'twscrape-0.21.1'}
        if read:
            length = row.get('text_characters') if type(row.get('text_characters')) is int else len(text)
            result.update(content=text, content_truncated=length > len(text), extracted_characters=length, retained_characters=len(text))
        return result

    async def search(self, query, limit=3):
        if not isinstance(query, str) or not query.strip() or len(query) > 500 or type(limit) is not int or not 1 <= limit <= 5:
            raise SourceError('failed', 'X requires a bounded query and 1–5 results.')
        rows = await self._run('search', query=query, limit=limit)
        if not isinstance(rows, list) or len(rows) > limit:
            raise SourceError('failed', 'X returned an invalid bounded result list.')
        results = [self._record(row, query) for row in rows]
        for row in results:
            self.candidates[(row['original_id'], query)] = row
        return results

    async def fetch(self, original_id, query):
        if (original_id, query) not in self.candidates:
            raise SourceError('failed', 'X read must match this instance’s previous search result and query.')
        row = await self._run('fetch', id=original_id)
        result = self._record(row, query, True)
        if result['original_id'] != original_id:
            raise SourceError('failed', 'X detail identity differs from the selected result.')
        return result

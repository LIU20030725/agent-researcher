"""Small opt-in probes of the same adapters that run native research."""
from dataclasses import dataclass

from .bilibili import SourceError
from .github_public import GitHubPublic
from .native_douyin_browser import ADAPTER_VERSION as DOUYIN_BROWSER_VERSION, NativeDouyinBrowser
from .native_douyin_official import NativeDouyinOfficial
from .native_github_content import NativeGitHub, _token
from .native_mediacrawler import NativeMediaCrawler, SESSION_IMPORTS
from .native_patents import NativeGooglePatents, NativeOPS
from .native_youtube import DETAIL_VERSION, NativeYouTube
from .native_x import NativeX
from .openalex_public import OpenAlexPublic


@dataclass(frozen=True)
class ProbeDefinition:
    query: str
    adapter_version: str
    maximum: int
    capabilities: tuple[str, ...]
    accounting: str = 'http_requests'


MEDIA_READ_CAPABILITIES = {'bilibili': 'description', 'xiaohongshu': 'post_text', 'zhihu': 'post_text'}
MEDIA_SEARCH_PROBE_VERSION = 'mediacrawler-client-v2-search-check'


PROBES = {
    **{platform: ProbeDefinition('机器人', 'mediacrawler-client-v3-read-check', 3,
                                 ('session', 'search', capability), 'tool_operations')
       for platform, capability in MEDIA_READ_CAPABILITIES.items()},
    'github': ProbeDefinition('gpt-researcher in:name org:assafelovic; Next.js discussions', 'github-rest-2026-03-10+graphql', 4,
                              ('search', 'readme', 'discussion_search', 'discussion_text')),
    'openalex': ProbeDefinition('Attention is All You Need', 'openalex-basic-anonymous-v1', 2, ('search', 'abstract')),
    'google_patents': ProbeDefinition('robot gripper', 'google-patents-public-v1', 2, ('search', 'abstract', 'claims')),
    'epo_ops': ProbeDefinition('robot gripper', 'epo-ops-3.2', 6, ('search', 'abstract', 'claims', 'description')),
    'douyin': ProbeDefinition('机器人', 'douyin-official-search-v1', 1, ('search', 'metadata')),
    'youtube': ProbeDefinition('Me at the zoo', DETAIL_VERSION, 2, ('search', 'description'), 'tool_operations'),
    'x': ProbeDefinition('from:nasa Artemis', 'twscrape-0.21.1', 1, ('search',), 'tool_operations'),
}


DOUYIN_BROWSER_PROBE = ProbeDefinition('机器人', DOUYIN_BROWSER_VERSION, 1,
                                       ('search', 'metadata', 'search_excerpt'), 'tool_operations')


def probe_definition(row):
    if row['id'] == 'douyin' and row.get('access_mode') == 'browser_search':
        return DOUYIN_BROWSER_PROBE
    return PROBES.get(row['id'])

REASON = {
    'unconfigured': 'authorization_or_permission_denied', 'expired': 'token_expired', 'rate_limited': 'rate_limited',
    'quota_exhausted': 'quota_exhausted', 'blocked': 'access_restricted', 'login_required': 'authorization_or_permission_denied',
    'network_error': 'network_failed', 'no_content': 'sample_content_missing', 'not_found': 'sample_content_missing',
    'failed': 'unrecognized_response', 'too_large': 'response_too_large', 'budget_exhausted': 'check_budget_exhausted',
    'runtime_unavailable': 'mediacrawler_runtime_unavailable',
    'access_denied': 'access_restricted',
    'browser_bridge_unavailable': 'browser_bridge_unavailable',
    'browser_tab_unavailable': 'browser_tab_unavailable',
    'browser_results_unavailable': 'browser_results_unavailable',
    'douyin_browser_unavailable': 'douyin_browser_unavailable',
    'douyin_daemon_version': 'douyin_daemon_version',
}


class PlatformProbe:
    def __init__(self, platform, reserve, transport=None, youtube_runner=None, definition=None):
        self.platform = platform
        self.definition = definition or PROBES[platform]
        self.reserve = reserve
        self.transport = transport
        self.youtube_runner = youtube_runner
        self.authorization = 'unverified'
        self.network = 'unverified'
        self.results = {key: {'state': 'unverified'} for key in self.definition.capabilities}

    def result(self, key, available, reason='sample_content_missing'):
        self.results[key] = {'state': 'available'} if available else {'state': 'limited', 'reason': reason}

    async def request_event(self, operation, **_):
        self.reserve(operation)

    async def github_event(self, operation, query, url):
        self.reserve(operation)

    async def attempt(self, key, operation, *, authorized=False):
        try:
            value = await operation()
        except SourceError as exc:
            reason = REASON.get(exc.status, 'unrecognized_response')
            self.results[key] = {'state': 'limited', 'reason': reason}
            if reason not in ('network_failed', 'check_budget_exhausted', 'mediacrawler_runtime_unavailable',
                              'browser_bridge_unavailable', 'browser_tab_unavailable',
                              'douyin_browser_unavailable', 'douyin_daemon_version'):
                self.network = 'responded'
            elif reason == 'network_failed' and self.network != 'responded':
                self.network = 'failed'
            if authorized:
                if reason == 'authorization_or_permission_denied':
                    self.authorization = 'denied'
                elif reason == 'token_expired':
                    self.authorization = 'expired'
            return None
        self.network = 'responded'
        if authorized:
            self.authorization = 'authorized'
        self.result(key, bool(value))
        return value

    async def single(self, operation, callback):
        # These adapters account exactly one HTTP request, or one bounded tool call.
        self.reserve(operation)
        return await callback()

    async def github(self):
        query = 'gpt-researcher in:name org:assafelovic'
        adapter = GitHubPublic(self.transport, request_event=self.github_event)
        rows = await self.attempt('search', lambda: adapter.search(query, limit=1))
        if rows:
            await self.attempt('readme', lambda: adapter.fetch(rows[0]['original_id'], query))
        if not _token():
            for capability in ('discussion_search', 'discussion_text'):
                self.results[capability] = {'state': 'unverified', 'reason': 'credential_reference_unavailable'}
            return
        query = 'repo:vercel/next.js next'
        discussion = NativeGitHub(self.transport, request_event=self.github_event)
        discussions = await self.attempt('discussion_search', lambda: discussion.search_discussions(query), authorized=True)
        if discussions:
            await self.attempt('discussion_text', lambda: discussion.fetch(discussions[0]['original_id'], query), authorized=True)

    async def search_and_detail(self, adapter, field, *, metered=False, authorized=False, body_field=None):
        query = self.definition.query
        async def search():
            return await adapter.search(query, limit=1)
        rows = await self.attempt('search', search if metered else lambda: self.single('search', search), authorized=authorized)
        if not rows:
            return None

        async def detail():
            doc = await adapter.fetch(rows[0]['original_id'], query)
            return doc if doc.get(body_field or field) else None
        return await self.attempt(field, detail if metered else lambda: self.single('read', detail), authorized=authorized)

    async def patents(self, *, ops=False):
        adapter = NativeOPS(transport=self.transport) if ops else NativeGooglePatents(transport=self.transport)
        if ops:
            adapter.request_event = self.request_event
        # Claims can be present even when the abstract is missing.
        doc = await self.search_and_detail(adapter, 'content', metered=ops, authorized=ops)
        detail = self.results.pop('content', None)
        for key in ('abstract', 'claims', *(('description',) if ops else ())):
            if doc:
                available = doc.get(key) if key != 'description' else any(x['kind'] == key for x in doc['patent_sections'])
                status = doc.get('patent_read_status', {}).get(key, {}).get('status')
                self.result(key, bool(available), REASON.get(status, 'sample_content_missing'))
            elif detail:
                self.results[key] = detail
        if ops:
            if adapter.stopped == 'unconfigured':
                self.authorization = 'denied'
            elif adapter.token and self.authorization == 'unverified':
                self.authorization = 'authorized'

    async def run(self):
        if self.platform in SESSION_IMPORTS:
            adapter = NativeMediaCrawler(self.platform)
            session = await self.attempt('session', lambda: self.single('authorize', adapter.verify_session), authorized=True)
            if session and 'search' in self.definition.capabilities:
                await self.search_and_detail(adapter, MEDIA_READ_CAPABILITIES[self.platform], body_field='content')
        elif self.platform == 'github':
            await self.github()
        elif self.platform == 'openalex':
            # This adapter returns abstract text as the content field.
            await self.search_and_detail(OpenAlexPublic(self.transport), 'content')
            if 'content' in self.results:
                self.results['abstract'] = self.results.pop('content')
        elif self.platform in ('google_patents', 'epo_ops'):
            await self.patents(ops=self.platform == 'epo_ops')
        elif self.platform == 'douyin':
            browser = self.definition == DOUYIN_BROWSER_PROBE
            adapter = NativeDouyinBrowser() if browser else NativeDouyinOfficial(self.transport, request_event=self.request_event)
            async def search():
                return await adapter.search(self.definition.query, limit=1)
            rows = await self.attempt('search', (lambda: self.single('search', search)) if browser else search, authorized=True)
            if rows is not None:
                self.result('metadata', bool(rows))
                if browser:
                    self.result('search_excerpt', any(row.get('content') for row in rows))
                    if not rows:
                        self.authorization = 'unverified'
        elif self.platform == 'youtube':
            await self.search_and_detail(NativeYouTube(runner=self.youtube_runner), 'description')
        elif self.platform == 'x':
            await self.attempt('search', lambda: self.single('search', lambda: NativeX().search(self.definition.query, limit=1)), authorized=True)

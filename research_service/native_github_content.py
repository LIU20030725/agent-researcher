"""Bounded official GitHub Issues, Releases and Discussions; no credential discovery.
Contracts: docs.github.com/en/rest/issues/issues, /rest/releases/releases,
/en/graphql/guides/using-the-graphql-api-for-discussions.
"""
import inspect
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit
import httpx
from .github_public import GitHubPublic
from .bilibili import SourceError
from .native_platform_config import bound_configuration, UNBOUND
from .storage import now

_QUERY_QUALIFIER = re.compile(r'\b[\w-]+:(?:"[^"]*"|\S+)')
_TOPIC_WORD = re.compile(r'[a-z][a-z0-9]{2,}|[\u3400-\u9fff]{2,}', re.I)
_QUERY_FILLER = frozenset('about and compare comparison does for from github issue latest official open project repo research source the use using versus what where which with'.split())


def matches_issue_topic(issue, query, repositories):
    """Require a repository or title match before an Issue may be fetched."""
    url = issue.get('html_url')
    if not isinstance(url, str):
        return False
    try:
        repository = '/'.join(urlsplit(url).path.strip('/').split('/')[:2]).casefold()
    except ValueError:
        return False
    explicit = re.findall(r'\brepo:([a-z0-9_.-]+/[a-z0-9_.-]+)', query.casefold())
    if explicit:
        return repository in explicit
    if repository in repositories:
        return True
    query_terms = set(_TOPIC_WORD.findall(_QUERY_QUALIFIER.sub('', query).casefold())) - _QUERY_FILLER
    subject = repository + ' ' + str(issue.get('title') or '').casefold()
    subject_words = set(_TOPIC_WORD.findall(subject))
    return any(term in subject_words or (ord(term[0]) > 127 and term in subject) for term in query_terms)


def _token():
    bound = bound_configuration('github')
    if bound is not UNBOUND:
        return bound
    return external_token()


def external_token():
    value = os.environ.get('RESEARCH_GITHUB_TOKEN_FILE', '')
    try:
        path = Path(value)
        if not value or not path.is_absolute() or not path.is_file() or path.stat().st_size > 4096:
            return None
        token = path.read_text(encoding='utf-8').strip()
        return token if token and all(33 <= ord(c) <= 126 for c in token) else None
    except (OSError, UnicodeError):
        return None


def configuration_status(token=UNBOUND):
    if token is UNBOUND:
        token = _token()
    return {'status': 'unverified', 'network_checked': False, 'capabilities': ['repository_readme', 'issue_text', 'release_notes', 'discussion_text'],
            'components': {'repositories': 'unverified', 'issues': 'unverified', 'releases': 'unverified', 'discussions': 'unverified' if token else 'unconfigured'}}


class NativeGitHub:
    manages_request_events = True
    configuration_status = staticmethod(configuration_status)

    def __init__(self, transport=None, request_event=None):
        self.transport, self.request_event = transport, request_event
        self.token = _token()
        self.repo = GitHubPublic(transport, request_event=self._event)
        self.candidates = {}
        self.last_component_states = {}
        self.blocked = {}
        self.round = 0

    async def _event(self, operation, query, url):
        if self.request_event:
            result = self.request_event(operation, query, url)
            if inspect.isawaitable(result):
                await result

    async def _request(self, path, query, *, params=None, payload=None, token=None, operation='search'):
        lane = 'graphql' if payload is not None else 'rest'
        if lane in self.blocked:
            raise SourceError(self.blocked[lane], 'GitHub channel stopped after authorization or rate limit failure.')
        url = 'https://api.github.com' + path
        await self._event(operation, query, url)
        headers = {'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2026-03-10', 'User-Agent': 'CodexResearchLocal/0.1'}
        if token:
            headers['Authorization'] = 'Bearer ' + token
        try:
            async with httpx.AsyncClient(transport=self.transport, trust_env=False, follow_redirects=False, timeout=25) as client:
                async with client.stream('POST' if payload is not None else 'GET', url, params=params, json=payload, headers=headers) as response:
                    status = response.status_code
                    error = ('rate_limited' if status == 429 or (status == 403 and (response.headers.get('retry-after') or response.headers.get('x-ratelimit-remaining') == '0')) else 'unconfigured' if status in (401, 403) else 'no_content' if status == 404 else 'failed')
                    if status != 200:
                        if error in ('rate_limited', 'unconfigured'):
                            self.blocked[lane] = error
                        raise SourceError(error, 'GitHub returned HTTP ' + str(status) + '; no retries or credential fallback.')
                    raw = bytearray()
                    async for chunk in response.aiter_bytes():
                        raw.extend(chunk)
                        if len(raw) > 2_000_000:
                            raise SourceError('failed', 'GitHub response exceeds size limit.')
                    if token and token.encode() in raw:
                        raise SourceError('failed', 'Sensitive response was withheld.')
                    try:
                        data = json.loads(raw)
                    except (ValueError, UnicodeError):
                        raise SourceError('failed', 'Malformed GitHub JSON.') from None
        except httpx.RequestError:
            raise SourceError('network_error', 'GitHub request failed; no retry.') from None
        if payload is not None:
            if not isinstance(data, dict) or data.get('errors'):
                errors = data.get('errors', []) if isinstance(data, dict) else []
                rate = any(isinstance(e, dict) and e.get('type') == 'RATE_LIMITED' for e in errors)
                error = 'rate_limited' if rate else 'unconfigured'
                self.blocked[lane] = error
                raise SourceError(error, 'GitHub GraphQL denied or could not complete this request.')
            data = data.get('data')
        return data

    def _row(self, item, kind, query, repo=None):
        if not isinstance(item, dict):
            raise SourceError('failed', 'Malformed GitHub item.')
        url = item.get('url' if kind == 'discussion' else 'html_url', '')
        parsed = urlsplit(url)
        parts = parsed.path.strip('/').split('/')
        if parsed.scheme != 'https' or parsed.netloc != 'github.com' or parsed.query or parsed.fragment or len(parts) < 4:
            raise SourceError('failed', 'GitHub content URL identity mismatch.')
        found_repo = GitHubPublic._repo('/'.join(parts[:2]))
        if repo and repo != found_repo:
            raise SourceError('failed', 'GitHub repository identity mismatch.')
        repo = found_repo
        if kind == 'issue':
            identity = item.get('number')
            valid = type(identity) is int and identity > 0 and parts[2:] == ['issues', str(identity)] and not item.get('pull_request')
        elif kind == 'release':
            identity = item.get('id')
            valid = type(identity) is int and identity > 0 and len(parts) >= 5 and parts[2:4] == ['releases', 'tag'] and not item.get('draft')
        else:
            identity = item.get('id')
            valid = isinstance(identity, str) and 0 < len(identity) <= 200 and len(parts) == 4 and parts[2] == 'discussions' and parts[3].isdigit() and (item.get('repository') or {}).get('nameWithOwner') == repo and (item.get('repository') or {}).get('isPrivate') is False
        if not valid:
            raise SourceError('failed', 'Invalid GitHub content identity.')
        oid = kind + ':' + repo + ':' + str(identity)
        author = item.get('author' if kind != 'issue' else 'user') or {}
        row = dict(platform='github', original_id=oid, document_id='github:' + oid, url=url, title=item.get('title') or item.get('name') or item.get('tag_name') or url,
                   author=author.get('login'), published_at=item.get('createdAt') or item.get('published_at') or item.get('created_at'), fetched_at=now(),
                   read_depth='metadata', content_kind=kind, query=query, provenance='github_official_' + ('graphql' if kind == 'discussion' else 'rest'), repository_url='https://github.com/' + repo)
        self.candidates[(oid, query)] = (row, kind, repo, identity)
        return row

    async def search_discussions(self, query):
        if not self.token:
            raise SourceError('unconfigured', 'Discussion requires an explicitly configured access token.')
        data = await self._request('/graphql', query, token=self.token, payload={'query': 'query($q:String!){search(query:$q,type:DISCUSSION,first:1){nodes{... on Discussion{id title url createdAt author{login} repository{nameWithOwner isPrivate}}}}}', 'variables': {'q': query + ' is:public'}})
        if not isinstance(data, dict) or not isinstance(data.get('search'), dict) or not isinstance(data['search'].get('nodes'), list):
            raise SourceError('failed', 'Malformed discussion search.')
        return [self._row(item, 'discussion', query) for item in data['search']['nodes'][:1]]

    async def search(self, query, limit=3):
        if not isinstance(query, str) or not query.strip() or len(query) > 256 or type(limit) is not int or not 1 <= limit <= 5:
            raise SourceError('failed', 'GitHub requires a concise query and 1–5 results.')
        self.last_component_states = dict(configuration_status(self.token)['components'])
        if 'rest' in self.blocked:
            raise SourceError(self.blocked['rest'], 'GitHub REST channel stopped.')
        try:
            repositories = await self.repo.search(query, limit)
        except SourceError as exc:
            if exc.status in ('rate_limited', 'unconfigured'):
                self.blocked['rest'] = exc.status
            raise
        matching_repositories = {row['original_id'].casefold() for row in repositories}
        lanes = ['issues', 'releases', 'discussions', 'repositories']
        offset = self.round % len(lanes)
        self.round += 1
        lanes = lanes[offset:] + lanes[:offset]
        results = []
        for lane in lanes:
            if len(results) >= limit:
                break
            try:
                rows = []
                if lane == 'repositories':
                    rows = repositories
                elif lane == 'issues':
                    data = await self._request('/search/issues', query, params={'q': query + ' is:issue is:public', 'per_page': 1, 'page': 1})
                    if not isinstance(data, dict) or not isinstance(data.get('items'), list):
                        raise SourceError('failed', 'Malformed issues search.')
                    issues = [i for i in data['items'][:1] if isinstance(i, dict) and not i.get('pull_request')]
                    rows = [self._row(i, 'issue', query) for i in issues if matches_issue_topic(i, query, matching_repositories)]
                    if issues and not rows:
                        self.last_component_states[lane] = 'topic_mismatch'
                        continue
                elif lane == 'releases' and repositories:
                    repo = repositories[0]['original_id']
                    data = await self._request('/repos/' + repo + '/releases', query, params={'per_page': 1, 'page': 1})
                    if not isinstance(data, list):
                        raise SourceError('failed', 'Malformed releases list.')
                    rows = [self._row(i, 'release', query, repo) for i in data[:1] if isinstance(i, dict) and not i.get('draft')]
                elif lane == 'discussions':
                    rows = await self.search_discussions(query)
                self.last_component_states[lane] = 'ok' if rows else 'no_content'
                results.extend(rows[:limit - len(results)] if lane == 'repositories' else rows[:1])
            except SourceError as exc:
                self.last_component_states[lane] = exc.status
                if exc.status == 'rate_limited' or ('rest' in self.blocked and lane != 'discussions'):
                    raise
        return results[:limit]

    async def fetch(self, original_id, query):
        if (original_id, query) not in self.candidates:
            if (original_id, query) not in self.repo.candidates:
                raise SourceError('failed', 'Content must belong to this exact search.')
            if 'rest' in self.blocked:
                raise SourceError(self.blocked['rest'], 'GitHub REST channel stopped.')
            try:
                return await self.repo.fetch(original_id, query)
            except SourceError as exc:
                if exc.status in ('rate_limited', 'unconfigured'):
                    self.blocked['rest'] = exc.status
                raise
        prior, kind, repo, identity = self.candidates[(original_id, query)]
        if kind == 'discussion':
            if not self.token:
                raise SourceError('unconfigured', 'Discussion requires the explicitly configured token file.')
            data = await self._request('/graphql', query, token=self.token, operation='read', payload={'query': 'query($id:ID!){node(id:$id){... on Discussion{id title url body createdAt author{login} repository{nameWithOwner isPrivate}}}}', 'variables': {'id': identity}})
            item = data.get('node') if isinstance(data, dict) else None
        else:
            item = await self._request('/repos/' + repo + '/' + ('issues' if kind == 'issue' else 'releases') + '/' + str(identity), query, operation='read')
        checked = self._row(item, kind, query, repo)
        if checked['original_id'] != original_id or checked['url'] != prior['url']:
            raise SourceError('failed', 'Detail changed the bound GitHub identity.')
        body = item.get('body')
        if not isinstance(body, str) or not body.strip() or '\x00' in body:
            raise SourceError('no_content', 'GitHub item has no readable body.')
        return {**prior, 'content': body[:30000], 'read_depth': {'issue': 'issue_text', 'release': 'release_notes', 'discussion': 'discussion_text'}[kind],
                'content_truncated': len(body) > 30000, 'extracted_characters': len(body), 'retained_characters': min(len(body), 30000),
                'comments_read': False, 'fetched_at': now()}

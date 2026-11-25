"""Anonymous GitHub repository search and README reads only.
Official contracts: https://docs.github.com/en/rest/search/search
https://docs.github.com/en/rest/repos/contents#get-a-repository-readme
"""
import base64
import binascii
import re
import inspect
from urllib.parse import urlsplit
from .public_json import PublicJSON
from .bilibili import SourceError
from .storage import now


class GitHubPublic:
    def __init__(self, transport=None, request_event=None):
        self.request_event = request_event
        self.http = PublicJSON('https://api.github.com', transport, {'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2026-03-10'})
        self.candidates = {}

    async def _event(self, operation, query, path):
        if self.request_event:
            result = self.request_event(operation, query, 'https://api.github.com' + path)
            if inspect.isawaitable(result):
                await result

    @staticmethod
    def _repo(value):
        if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}', value) or value.split('/')[1] in ('.', '..'):
            raise SourceError('failed', 'Invalid repository identity.')
        return value

    async def search(self, query, limit=3):
        if not isinstance(query, str) or not query.strip() or len(query) > 256 or type(limit) is not int or not 1 <= limit <= 5:
            raise SourceError('failed', 'GitHub needs a concise repository query and 1–5 results.')
        await self._event('search', query, '/search/repositories')
        data = await self.http.get('/search/repositories', {'q': query, 'per_page': limit, 'page': 1})
        if not isinstance(data.get('items'), list):
            raise SourceError('failed', 'Malformed repository search response.')
        docs = []
        for item in data['items'][:limit]:
            if not isinstance(item, dict) or item.get('private') is True:
                continue
            repo = self._repo(item.get('full_name'))
            if item.get('html_url') != 'https://github.com/' + repo:
                raise SourceError('failed', 'Repository URL identity mismatch.')
            row = dict(platform='github', original_id=repo, document_id='github:' + repo, url=item['html_url'],
                       title=repo, description=item.get('description') or '', author=repo.split('/')[0],
                       published_at=item.get('created_at'), updated_at=item.get('updated_at'), fetched_at=now(),
                       read_depth='metadata', query=query, search_incomplete=data.get('incomplete_results') is True,
                       provenance='github_official_rest_anonymous_repository_metadata', backend_version='github-rest-2026-03-10')
            self.candidates[(repo, query)] = row
            docs.append(row)
        return docs

    async def fetch(self, original_id, query):
        repo = self._repo(original_id)
        prior = self.candidates.get((repo, query))
        if not prior:
            raise SourceError('failed', 'README must belong to a result of this exact search.')
        await self._event('read', query, '/repos/' + repo + '/readme')
        data = await self.http.get('/repos/' + repo + '/readme')
        parsed = urlsplit(data.get('html_url') or '')
        if parsed.scheme != 'https' or parsed.netloc != 'github.com' or not parsed.path.startswith('/' + repo + '/blob/') or parsed.query or parsed.fragment:
            raise SourceError('failed', 'README URL is not bound to the searched repository.')
        if data.get('encoding') != 'base64' or not isinstance(data.get('content'), str):
            raise SourceError('no_content', 'README body is unavailable in the bounded API response.')
        try:
            content = base64.b64decode(''.join(data['content'].split()), validate=True).decode('utf-8')
        except (ValueError, UnicodeError, binascii.Error):
            raise SourceError('failed', 'README is not valid base64 UTF-8 text.') from None
        if not content.strip() or '\x00' in content:
            raise SourceError('no_content', 'README has no readable text.')
        truncated = len(content) > 30000
        return {**prior, 'url': data['html_url'], 'repository_url': prior['url'], 'read_depth': 'text_excerpt' if truncated else 'page_text',
                'content': content[:30000], 'content_truncated': truncated, 'extracted_characters': len(content),
                'retained_characters': min(len(content), 30000), 'fetched_at': now(), 'content_kind': 'repository_readme',
                'provenance': 'github_official_rest_anonymous_readme', 'readme_sha': data.get('sha')}

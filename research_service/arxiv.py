"""Public arXiv Atom API; abstracts only, no PDF/full-text claim."""
import re
import xml.etree.ElementTree as ET
import httpx
from .bilibili import SourceError
from .storage import now

NS = {'a': 'http://www.w3.org/2005/Atom'}
ENDPOINT = 'https://export.arxiv.org/api/query'


class Arxiv:
    async def request(self, params):
        try:
            async with httpx.AsyncClient(timeout=25, follow_redirects=False) as client:
                response = await client.get(ENDPOINT, params=params, headers={'User-Agent': 'CodexResearchLocal/0.1 (bounded academic research)'})
        except httpx.RequestError:
            raise SourceError('network_error', 'arXiv network request failed; no retry.') from None
        if response.status_code == 429:
            raise SourceError('rate_limited', 'arXiv rate limited; no retry.')
        if response.status_code != 200:
            raise SourceError('failed', f'arXiv HTTP {response.status_code}; no retry.')
        if len(response.content) > 2_000_000:
            raise SourceError('failed', 'arXiv response exceeds size limit.')
        try:
            root = ET.fromstring(response.content)
        except ET.ParseError:
            raise SourceError('failed', 'arXiv returned malformed Atom.') from None
        if root.tag != '{http://www.w3.org/2005/Atom}feed':
            raise SourceError('failed', 'arXiv returned a non-Atom feed.')
        docs = []
        for entry in root.findall('a:entry', NS):
            url = entry.findtext('a:id', '', NS)
            if '/api/errors' in url:
                raise SourceError('failed', 'arXiv rejected the query.')
            if not re.match(r'https?://arxiv\.org/abs/', url):
                continue
            original_id = url.split('/abs/', 1)[1]
            docs.append(dict(document_id='arxiv:' + original_id, platform='arxiv', original_id=original_id,
                             url='https://arxiv.org/abs/' + original_id,
                             title=' '.join(entry.findtext('a:title', '', NS).split()),
                             author=[a.findtext('a:name', '', NS) for a in entry.findall('a:author', NS)],
                             published_at=entry.findtext('a:published', None, NS), fetched_at=now(),
                             updated_at=entry.findtext('a:updated', None, NS),
                             description=entry.findtext('a:summary', '', NS).strip(), read_depth='abstract',
                             backend_version='arxiv-atom-v1', raw=ET.tostring(entry, encoding='unicode')))
        return docs

    async def search(self, query, limit=2):
        docs = await self.request({'search_query': 'all:"' + query.replace('"', ' ') + '"', 'start': 0, 'max_results': limit})
        for doc in docs:
            doc['query'] = query
        return docs

    async def fetch(self, paper_id, query):
        if not re.fullmatch(r'(?:\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?', paper_id):
            raise ValueError('Invalid arXiv ID')
        docs = await self.request({'id_list': paper_id, 'max_results': 1})
        if not docs:
            raise SourceError('failed', 'Requested arXiv record is unavailable.')
        docs[0]['query'] = query
        return docs[0]

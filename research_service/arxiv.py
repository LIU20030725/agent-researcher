"""Public arXiv Atom API; abstracts only, no PDF/full-text claim."""
import re
import asyncio
import time
from contextlib import asynccontextmanager
import xml.etree.ElementTree as ET
import httpx
from .bilibili import SourceError
from .storage import now

NS = {'a': 'http://www.w3.org/2005/Atom'}
ENDPOINT = 'https://export.arxiv.org/api/query'
PAPER_ID = re.compile(r'(?:\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?/\d{7})(?:v[1-9]\d*)?')
_gate = asyncio.Lock()
_last_dispatch = float('-inf')


@asynccontextmanager
async def arxiv_slot():
    """One service-wide connection and >=3 seconds between request starts."""
    global _last_dispatch
    async with _gate:
        await asyncio.sleep(max(0, 3.0 - (time.monotonic() - _last_dispatch)))
        _last_dispatch = time.monotonic()
        yield


def build_query(query):
    terms = re.findall(r'[\w.-]+', query, flags=re.UNICODE)
    if not terms or len(terms) > 12 or any(len(term) > 40 for term in terms):
        raise SourceError('failed', 'Provide up to 12 concise arXiv query terms in source_queries.arxiv.')
    if any(re.search(r'[\u4e00-\u9fff]', term) and len(term) > 12 for term in terms):
        raise SourceError('failed', 'Long Chinese research question needs concise scholarly query terms in source_queries.arxiv.')
    return ' AND '.join('all:"' + term + '"' for term in terms)


class Arxiv:
    slot = staticmethod(arxiv_slot)

    async def request(self, params, _slot_held=False):
        if not _slot_held:
            async with arxiv_slot():
                return await self.request(params, _slot_held=True)
        try:
            async with httpx.AsyncClient(timeout=25, follow_redirects=False) as client:
                response = await client.get(ENDPOINT, params=params, headers={'User-Agent': 'CodexResearchLocal/0.1 (bounded academic research)'})
        except httpx.RequestError:
            raise SourceError('network_error', 'arXiv network request failed; no retry.') from None
        if response.status_code == 429:
            raise SourceError('rate_limited', 'arXiv rate limited; no retry.')
        if response.status_code in (401, 403):
            error = SourceError('access_denied', 'arXiv public API denied this request; this does not establish an account or query problem.')
            error.http_status = response.status_code
            raise error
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
            if not PAPER_ID.fullmatch(original_id):
                continue
            summary = entry.findtext('a:summary', '', NS).strip()
            docs.append(dict(document_id='arxiv:' + original_id, platform='arxiv', original_id=original_id,
                             url='https://arxiv.org/abs/' + original_id,
                             title=' '.join(entry.findtext('a:title', '', NS).split()),
                             author=[a.findtext('a:name', '', NS) for a in entry.findall('a:author', NS)],
                             published_at=entry.findtext('a:published', None, NS), fetched_at=now(),
                             updated_at=entry.findtext('a:updated', None, NS),
                             description=summary, read_depth='abstract', content_truncated=False,
                             extracted_characters=len(summary), retained_characters=len(summary),
                             backend_version='arxiv-atom-v1', raw=ET.tostring(entry, encoding='unicode')))
        return docs

    async def search(self, query, limit=2, _slot_held=False):
        docs = await self.request({'search_query': build_query(query), 'start': 0, 'max_results': limit}, _slot_held=_slot_held)
        for doc in docs:
            doc['query'] = query
        return docs

    async def fetch(self, paper_id, query):
        if not PAPER_ID.fullmatch(paper_id):
            raise ValueError('Invalid arXiv ID')
        docs = await self.request({'id_list': paper_id, 'max_results': 1})
        if not docs:
            raise SourceError('failed', 'Requested arXiv record is unavailable.')
        returned = docs[0]['original_id']
        if (re.search(r'v\d+$', paper_id) and returned != paper_id) or (not re.search(r'v\d+$', paper_id) and re.sub(r'v\d+$', '', returned) != paper_id):
            raise SourceError('failed', 'arXiv returned a different paper/version than requested.')
        docs[0]['query'] = query
        return docs[0]

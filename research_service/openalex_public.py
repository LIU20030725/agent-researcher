"""Anonymous OpenAlex basic Works queries; no keys, paid credits or PDF fetching.
Official current contract: https://help.openalex.org/api/authentication/
"""
import re
from .public_json import PublicJSON
from .bilibili import SourceError
from .storage import now


class OpenAlexPublic:
    def __init__(self, transport=None):
        self.http = PublicJSON('https://api.openalex.org', transport)
        self.candidates = {}

    @staticmethod
    def _id(value):
        if not isinstance(value, str) or not re.fullmatch(r'https://openalex.org/W[0-9]+', value):
            raise SourceError('failed', 'Invalid OpenAlex work identity.')
        return value.rsplit('/', 1)[1]

    async def search(self, query, limit=3):
        if not isinstance(query, str) or not query.strip() or len(query) > 2000 or type(limit) is not int or not 1 <= limit <= 5:
            raise SourceError('failed', 'OpenAlex needs a query and 1–5 results.')
        data = await self.http.get('/works', {'search': query, 'per-page': limit, 'page': 1})
        if not isinstance(data.get('results'), list):
            raise SourceError('failed', 'Malformed OpenAlex search response.')
        docs = []
        for item in data['results'][:limit]:
            if not isinstance(item, dict):
                raise SourceError('failed', 'Malformed work search item.')
            identity = self._id(item.get('id'))
            row = dict(platform='openalex', original_id=identity, document_id='openalex:' + identity,
                       url=item['id'], title=item.get('display_name') or identity, read_depth='metadata',
                       published_at=item.get('publication_date'), fetched_at=now(), query=query,
                       provenance='openalex_official_anonymous_work_metadata', backend_version='openalex-basic-anonymous-v1')
            self.candidates[(identity, query)] = row
            docs.append(row)
        return docs

    async def fetch(self, original_id, query):
        if not isinstance(original_id, str) or not re.fullmatch(r'W[0-9]+', original_id) or (original_id, query) not in self.candidates:
            raise SourceError('failed', 'Work must belong to a result of this exact search.')
        data = await self.http.get('/works/' + original_id)
        if self._id(data.get('id')) != original_id:
            raise SourceError('failed', 'OpenAlex work identity mismatch.')
        index = data.get('abstract_inverted_index')
        if not isinstance(index, dict) or not index:
            raise SourceError('no_content', 'This work has no openly supplied abstract; metadata is not full text.')
        positions = {}
        for word, offsets in index.items():
            if not isinstance(word, str) or not word or len(word) > 1000 or not isinstance(offsets, list):
                raise SourceError('failed', 'Malformed abstract index.')
            for offset in offsets:
                if type(offset) is not int or not 0 <= offset < 50000 or offset in positions:
                    raise SourceError('failed', 'Malformed abstract position.')
                positions[offset] = word
        if not positions or set(positions) != set(range(max(positions) + 1)):
            raise SourceError('failed', 'Incomplete abstract position index.')
        content = ' '.join(positions[i] for i in range(len(positions)))
        truncated = len(content) > 30000
        authorships = data.get('authorships') or []
        if not isinstance(authorships, list):
            raise SourceError('failed', 'Malformed work authorships.')
        authors = [item['author'].get('display_name') for item in authorships if isinstance(item, dict) and isinstance(item.get('author'), dict)]
        doi = data.get('doi')
        if not isinstance(doi, str) or not re.fullmatch(r'https://doi.org/10\.[0-9]{4,9}/[^\s]+', doi):
            doi = None
        return {**self.candidates[(original_id, query)], 'title': data.get('display_name') or original_id,
                'doi': doi, 'author': [author for author in authors if isinstance(author, str)],
                'published_at': data.get('publication_date'), 'fetched_at': now(), 'read_depth': 'abstract',
                'content': content[:30000], 'content_truncated': truncated, 'extracted_characters': len(content),
                'retained_characters': min(len(content), 30000), 'provenance': 'openalex_official_anonymous_abstract', 'content_kind': 'paper_abstract'}

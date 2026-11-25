"""Crossref checks for already-known DOIs, never search or another evidence source.
Official contract: https://www.crossref.org/documentation/retrieve-metadata/rest-api/
No credential, Plus-token, mail-address discovery, content/link fetch or retry.
"""
import asyncio
import copy
from datetime import date
import inspect
import re
import unicodedata
from urllib.parse import quote, unquote, urlsplit
from .bilibili import SourceError
from .public_json import PublicJSON
from .storage import now


def normalize_doi(value):
    if not isinstance(value, str) or len(value) > 2048:
        return None
    value = value.strip()
    if value.lower().startswith(('https://', 'http://')):
        try:
            parsed = urlsplit(value)
            if parsed.hostname not in ('doi.org', 'dx.doi.org') or parsed.username or parsed.password or parsed.port is not None or parsed.query or parsed.fragment:
                return None
            value = unquote(parsed.path.lstrip('/'), errors='strict')
        except (ValueError, UnicodeError):
            return None
    value = re.sub(r'^doi:\s*', '', value, flags=re.I)
    if not re.fullmatch(r'10\.\d{4,9}/[^\s<>"\x00-\x1f\x7f]{1,1000}', value):
        return None
    return value.lower()


def _strings(value, limit=1000):
    items = value if isinstance(value, list) else []
    return [item[:limit] for item in items[:100] if isinstance(item, str) and item.strip()]


def _date(value):
    if not isinstance(value, dict):
        return None
    parts = value.get('date-parts')
    if not isinstance(parts, list) or not parts or not isinstance(parts[0], list) or not 1 <= len(parts[0]) <= 3:
        return None
    parts = parts[0]
    if any(type(n) is not int for n in parts):
        return None
    try:
        date(parts[0], parts[1] if len(parts) > 1 else 1, parts[2] if len(parts) > 2 else 1)
    except (ValueError, OverflowError):
        return None
    return {'date_parts': parts, 'precision': ('year', 'month', 'day')[len(parts)-1],
            'value': '-'.join(str(n).zfill(4 if i == 0 else 2) for i, n in enumerate(parts))}


def _metadata(message, doi):
    if not isinstance(message, dict) or normalize_doi(message.get('DOI')) != doi:
        raise SourceError('failed', 'Crossref returned a different or absent DOI identity.')
    authors = []
    for author in (message.get('author') if isinstance(message.get('author'), list) else [])[:100]:
        if not isinstance(author, dict):
            continue
        row = {key: author[key][:500] for key in ('given', 'family', 'name') if isinstance(author.get(key), str)}
        if row:
            authors.append(row)
    # Abstract, references, resource links, full-text links and counts are deliberately excluded.
    return {'doi': doi, 'titles': _strings(message.get('title'), 2000), 'authors': authors,
            'container_titles': _strings(message.get('container-title')), 'publisher': message.get('publisher', '')[:1000] if isinstance(message.get('publisher'), str) else '',
            'type': message.get('type') if isinstance(message.get('type'), str) else None,
            'volume': str(message.get('volume') or '')[:100], 'issue': str(message.get('issue') or '')[:100],
            'pages': str(message.get('page') or '')[:100], 'issn': _strings(message.get('ISSN'), 30),
            'dates': {field: parsed for field in ('published', 'published-print', 'published-online', 'issued', 'created', 'deposited', 'indexed') if (parsed := _date(message.get(field)))}}


def _title_key(value):
    return ''.join(c for c in unicodedata.normalize('NFKC', value).casefold() if c.isalnum())


def _comparisons(existing, metadata):
    if not isinstance(existing, dict):
        return {}
    comparisons = {}
    prior = existing.get('title')
    titles = metadata['titles']
    if isinstance(prior, str) and prior.strip() and titles:
        comparisons['title'] = {'state': 'matched' if any(_title_key(prior) == _title_key(t) for t in titles) else 'different',
                                'saved': prior[:2000], 'crossref': titles}
    prior_doi = normalize_doi(existing.get('doi'))
    if prior_doi:
        comparisons['doi'] = {'state': 'matched' if prior_doi == metadata['doi'] else 'different', 'saved': prior_doi, 'crossref': metadata['doi']}
    # Publication/deposit/index dates are not interchangeable; expose without rewriting source dates.
    return comparisons


class NativeCrossref:
    manages_request_events = True

    def __init__(self, transport=None, request_event=None):
        self.http = PublicJSON('https://api.crossref.org', transport)
        self.request_event = request_event
        self.cache = {}
        self.blocked_status = None
        self.lock = asyncio.Lock()

    async def check(self, doi, existing=None):
        identity = normalize_doi(doi)
        base = {'provider': 'crossref', 'doi': identity, 'metadata': None, 'comparisons': {},
                'evidence_role': 'metadata_check_only', 'usable_body': False, 'content_read': False,
                'adds_evidence_source': False, 'checked_at': now(), 'request_performed': False, 'cache_hit': False,
                'note': 'Crossref deposited metadata does not verify research claims, full text, or source correctness; differing titles require review.'}
        if identity is None:
            return {**base, 'status': 'invalid_doi'}
        async with self.lock:
            if identity in self.cache:
                result = copy.deepcopy(self.cache[identity])
                result.update(cache_hit=True, request_performed=False)
            elif self.blocked_status:
                result = {**base, 'status': self.blocked_status, 'channel_stopped': True}
            else:
                path = '/works/' + quote(identity, safe='')
                if self.request_event:
                    pending = self.request_event(operation='metadata_check', query=identity, url='https://api.crossref.org' + path)
                    if inspect.isawaitable(pending):
                        await pending
                result = {**base, 'request_performed': True}
                try:
                    response = await self.http.get(path)
                    if response.get('status') != 'ok' or response.get('message-type') != 'work':
                        raise SourceError('failed', 'Unexpected Crossref metadata envelope.')
                    result.update(status='matched', metadata=_metadata(response.get('message'), identity))
                except SourceError as exc:
                    result['status'] = 'not_found' if exc.status == 'no_content' else exc.status
                    if exc.status in ('rate_limited', 'unconfigured', 'quota_exhausted'):
                        self.blocked_status = exc.status
                        result['channel_stopped'] = True
                self.cache[identity] = copy.deepcopy(result)
            if result['metadata']:
                result['comparisons'] = _comparisons(existing, result['metadata'])
                if any(item['state'] == 'different' for item in result['comparisons'].values()):
                    result['status'] = 'metadata_mismatch'
            return result

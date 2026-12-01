"""Native patent adapters: existing public parser and explicit free-account OPS.
OPS specification: https://ops.epo.org/wsdl/ops.yaml (3.2).
Authentication: official OPS reference guide 1.3.20, section 2.3.2.
"""
import asyncio
import base64
import json
import os
import re
import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
import xml.etree.ElementTree as ET

import httpx
from .bilibili import SourceError
from .native_platform_config import bound_configuration, UNBOUND
from .patents_public import PublicPatents, PublicPatentConfig
from .storage import now


class NativeGooglePatents:
    def __init__(self, config=None, transport=None):
        bound = bound_configuration('google_patents')
        if config is None and bound is not UNBOUND:
            config = PublicPatentConfig(**bound)
        self.adapter = PublicPatents(config, transport=transport)
        self.candidates = {}

    def configuration_status(self):
        return self.adapter.configuration_status()

    async def search(self, query, limit=3):
        rows = await self.adapter.search(query, limit)
        for row in rows:
            row['platform'] = 'google_patents'
            self.candidates[(row['original_id'], query)] = row
        return rows

    async def fetch(self, original_id, query):
        candidate = self.candidates.get((original_id, query))
        if not candidate:
            raise SourceError('failed', 'Patent detail must match a result from this exact search.')
        doc = await self.adapter.fetch(candidate['url'], query)
        if doc['original_id'] != original_id:
            raise SourceError('failed', 'Patent publication mismatch.')
        parts = ([doc['abstract']] if doc.get('abstract') else []) + [f'Claim {index + 1}: {claim}' for index, claim in enumerate(doc.get('claims', []))]
        content = '\n\n'.join(parts)
        if not content.strip():
            raise SourceError('no_content', 'Patent has no saved abstract or claims; metadata is not full text.')
        return {**doc, 'platform': 'google_patents', 'content': content[:50000], 'content_truncated': len(content) > 50000,
                'extracted_characters': len(content), 'retained_characters': min(len(content), 50000),
                'content_kind': 'patent_claims_and_abstract' if doc.get('claims') else 'patent_abstract',
                'provenance': 'google_patents_public_html', 'request_accounting': 'single_http_request'}


@dataclass(frozen=True)
class OPSConfig:
    enabled: bool = False
    free_only: bool = True
    free_account_confirmed: bool = False
    consumer_key: str = field(default='', repr=False)
    consumer_secret: str = field(default='', repr=False)

    @classmethod
    def from_env(cls):
        filename = os.getenv('RESEARCH_EPO_OPS_CONFIG')
        if not filename:
            return cls()
        try:
            path = Path(filename)
            if not path.is_absolute() or not path.is_file() or path.stat().st_size > 32768:
                return cls()
            data = json.loads(path.read_text(encoding='utf-8-sig'))
            if not isinstance(data, dict):
                return cls()
            if set(data) - {'enabled', 'free_only', 'free_account_confirmed', 'consumer_key', 'consumer_secret'}:
                return cls()
            if any(type(data.get(key, False)) is not bool for key in ('enabled', 'free_only', 'free_account_confirmed')):
                return cls()
            if any(not isinstance(data.get(key, ''), str) for key in ('consumer_key', 'consumer_secret')):
                return cls()
            return cls(**data)
        except (OSError, ValueError, TypeError):
            return cls()

    def ready(self):
        return self.enabled is True and self.free_only is True and self.free_account_confirmed is True and bool(self.consumer_key.strip() and self.consumer_secret.strip())


def _xml(body):
    if b'<!DOCTYPE' in body.upper() or b'<!ENTITY' in body.upper():
        raise SourceError('failed', 'OPS XML declarations are not allowed.')
    try:
        return ET.fromstring(body)
    except ET.ParseError:
        raise SourceError('failed', 'Malformed OPS XML.') from None


def _elements(element, name):
    return [node for node in element.iter() if node.tag.rsplit('}', 1)[-1] == name]


def _text(element):
    return ' '.join(''.join(element.itertext()).split())


def _date(value):
    try:
        return date(int(value[:4]), int(value[4:6]), int(value[6:8])).isoformat() if re.fullmatch(r'\d{8}', value or '') else None
    except ValueError:
        return None


class NativeOPS:
    manages_request_events = True
    search_interval = 6.0

    def __init__(self, config=None, transport=None):
        bound = bound_configuration('epo_ops')
        if config is None and bound is not UNBOUND:
            config = OPSConfig(**bound)
        self.config = config or OPSConfig.from_env()
        self.transport = transport
        self.token = None
        self.expires = 0
        self.candidates = {}
        self.request_event = None
        self.stopped = None
        self.last_search = float('-inf')

    def configuration_status(self):
        return {'status': 'unverified' if self.config.ready() else 'unconfigured', 'provider': 'epo_ops',
                'free_only': True, 'api_key_required': True, 'capabilities': ['title_abstract_search', 'abstract', 'fulltext_availability', 'available_claims', 'available_description'],
                'request_accounting': 'each_auth_search_read_HTTP_recorded', 'verified': False}

    async def _request(self, method, path, *, operation, query='', params=None, data=None, headers=None):
        if not self.config.ready():
            raise SourceError('unconfigured', 'Explicit non-paying OPS account configuration is required.')
        if self.stopped:
            raise SourceError(self.stopped, 'OPS channel stopped; no automatic retry or token refresh.')
        url = 'https://ops.epo.org' + path
        if self.request_event:
            result = self.request_event(operation=operation, query=query, url=url)
            if __import__('inspect').isawaitable(result):
                await result
        try:
            async with httpx.AsyncClient(timeout=25, follow_redirects=False, transport=self.transport, trust_env=False) as client:
                async with client.stream(method, url, params=params, data=data, headers={'Accept': 'application/xml', **(headers or {})}) as response:
                    if 'x-registeredpayingquotaperweek-used' in response.headers:
                        self.stopped = 'unconfigured'
                        raise SourceError('unconfigured', 'OPS reports a paying-account quota; free-only route stopped.')
                    if response.status_code in (403, 429) and (response.status_code == 429 or response.headers.get('x-rejection-reason')):
                        self.stopped = 'rate_limited'
                        raise SourceError('rate_limited', 'OPS free quota or rate limit reached; no retry.')
                    if response.status_code in (401, 403):
                        self.stopped = 'unconfigured'
                        raise SourceError('unconfigured', 'OPS authorization rejected; no automatic refresh.')
                    if response.status_code == 404:
                        raise SourceError('no_content', 'OPS publication content not found.')
                    if response.status_code != 200:
                        raise SourceError('failed', 'OPS returned HTTP ' + str(response.status_code) + '; no redirect or retry.')
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > 2_000_000:
                            raise SourceError('failed', 'OPS response exceeds size limit.')
                    if response.headers.get('x-registeredquotaperweek-used', '').isdigit() and int(response.headers['x-registeredquotaperweek-used']) >= 4_000_000_000:
                        self.stopped = 'rate_limited'
                    if operation != 'authorize' and any(secret.encode() in body for secret in (
                        self.config.consumer_key, self.config.consumer_secret, self.token,
                    ) if secret and len(secret) >= 8):
                        raise SourceError('failed', 'Sensitive response was withheld.')
                    return bytes(body)
        except httpx.RequestError:
            raise SourceError('network_error', 'OPS request failed; details withheld and no retry.') from None

    async def _authorize(self, query):
        if self.token:
            if time.monotonic() >= self.expires:
                self.stopped = 'unconfigured'
                raise SourceError('unconfigured', 'OPS token expired; no automatic refresh.')
            return
        credentials = base64.b64encode((self.config.consumer_key + ':' + self.config.consumer_secret).encode()).decode()
        raw = await self._request('POST', '/3.2/auth/accesstoken', operation='authorize', query=query,
                                  data={'grant_type': 'client_credentials'}, headers={'Authorization': 'Basic ' + credentials, 'Accept': 'application/json'})
        try:
            result = json.loads(raw)
            token = result['access_token']
            duration = int(result['expires_in'])
            if not isinstance(token, str) or not token or len(token) > 4096 or not 0 < duration <= 86400:
                raise ValueError()
        except (ValueError, KeyError, TypeError):
            raise SourceError('failed', 'OPS returned an invalid authorization response; values withheld.') from None
        self.token, self.expires = token, time.monotonic() + duration

    @staticmethod
    def _identity(doc):
        country, number, kind = doc.get('country', ''), doc.get('doc-number', ''), doc.get('kind', '')
        if not re.fullmatch(r'[A-Z]{2}', country) or not re.fullmatch(r'[A-Za-z0-9]{1,24}', number) or not re.fullmatch(r'[A-Z][0-9]?', kind):
            raise SourceError('failed', 'OPS publication identity is malformed.')
        return country + number + kind, country + '.' + number + '.' + kind

    def _metadata(self, doc, query):
        publication, docdb = self._identity(doc)
        titles = _elements(doc, 'invention-title')
        title = next((_text(title) for title in titles if title.get('lang') == 'en'), _text(titles[0]) if titles else publication)
        dates = [_text(value) for reference in _elements(doc, 'publication-reference') for value in _elements(reference, 'date')]
        author = [_text(name) for inventor in _elements(doc, 'inventor-name') for name in _elements(inventor, 'name')]
        url = 'https://ops.epo.org/3.2/rest-services/published-data/publication/docdb/' + docdb + '/abstract'
        return dict(document_id='patents:' + publication, platform='epo_ops', original_id=publication, publication_number=publication,
                    docdb_reference=docdb, family_id=doc.get('family-id'), title=title, url=url, author=list(dict.fromkeys(author)),
                    published_at=next((value for raw in dates if (value := _date(raw))), None), fetched_at=now(), query=query,
                    read_depth='metadata', provenance='epo_ops_official_bibliography', request_accounting='single_http_request')

    async def search(self, query, limit=3):
        if not isinstance(query, str) or not query.strip() or len(query) > 1000 or type(limit) is not int or not 1 <= limit <= 5:
            raise SourceError('failed', 'OPS needs a concise query and 1–5 results.')
        terms = ' '.join(re.findall(r'[\w.-]+', query, re.UNICODE))
        if not terms:
            raise SourceError('failed', 'OPS query has no searchable terms.')
        await self._authorize(query)
        await asyncio.sleep(max(0, self.search_interval - (time.monotonic() - self.last_search)))
        self.last_search = time.monotonic()
        body = await self._request('GET', '/3.2/rest-services/published-data/search/biblio', operation='search', query=query,
                                   params={'q': 'ta all "' + terms + '"', 'Range': '1-' + str(limit)}, headers={'Authorization': 'Bearer ' + self.token})
        root = _xml(body)
        docs = _elements(root, 'exchange-document')
        if not docs:
            results = _elements(root, 'biblio-search')
            if not results or not any(item.get('total-result-count') == '0' for item in results):
                raise SourceError('failed', 'OPS search response has no recognizable result envelope.')
        rows = []
        for doc in docs[:limit]:
            row = self._metadata(doc, query)
            self.candidates[(row['original_id'], query)] = row
            rows.append(row)
        return rows

    async def fetch(self, original_id, query):
        prior = self.candidates.get((original_id, query))
        if not prior:
            raise SourceError('failed', 'OPS read must match a result of this exact search.')
        await self._authorize(query)
        from .native_ops_text import availability, constituent
        base = '/3.2/rest-services/published-data/publication/docdb/' + prior['docdb_reference']
        statuses, sections, abstract = {}, [], ''
        try:
            body = await self._request('GET', base + '/abstract', operation='read', query=query, headers={'Authorization': 'Bearer ' + self.token})
            docs = _elements(_xml(body), 'exchange-document')
            matched = [doc for doc in docs if self._identity(doc)[0] == original_id]
            if len(matched) != 1:
                raise SourceError('failed', 'OPS detail publication identity mismatch.')
            abstracts = _elements(matched[0], 'abstract')
            preferred = next((node for node in abstracts if node.get('lang') == 'en'), abstracts[0] if abstracts else None)
            abstract = _text(preferred) if preferred is not None else ''
            statuses['abstract'] = {'status': 'read' if abstract else 'no_content', 'url': prior['url'], 'content_truncated': len(abstract) > 20000}
        except SourceError as exc:
            statuses['abstract'] = {'status': exc.status, 'url': prior['url']}
        advertised = {}
        if not self.stopped:
            try:
                body = await self._request('GET', base + '/fulltext', operation='availability', query=query,
                    headers={'Authorization': 'Bearer ' + self.token, 'Accept': 'application/fulltext+xml'})
                advertised = availability(_xml(body), original_id)
                statuses['availability'] = {'status': 'checked', 'url': 'https://ops.epo.org' + base + '/fulltext', 'available': advertised}
            except SourceError as exc:
                statuses['availability'] = {'status': exc.status, 'url': 'https://ops.epo.org' + base + '/fulltext'}
        else:
            statuses['availability'] = {'status': 'not_dispatched', 'reason': self.stopped}
        for kind in ('claims', 'description'):
            url = 'https://ops.epo.org' + base + '/' + kind
            if self.stopped:
                statuses[kind] = {'status': 'not_dispatched', 'reason': self.stopped, 'url': url}
                continue
            if kind not in advertised:
                statuses[kind] = {'status': 'unavailable' if statuses['availability']['status'] == 'checked' else 'availability_unverified', 'url': url}
                continue
            try:
                body = await self._request('GET', base + '/' + kind, operation='read_' + kind, query=query,
                    headers={'Authorization': 'Bearer ' + self.token, 'Accept': 'application/fulltext+xml'})
                section = constituent(_xml(body), original_id, kind, advertised[kind], url)
                sections.append(section)
                statuses[kind] = {'status': 'read', 'url': url, 'language': section['language'], 'content_truncated': section['content_truncated']}
            except SourceError as exc:
                statuses[kind] = {'status': exc.status, 'url': url}
        parts = ([abstract[:20000]] if abstract else []) + [section['kind'].upper() + ' (' + section['language'] + ')\n' + section['content'] for section in sections]
        content = '\n\n'.join(parts)
        if not content:
            raise SourceError(self.stopped or 'no_content', 'OPS returned no readable abstract, claims or description for this exact publication.')
        description_read = any(section['kind'] == 'description' for section in sections)
        claims = [entry['text'] for section in sections if section['kind'] == 'claims' for entry in section['entries']]
        return {**prior, 'url': sections[0]['url'] if sections else prior['url'], 'content': content, 'abstract': abstract[:20000], 'claims': claims,
                'read_depth': 'partial_text' if description_read else 'claims' if claims else 'abstract',
                'content_truncated': len(abstract) > 20000 or any(section['content_truncated'] for section in sections),
                'extracted_characters': len(abstract) + sum(section['extracted_characters'] for section in sections),
                'retained_characters': len(content), 'patent_sections': sections, 'patent_read_status': statuses,
                'source_urls': list(dict.fromkeys(([prior['url']] if abstract else []) + [section['url'] for section in sections])),
                'channel_status': self.stopped, 'full_patent_read': False, 'drawings_read': False, 'legal_status_read': False,
                'fetched_at': now(), 'content_kind': 'patent_text_sections' if sections else 'patent_abstract',
                'provenance': 'epo_ops_official_constituents' if sections else 'epo_ops_official_abstract'}

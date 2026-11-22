"""Explicit public Google Patents backend; one bounded GET per operation.

No account, cookies, API key, retries, redirects, attachment fetches or legal
inference. Caller reserves its durable source budget before search/fetch.
Optional proxy is an explicit caller setting, never inherited from environment.
"""
import asyncio
from dataclasses import dataclass, field
from datetime import date
import hashlib
import json
import os
import re
from urllib.parse import urlencode, urlsplit

import httpx
from bs4 import BeautifulSoup
from .bilibili import SourceError
from .patents import normalize_patent
from .storage import now

ORIGIN = 'https://patents.google.com'
BACKEND_VERSION = 'google-patents-public-v1'
SEARCH_BYTES = 2_000_000
DETAIL_BYTES = 8 * 1024 * 1024
DEADLINE_SECONDS = 9.5
CHUNK_BYTES = 65536
_ID = r'([A-Z]{2}[A-Z0-9]{3,30})'
_LANGUAGE = r'([a-z]{2}(?:-[A-Z]{2})?)'


def publication_reference(value):
    if not isinstance(value, str):
        raise ValueError('Expected a publication ID or exact Google Patents URL.')
    match = re.fullmatch(_ID, value)
    if match:
        return match.group(1), 'en'
    match = re.fullmatch(r'(?:https://patents\.google\.com/)?patent/' + _ID + '/' + _LANGUAGE, value)
    if not match:
        raise ValueError('Expected a publication ID or exact Google Patents URL; no query/fragment/other host.')
    return match.group(1), match.group(2)


def _clean(value):
    if not isinstance(value, str):
        return None
    text = re.sub(r'\s+', ' ', BeautifulSoup(value, 'html.parser').get_text(' ', strip=True)).strip()
    return text or None


def _plain(value):
    return re.sub(r'\s+', ' ', value).strip() or None


def _date(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        return None


def _document(item, query, *, detail=False, requested=None, raw_fields=None):
    doc = normalize_patent(item, query, detail=detail, requested_id=requested)
    if doc is None:
        raise SourceError('failed', 'Public patent record is missing a valid publication ID.')
    doc.update(provider='google_patents_public', backend_version=BACKEND_VERSION,
               available={name:bool(doc.get(name)) for name in ('title', 'abstract', 'snippet', 'claims', 'priority_date', 'published_at', 'inventors', 'assignees')})
    if raw_fields is not None:
        doc['raw']['public_fields'] = raw_fields
    return doc


def parse_search(body, query, limit):
    """Parse saved JSON only; no network. Empty must be explicit, not swallowed."""
    if not isinstance(body, bytes) or len(body) > SEARCH_BYTES:
        raise SourceError('too_large', 'Public search input exceeds parser byte limit.')
    if type(limit) is not int or not 1 <= limit <= 10:
        raise ValueError('Patent result limit must be 1-10.')
    try:
        payload = json.loads(body)
    except (ValueError, UnicodeError):
        raise SourceError('blocked', 'Public patent search returned non-JSON or a challenge page.') from None
    result = payload.get('results') if isinstance(payload, dict) else None
    clusters = result.get('cluster') if isinstance(result, dict) else None
    if not isinstance(clusters, list):
        raise SourceError('failed', 'Public patent result schema missing; not an empty search.')
    docs, seen = [], set()
    for cluster in clusters:
        if not isinstance(cluster, dict) or not isinstance(cluster.get('result'), list):
            raise SourceError('failed', 'Malformed public patent cluster.')
        for row in cluster['result']:
            if not isinstance(row, dict) or not isinstance(row.get('patent'), dict):
                continue  # Scholar/non-patent results are not publications.
            patent = row['patent']
            try:
                identifier, language = publication_reference(row.get('id'))
                declared, _ = publication_reference(patent.get('publication_number'))
            except ValueError:
                continue
            if identifier != declared:
                raise SourceError('failed', 'Search result URL and publication number disagree.')
            if identifier in seen:
                continue
            seen.add(identifier)
            item = dict(publication_number=identifier, patent_id=f'patent/{identifier}/{language}',
                        title=_clean(patent.get('title')), snippet=_clean(patent.get('snippet')),
                        inventor=_clean(patent.get('inventor')), assignee=_clean(patent.get('assignee')),
                        priority_date=_date(patent.get('priority_date')), filing_date=_date(patent.get('filing_date')),
                        publication_date=_date(patent.get('publication_date')))
            public = {k:patent[k] for k in ('publication_number','title','snippet','priority_date','filing_date','publication_date','inventor','assignee') if k in patent}
            doc = _document(item, query, raw_fields=public)
            doc['raw'].update(response_sha256=hashlib.sha256(body).hexdigest(), http_requests=1)
            docs.append(doc)
            if len(docs) == limit:
                return docs
    if not docs and any(cluster.get('result') for cluster in clusters):
        raise SourceError('failed', 'Search contained records but no valid bound patent IDs; not an empty search.')
    return docs


def parse_detail(body, requested_id, query):
    """Extract numbered claim containers once; unnumbered wrappers are not claims."""
    if not isinstance(body, bytes) or len(body) > DETAIL_BYTES:
        raise SourceError('too_large', 'Public detail input exceeds parser byte limit.')
    identifier, language = publication_reference(requested_id)
    soup = BeautifulSoup(body, 'lxml')
    identity = soup.select_one('dd[itemprop="publicationNumber"]')
    if identity is None:
        raise SourceError('blocked', 'Public page lacks primary publication identity; challenge or unsupported HTML.')
    actual = identity.get_text(' ', strip=True)
    if actual != identifier:
        raise SourceError('failed', 'Patent page publication identity differs from the requested ID.')
    title_meta = soup.select_one('meta[name="DC.title"]')
    title = _plain(title_meta.get('content', '')) if title_meta else None
    abstract_nodes = soup.select('section[itemprop="abstract"] div.abstract')
    abstract = _plain(abstract_nodes[0].get_text(' ', strip=True)) if len(abstract_nodes) == 1 else None
    sections = soup.select('section[itemprop="claims"]')
    claims, locations, seen, issues = [], [], set(), []
    declared_count = None
    all_nodes = text_nodes = 0
    if len(sections) == 1:
        section = sections[0]
        count = section.select_one('[itemprop="count"]')
        if count and re.fullmatch(r'\d{1,5}', count.get_text(strip=True)):
            declared_count = int(count.get_text(strip=True))
        all_nodes, text_nodes = len(section.select('div.claim')), len(section.select('div.claim-text'))
        for node in section.select('div.claim[id][num]'):
            cid, number = node.get('id'), node.get('num')
            if not re.fullmatch(r'CLM-\d{5}', cid or '') or not re.fullmatch(r'\d{5}', number or '') or int(number) < 1 or int(cid[4:]) != int(number):
                issues.append('invalid_claim_identity'); continue
            if node.find_parent('div', attrs={'class':'claim','id':re.compile(r'^CLM-')}):
                issues.append('nested_numbered_claim'); continue
            if cid in seen:
                issues.append('duplicate_claim_identity'); continue
            seen.add(cid)
            # Avoid including another numbered claim if malformed markup nests it.
            if node.select('div.claim[id][num]'):
                issues.append('nested_numbered_claim'); continue
            text = _plain(node.get_text(' ', strip=True))
            if text:
                claims.append(text);locations.append(dict(index=len(claims),field=f'claims[{len(claims)-1}]',source_id=cid,source_number=int(number)))
        if declared_count is not None and declared_count != len(claims):
            issues.append('claim_count_mismatch')
    elif len(sections) > 1:
        issues.append('multiple_claim_sections')
    if issues:
        # Ambiguity must not silently produce a claimed complete claims reading.
        claims, locations = [], []
    dates = {}
    for field, selector in [('priority_date','time[itemprop="priorityDate"]'),('filing_date','time[itemprop="filingDate"]'),('publication_date','time[itemprop="publicationDate"]')]:
        node = soup.select_one(selector)
        dates[field] = node.get('datetime') or node.get_text(strip=True) if node else None
    def names(prop):
        return list(dict.fromkeys(filter(None,(_plain(n.get_text(' ',strip=True)) for n in soup.select(f'dd[itemprop="{prop}"]')))))
    item=dict(publication_number=identifier,patent_id=f'patent/{identifier}/{language}',title=title,abstract=abstract,claims=claims,
              inventors=names('inventor'),assignees=names('assigneeOriginal'),**{k:_date(v) for k,v in dates.items()})
    doc=_document(item,query,detail=True,requested=identifier,raw_fields={'publication_number':actual,'date_texts':dates})
    doc.update(claim_locations=locations,claims_status='ambiguous_not_accepted' if issues else 'retrieved' if claims else 'not_returned')
    doc['raw'].update(response_sha256=hashlib.sha256(body).hexdigest(),html_bytes=len(body),http_requests=1,
                      extraction={'claim_nodes':len(claims),'all_div_claim_nodes':all_nodes,'claim_text_nodes':text_nodes,'declared_count':declared_count,'issues':issues,'abstract_nodes':len(abstract_nodes)},
                      claims_text_sha256=[hashlib.sha256(t.encode()).hexdigest() for t in claims])
    return doc


@dataclass(frozen=True)
class PublicPatentConfig:
    enabled: bool = False
    proxy: str | None = field(default=None, repr=False)

    def __post_init__(self):
        if type(self.enabled) is not bool:
            raise ValueError('Public patent enabled must be a boolean.')
        if self.proxy is not None:
            if not isinstance(self.proxy, str) or any(c.isspace() for c in self.proxy):
                raise ValueError('Invalid explicit public patent proxy.')
            try:
                value=urlsplit(self.proxy)
                value.port
            except ValueError:
                raise ValueError('Invalid explicit public patent proxy.') from None
            if value.scheme not in ('http','https') or not value.hostname or value.username or value.password or value.query or value.fragment or value.path not in ('','/'):
                raise ValueError('Public patent proxy must be explicit HTTP(S), without authentication or URL parameters.')

    @classmethod
    def from_env(cls):
        return cls(enabled=os.getenv('PATENTS_PUBLIC_ENABLED')=='1',proxy=os.getenv('PATENTS_PUBLIC_PROXY') or None)


class PublicPatents:
    def __init__(self,config=None,*,transport=None):
        self.config=config or PublicPatentConfig.from_env();self.transport=transport;self.last_request=None

    @classmethod
    def from_env(cls):
        return cls(PublicPatentConfig.from_env())

    def configuration_status(self):
        return dict(status='unverified' if self.config.enabled else 'unconfigured',provider='google_patents_public',backend_version=BACKEND_VERSION,
                    api_key_required=False,explicit_proxy=bool(self.config.proxy),capabilities=['search','fetch'])

    async def _get(self,path,params,cap):
        if not self.config.enabled:
            raise SourceError('unconfigured','Explicitly enable the public patent backend; no request sent.')
        self.last_request=dict(status='unknown',http_requests=1,started_at=now(),backend_version=BACKEND_VERSION)
        try:
            async with httpx.AsyncClient(proxy=self.config.proxy,transport=self.transport,timeout=8,trust_env=False,follow_redirects=False) as client:
                async with client.stream('GET',ORIGIN+path,params=params,headers={'Accept-Encoding':'identity'}) as response:
                    self.last_request.update(http_status=response.status_code,content_type=response.headers.get('content-type'),content_length=response.headers.get('content-length'),content_encoding=response.headers.get('content-encoding'))
                    if 300<=response.status_code<400:
                        raise SourceError('blocked','Public patent redirect refused; no second request.')
                    if response.status_code in (401,403):raise SourceError('blocked','Public patent access rejected or challenged; no retry.')
                    if response.status_code==429:raise SourceError('rate_limited','Public patent rate limited; no retry.')
                    if response.status_code!=200:raise SourceError('failed','Public patent endpoint returned non-success; no retry.')
                    if response.headers.get('content-encoding', 'identity').lower() not in ('', 'identity'):
                        raise SourceError('blocked','Unexpected compressed public response refused before decoding; no retry.')
                    length=response.headers.get('content-length')
                    if length and length.isdigit() and not response.headers.get('content-encoding') and int(length)>cap:
                        raise SourceError('too_large','Public patent response exceeds bounded body limit.')
                    body=bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=CHUNK_BYTES):
                        remaining=cap-len(body);body.extend(chunk[:remaining])
                        if len(body)>=cap:
                            raise SourceError('too_large','Public patent decoded body reached limit; no additional chunk or retry.')
                    self.last_request.update(status='received',decoded_bytes=len(body),response_sha256=hashlib.sha256(body).hexdigest())
                    return bytes(body)
        except asyncio.CancelledError:
            self.last_request['status']='unknown';raise
        except SourceError as exc:
            self.last_request.update(status=exc.status);raise
        except httpx.TimeoutException:
            raise SourceError('network_error','Public patent request timed out; no retry.') from None
        except httpx.HTTPError:
            raise SourceError('network_error','Public patent network failure; details withheld; no retry.') from None
        finally:
            self.last_request['finished_at']=now()

    async def search(self,query,limit=2):
        if not isinstance(query,str) or not query.strip() or len(query)>2000:raise ValueError('Patent query must be 1-2000 characters.')
        if type(limit) is not int or not 1<=limit<=10:raise ValueError('Patent result limit must be 1-10.')
        try:
            async with asyncio.timeout(DEADLINE_SECONDS):
                body=await self._get('/xhr/query',{'url':urlencode({'q':query.strip(),'num':limit})},SEARCH_BYTES)
                return await asyncio.to_thread(parse_search,body,query,limit)
        except TimeoutError:raise SourceError('network_error','Public patent operation deadline reached; no retry.') from None

    async def fetch(self,identifier,query=''):
        publication,language=publication_reference(identifier)
        if not isinstance(query,str) or len(query)>2000:raise ValueError('Patent query exceeds limit.')
        try:
            async with asyncio.timeout(DEADLINE_SECONDS):
                body=await self._get(f'/patent/{publication}/{language}',None,DETAIL_BYTES)
                return await asyncio.to_thread(parse_detail,body,f'patent/{publication}/{language}',query)
        except TimeoutError:raise SourceError('network_error','Public patent operation deadline reached; no retry.') from None

"""Free-plan-only SerpApi patents. No retries, account changes or browser access.

Caller must reserve its persistent task budget before each remote request.
Explicit preflight() performs one free account GET, returning a 30-second,
single-use permit. search/fetch each make at most one quota-consuming request.
"""
import asyncio
import logging
import os
import re
import time
import uuid
from dataclasses import dataclass, field

import httpx

from .bilibili import SourceError
from .storage import now

BACKEND_VERSION = 'serpapi-google-patents-v1'
ORIGIN = 'https://serpapi.com'
_PATENT = re.compile(r'(?:patent/)?([A-Z]{2}[A-Z0-9]{3,30})(?:/([a-z]{2}(?:-[A-Z]{2})?))?')


class _RedactQueryKeys(logging.Filter):
    def filter(self, record):
        # httpx emits request URLs at INFO; SerpApi's documented key is a query
        # parameter. Redact before formatting, without disabling HTTP logging.
        message = record.getMessage()
        record.msg = re.sub(r'(?i)(api_key=)[^&\s\"\'<>]+', r'\1[REDACTED]', message)
        record.args = ()
        return True


if not any(isinstance(f, _RedactQueryKeys) for f in logging.getLogger('httpx').filters):
    logging.getLogger('httpx').addFilter(_RedactQueryKeys())


@dataclass(frozen=True)
class PatentConfig:
    api_key: str = field(default='', repr=False)
    enabled: bool = False
    free_only: bool = True
    free_plan_confirmed: bool = False

    @classmethod
    def from_env(cls):
        return cls(api_key=os.getenv('SERPAPI_API_KEY', ''),
                   enabled=os.getenv('PATENTS_ENABLED') == '1',
                   free_only=os.getenv('PATENTS_FREE_ONLY', '1') == '1',
                   free_plan_confirmed=os.getenv('PATENTS_FREE_PLAN_CONFIRMED') == '1')


def _patent_id(value):
    match = _PATENT.fullmatch(value) if isinstance(value, str) else None
    if not match:
        raise ValueError('Expected patent publication ID, not a URL or scholar ID.')
    return match.group(1), match.group(2) or 'en'


def _text(value):
    return value.strip() if isinstance(value, str) else None


def _names(value):
    if isinstance(value, str):
        return [value] if value.strip() else []
    if not isinstance(value, list):
        return []
    return [name for item in value if (name := _text(item.get('name') if isinstance(item, dict) else item))]


def normalize_patent(item, query, *, detail=False, requested_id=None):
    if not isinstance(item, dict) or item.get('is_scholar') or item.get('type') == 'scholar':
        return None
    identifier = item.get('patent_id') or item.get('publication_number') or requested_id
    try:
        publication, language = _patent_id(identifier)
    except ValueError:
        return None
    if requested_id and _patent_id(requested_id)[0] != publication:
        raise SourceError('failed', 'Patent detail identity does not match requested publication.')
    abstract = _text(item.get('abstract')) if detail else None
    snippet = _text(item.get('snippet'))
    claims = [s.strip() for s in item.get('claims', []) if isinstance(s, str) and s.strip()] if detail and isinstance(item.get('claims'), list) else []
    inventors = _names(item.get('inventors') if detail else item.get('inventor'))
    assignees = _names(item.get('assignees') if detail else item.get('assignee'))
    # Deliberately omit request metadata, account responses and provider URLs.
    raw = {k: item[k] for k in ('title', 'publication_number', 'priority_date', 'filing_date', 'publication_date', 'grant_date', 'abstract', 'snippet', 'claims', 'family_id') if k in item}
    return dict(document_id='patents:' + publication, platform='patents', original_id=publication,
                provider='serpapi', backend_version=BACKEND_VERSION,
                url=f'https://patents.google.com/patent/{publication}/{language}',
                title=_text(item.get('title')) or '', author=inventors, inventors=inventors,
                assignees=assignees, publication_number=publication, language=language,
                priority_date=_text(item.get('priority_date')), filing_date=_text(item.get('filing_date')),
                published_at=_text(item.get('publication_date')), fetched_at=now(),
                family_id=_text(item.get('family_id')), abstract=abstract, snippet=snippet,
                description=abstract or snippet or '', claims=claims,
                claim_locations=[{'index': i + 1, 'field': f'claims[{i}]'} for i in range(len(claims))],
                read_depth='claims' if claims else 'abstract' if abstract else 'snippet' if snippet else 'metadata',
                claims_status='retrieved' if claims else 'not_returned' if detail else 'not_requested',
                query=query, raw=raw)


class Patents:
    def __init__(self, config=None, *, transport=None):
        self.config = config or PatentConfig.from_env()
        self._transport = transport
        self._lock = asyncio.Lock()
        self._permits = {}
        self.last_request = None  # Only nonsecret diagnostics; not a persistent quota ledger.

    def configuration_status(self):
        c = self.config
        ready = c.enabled and c.free_only and c.free_plan_confirmed and bool(c.api_key.strip())
        return {'status': 'unverified' if ready else 'unconfigured', 'provider': 'serpapi',
                'free_only': True, 'capabilities': ['search', 'fetch'],
                'note': 'Explicit free account preflight required before every search/fetch.'}

    def _require_configuration(self):
        if self.configuration_status()['status'] != 'unverified':
            raise SourceError('unconfigured', 'Enable patents with an explicitly confirmed free SerpApi plan and key; no request sent.')

    async def _json(self, path, params):
        try:
            async with httpx.AsyncClient(timeout=25, follow_redirects=False, transport=self._transport) as client:
                async with client.stream('GET', ORIGIN + path, params={**params, 'api_key': self.config.api_key}) as response:
                    if response.status_code in (401, 403):
                        raise SourceError('auth_required', 'Patent provider rejected credentials; no retry.')
                    if response.status_code == 429:
                        raise SourceError('rate_limited', 'Patent provider rate/quota limit reached; no retry.')
                    if response.status_code != 200:
                        raise SourceError('failed', f'Patent provider HTTP {response.status_code}; no retry.')
                    chunks, length = [], 0
                    async for chunk in response.aiter_bytes():
                        length += len(chunk)
                        if length > 4_000_000:
                            raise SourceError('failed', 'Patent provider response exceeds size limit.')
                        chunks.append(chunk)
                    import json
                    payload = json.loads(b''.join(chunks))
        except httpx.RequestError:
            raise SourceError('network_error', 'Patent provider request failed; outcome may be unknown; no retry.') from None
        except (ValueError, UnicodeError):
            raise SourceError('failed', 'Patent provider returned invalid JSON.') from None
        if not isinstance(payload, dict):
            raise SourceError('failed', 'Patent provider returned a nonobject response.')
        if payload.get('error'):
            raise SourceError('failed', 'Patent provider reported an error; diagnostic payload withheld.')
        return payload

    async def _verify_free_account(self):
        account = await self._json('/account.json', {})
        name = str(account.get('plan_name', '')).strip().casefold()
        plan = str(account.get('plan_id', '')).strip().casefold()
        price = account.get('plan_monthly_price')
        remaining = account.get('plan_searches_left')
        # Unknown account schemas, trial pools, paid plans and extra credits fail closed.
        if (account.get('account_status') != 'Active' or name not in ('free', 'free plan') and plan != 'free'
                or isinstance(price, bool) or not isinstance(price, (int, float)) or price != 0
                or account.get('extra_credits') != 0):
            raise SourceError('unconfigured', 'Cannot verify a zero-price free plan without extra credits; search blocked.')
        if isinstance(remaining, bool) or not isinstance(remaining, int) or remaining < 1:
            raise SourceError('quota_exhausted', 'No verified free monthly patent searches remain; no search sent.')
        return remaining

    async def preflight(self, operation='search'):
        """One free account GET; no search credits. Record separately in ledger.

        Return permit is not a credential; it authorizes one search on this
        adapter for 30 seconds. It cannot survive service restart.
        """
        if operation not in ('search', 'fetch'):
            raise ValueError('Patent preflight operation must be search or fetch.')
        self._require_configuration()
        async with self._lock:
            remaining = await self._verify_free_account()
            current = time.monotonic()
            self._permits = {key: value for key, value in self._permits.items() if value[0] > current}
            if len(self._permits) >= remaining:
                raise SourceError('quota_exhausted', 'All observed free searches already reserved by pending permits.')
            permit = uuid.uuid4().hex
            self._permits[permit] = (current + 30, remaining, operation)
            return {'permit': permit, 'expires_in_seconds': 30, 'free_searches_left': remaining,
                    'provider_requests': 1, 'quota_requests': 0, 'operation': 'account_check',
                    'allowed_operation': operation}

    async def _request(self, engine, params, permit):
        self._require_configuration()
        async with self._lock:
            reservation = self._permits.pop(permit, None) if isinstance(permit, str) else None
            expected_operation = 'search' if engine == 'google_patents' else 'fetch'
            if not reservation or reservation[0] <= time.monotonic() or reservation[2] != expected_operation:
                raise SourceError('unconfigured', 'A current single-use free account preflight permit is required; no search sent.')
            remaining = reservation[1]
            self.last_request = {'engine': engine, 'status': 'dispatched', 'started_at': now(),
                                 'free_searches_left_before': remaining, 'quota_requests': 1, 'provider_requests': 1}
            try:
                payload = await self._json('/search.json', {'engine': engine, **params})
                metadata = payload.get('search_metadata')
                if not isinstance(metadata, dict) or metadata.get('status') != 'Success':
                    raise SourceError('failed', 'Patent search did not return a completed success response.')
                self.last_request['status'] = 'settled'
                return self._redact(payload)
            except asyncio.CancelledError:
                self.last_request['status'] = 'unknown'
                raise
            except SourceError as exc:
                self.last_request['status'] = 'unknown' if exc.status == 'network_error' else 'failed'
                raise
            finally:
                self.last_request['finished_at'] = now()

    def _redact(self, value):
        if isinstance(value, str):
            return value.replace(self.config.api_key, '[REDACTED]')
        if isinstance(value, dict):
            return {k: self._redact(v) for k, v in value.items() if k.casefold() not in ('api_key', 'account_email')}
        if isinstance(value, list):
            return [self._redact(v) for v in value]
        return value

    async def search(self, query, limit=2, page=1, *, permit=None):
        if not isinstance(query, str) or not query.strip() or len(query) > 2000:
            raise ValueError('Patent query must be 1–2000 characters.')
        if type(limit) is not int or not 1 <= limit <= 10 or type(page) is not int or not 1 <= page <= 3:
            raise ValueError('Patent limit must be 1–10 and page 1–3.')
        data = await self._request('google_patents', {'q': query, 'num': 10, 'page': page}, permit)
        results = data.get('organic_results')
        info = data.get('search_information')
        if results is None and isinstance(info, dict) and info.get('total_results') == 0:
            results = []
        if not isinstance(results, list):
            raise SourceError('failed', 'Patent search results are missing or malformed.')
        docs = [doc for item in results if (doc := normalize_patent(item, query))]
        return docs[:limit]

    async def fetch(self, patent_id, query, *, permit=None):
        publication, language = _patent_id(patent_id)
        data = await self._request('google_patents_details', {'patent_id': f'patent/{publication}/{language}'}, permit)
        if data.get('type') != 'patent' or not data.get('publication_number'):
            raise SourceError('failed', 'Detail response does not identify a patent publication.')
        doc = normalize_patent(data, query, detail=True, requested_id=patent_id)
        if doc is None:
            raise SourceError('failed', 'Invalid patent detail response.')
        return doc

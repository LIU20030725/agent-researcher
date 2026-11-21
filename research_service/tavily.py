"""Explicit free-only Tavily basic search; no fallback, retries or account writes."""
import hashlib
import json
import os
import secrets
import time
import httpx
from .bilibili import SourceError
from .storage import now
from .web import validate_url
from .domains import normalize_domains, matches_domains


class Tavily:
    def __init__(self, *, api_key=None, enabled=False, free_only=False, paygo_disabled=False, transport=None):
        self._key = api_key
        self.enabled = enabled and free_only and paygo_disabled
        self.transport = transport
        self._permits = {}
        self._dispatched_reservations = 0
        self.last_usage_credits = None

    @classmethod
    def from_env(cls):
        return cls(api_key=os.environ.get('TAVILY_API_KEY'), enabled=os.environ.get('TAVILY_ENABLED') == '1',
                   free_only=os.environ.get('TAVILY_FREE_ONLY') == '1', paygo_disabled=os.environ.get('TAVILY_PAYGO_DISABLED_CONFIRMED') == '1')

    def configuration_status(self):
        return dict(status='unverified' if self.enabled and self._key else 'unconfigured', provider='tavily_basic_free_only',
                    paid=False, note='Explicit key/free-only/paygo-disabled confirmation required; authoritative usage check before each search. No fallback.')

    def require_configured(self):
        if self.configuration_status()['status'] != 'unverified':
            raise SourceError('unconfigured', 'Tavily free-only configuration is incomplete; no request sent.')

    async def _request(self, method, endpoint, payload=None):
        self.require_configured()
        try:
            async with httpx.AsyncClient(timeout=25, trust_env=False, follow_redirects=False, transport=self.transport) as client:
                async with client.stream(method, 'https://api.tavily.com/' + endpoint, json=payload,
                                         headers={'Authorization': 'Bearer ' + self._key, 'Accept-Encoding': 'identity'}) as response:
                    data = bytearray()
                    async for chunk in response.aiter_bytes():
                        data.extend(chunk)
                        if len(data) > 2_000_000:
                            raise SourceError('failed', 'Tavily response exceeded limit.')
                    status = response.status_code
        except httpx.RequestError:
            raise SourceError('network_error', 'Tavily network outcome unknown; no retry.') from None
        if status in (401, 403):
            raise SourceError('auth_required', 'Tavily authorization rejected; no fallback.')
        if status in (429, 432, 433):
            raise SourceError('quota_exhausted', 'Tavily quota/rate limit reached; no retry or paid fallback.')
        if status != 200:
            raise SourceError('failed', f'Tavily HTTP {status}; no retry.')
        try:
            result = json.loads(data)
            if not isinstance(result, dict):
                raise ValueError()
            return result
        except (ValueError, UnicodeError):
            raise SourceError('failed', 'Tavily response schema invalid; payload withheld.') from None

    async def preflight(self):
        data = await self._request('GET', 'usage')
        account, key = data.get('account', {}), data.get('key', {})
        if not isinstance(account, dict) or not isinstance(key, dict):
            raise SourceError('unconfigured', 'Tavily free usage could not be verified.')
        fields = [account.get(k) for k in ('plan_usage', 'plan_limit', 'paygo_usage', 'paygo_limit')] + [key.get('usage')]
        key_limit_valid = 'limit' in key and (key['limit'] is None or type(key['limit']) is int and key['limit'] >= 0)
        if (not key_limit_valid or any(type(x) is not int or x < 0 for x in fields) or account.get('current_plan') != 'Researcher'
                or not 1 <= account['plan_limit'] <= 1000 or account['paygo_usage'] != 0 or account['paygo_limit'] != 0):
            raise SourceError('unconfigured', 'Tavily requires a verified free plan and zero pay-as-you-go limit/usage; no search sent.')
        remaining = account['plan_limit'] - account['plan_usage']
        if key['limit'] is not None:
            remaining = min(remaining, key['limit'] - key['usage'])
        if remaining < 1:
            raise SourceError('quota_exhausted', 'Verified Tavily free allowance exhausted.')
        self._permits = {k: v for k, v in self._permits.items() if v > time.monotonic()}
        # Stale /usage snapshots cannot authorize the same last credit twice.
        # Expired undispatched permits are released; dispatched/unknown calls
        # remain charged for this adapter lifetime. Service also persists a cap.
        if self._dispatched_reservations + len(self._permits) >= remaining:
            raise SourceError('quota_exhausted', 'Observed Tavily allowance already reserved by local permits or dispatched requests.')
        permit = secrets.token_hex(16)
        self._permits[permit] = time.monotonic() + 30
        return {'permit': permit, 'free_remaining_observed': remaining, 'paygo_limit_observed': 0,
                'paygo_usage_observed': 0, 'paygo_disabled_user_confirmed': True,
                'quota_limit': account['plan_limit'], 'quota_observed_used': account['plan_limit'] - remaining,
                'note': 'Usage response reports limits, not an authoritative PAYGO enabled/disabled switch.'}

    async def search(self, query, limit=2, *, permit, query_domains=()):
        self.last_usage_credits = None
        expires = self._permits.pop(permit, 0)
        if expires <= time.monotonic():
            raise SourceError('unconfigured', 'Fresh single-use free-plan permit required.')
        if not isinstance(query, str) or not query.strip() or len(query) > 2000 or type(limit) is not int or not 1 <= limit <= 5:
            raise ValueError('Invalid bounded Tavily query/limit.')
        query_domains = normalize_domains(query_domains)
        self._dispatched_reservations += 1  # Never released after dispatch/unknown outcome.
        result = await self._request('POST', 'search', dict(query=query, max_results=limit, topic='general', search_depth='basic',
                                    auto_parameters=False, include_answer=False, include_raw_content=False, include_images=False, include_usage=True,
                                    include_domains=query_domains))
        if not isinstance(result.get('results'), list):
            raise SourceError('failed', 'Tavily search results schema invalid.')
        usage = result.get('usage')
        credits = usage.get('credits') if isinstance(usage, dict) else None
        self.last_usage_credits = credits if type(credits) in (int, float) and 0 <= credits < 1000000 else None
        docs = []
        for item in result['results'][:limit]:
            if not isinstance(item, dict) or not isinstance(item.get('title'), str) or not isinstance(item.get('content'), str):
                raise SourceError('failed', 'Tavily result item invalid.')
            try:
                url = validate_url(item.get('url'))
            except SourceError:
                continue
            if not matches_domains(url, query_domains):
                continue
            docs.append(dict(document_id='web:' + hashlib.sha256(url.encode()).hexdigest(), platform='web', original_id=url,
                             url=url, title=item['title'][:2000], description=item['content'][:30000], query=query,
                             read_depth='snippet', author=None, published_at=None, fetched_at=now(), source='tavily_basic_free_only',
                             backend_version='tavily-basic-v1', raw={'http_requests': 1, 'credit_reservation': 1,
                                                                  'usage_credits_reported': self.last_usage_credits}))
        return docs

"""Single-request public JSON transport: fixed endpoints, no credentials/retries."""
import json
import httpx
from .bilibili import SourceError


class PublicJSON:
    def __init__(self, origin, transport=None, headers=None):
        self.origin, self.transport = origin, transport
        self.headers = {'User-Agent': 'CodexResearchLocal/0.1', 'Accept': 'application/json', **(headers or {})}

    async def get(self, path, params=None):
        try:
            async with httpx.AsyncClient(timeout=25, follow_redirects=False, transport=self.transport, trust_env=False) as client:
                async with client.stream('GET', self.origin + path, params=params, headers=self.headers) as response:
                    if response.status_code in (402, 409, 429) or (response.status_code == 403 and (response.headers.get('x-ratelimit-remaining') == '0' or response.headers.get('retry-after'))):
                        raise SourceError('rate_limited', 'Official public API quota/rate limit reached; no retry or paid fallback.')
                    if response.status_code in (401, 403):
                        raise SourceError('unconfigured', 'Official API requires authorization or denied anonymous access; no credential fallback.')
                    if response.status_code == 404:
                        raise SourceError('no_content', 'Public content was not found.')
                    if response.status_code != 200:
                        raise SourceError('failed', 'Official API returned HTTP ' + str(response.status_code) + '; no redirects or retry.')
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > 2_000_000:
                            raise SourceError('failed', 'Official API response exceeds size limit.')
                    try:
                        payload = json.loads(body)
                    except (UnicodeError, ValueError):
                        raise SourceError('failed', 'Official API returned malformed JSON.') from None
                    if not isinstance(payload, dict):
                        raise SourceError('failed', 'Official API returned an unexpected JSON shape.')
                    return payload
        except httpx.RequestError:
            raise SourceError('network_error', 'Official API request failed; no retry.') from None

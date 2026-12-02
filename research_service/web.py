"""Bounded, keyless public web: DuckDuckGo HTML + pinned GPTR soup parsing.

No paid fallback, proxy environment, cookies, JS browser, automatic retry or
subresource fetch. Default search/fetch makes at most one HTTP request. Optional
redirects require an explicit per-hop async budget hook and are revalidated.
"""
import asyncio
import hashlib
import importlib.util
import ipaddress
import re
import socket
import ssl
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit, urlunsplit

import httpcore
from bs4 import BeautifulSoup

from .bilibili import SourceError
from .storage import now
from .domains import normalize_domains, matches_domains

SEARCH_URL = 'https://html.duckduckgo.com/html/'
BACKEND_VERSION = 'ddg-html+gptr-bs-utils-v1'
MAX_BYTES = 2_000_000
MAX_TEXT = 30_000
USER_AGENT = 'GPT-Researcher/1.0 (+https://github.com/assafelovic/gpt-researcher; source retrieval)'


def _network_error(phase, exc):
    error = SourceError('network_error', f'Public web {phase} failed ({type(exc).__name__}); no retry.')
    error.phase = phase
    error.exception_type = type(exc).__name__
    return error


class _CheckedTLSStream(httpcore.AsyncNetworkStream):
    """Preserve transport behavior while identifying TLS failure separately."""
    def __init__(self, stream):
        self.stream = stream

    async def read(self, max_bytes, timeout=None):
        return await self.stream.read(max_bytes, timeout=timeout)

    async def write(self, buffer, timeout=None):
        return await self.stream.write(buffer, timeout=timeout)

    async def aclose(self):
        await self.stream.aclose()

    def get_extra_info(self, info):
        return self.stream.get_extra_info(info)

    async def start_tls(self, ssl_context, server_hostname=None, timeout=None):
        try:
            stream = await self.stream.start_tls(ssl_context, server_hostname=server_hostname, timeout=timeout)
        except (httpcore.NetworkError, httpcore.TimeoutException, ssl.SSLError, OSError) as exc:
            raise _network_error('tls_handshake', exc) from None
        return _CheckedTLSStream(stream)


def _public_ip(value):
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        raise SourceError('blocked_url', 'Destination address is invalid.') from None
    if (not address.is_global or address.is_multicast or address.is_reserved or
            address.is_loopback or address.is_link_local or address.is_unspecified or
            getattr(address, 'ipv4_mapped', None) or getattr(address, 'sixtofour', None) or
            getattr(address, 'teredo', None)):
        raise SourceError('blocked_url', 'Only public destination addresses are allowed.')
    return str(address)


def validate_url(url):
    """Syntactic validation only; DNS is checked again at actual connection."""
    if not isinstance(url, str) or len(url) > 4096 or not url:
        raise SourceError('blocked_url', 'Invalid public URL.')
    if re.search(r'[\x00-\x20\x7f\\]', url):
        raise SourceError('blocked_url', 'Control characters or backslashes are not allowed in URLs.')
    try:
        parts = urlsplit(url)
        host, port = parts.hostname, parts.port
        if parts.scheme not in ('http', 'https') or not host or parts.username is not None or parts.password is not None:
            raise ValueError()
        if port is not None and port != (443 if parts.scheme == 'https' else 80):
            raise ValueError()
        if '%' in host or host.endswith('.'):
            raise ValueError()
        host = host.encode('idna').decode('ascii').lower()
    except (ValueError, UnicodeError):
        raise SourceError('blocked_url', 'Only credential-free HTTP(S) URLs on standard ports are allowed.') from None
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if '.' not in host or host.endswith(('.localhost', '.local', '.internal', '.lan', '.home', '.test', '.invalid')):
            raise SourceError('blocked_url', 'Local or reserved hostnames are not allowed.')
        if not re.fullmatch(r'[a-z0-9.-]+', host):
            raise SourceError('blocked_url', 'Invalid destination hostname.')
    else:
        _public_ip(host)
    authority = '[' + host + ']' if ':' in host else host
    return urlunsplit((parts.scheme, authority, parts.path or '/', parts.query, ''))


class PublicNetworkBackend(httpcore.AsyncNetworkBackend):
    """Check DNS then connect to the checked numeric IP; no second DNS lookup.

    httpcore starts TLS separately with the original hostname, retaining SNI and
    certificate hostname checks. Optional explicit loopback proxy retains IP pinning.
    """
    def __init__(self, *, resolver=None, delegate=None, proxy_url=None):
        self._resolver = resolver
        self._delegate = delegate or httpcore.AnyIOBackend()
        self.proxy_url = proxy_url

    def _proxy_address(self):
        try:
            proxy = urlsplit(self.proxy_url)
            if proxy.scheme != 'http' or proxy.username or proxy.password or proxy.path not in ('', '/') or proxy.query or proxy.fragment:
                raise ValueError()
            address = ipaddress.ip_address(proxy.hostname)
            if not address.is_loopback or not proxy.port:
                raise ValueError()
            return str(address), proxy.port
        except (ValueError, TypeError):
            raise SourceError('unconfigured', 'Explicit web proxy must be a credential-free HTTP loopback endpoint.') from None

    async def _connect_proxy(self, checked_ip, port, timeout, socket_options):
        proxy_host, proxy_port = self._proxy_address()
        stream = await self._delegate.connect_tcp(proxy_host, proxy_port, timeout=timeout, local_address=None, socket_options=socket_options)
        authority = f'[{checked_ip}]:{port}' if ':' in checked_ip else f'{checked_ip}:{port}'
        try:
            await stream.write(f'CONNECT {authority} HTTP/1.1\r\nHost: {authority}\r\n\r\n'.encode('ascii'), timeout=timeout)
            headers = b''
            while b'\r\n\r\n' not in headers:
                chunk = await stream.read(4096, timeout=timeout)
                if not chunk or len(headers) + len(chunk) > 16384:
                    raise SourceError('network_error', 'Existing proxy returned an invalid tunnel response; no fallback.')
                headers += chunk
            head, remainder = headers.split(b'\r\n\r\n', 1)
            if not re.fullmatch(rb'HTTP/1\.[01] 200(?: [^\r\n]*)?', head.split(b'\r\n', 1)[0]) or remainder:
                raise SourceError('network_error', 'Existing proxy refused a bounded public-IP tunnel; no fallback.')
            return stream
        except BaseException:
            await stream.aclose()
            raise

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        if port not in (80, 443) or local_address:
            raise SourceError('blocked_url', 'Nonstandard destination or local binding blocked.')
        try:
            try:
                literal = ipaddress.ip_address(host)
            except ValueError:
                resolver = self._resolver or asyncio.get_running_loop().getaddrinfo
                answers = await asyncio.wait_for(resolver(host, port, type=socket.SOCK_STREAM), timeout=timeout or 10)
                addresses = list(dict.fromkeys(_public_ip(item[4][0]) for item in answers))
            else:
                addresses = [_public_ip(str(literal))]
        except (OSError, asyncio.TimeoutError) as exc:
            raise _network_error('dns_resolution', exc) from None
        if not addresses:
            raise SourceError('network_error', 'Public destination DNS returned no addresses.')
        try:
            if self.proxy_url:
                stream = await self._connect_proxy(addresses[0], port, timeout, socket_options)
            else:
                stream = await self._delegate.connect_tcp(addresses[0], port, timeout=timeout,
                                                         local_address=None, socket_options=socket_options)
        except (httpcore.NetworkError, httpcore.TimeoutException, OSError) as exc:
            raise _network_error('tcp_connect', exc) from None
        return _CheckedTLSStream(stream)

    async def connect_unix_socket(self, *args, **kwargs):
        raise SourceError('blocked_url', 'Unix sockets are not allowed.')


class _TrustedSearchProxy(httpcore.AsyncNetworkBackend):
    """Narrow opt-in exception: the trusted local proxy resolves one fixed host.

    Unlike arbitrary page retrieval, this route cannot assert remote IP pinning.
    TLS still verifies the fixed service name with the default certificate store.
    """
    def __init__(self, backend):
        self.backend = backend

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        if host != 'html.duckduckgo.com' or port != 443 or local_address:
            raise SourceError('blocked_url', 'Trusted proxy route is restricted to the fixed HTTPS search host.')
        try:
            stream = await self.backend._connect_proxy(host, port, timeout, socket_options)
        except (httpcore.NetworkError, httpcore.TimeoutException, OSError) as exc:
            raise _network_error('proxy_tunnel', exc) from None
        return _CheckedTLSStream(stream)

    async def connect_unix_socket(self, *args, **kwargs):
        raise SourceError('blocked_url', 'Unix sockets are not allowed.')


@lru_cache(maxsize=1)
def _upstream_parser():
    path = Path(__file__).resolve().parents[1] / 'upstream/gpt_researcher/scraper/utils.py'
    if not path.is_file():
        raise SourceError('unconfigured', 'Pinned GPT Researcher soup utilities are required.')
    spec = importlib.util.spec_from_file_location('_research_upstream_soup_utils', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, hashlib.sha256(path.read_bytes()).hexdigest()


@dataclass(frozen=True)
class Page:
    url: str
    status: int
    content_type: str
    body: bytes
    requests: int


class Web:
    def __init__(self, *, before_request=None, max_redirects=0, network_backend=None,
                 trusted_search_hostname=False):
        if type(max_redirects) is not int or not 0 <= max_redirects <= 2:
            raise ValueError('Web redirects must be between zero and two.')
        if max_redirects and before_request is None:
            raise ValueError('Following redirects requires a per-request persistent budget hook.')
        self.before_request = before_request
        self.max_redirects = max_redirects
        self.network_backend = network_backend or PublicNetworkBackend()
        self.trusted_search_hostname = trusted_search_hostname
        if trusted_search_hostname and (max_redirects or type(self.network_backend) is not PublicNetworkBackend
                                       or not self.network_backend.proxy_url):
            raise ValueError('Trusted search hostname requires an explicit public backend proxy and zero redirects.')
        self.request_records = []  # Diagnostic only; caller owns persistent ledger.

    def configuration_status(self):
        return {'status': 'unverified', 'provider': 'duckduckgo_html', 'paid': False,
                'capabilities': ['search', 'fetch'], 'api_key_required': False,
                'max_http_requests_per_operation': self.max_redirects + 1,
                'note': 'Public HTML search may be blocked; no fallback or browser login.'}

    async def _single(self, url, *, network_backend=None):
        # Pool is per hop: no cookie jar, redirects, proxy, environment proxy or
        # connection reuse that could evade the current destination check.
        async with httpcore.AsyncConnectionPool(ssl_context=ssl.create_default_context(),
                network_backend=network_backend or self.network_backend, retries=0, max_connections=1,
                max_keepalive_connections=0) as pool:
            async with pool.stream('GET', url, headers=[(b'User-Agent', USER_AGENT.encode()),
                    (b'Accept', b'text/html,application/xhtml+xml,text/plain;q=0.8'),
                    (b'Accept-Encoding', b'identity')],
                    extensions={'timeout': {'connect': 10, 'read': 15, 'write': 10, 'pool': 10}}) as response:
                headers = {k.decode('ascii').lower(): v.decode('latin1') for k, v in response.headers}
                if headers.get('content-encoding', 'identity').lower() not in ('', 'identity'):
                    raise SourceError('unsupported_content', 'Compressed response refused; bounded identity response required.')
                declared = headers.get('content-length')
                if declared and declared.isdigit() and int(declared) > MAX_BYTES:
                    raise SourceError('content_too_large', 'Web response exceeds the byte limit.')
                body, length = [], 0
                async for chunk in response.aiter_stream():
                    length += len(chunk)
                    if length > MAX_BYTES:
                        raise SourceError('content_too_large', 'Web response exceeds the byte limit.')
                    body.append(chunk)
                return response.status, headers, b''.join(body)

    async def _get(self, url, operation):
        url = validate_url(url)
        for hop in range(self.max_redirects + 1):
            record = {'platform': 'web', 'operation': operation, 'url': url, 'hop': hop,
                      'status': 'reserved', 'started_at': now(), 'retries': 0}
            if self.before_request:
                await self.before_request(dict(record))  # Rejection prevents request.
            self.request_records.append(record)
            if len(self.request_records) > 200:
                del self.request_records[:-200]
            record['status'] = 'dispatched'
            try:
                async with asyncio.timeout(25):
                    if operation == 'search' and self.trusted_search_hostname:
                        parts = urlsplit(url)
                        if (parts.scheme != 'https' or parts.netloc != 'html.duckduckgo.com'
                                or parts.path != '/html/' or parts.fragment
                                or set(parse_qs(parts.query, keep_blank_values=True)) != {'q'}):
                            raise SourceError('blocked_url', 'Trusted search route accepts only the fixed search endpoint.')
                        record['proxy_route'] = 'trusted_search_hostname; proxy_resolves_destination'
                        status, headers, body = await self._single(url, network_backend=_TrustedSearchProxy(self.network_backend))
                    else:
                        status, headers, body = await self._single(url)
                record.update(status='settled', http_status=status)
            except asyncio.CancelledError:
                record['status'] = 'unknown'
                raise
            except SourceError as exc:
                record.update(status='blocked' if exc.status == 'blocked_url' else 'failed', error=exc.status)
                if hasattr(exc, 'phase'):
                    record.update(failure_phase=exc.phase, exception_type=exc.exception_type)
                raise
            except (httpcore.NetworkError, httpcore.TimeoutException, httpcore.ProtocolError, TimeoutError, OSError) as exc:
                record['status'] = 'unknown'
                phase = ('http_protocol' if isinstance(exc, httpcore.ProtocolError) else
                         'response_read' if isinstance(exc, (httpcore.ReadTimeout, httpcore.ReadError)) else
                         'request_write' if isinstance(exc, (httpcore.WriteTimeout, httpcore.WriteError)) else
                         'operation_timeout' if isinstance(exc, TimeoutError) else 'transport')
                record.update(failure_phase=phase, exception_type=type(exc).__name__)
                raise _network_error(phase, exc) from None
            finally:
                record['finished_at'] = now()
            if status in (301, 302, 303, 307, 308):
                location = headers.get('location')
                if not location:
                    raise SourceError('failed', 'Web redirect omitted its location.')
                next_url = validate_url(urljoin(url, location))
                if url.startswith('https:') and next_url.startswith('http:'):
                    raise SourceError('blocked_url', 'HTTPS to HTTP downgrade blocked.')
                if hop == self.max_redirects:
                    raise SourceError('redirect_required', 'Redirect not followed within configured hop budget.')
                url = next_url
                continue
            if status in (401, 403):
                raise SourceError('access_denied', 'Public web destination denied access; no bypass.')
            if status == 202:
                raise SourceError('access_denied', 'Public search returned a verification/challenge response instead of results; no bypass or retry.')
            if status == 429:
                raise SourceError('rate_limited', 'Public web destination throttled the request; no retry.')
            if status != 200:
                raise SourceError('failed', f'Public web HTTP {status}; no retry.')
            content_type = headers.get('content-type', '').lower()
            if content_type.split(';')[0].strip() not in ('text/html', 'application/xhtml+xml', 'text/plain', 'application/pdf'):
                raise SourceError('unsupported_content', 'Only declared HTML, plain text or PDF documents are supported.')
            return Page(url, status, content_type, body, hop + 1)

    @staticmethod
    def _soup(page, markup_parser='lxml'):
        charset = re.search(r'charset\s*=\s*[\"\']?([\w-]+)', page.content_type)
        soup = BeautifulSoup(page.body, markup_parser, from_encoding=charset.group(1) if charset else None)
        if soup.select_one('.anomaly-modal, #challenge-form, form[action*="anomaly.js"]'):
            raise SourceError('access_denied', 'Search/page challenge detected; no bypass.')
        title = soup.title.get_text(' ', strip=True).lower() if soup.title else ''
        text = soup.get_text(' ', strip=True).lower()
        if (('checking your browser' in title or 'just a moment' in title or 'verify you are human' in title)
                and any(marker in text for marker in ('recaptcha', 'checking your browser before accessing',
                                                      'verify you are human', 'enable javascript and cookies'))):
            raise SourceError('access_denied', 'Browser verification page detected; no bypass.')
        return soup

    async def search(self, query, limit=2, *, query_domains=()):
        if not isinstance(query, str) or not query.strip() or len(query) > 300:
            raise ValueError('Web query must be 1–300 characters.')
        if type(limit) is not int or not 1 <= limit <= 5:
            raise ValueError('Web result limit must be 1–5.')
        query_domains = normalize_domains(query_domains)
        scoped_query = ('(' + ' OR '.join('site:' + d for d in query_domains) + ') ' if query_domains else '') + query
        page = await self._get(SEARCH_URL + '?' + urlencode({'q': scoped_query}), 'search')
        soup = self._soup(page)
        docs, seen, scope_excluded = [], set(), 0
        results = soup.select('.result')
        for item in results:
            a = item.select_one('a.result__a')
            if not a or not a.get('href'):
                continue
            target = urljoin(SEARCH_URL, a['href'])
            wrapper = urlsplit(target)
            if wrapper.hostname in ('duckduckgo.com', 'www.duckduckgo.com') and wrapper.path == '/l/':
                target = parse_qs(wrapper.query).get('uddg', [''])[0]
            try:
                target = validate_url(target)
            except SourceError:
                continue
            if target in seen:
                continue
            seen.add(target)
            if not matches_domains(target, query_domains):
                scope_excluded += 1
                continue
            snippet = item.select_one('.result__snippet')
            excerpt = snippet.get_text(' ', strip=True) if snippet else ''
            docs.append(dict(document_id='web:' + hashlib.sha256(target.encode()).hexdigest(),
                platform='web', original_id=target, url=target, title=a.get_text(' ', strip=True),
                author=None, published_at=None, fetched_at=now(), query=query,
                description=excerpt, snippet=excerpt, read_depth='snippet',
                backend_version=BACKEND_VERSION, source='duckduckgo_html',
                raw={'search_url': page.url, 'response_sha256': hashlib.sha256(page.body).hexdigest(),
                     'http_requests': page.requests}))
            if len(docs) == limit:
                break
        if not docs and not scope_excluded and not soup.select_one('.no-results, .result--no-result'):
            raise SourceError('failed', 'No recognizable search results or explicit empty-result marker; not treated as empty success.')
        return docs

    async def fetch(self, url, query, *, paper_platform=None, allowed_domains=None, article_platform=None):
        page = await self._get(url, 'fetch')
        image_candidates=[]
        if article_platform:
            if article_platform != 'wechat' or page.content_type.split(';')[0].strip() not in ('text/html', 'application/xhtml+xml'):
                raise SourceError('unsupported_content', 'WeChat article reading requires its public HTML body.')
            from .native_wechat import parse_article
            parsed = parse_article(page.url, str(self._soup(page)))
            return {**parsed, 'platform': 'wechat', 'original_id': page.url, 'url': page.url,
                    'requested_url': url, 'query': query, 'fetched_at': now(), 'extraction_backend': 'web',
                    'raw': {'response_sha256': hashlib.sha256(page.body).hexdigest(), 'content_type': page.content_type,
                            'bytes_received': len(page.body), 'http_requests': page.requests}}
        if page.content_type.split(';')[0].strip() == 'application/pdf':
            from .native_pdf import extract_pdf_text, PDFTextError
            try:
                extracted = extract_pdf_text(page.body)
            except PDFTextError as exc:
                raise SourceError(exc.code, 'PDF text layer is unavailable: ' + exc.code) from exc
            return dict(**extracted, document_id='web:' + hashlib.sha256(page.url.encode()).hexdigest(),
                        platform='web', original_id=page.url, url=page.url, requested_url=url,
                        title='', author=None, published_at=None, fetched_at=now(), query=query,
                        description=extracted['content'], backend_version=BACKEND_VERSION, source='public_http',
                        image_candidates=[], raw={'response_sha256': hashlib.sha256(page.body).hexdigest(),
                        'content_type': page.content_type, 'bytes_received': len(page.body), 'http_requests': page.requests})
        if paper_platform:
            from .native_paper_routes import parse_paper_html
            soup = self._soup(page)
            parsed = parse_paper_html(paper_platform, page.url, str(soup), allowed_domains)
            if not parsed['usable_body']:
                raise SourceError('no_content', 'Only paper metadata was available; no explicit abstract or article body was read.')
            return {**parsed, 'platform': paper_platform, 'original_id': page.url,
                    'document_id': 'web:' + hashlib.sha256(page.url.encode()).hexdigest(),
                    'requested_url': url, 'query': query, 'fetched_at': now(), 'image_candidates': [],
                    'raw': {'response_sha256': hashlib.sha256(page.body).hexdigest(), 'content_type': page.content_type,
                            'bytes_received': len(page.body), 'http_requests': page.requests}}
        parser, parser_hash = _upstream_parser()
        if page.content_type.startswith('text/plain'):
            content, title = page.body.decode('utf-8', errors='replace'), ''
        else:
            soup = self._soup(page)
            document = soup
            destination = urlsplit(page.url)
            if (destination.hostname in ('www.gov.cn', 'big5.www.gov.cn')
                    and '/zhengce/' in destination.path
                    and re.search(r'/content_\d+\.s?html?$', destination.path)):
                selector = '#UCAP-CONTENT, #ucap-content, .pages_content'
                document = soup.select_one(selector)
                if document is None:
                    # Some official templates contain a stray script end tag
                    # that causes libxml to drop the article later in the HTML.
                    soup = self._soup(page, 'html.parser')
                    document = soup.select_one(selector)
                if document is None:
                    raise SourceError('no_content', 'The policy page did not expose its article body.')
            from .source_images import candidates
            image_candidates=candidates(document,page.url,'web:'+hashlib.sha256(page.url.encode()).hexdigest())
            title = parser.extract_title(soup)
            content = parser.get_text_from_soup(parser.clean_soup(document))
        if not content.strip():
            raise SourceError('empty_content', 'Public page yielded no readable text.')
        extracted_characters = len(content)
        truncated = extracted_characters > MAX_TEXT
        content = content[:MAX_TEXT]
        return dict(document_id='web:' + hashlib.sha256(page.url.encode()).hexdigest(), platform='web',
                    original_id=page.url, url=page.url, requested_url=url, title=title,
                    author=None, published_at=None, fetched_at=now(), query=query,
                    description=content, content=content, read_depth='text_excerpt' if truncated else 'page_text',
                    content_truncated=truncated, extracted_characters=extracted_characters,
                    retained_characters=len(content), backend_version=BACKEND_VERSION, source='public_http',
                    image_candidates=image_candidates,
                    raw={'response_sha256': hashlib.sha256(page.body).hexdigest(), 'content_type':page.content_type,
                         'bytes_received':len(page.body), 'http_requests':page.requests,
                         'upstream_parser_sha256':parser_hash})

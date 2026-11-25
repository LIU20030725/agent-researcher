"""Pure scholarly site discovery and conservative parsing of already-fetched HTML.
No network, credentials, external JSON-LD context, PDF reads, or native search.
Metadata contracts: https://scholar.google.com/intl/en/scholar/inclusion.html
https://schema.org/ScholarlyArticle https://schema.org/abstract
"""
from dataclasses import dataclass
import hashlib
from html import unescape
import json
import re
from urllib.parse import urlsplit, urldefrag
from bs4 import BeautifulSoup
from .domains import normalize_domains
from .native_site_routes import SiteRouteError


@dataclass(frozen=True)
class PaperRoute:
    platform: str
    label: str
    domains: tuple[str, ...]
    explicit_domains_required: bool = False


PAPER_ROUTES = {
    'cnki': PaperRoute('cnki', '知网', ('cnki.net',)),
    'wanfang': PaperRoute('wanfang', '万方', ('wanfangdata.com.cn',)),
    'cqvip': PaperRoute('cqvip', '维普', ('cqvip.com',)),
    'sciencepaper': PaperRoute('sciencepaper', '中国科技论文在线', ('paper.edu.cn',)),
    'cas_ir': PaperRoute('cas_ir', '中科院机构知识库', ('ir.cas.cn',)),
    'university_ir': PaperRoute('university_ir', '高校机构知识库', (), True),
    'ieee': PaperRoute('ieee', 'IEEE Xplore', ('ieeexplore.ieee.org',)),
    'acm': PaperRoute('acm', 'ACM Digital Library', ('dl.acm.org',)),
    'springer': PaperRoute('springer', 'Springer', ('link.springer.com', 'link.springernature.com')),
    'sciencedirect': PaperRoute('sciencedirect', 'ScienceDirect', ('sciencedirect.com',)),
}
PAPER_DISCOVERY_IDS = tuple(PAPER_ROUTES)
_ACADEMIC_SUFFIXES = ('edu.cn', 'ac.cn', 'edu', 'ac.uk', 'edu.hk', 'edu.tw', 'edu.au', 'ac.jp', 'ac.kr')


def resolve_paper_route(platform_id, allowed_domains=None):
    if not isinstance(platform_id, str) or platform_id not in PAPER_ROUTES:
        raise SiteRouteError('unsupported_platform', 'No scholarly discovery route for this source.')
    route = PAPER_ROUTES[platform_id]
    if platform_id not in ('university_ir', 'cas_ir'):
        if allowed_domains is not None:
            raise SiteRouteError('invalid_scope', 'Fixed scholarly domains cannot be overridden.')
        return route
    if allowed_domains is None:
        return route
    try:
        domains = normalize_domains(allowed_domains)
    except (ValueError, TypeError):
        raise SiteRouteError('invalid_scope', 'Provide explicit bare institution repository domains.') from None
    suffixes = ('ac.cn', 'cas.cn') if platform_id == 'cas_ir' else _ACADEMIC_SUFFIXES
    if any(not any(d.endswith('.' + suffix) for suffix in suffixes) or d in suffixes for d in domains):
        raise SiteRouteError('invalid_scope', 'Use a specific academic institution domain, not a registry or unrelated domain.')
    return PaperRoute(route.platform, route.label, tuple(domains), route.explicit_domains_required)


def paper_route_status(platform_id, allowed_domains=None):
    route = resolve_paper_route(platform_id, allowed_domains)
    return dict(platform=platform_id, label=route.label, domains=list(route.domains), access_mode='site_discovery',
                explicit_domains_required=route.explicit_domains_required,
                state='ready_unverified' if route.domains else 'unconfigured', implemented=True, verified=False,
                network_checked=False, native_search=False, comprehensive_search=False, official_data_api=False,
                institution_ownership_verified=False if platform_id in ('cas_ir', 'university_ir') else None,
                content_scope='公开题录、明确摘要或明确标注的页面正文；实际可读范围逐页记录，不承诺论文全文',
                note='通用搜索的指定站点发现，不是站内原生检索；未配置登录，不绕过付费限制，不自动读取 PDF。')


def build_paper_queries(platform_id, query, allowed_domains=None):
    route = resolve_paper_route(platform_id, allowed_domains)
    if not route.domains:
        raise SiteRouteError('unconfigured', 'Explicit institution repository domains are required.')
    if (not isinstance(query, str) or not query.strip() or len(query) > 1800
            or any(ord(c) < 32 or ord(c) == 127 for c in query)
            or re.search(r'(?<!\w)(?:site|domain|inurl|url)\s*:', query, re.I)):
        raise SiteRouteError('invalid_query', 'Use a bounded plain query without domain operators.')
    return ['site:' + domain + ' ' + query.strip() for domain in route.domains]


def matches_paper_url(platform_id, url, allowed_domains=None):
    route = resolve_paper_route(platform_id, allowed_domains)
    if not isinstance(url, str) or not url or len(url) > 8192 or '\\' in url or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url):
        return False
    try:
        parsed = urlsplit(url)
        if parsed.scheme not in ('http', 'https') or parsed.username is not None or parsed.password is not None:
            return False
        if parsed.port is not None and parsed.port != (443 if parsed.scheme == 'https' else 80):
            return False
        host = normalize_domains([parsed.hostname or ''])[0]
    except (ValueError, TypeError, UnicodeError):
        return False
    return any(host == d or host.endswith('.' + d) for d in route.domains)


def prepare_paper_search(platform_id, query, allowed_domains=None):
    return {**paper_route_status(platform_id, allowed_domains), 'queries': build_paper_queries(platform_id, query, allowed_domains)}


def _plain(value, limit=2_000_000):
    if not isinstance(value, str) or len(value) > 2_000_000:
        return ''
    if '<' not in value:
        return re.sub(r'\s+', ' ', unescape(value)).strip()[:limit]
    soup = BeautifulSoup(value, 'html.parser')
    for bad in soup(['script', 'style', 'noscript', 'iframe', 'object', 'a']):
        bad.decompose()
    return re.sub(r'\s+', ' ', soup.get_text(' ', strip=True)).strip()[:limit]


def _doi(value):
    if not isinstance(value, str):
        return None
    value = re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)', '', value.strip(), flags=re.I)
    return value.lower() if re.fullmatch(r'10\.\d{4,9}/[^\s<>"\x00-\x1f]{1,200}', value) else None


def _scholarly(value):
    values = value if isinstance(value, list) else [value]
    return any(v in ('ScholarlyArticle', 'https://schema.org/ScholarlyArticle', 'http://schema.org/ScholarlyArticle') for v in values if isinstance(v, str))


def _visible_text(element):
    copy = BeautifulSoup(str(element), 'html.parser')
    for bad in copy.select('script,style,noscript,iframe,object,a,[hidden],[aria-hidden="true"]'):
        bad.decompose()
    return re.sub(r'\s+', ' ', copy.get_text(' ', strip=True)).strip()


def parse_paper_html(platform_id, url, html, allowed_domains=None):
    """Read only local HTML. Metadata and PDF/abstract links are never body text.

    The caller must enforce public DNS and final URL on transport, and retain
    this scope instead of treating arbitrary scraped page chrome as a paper.
    Generic description and page text are deliberately not abstract fallbacks.
    """
    if not matches_paper_url(platform_id, url, allowed_domains):
        raise SiteRouteError('invalid_scope', 'Paper URL is outside the confirmed publisher scope.')
    if not isinstance(html, str) or len(html.encode('utf-8')) > 2_000_000:
        raise SiteRouteError('invalid_content', 'Expected bounded, decoded HTML.')
    soup = BeautifulSoup(html, 'html.parser')
    meta = {}
    for node in soup.find_all('meta', limit=2000):
        key = node.get('name') or node.get('property')
        if isinstance(key, str) and isinstance(node.get('content'), str):
            meta.setdefault(key.lower(), []).append(node['content'])
    def first(key):
        return _plain(meta.get(key, [''])[0], 2000)
    titles = list(dict.fromkeys(_plain(x, 2000) for x in meta.get('citation_title', []) if _plain(x, 2000)))
    title = titles[0] if len(titles) == 1 else ''
    authors = list(dict.fromkeys(_plain(x, 500) for x in meta.get('citation_author', []) if _plain(x, 500)))[:100]
    doi = _doi(first('citation_doi'))
    date = first('citation_publication_date') or first('dc.date.issued')
    abstracts = []
    bodies = []
    markers = []
    if title:
        for value in meta.get('citation_abstract', []):
            text = _plain(value)
            if text and not re.match(r'https?://', text, re.I):
                abstracts.append(text)
                markers.append('meta:citation_abstract')
    objects = []
    for script in soup.find_all('script', attrs={'type': 'application/ld+json'}, limit=100):
        raw = script.string or script.get_text()
        if len(raw) > 500000:
            continue
        try:
            value = json.loads(raw)
        except (ValueError, RecursionError):
            continue
        roots = value if isinstance(value, list) else [value]
        for root in roots[:100]:
            if not isinstance(root, dict):
                continue
            # No recursive traversal of citations/references or external context.
            candidates = [root] + (root.get('@graph', []) if isinstance(root.get('@graph'), list) else [])
            objects.extend(x for x in candidates[:100] if isinstance(x, dict) and _scholarly(x.get('@type')))
    bound = [o for o in objects if isinstance(o.get('url'), str) and urldefrag(o['url'])[0] == urldefrag(url)[0]]
    selected = bound[0] if len(bound) == 1 else objects[0] if len(objects) == 1 and not objects[0].get('url') else None
    if selected and len(titles) <= 1:
        json_title = _plain(selected.get('headline') or selected.get('name'), 2000)
        # Do not combine two differently identified articles on the same page.
        if title and json_title and title != json_title:
            selected = None
        elif json_title:
            title = title or json_title
    if selected and title and len(titles) <= 1:
        if not authors:
            names = selected.get('author', [])
            names = names if isinstance(names, list) else [names]
            authors = [_plain(n.get('name') if isinstance(n, dict) else n, 500) for n in names[:100]]
            authors = [n for n in authors if n]
        date = date or _plain(selected.get('datePublished'), 100)
        identifier = selected.get('identifier')
        if isinstance(identifier, dict) and str(identifier.get('propertyID', '')).lower() == 'doi':
            identifier = identifier.get('value')
        doi = doi or _doi(identifier)
        for prop, target in (('abstract', abstracts), ('articleBody', bodies)):
            text = _plain(selected.get(prop))
            if text and not re.match(r'https?://', text, re.I):
                target.append(text)
                markers.append('jsonld:ScholarlyArticle.' + prop)
    # Scoped schema.org microdata is explicit; generic div#content is not.
    scopes = [n for n in soup.find_all(attrs={'itemscope': True}, limit=1000) if _scholarly(n.get('itemtype'))]
    if len(scopes) == 1 and not title and not titles:
        heading = scopes[0].find(attrs={'itemprop': 'headline'}) or scopes[0].find(attrs={'itemprop': 'name'})
        if heading:
            title = _visible_text(heading)[:2000]
    if len(scopes) == 1 and title and len(titles) <= 1:
        for prop, target in (('abstract', abstracts), ('articleBody', bodies)):
            for node in scopes[0].find_all(attrs={'itemprop': prop}, limit=10):
                if node.name in ('a', 'link', 'meta') or node.find_parent(attrs={'hidden': True}) or node.find_parent(attrs={'itemscope': True}) is not scopes[0]:
                    continue
                text = _visible_text(node)
                if text:
                    target.append(text)
                    markers.append('microdata:ScholarlyArticle.' + prop)
    abstract = max(abstracts, key=len, default='')
    body = max(bodies, key=len, default='')
    content = body or abstract
    depth = 'page_text' if body else 'abstract' if abstract else 'metadata'
    truncated = len(content) > 30000
    return dict(platform=platform_id, url=url, source_url=url, original_id=url,
                document_id=platform_id + ':' + hashlib.sha256(url.encode('utf-8')).hexdigest(),
                title=title, authors=authors, author='; '.join(authors), doi=doi, published_at=date or None,
                journal=first('citation_journal_title'), abstract=abstract[:30000],
                content=content[:30000], read_depth='text_excerpt' if body and truncated else depth,
                content_kind='scholarly_page_body' if body else 'scholarly_abstract' if abstract else 'scholarly_metadata',
                usable_body=bool(content), content_truncated=truncated, extracted_characters=len(content), retained_characters=min(len(content), 30000),
                evidence_markers=list(dict.fromkeys(markers)), access_mode='site_discovery', native_search=False,
                full_text_verified=False, pdf_read=False, login_configured=False,
                provenance='publisher_public_html_explicit_scholarly_fields',
                limitations=['No native publisher search or completeness claim.', 'Links and generic descriptions are not read abstracts or full text.'])

"""Pure, explicit site-discovery scopes for native research.

This module does not search, fetch, resolve DNS, read configuration, or infer user
domains. A caller must enforce matches_site_url on every discovered/final URL and
retain the Web transport's public-DNS and content checks. A site-scoped web search
is never represented as a publisher's native API or comprehensive site search.
"""
from dataclasses import dataclass
import posixpath
import re
from urllib.parse import unquote, urlsplit

from .domains import normalize_domains


@dataclass(frozen=True)
class SiteDiscoveryRoute:
    platform: str
    label: str
    domains: tuple[str, ...]
    explicit_domains_required: bool = False
    path_prefixes: tuple[str, ...] = ()


# Configured public publishing scopes, not a statement of current availability.
# www.gov.cn is intentional: the gov.cn registry would include unrelated agencies.
SITE_ROUTES = {
    'wechat': SiteDiscoveryRoute('wechat', '微信公众号公开文章', ('mp.weixin.qq.com',), path_prefixes=('/s',)),
    'douyin_index': SiteDiscoveryRoute('douyin_index', '抖音（公开索引）', ('www.douyin.com',), path_prefixes=('/video',)),
    'gov_cn': SiteDiscoveryRoute('gov_cn', '中国政府网', ('www.gov.cn',)),
    'miit': SiteDiscoveryRoute('miit', '工业和信息化部', ('miit.gov.cn',)),
    'ndrc': SiteDiscoveryRoute('ndrc', '国家发展改革委', ('ndrc.gov.cn',)),
    'most': SiteDiscoveryRoute('most', '科学技术部', ('most.gov.cn',)),
    'eu_commission': SiteDiscoveryRoute('eu_commission', '欧盟委员会', ('ec.europa.eu', 'commission.europa.eu')),
    'caict': SiteDiscoveryRoute('caict', '中国信通院', ('caict.ac.cn',)),
    'sec': SiteDiscoveryRoute('sec', 'SEC EDGAR 公开披露页面', ('sec.gov',)),
    'cninfo': SiteDiscoveryRoute('cninfo', '巨潮资讯', ('cninfo.com.cn',)),
    'sse': SiteDiscoveryRoute('sse', '上海证券交易所', ('sse.com.cn',)),
    'szse': SiteDiscoveryRoute('szse', '深圳证券交易所', ('szse.cn',)),
    'hkex': SiteDiscoveryRoute('hkex', '港交所披露易', ('hkexnews.hk',)),
    'nbs': SiteDiscoveryRoute('nbs', '国家统计局公开页面', ('stats.gov.cn',)),
    'customs': SiteDiscoveryRoute('customs', '海关总署公开页面', ('customs.gov.cn',)),
    'world_bank': SiteDiscoveryRoute('world_bank', 'World Bank 公开数据页面', ('data.worldbank.org', 'databank.worldbank.org')),
    'oecd': SiteDiscoveryRoute('oecd', 'OECD 公开页面', ('oecd.org',)),
    'eurostat': SiteDiscoveryRoute('eurostat', 'Eurostat 公开页面', ('ec.europa.eu',), path_prefixes=('/eurostat',)),
    'un_comtrade': SiteDiscoveryRoute('un_comtrade', 'UN Comtrade 公开页面', ('comtradeplus.un.org', 'comtrade.un.org')),
    'ccgp': SiteDiscoveryRoute('ccgp', '中国政府采购网', ('ccgp.gov.cn',)),
    'ggzy': SiteDiscoveryRoute('ggzy', '全国公共资源交易平台', ('ggzy.gov.cn',)),
    'ted': SiteDiscoveryRoute('ted', '欧盟 TED 公开公告', ('ted.europa.eu',)),
    'sam_gov': SiteDiscoveryRoute('sam_gov', 'SAM.gov 公开页面', ('sam.gov',)),
    'company_ir': SiteDiscoveryRoute('company_ir', '企业投资者关系', (), True),
    'industry_associations': SiteDiscoveryRoute('industry_associations', '行业协会与研究机构', (), True),
    'product_docs': SiteDiscoveryRoute('product_docs', '企业白皮书、产品手册与开发文档', (), True),
    'other_government': SiteDiscoveryRoute('other_government', '其他国家政府部门', (), True),
    'local_statistics': SiteDiscoveryRoute('local_statistics', '地方统计局', (), True),
}
SITE_DISCOVERY_IDS = tuple(SITE_ROUTES)
_REGISTRY_SCOPES = frozenset(('com.cn', 'net.cn', 'org.cn', 'gov.cn', 'edu.cn', 'ac.cn',
    'co.uk', 'org.uk', 'gov.uk', 'ac.uk', 'com.au', 'net.au', 'org.au', 'gov.au', 'edu.au',
    'co.jp', 'ac.jp', 'go.jp', 'co.kr', 'go.kr', 'co.in', 'gov.in', 'com.hk', 'org.hk',
    'gov.hk', 'edu.hk', 'com.tw', 'org.tw', 'gov.tw', 'edu.tw'))


class SiteRouteError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.status = code


def resolve_site_route(platform_id, allowed_domains=None):
    """Resolve only an explicitly supported route; never turn another ID into web."""
    if not isinstance(platform_id, str) or platform_id not in SITE_ROUTES:
        raise SiteRouteError('unsupported_platform', 'This platform has no site-discovery route.')
    route = SITE_ROUTES[platform_id]
    if not route.explicit_domains_required:
        if allowed_domains is not None:
            raise SiteRouteError('invalid_scope', 'Fixed official site scopes cannot be overridden.')
        return route
    if allowed_domains is None:
        return route
    try:
        domains = normalize_domains(allowed_domains)
    except (TypeError, ValueError):
        raise SiteRouteError('invalid_scope', 'Provide explicit bare public domains for this source.') from None
    if any(domain in _REGISTRY_SCOPES for domain in domains):
        raise SiteRouteError('invalid_scope', 'A public registry suffix is not an explicit publisher scope.')
    return SiteDiscoveryRoute(route.platform, route.label, tuple(domains), True)


def site_route_status(platform_id, allowed_domains=None):
    route = resolve_site_route(platform_id, allowed_domains)
    configured = bool(route.domains)
    return {
        'platform': route.platform, 'label': route.label,
        'explicit_domains_required': route.explicit_domains_required,
        'access_mode': 'site_discovery', 'domains': list(route.domains), 'path_prefixes': list(route.path_prefixes),
        'state': 'ready_unverified' if configured else 'unconfigured',
        'implemented': True, 'verified': False, 'network_checked': False,
        'native_search': False, 'comprehensive_search': False, 'official_data_api': False,
        'content_scope': '指定公开站点发现及已读取页面文本；文档可读范围由实际读取记录决定',
        'note': ('使用通用搜索发现指定公开页面，不是站内原生检索、官方数据 API 或完整披露库。'
                 if configured else '需要用户明确配置 allowed_domains；未猜测目标网站，也未检索。'),
    }


def build_site_queries(platform_id, query, allowed_domains=None):
    """One bounded query per allowed host; result filtering is still mandatory."""
    route = resolve_site_route(platform_id, allowed_domains)
    if not route.domains:
        raise SiteRouteError('unconfigured', 'Explicit allowed_domains are required before discovery.')
    if (not isinstance(query, str) or not query.strip() or len(query) > 1800
            or any(ord(char) < 32 or ord(char) == 127 for char in query)
            or re.search(r'(?<!\w)(?:site|domain|inurl|url)\s*:', query, re.IGNORECASE)):
        raise SiteRouteError('invalid_query', 'Provide a bounded plain research query without domain operators.')
    return [f'site:{domain}{prefix} {query.strip()}' for domain in route.domains for prefix in (route.path_prefixes or ('',))]


def matches_site_url(platform_id, url, allowed_domains=None):
    """Match exact hosts/subdomains at dot boundaries; no DNS or redirect following."""
    route = resolve_site_route(platform_id, allowed_domains)
    if not route.domains or not isinstance(url, str) or not url or len(url) > 8192:
        return False
    if any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in url) or '\\' in url:
        return False
    try:
        parsed = urlsplit(url)
        if parsed.scheme.lower() not in ('http', 'https') or not parsed.netloc or parsed.username is not None or parsed.password is not None:
            return False
        if parsed.port is not None and parsed.port != (443 if parsed.scheme.lower() == 'https' else 80):
            return False
        host = normalize_domains([parsed.hostname or ''])[0]
    except (TypeError, ValueError, UnicodeError):
        return False
    if not any(host == domain or host.endswith('.' + domain) for domain in route.domains):
        return False
    if platform_id == 'wechat':
        from .native_wechat import matches_article_url
        return matches_article_url(url)
    if platform_id == 'douyin_index':
        return (parsed.scheme.lower() == 'https' and parsed.netloc.lower() == 'www.douyin.com'
                and re.fullmatch(r'/video/[0-9]{5,30}/?', parsed.path) is not None)
    if not route.path_prefixes:
        return True
    path = parsed.path
    for _ in range(3):
        decoded = unquote(path)
        if decoded == path:
            break
        path = decoded
    if '\\' in path or re.search(r'%[0-9a-fA-F]{2}', path) or any(ord(char) < 32 for char in path):
        return False
    path = posixpath.normpath(path)
    return any(path == prefix or path.startswith(prefix + '/') for prefix in route.path_prefixes)


def prepare_site_search(platform_id, query, allowed_domains=None):
    """Return a transparent route plan. This function performs no source request."""
    result = site_route_status(platform_id, allowed_domains)
    result['queries'] = build_site_queries(platform_id, query, allowed_domains)
    return result

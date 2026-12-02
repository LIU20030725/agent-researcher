"""Native source inventory. Reading it never dispatches a network probe."""
from typing import Literal
from .storage import now
from .native_platform_config import use_platform_configurations
from .native_paper_routes import PAPER_DISCOVERY_IDS, paper_route_status
from .native_site_routes import SITE_DISCOVERY_IDS, site_route_status

# IDs are persisted in confirmed plans; do not rename old identifiers.
_ENTRIES = [
    ('web', '其他公开网页', '公开网页', 'GPT Researcher 网页检索与读取'),
    ('arxiv', 'arXiv', '海外论文', '官方 Atom API'),
    ('openalex', 'OpenAlex', '海外论文', '官方匿名 Works API'),
    ('cnki', '知网', '国内论文', '逐站题录/摘要/公开全文'),
    ('wanfang', '万方', '国内论文', '逐站题录/摘要/公开全文'),
    ('cqvip', '维普', '国内论文', '逐站题录/摘要/公开全文'),
    ('sciencepaper', '中国科技论文在线', '国内论文', '公开论文检索'),
    ('cas_ir', '中科院机构知识库', '国内论文', '机构知识库公开页面'),
    ('university_ir', '高校机构知识库', '国内论文', '指定高校机构知识库'),
    ('ieee', 'IEEE', '海外论文', '公开题录/摘要/开放全文'),
    ('acm', 'ACM', '海外论文', '公开题录/摘要/开放全文'),
    ('springer', 'Springer', '海外论文', '公开题录/摘要/开放全文'),
    ('sciencedirect', 'ScienceDirect', '海外论文', '公开题录/摘要/开放全文'),
    ('epo_ops', 'EPO OPS', '专利', '官方免费账号接口'),
    ('espacenet', 'Espacenet', '专利', '专利发现与原文核对'),
    ('cnipa', '国家知识产权局', '专利', '国内系统适配'),
    ('google_patents', 'Google Patents', '专利', '公开专利搜索与原文'),
    ('wipo', 'WIPO PATENTSCOPE', '专利', '专利发现与原文核对'),
    ('bilibili', 'B站', '国内社交', 'MediaCrawler 基础信息'),
    ('douyin', '抖音', '国内社交', '抖音网页版关键词搜索'),
    ('douyin_index', '抖音（公开索引）', '国内社交', '抖音公开视频索引'),
    ('xiaohongshu', '小红书', '国内社交', 'MediaCrawler 公开正文'),
    ('zhihu', '知乎', '国内社交', 'MediaCrawler 公开正文'),
    ('wechat', '微信公众号', '国内社交', '公开文章发现与正文'),
    ('x', 'X', '海外与技术', 'twscrape 授权账号'),
    ('youtube', 'YouTube', '海外与技术', 'yt-dlp 仅基础信息'),
    ('github', 'GitHub', '海外与技术', '官方匿名 REST'),
    ('cninfo', '巨潮资讯', '企业披露', '官方披露与公开文档'),
    ('sse', '上海证券交易所', '企业披露', '官方披露与公开文档'),
    ('szse', '深圳证券交易所', '企业披露', '官方披露与公开文档'),
    ('hkex', '港交所披露易', '企业披露', '官方披露与公开文档'),
    ('sec', 'SEC EDGAR', '企业披露', '官方免费接口'),
    ('company_ir', '企业投资者关系', '企业披露', '企业 IR 公开网页/PDF'),
    ('nbs', '国家统计局', '官方统计', '官方数据接口/页面'),
    ('customs', '海关总署', '官方统计', '官方数据接口/页面'),
    ('local_statistics', '地方统计局', '官方统计', '指定官方统计页面'),
    ('world_bank', 'World Bank', '官方统计', '官方免费数据接口'),
    ('oecd', 'OECD', '官方统计', '官方免费数据接口'),
    ('eurostat', 'Eurostat', '官方统计', '官方免费数据接口'),
    ('un_comtrade', 'UN Comtrade', '官方统计', '官方免费范围接口'),
    ('gov_cn', '中国政府网', '政策', '原始政策发布页'),
    ('miit', '工业和信息化部', '政策', '原始政策发布页'),
    ('ndrc', '国家发展改革委', '政策', '原始政策发布页'),
    ('most', '科学技术部', '政策', '原始政策发布页'),
    ('eu_commission', '欧盟委员会', '政策', '原始政策发布页'),
    ('other_government', '其他国家政府部门', '政策', '指定原始政策发布页'),
    ('ccgp', '中国政府采购网', '采购', '官方采购公告'),
    ('ggzy', '全国公共资源交易平台', '采购', '官方采购公告'),
    ('ted', '欧盟 TED', '采购', '官方免费范围接口'),
    ('sam_gov', 'SAM.gov', '采购', '官方免费范围接口'),
    ('caict', '中国信通院', '行业与产品', '公开报告/白皮书'),
    ('industry_associations', '行业协会与研究机构', '行业与产品', '公开网页/PDF'),
    ('product_docs', '企业白皮书、产品手册与开发文档', '行业与产品', '公开网页/PDF'),
]
PLATFORM_IDS = tuple(row[0] for row in _ENTRIES)
NativeSource = Literal[PLATFORM_IDS]
IMPLEMENTED = frozenset(('web', 'arxiv', 'github', 'openalex', 'google_patents', 'epo_ops', 'x', 'youtube', 'bilibili', 'douyin', 'xiaohongshu', 'zhihu')) | frozenset(SITE_DISCOVERY_IDS) | frozenset(PAPER_DISCOVERY_IDS)


_AUTH_REQUIRED = frozenset(('bilibili', 'douyin', 'xiaohongshu', 'zhihu', 'x', 'epo_ops'))


def platform_readiness(identity, state):
    configuration = {'ready_unverified': 'ready', 'unconfigured': 'unconfigured',
                     'not_implemented': 'not_implemented'}.get(state, 'unknown')
    if state == 'not_implemented':
        authorization = 'unknown'
    elif identity not in _AUTH_REQUIRED:
        authorization = 'not_required'
    elif state == 'ready_unverified':
        authorization = 'unverified'
    elif state in ('login_required', 'unconfigured'):
        authorization = 'missing'
    else:
        authorization = 'unknown'
    return {'configuration_state': configuration, 'authorization_state': authorization}


def platform_status(identities=None, source_domains=None, *, connections=None):
    if connections is not None:
        selected = tuple(identities) if identities is not None else PLATFORM_IDS
        runtimes = connections.runtimes(selected)
        with use_platform_configurations({key: value[1] for key, value in runtimes.items()}):
            inventory = platform_status(selected, source_domains)
        inventory['platforms'] = [connections.decorate(row, runtimes.get(row['id'])) for row in inventory['platforms']]
        return inventory
    rows = []
    selected = set(identities) if identities is not None else set(PLATFORM_IDS)
    source_domains = source_domains or {}
    for identity, label, category, route in _ENTRIES:
        if identity not in selected:
            continue
        implemented = identity in IMPLEMENTED
        row = dict(id=identity, label=label, category=category, route=route,
                   state='ready_unverified' if implemented else 'not_implemented', implemented=implemented, verified=False,
                   content_scope='尚未接入原生执行链路', capabilities={},
                   note='选中后会如实记录受限；公开网页链接不等于站内直连。')
        if identity == 'web':
            row.update(content_scope='公开页面正文或截断文本', capabilities={'search': True, 'read': True}, note='Codex 原生搜索或 API 模式公开搜索；当前连通性/限流未探测。')
        elif identity == 'arxiv':
            row.update(content_scope='题录和摘要，不代表论文全文', capabilities={'search': True, 'abstract': True, 'full_text': False}, note='官方免费 Atom API，当前连通性未探测。')
        elif identity == 'github':
            from .native_github_content import configuration_status
            config = configuration_status()
            row.update(content_scope='公开仓库 README、Issue 正文、首项 Release 与可配置 Discussion 正文',
                       capabilities={'repositories': True, 'readme': True, 'issues': True, 'discussions': True, 'releases': True, 'comments': False},
                       components=config['components'], note='公开 REST 可匿名使用。Discussion 需要在调研平台完成授权，或由后台提供访问令牌。Release 随本次仓库搜索读取。')
        elif identity == 'openalex':
            row.update(content_scope='题录和可用摘要，不代表全文', capabilities={'search': True, 'abstract': True, 'full_text': False, 'cursor_paging': False}, note='仅匿名 basic Works API 首屏；不读取 API key，不涉及预付余额，免费范围耗尽即停止。')
        elif identity in ('bilibili', 'xiaohongshu', 'zhihu'):
            from .native_mediacrawler import configuration_status
            config = configuration_status(identity)
            row.update(state='ready_unverified' if config['status'] == 'unverified' else config['status'],
                       capabilities=config['capabilities'], request_accounting=config['request_accounting'], reason=config.get('reason'),
                       content_scope='视频基础信息与简介，未看视频/字幕' if identity == 'bilibili' else '已返回的帖子正文，仅代表作者陈述',
                       note='需用户显式配置 MediaCrawler checkout、解释器和授权会话文件；运行依赖/签名及真实登录未验证，不启浏览器、不抓评论/媒体。')
        elif identity in ('x', 'youtube'):
            from .native_x import configuration_status as x_status
            from .native_youtube import configuration_status as youtube_status
            config = (x_status if identity == 'x' else youtube_status)()
            row.update(state='ready_unverified' if config['status'] == 'unverified' else config['status'],
                       capabilities=config['capabilities'], request_accounting=config['request_accounting'],
                       content_scope='帖子原文，仅代表作者陈述' if identity == 'x' else '视频基础信息与简介，未读取视频或字幕',
                       note='本地受控工具，当前连通性未探测；操作数不等于工具内部 HTTP 请求数。')
        elif identity in ('google_patents', 'epo_ops'):
            from .native_patents import NativeGooglePatents, NativeOPS
            try:
                config = (NativeGooglePatents() if identity == 'google_patents' else NativeOPS()).configuration_status()
                configured = config['status'] == 'unverified'
            except (ValueError, TypeError):
                configured = False
            row.update(state='ready_unverified' if configured else 'unconfigured',
                       content_scope='摘要及页面实际权利要求，非完整专利/法律状态' if identity == 'google_patents' else '题录、可用摘要及同公开号 advertised 权利要求/说明书文本；不含图纸和法律状态',
                       capabilities={'search': True, 'abstract': True, 'claims': True, 'description': identity == 'epo_ops', 'fulltext_availability': identity == 'epo_ops', 'legal_status': False},
                       note='需显式启用既有公开专利适配器；不购买代理、不走付费搜索。' if identity == 'google_patents' else '需明确配置免费非付费 OPS 账号；缺配置不派发，认证/查询/读取分别计数，不自动刷新令牌。')
        if identity in SITE_DISCOVERY_IDS:
            row.update(site_route_status(identity, source_domains.get(identity)))
            row['capabilities'] = {'site_discovery': True, 'native_search': False, 'official_data_api': False}
        if identity == 'douyin_index':
            row.update(content_scope='搜索索引中的抖音视频原链接、标题和摘要；未核验原页或读取视频内容',
                       capabilities={'site_discovery': True, 'native_search': False, 'full_text': False, 'search_excerpt': True},
                       note='无需抖音登录或开发者授权。复用已选模型入口的网页检索；收录范围和更新时间由公开索引决定。')
        if identity == 'sec':
            from .native_sec import configuration_status
            sec_status = configuration_status()
            row['capabilities']['official_data_api'] = True
            row['components'] = {'site_discovery': 'ready_unverified', 'official_data_api': sec_status['status']}
            row['note'] = '明确公司 CIK/查询映射及联系 User-Agent 后读取官方 submissions/companyfacts；未匹配映射走已选公开站点发现。不猜公司、不承诺全站 API 搜索或完整财报。'
        if identity == 'wechat':
            row.update(content_scope='公开文章页面中实际可读的标题、作者和正文；不包括评论',
                       note='仅通用搜索发现 mp.weixin.qq.com 公开文章并专门读取文章正文，不是微信原生搜索或全站覆盖。验证码/登录/删除页保留真实失败，不绕过。')
        if identity in PAPER_DISCOVERY_IDS:
            row.update(paper_route_status(identity, source_domains.get(identity)))
            row['capabilities'] = {'site_discovery': True, 'native_search': False, 'explicit_abstract': True, 'full_text': False}
        if identity == 'douyin':
            from .native_douyin_browser import ACCOUNTING, configuration_status as browser_status
            from .native_douyin_official import configuration_status
            official = configuration_status()
            browser = browser_status()
            row['components'] = {'browser_search': browser['status'], 'official_api': official['status']}
            if official['status'] == 'unverified':
                row.update(state='ready_unverified', route='抖音开放平台视频垂搜', capabilities=official['capabilities'], content_scope=official['content_scope'],
                           access_mode='official_api', native_search=True, request_accounting='per_http_request', reason=None, note=official['note'])
            else:
                row.update(state='ready_unverified' if browser['status'] == 'unverified' else 'unconfigured',
                           access_mode='browser_search', native_search=True, capabilities=browser['capabilities'],
                           content_scope=browser['content_scope'], request_accounting=ACCOUNTING,
                           note='通过本机 OpenCLI 浏览器扩展在抖音网页版自动搜索；使用普通抖音登录。')
        if identity in ('espacenet', 'wipo'):
            from .native_patent_routes import patent_route_status
            row.update(patent_route_status(identity))
            row['manual_import_implemented'] = True
            row['note'] += ' 用户主动提供的已保存公开HTML可作为固定草稿资料；不验证其官方联机真实性。'
            row['capabilities'] = {'official_domain_query_builder': True, 'automatic_fetch': False, 'manual_import': True, 'native_search': False}
        row.update(platform_readiness(identity, row['state']))
        rows.append(row)
    return {'platforms': rows, 'checked_at': now(), 'network_checked': False}


def platform_label(identity):
    return next(row[1] for row in _ENTRIES if row[0] == identity)

"""Role planning uses saved inputs and capability metadata. It performs no dispatch."""
import re
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, AfterValidator

from .native_platforms import IMPLEMENTED, platform_label
from .native_site_routes import SITE_ROUTES
from .patents_public import PublicPatentConfig

ResearchRole = Literal['general', 'rd', 'procurement', 'product', 'market', 'patent']


def validate_focus(items):
    if len(set(items)) != len(items):
        raise ValueError('Duplicate role focus.')
    return items


Focus = Annotated[list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)]],
                  Field(max_length=8), AfterValidator(validate_focus)]


class RolePreviewRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    expected_version: int = Field(ge=1)
    expected_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    research_role: ResearchRole
    role_focus: Focus | None = None
    restore_recommendations: bool = False


class RoleApplyRequest(RolePreviewRequest):
    preview_hash: str = Field(pattern=r'^[a-f0-9]{64}$')


# Classify topics for the legacy platform recommendation endpoint.
TOPIC_KEYWORDS = {
    'rd': ('技术路线', '样机验证', '工况', '负载', '精度', 'feasibility', 'engineering'),
    'replacement': ('替换', '迁移', '二供', '准入', '替代', '兼容', '替换选型', 'replacement', 'migration', 'compatibility', 'qualification'),
    'quote': ('比价', '询价', '报价', '价格', '采购价', '总成本', 'quote', 'pricing', 'price', 'tco'),
    'tender': ('招标', '投标', '政府采购', '成交公告', 'tender', 'public procurement'),
    'product': ('产品取舍', '产品路线', '用户场景', '竞品', 'mvp', 'roadmap', 'product tradeoff'),
    'market': ('市场规模', '市场定位', '市场机会', '细分市场', 'market size', 'positioning', 'segmentation'),
    'sales': ('销售', '成交', '询盘', '转化', 'sales', 'conversion', 'deals'),
    'growth': ('增长', '激活', '留存', '复购', 'retention', 'activation', 'growth'),
    'social': ('社媒', '传播', '内容获客', '公众号', 'social media', 'reach', 'attribution'),
    'satisfaction': ('满意', '投诉', '工单', '售后', 'satisfaction', 'complaints', 'support tickets'),
    'patent': ('专利', '法域', '自由实施', '权利要求', '侵权', 'patent', 'claims', 'freedom to operate', 'fto'),
    'decision': (),
}

ROLES = {
    'general': ('通用 · 按问题', {}, 'decision'),
    'rd': ('研发', {'技术路线': 'rd', '工况与系统集成': 'rd', '验证与量产': 'rd', '成本与供应可得性': 'quote'}, 'rd'),
    'procurement': ('采购', {'供应商技术能力': 'replacement', '接口与部署': 'replacement', '样机验收与二供': 'replacement', '总成本': 'quote', '合规与交付风险': 'tender'}, 'replacement'),
    'product': ('产品经理', {'用户场景': 'product', '竞品与体验': 'product', '技术边界': 'rd', '价格与商业取舍': 'quote', '路线图与验证': 'product'}, 'product'),
    'market': ('市场（含用户满意中心）', {'市场与定位': 'market', '销售转化': 'sales', '用户增长': 'growth', '社媒传播': 'social', '满意度及服务改进': 'satisfaction'}, 'market'),
    'patent': ('专利人士', {'技术特征与非专利文献': 'patent', '代表同族与权利要求': 'patent', '法域法律状态': 'patent', '产品风险与专业复核': 'patent'}, 'patent'),
}


def role_catalog_guidance():
    reference = Path(__file__).resolve().parents[1] / 'skills/research/references/research-roles.md'
    return reference.read_text(encoding='utf-8').strip()


def role_catalog():
    return {'roles': [{'id': key, 'label': label, 'focus': list(focus)}
                      for key, (label, focus, _) in ROLES.items()]}


def _match(value, keyword):
    if keyword.isascii():
        return bool(re.search(r'(?<![a-z0-9])' + re.escape(keyword) + r'(?![a-z0-9])', value))
    return keyword in value


def _topics(text):
    text = text.casefold()
    positions = {}
    for key, keywords in TOPIC_KEYWORDS.items():
        matched = [text.find(word) for word in keywords if _match(text, word)]
        if matched:
            positions[key] = min(matched)
    return sorted(positions, key=positions.get)


def decision_topics(plan, role, focus):
    _, dimensions, default = ROLES[role]
    stated = _topics(plan['purpose'])
    query = _topics(plan['query'])
    # A saved purpose is the strongest structured expression of the decision.
    # A single cross-cutting metric in the question keeps its place as evidence.
    indicators = {'quote': ('比价', '报价', '询价', 'quote', 'tco'),
                  'rd': ('技术验证', '样机验证', '研发验证', '可行性', 'feasibility', 'engineering')}
    decisive_query = next((key for key in query if key not in indicators or any(
        _match(plan['query'].casefold(), word) for word in indicators[key])), None)
    primary = next(iter(stated), decisive_query or default)
    chosen_focus = [dimensions[item] for item in focus if item in dimensions]
    if not stated and not decisive_query and chosen_focus:
        primary = chosen_focus[0]
    constraints = _topics(' '.join(plan['hard_conditions']))
    return list(dict.fromkeys([primary, *chosen_focus, default, *stated, *query, *constraints]))


def _regional_channel(region, choices):
    region = region.casefold()
    for aliases, channel in choices:
        if any(_match(region, alias) for alias in aliases):
            return channel
    return None


_CN = ('中国', '大陆', '国内', 'china', 'cn')
_EU = ('欧洲', '欧盟', 'europe', 'eu')
_US = ('美国', 'united states', 'usa', 'us')


def suggest_sources(plan, role, topics):
    """Use only anonymous routes, fixed scopes and credential-free config flags."""
    selected, preparation, seen = [], [], set()
    domains = plan.get('source_domains') or {}

    def consider(identity, reason, action=None):
        if identity in seen:
            return
        seen.add(identity)
        item = {'id': identity, 'label': platform_label(identity), 'reason': reason}
        if identity in SITE_ROUTES and SITE_ROUTES[identity].explicit_domains_required and not domains.get(identity):
            action = '在平台设置填写明确的公开域名'
        if identity not in IMPLEMENTED and action is None:
            action = '当前接入未提供自动检索'
        if action:
            preparation.append({**item, 'action': action})
        elif len(selected) < 3:
            selected.append(item)

    decision = topics[0]
    region = plan['region']
    if 'tender' in _topics(plan['purpose'] + ' ' + plan['query']):
        channel = _regional_channel(region, [(_CN, 'ccgp'), (_EU, 'ted'), (_US, 'sam_gov')])
        if channel:
            consider(channel, '核对本地区采购公告、准入要求和公开成交参照')
    if decision in ('market', 'sales', 'quote', 'growth'):
        channel = _regional_channel(region, [(_CN, 'nbs'), (_EU, 'eurostat'), (_US, 'world_bank')])
        if decision in ('market', 'growth'):
            consider(channel or 'world_bank', '核对市场规模、统计口径和地域基线')
        if decision in ('sales', 'quote') or 'sales' in topics:
            disclosure = _regional_channel(region, [(_CN, 'cninfo'), (_US, 'sec')])
            consider(disclosure or 'company_ir', '核对企业公开披露、商品条件及业务信号')
    if 'social' in topics or 'satisfaction' in topics:
        consider('wechat', '通过公开文章核对传播内容与用户反馈线索')
        consider('zhihu', '按目标人群补充公开体验与痛点线索', '在平台设置确认显式授权会话')
    if 'patent' in topics:
        try:
            public_patents = PublicPatentConfig.from_env().enabled
        except (TypeError, ValueError):
            public_patents = False
        consider('google_patents', '按技术特征核对摘要、同族线索及实际可见权利要求',
                 None if public_patents else '明确启用既有公开专利接入后再选入')
        consider('epo_ops', '补代表公开号的可用题录和原文', '在平台设置确认 EPO OPS 免费账号配置')
        consider('espacenet', '补代表同族与公开号原文', '在方案中主动上传已保存的公开 HTML')
        consider('wipo', '补 PCT 公开文本', '在方案中主动上传已保存的公开 HTML')
        if _regional_channel(region, [(_CN, 'cnipa')]):
            consider('cnipa', '在中国法域核对官方登记与法律状态', '该渠道暂无自动检索接入，向官方登记核实')
    if role in ('rd', 'procurement', 'product', 'patent') or any(key in topics for key in ('rd', 'replacement', 'product', 'patent')):
        consider('product_docs', '核对厂商规格、开发接口和实际应用文档')
    consider('web', '发现相关官方公开页面及独立交叉证据')
    technical = ' '.join((plan['query'], plan['purpose'], *plan['hard_conditions'])).casefold()
    if any(_match(technical, word) for word in ('sdk', '开源', '代码', '复现', 'github', 'open source', 'repository', 'reproduce')):
        consider('github', '核对 SDK、代码实现与可复现实验')
    if role in ('rd', 'patent') or 'rd' in topics or 'patent' in topics:
        paper = 'arxiv' if any(_match(technical, word) for word in ('arxiv', '预印本', 'preprint')) else 'openalex'
        consider(paper, '对照相关论文题录、可用摘要和原始技术出处')
    gaps = []
    if any(key in topics for key in ('sales', 'growth', 'social', 'satisfaction')):
        gaps.append('成交、留存、满意度等依赖相应的 CRM、运营报表、问卷或服务记录，由用户主动提供。')
    if 'patent' in topics:
        gaps.append('法律状态及核查日期由目标法域官方登记确认，正式自由实施意见由专业人士复核。')
    return selected, preparation, gaps

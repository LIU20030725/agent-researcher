"""Confirmed platform and conservative publication-date scope checks."""
import calendar
import re
from datetime import date,datetime
from urllib.parse import urlsplit

from .native_paper_routes import PAPER_ROUTES, matches_paper_url
from .native_patent_routes import HOSTS as PATENT_HOSTS
from .native_site_routes import SITE_ROUTES, matches_site_url


_NAMED_DOMAINS = {
    'arxiv': ('arxiv.org',),
    'openalex': ('openalex.org',),
    'github': ('github.com', 'githubusercontent.com'),
    'bilibili': ('bilibili.com', 'b23.tv'),
    'douyin': ('douyin.com', 'iesdouyin.com'),
    'xiaohongshu': ('xiaohongshu.com', 'xhslink.com'),
    'zhihu': ('zhihu.com',),
    'wechat': ('mp.weixin.qq.com',),
    'x': ('x.com', 'twitter.com', 't.co'),
    'youtube': ('youtube.com', 'youtu.be', 'youtube-nocookie.com'),
    'google_patents': ('patents.google.com',),
    'epo_ops': ('ops.epo.org',),
    'espacenet': ('espacenet.com',),
    'wipo': (PATENT_HOSTS['wipo'],),
    'cnipa': ('cnipa.gov.cn',),
}
_SITE_OPERATOR = re.compile(r"""(?<![\w-])(?:site|domain|inurl|url)\s*:\s*["']?([^\s"'<>()[\]]+)""", re.I)


def named_source_platforms(url, source_domains=None):
    """Identify recognized named scopes using fixed and confirmed bare domains."""
    try:
        host = (urlsplit(url).hostname or '').lower().rstrip('.')
    except (TypeError, UnicodeError, ValueError):
        return set()
    if not host:
        return set()
    matches = {platform for platform, domains in _NAMED_DOMAINS.items()
               if any(host == domain or host.endswith('.' + domain) for domain in domains)}
    domains = source_domains or {}
    for platform in SITE_ROUTES:
        if matches_site_url(platform, url, domains.get(platform)):
            matches.add(platform)
    for platform in PAPER_ROUTES:
        if matches_paper_url(platform, url, domains.get(platform)):
            matches.add(platform)
    if 'eurostat' in matches:
        matches.discard('eu_commission')
    # A manual domain scopes a named route but cannot erase a fixed publisher's scope.
    fixed = matches - set(domains)
    return fixed or matches


def web_platform_allows(url, selected, source_domains=None):
    named = named_source_platforms(url, source_domains)
    return not named or bool(named.intersection(selected))


def web_query_allows(query, selected, source_domains=None):
    for match in _SITE_OPERATOR.finditer(query):
        target = match[1].rstrip(',.，。;；')
        url = target if '://' in target else 'https://' + target
        if not web_platform_allows(url, selected, source_domains):
            return False
    return True


def saved_platform_allows(source, plan):
    """A cached observation cannot authorize reusing another route's saved body."""
    selected = plan['sources']
    platform = source.get('platform') or 'web'
    if platform not in selected:
        return False
    url = source.get('representative_url') or source.get('url')
    domains = plan.get('source_domains') or {}
    if platform in SITE_ROUTES:
        return matches_site_url(platform, url, domains.get(platform)) and web_platform_allows(url, selected, domains)
    if platform in PAPER_ROUTES:
        return matches_paper_url(platform, url, domains.get(platform)) and web_platform_allows(url, selected, domains)
    if platform == 'web':
        return web_platform_allows(url, selected, domains)
    return True

def _bound(value):
 if value is None or value=='':return None
 if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',value):raise ValueError('Date scope requires ISO day bounds')
 return date.fromisoformat(value)

def _publication_interval(source):
 value=source.get('published_at')
 # Never borrow report periods, fiscal years, event dates or fetched_at.
 if source.get('published_at_kind') in ('period','report_period','statistical_period','event_date','retrieved_at'):
  return None,'unknown','not_publication_date'
 if not isinstance(value,str) or not value.strip():return None,'unknown','publication_date_missing'
 value=value.strip()
 try:
  if re.fullmatch(r'\d{4}',value):
   year=int(value);return (date(year,1,1),date(year,12,31)),'year',None
  if re.fullmatch(r'\d{4}[-/]\d{2}',value):
   year,month=map(int,re.split('[-/]',value));return (date(year,month,1),date(year,month,calendar.monthrange(year,month)[1])),'month',None
  if re.fullmatch(r'\d{4}[-/]\d{2}[-/]\d{2}',value):
   day=date.fromisoformat(value.replace('/','-'))
  elif re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})?',value):
   day=datetime.fromisoformat(value.replace('Z','+00:00')).date()
  else:return None,'unknown','publication_date_ambiguous'
  precision=source.get('published_at_precision') or source.get('publication_date_precision')
  if precision=='year':return (date(day.year,1,1),date(day.year,12,31)),'year',None
  if precision=='month':return (date(day.year,day.month,1),date(day.year,day.month,calendar.monthrange(day.year,day.month)[1])),'month',None
  if precision not in (None,'day','second','datetime'):return None,'unknown','publication_precision_unknown'
  return (day,day),'day',None
 except (ValueError,OverflowError):return None,'unknown','publication_date_invalid'

def evaluate_source_scope(source,date_from=None,date_to=None,region=''):
 """Return include + durable scope metadata; exclude only disjoint known ranges.

 Caller stores result['scope'] on the source and persists excluded decisions as
 events. Source dictionaries are never mutated. Region is recorded, not inferred.
 """
 if not isinstance(source,dict):raise TypeError('Source must be a dictionary')
 start,end=_bound(date_from),_bound(date_to)
 if start and end and start>end:raise ValueError('Reversed date range')
 interval,precision,reason=_publication_interval(source)
 selected=bool(start or end)
 status='unrestricted' if not selected else 'unknown'
 include=True
 if selected and interval:
  first,last=interval
  if (start and last<start) or (end and first>end):status='out_of_range';include=False
  elif (start and first<start) or (end and last>end):status='overlap'
  else:status='in_range'
 return {'include':include,'scope':{'date':{'status':status,'field':'published_at','precision':precision,
          'interval_from':interval[0].isoformat() if interval else None,'interval_to':interval[1].isoformat() if interval else None,
          'requested_from':start.isoformat() if start else None,'requested_to':end.isoformat() if end else None,'reason':reason},
          'region':{'requested':region if isinstance(region,str) else '', 'status':'not_evaluated','filter_applied':False}}}

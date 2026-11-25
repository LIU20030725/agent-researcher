"""Public WeChat article pages, not WeChat native or exhaustive search."""
import re
from urllib.parse import urlsplit, parse_qs
from bs4 import BeautifulSoup
from .bilibili import SourceError

def matches_article_url(url):
    try:
        parsed=urlsplit(url)
        if parsed.scheme not in ('http','https') or parsed.hostname!='mp.weixin.qq.com' or parsed.username or parsed.password or parsed.port not in (None,443 if parsed.scheme=='https' else 80): return False
        if any(c.isspace() or ord(c)<32 for c in url) or '\\' in url: return False
        if re.fullmatch(r'/s/[A-Za-z0-9_-]{8,128}',parsed.path): return True
        params=parse_qs(parsed.query)
        return parsed.path=='/s' and all(len(params.get(k,[]))==1 and params[k][0] for k in ('__biz','mid','idx','sn'))
    except (ValueError,TypeError): return False

def parse_article(url,html):
    if not matches_article_url(url): raise SourceError('invalid_scope','Only public WeChat article URLs are allowed.')
    soup=BeautifulSoup(html,'html.parser')
    body=soup.select_one('#js_content')
    title=soup.select_one('#activity-name')
    if body is None or title is None:
        text=soup.get_text(' ',strip=True)
        if any(word in text for word in ('环境异常','完成验证','验证码','访问过于频繁','操作频繁')): raise SourceError('rate_limited','WeChat requires verification or has limited access; no bypass.')
        if any(word in text for word in ('内容已被删除','该内容已被发布者删除','内容不存在','无法查看')): raise SourceError('no_content','The WeChat article is removed or unavailable.')
        if any(word in text for word in ('登录后','请登录','微信扫码')): raise SourceError('unconfigured','The WeChat article requires authorized interactive access.')
        raise SourceError('no_content','No recognizable public WeChat article body was read.')
    for node in body.select('script,style,noscript,iframe,object,[hidden],[aria-hidden="true"]'): node.decompose()
    text=body.get_text('\n',strip=True)
    heading=title.get_text(' ',strip=True)
    if not text or not heading: raise SourceError('no_content','WeChat article title or body is empty.')
    author=soup.select_one('#js_name')
    published=soup.select_one('#publish_time')
    stamp=published.get_text(' ',strip=True) if published else None
    if stamp and not re.fullmatch(r'\d{4}-\d{2}-\d{2}(?: \d{2}:\d{2})?',stamp): stamp=None
    from .source_images import candidates
    import hashlib
    document_id='web:'+hashlib.sha256(url.encode()).hexdigest()
    return dict(title=heading[:1000],author=author.get_text(' ',strip=True)[:500] if author else None,
                published_at=stamp,content=text[:120000],description=text[:120000],read_depth='text_excerpt' if len(text)>120000 else 'page_text',
                content_kind='wechat_article',content_truncated=len(text)>120000,extracted_characters=len(text),retained_characters=min(len(text),120000),
                native_search=False,access_mode='site_discovery',comments_read=False,document_id=document_id,
                image_candidates=candidates(body,url,document_id))

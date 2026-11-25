"""Pure official patent-page discovery and record verification, no transport.

Espacenet's official guidance directs automated retrieval to OPS. This module
never permits an automatic Espacenet fetch or silently selects OPS. HTML parsing
is for already-obtained public documents; a manual import UI is not implemented.
References: https://www.epo.org/en/searching-for-patents/technical/espacenet
https://www.wipo.int/documents/d/patentscope/docs-en-patentscope_user_guide.pdf
"""
import re
from urllib.parse import parse_qs,urlsplit
from bs4 import BeautifulSoup

PATENT_ROUTE_IDS=('espacenet','wipo')
HOSTS={'espacenet':'worldwide.espacenet.com','wipo':'patentscope.wipo.int'}
class PatentPageError(ValueError):
 def __init__(self,code):self.code=code;super().__init__(code)

def publication_number(value):
 if not isinstance(value,str):raise PatentPageError('invalid_publication_number')
 value=re.sub(r'[\s./-]','',value).upper()
 if not re.fullmatch(r'[A-Z]{2}\d{4,14}[A-CUYZ]\d{0,2}',value):raise PatentPageError('invalid_publication_number')
 return value

def patent_record_url(platform,url):
 if platform not in HOSTS or not isinstance(url,str) or len(url)>3000:raise PatentPageError('unsupported_patent_url')
 try:parsed=urlsplit(url);port=parsed.port
 except ValueError:raise PatentPageError('unsupported_patent_url') from None
 if parsed.scheme!='https' or parsed.hostname!=HOSTS[platform] or parsed.username or parsed.password or port not in (None,443) or parsed.fragment or '%' in parsed.path or '\\' in url:raise PatentPageError('unsupported_patent_url')
 params=parse_qs(parsed.query,keep_blank_values=True)
 if any(len(values)!=1 for values in params.values()):raise PatentPageError('ambiguous_patent_url')
 if platform=='wipo':
  if not re.fullmatch(r'/search/[a-z]{2}/detail\.jsf',parsed.path):raise PatentPageError('unsupported_patent_url')
  doc_id=params.get('docId',[''])[0]
  if not re.fullmatch(r'(?:[A-Z]{2})?\d{6,20}',doc_id):raise PatentPageError('invalid_document_id')
  return {'platform':platform,'url':url,'document_id':doc_id,'publication_number':None}
 match=re.fullmatch(r'/patent/search/family/\d{1,15}/publication/([A-Z0-9]+)',parsed.path)
 if match:number=publication_number(match.group(1))
 elif parsed.path in ('/publicationDetails/biblio','/publicationDetails/claims'):
  country=params.get('CC',[''])[0];number=params.get('NR',[''])[0];kind=params.get('KC',[''])[0]
  if not re.fullmatch('[A-Z]{2}',country):raise PatentPageError('invalid_publication_number')
  number=publication_number(country+number+(kind if re.fullmatch(r'\d+',number) else ''))
 else:raise PatentPageError('unsupported_patent_url')
 return {'platform':platform,'url':url,'document_id':number,'publication_number':number}

def patent_route_status(platform):
 if platform not in HOSTS:raise PatentPageError('unsupported_platform')
 return {'platform':platform,'access_mode':'site_discovery','domains':[HOSTS[platform]],'state':'unconfigured',
         'implemented':True,'verified':False,'network_checked':False,'native_search':False,'automatic_fetch':False,
         'manual_import_implemented':False,'content_scope':'可发现专利公开记录链接；读取尚未接通，不代表题录、摘要或权利要求已取得',
         'note':'Espacenet 不支持机器人检索；自动数据读取需用户明确选择 OPS。' if platform=='espacenet' else '仅接受 PATENTSCOPE 具体 docId 记录；尚未接通公开读取，登录或验证页面不作为专利原文。'}

def build_patent_queries(platform,query):
 if platform not in HOSTS or not isinstance(query,str) or not query.strip() or len(query)>1200 or any(ord(c)<32 for c in query):raise PatentPageError('invalid_query')
 # Do not allow caller-supplied search operators to widen the official scope.
 if re.search(r'\b(?:site|inurl|filetype):',query,re.I):raise PatentPageError('invalid_query')
 return ['site:'+HOSTS[platform]+' '+query.strip()]

def parse_patent_page(platform,url,html,expected_publication=None):
 identity=patent_record_url(platform,url)
 if not isinstance(html,str) or len(html.encode('utf-8'))>2_000_000:raise PatentPageError('invalid_content_size')
 soup=BeautifulSoup(html,'html.parser')
 if soup.select('input[type="password"], iframe[src*="captcha"], .g-recaptcha, #captcha'):raise PatentPageError('login_or_verification_required')
 page_title=soup.title.get_text(' ',strip=True) if soup.title else ''
 if re.search(r'^(?:sign in|log in|login|access denied|please verify|captcha|登录|验证)',page_title,re.I):raise PatentPageError('login_or_verification_required')
 canonical=soup.find('link',rel='canonical')
 if canonical and canonical.get('href'):
  canonical_identity=patent_record_url(platform,canonical['href'])
  if canonical_identity['document_id']!=identity['document_id']:raise PatentPageError('document_identity_mismatch')
 for tag in soup.select('script,style,nav,header,footer'):tag.decompose()
 def field(*names):
  for name in names:
   tag=soup.find(attrs={'itemprop':name}) or soup.find('meta',attrs={'name':name}) or soup.find(id=name)
   if tag:
    value=tag.get('content') or tag.get('value') or tag.get_text(' ',strip=True)
    if value:return value
  return None
 number=field('publicationNumber','publication-number','citation_patent_number')
 if not number:raise PatentPageError('publication_number_missing')
 number=publication_number(number)
 expected=publication_number(expected_publication) if expected_publication else None
 if (expected and expected!=number) or (identity['publication_number'] and identity['publication_number']!=number):raise PatentPageError('publication_identity_mismatch')
 # WIPO internal docId is not a publication number. Require an explicit DOM
 # identity, rather than infer publication number from the URL or title.
 if platform=='wipo':
  doc=field('docId','documentId')
  if not doc or doc!=identity['document_id']:raise PatentPageError('document_identity_mismatch')
  if re.match(r'^[A-Z]{2}',doc) and number[:2]!=doc[:2]:raise PatentPageError('publication_identity_mismatch')
 title=field('inventionTitle','invention-title','citation_title')
 if not title:raise PatentPageError('patent_title_missing')
 abstract=field('abstract','abstractText','patent-abstract')
 claim_text=field('claims','claimsText','patent-claims')
 if len(title)>2000:raise PatentPageError('invalid_title')
 content='\n\n'.join(value for value in (number,title,abstract,claim_text) if value)
 return {**identity,'publication_number':number,'title':title,'abstract':abstract,'claims':claim_text,
         'content':content[:120000],'content_truncated':len(content)>120000,
         'read_depth':'claims_and_abstract' if claim_text and abstract else 'claims' if claim_text else 'abstract' if abstract else 'metadata',
         'available':{'title':True,'abstract':bool(abstract),'claims':bool(claim_text)},
         'access_mode':'site_discovery','native_search':False,'verified':False,'legal_status_verified':False,'full_text':False}

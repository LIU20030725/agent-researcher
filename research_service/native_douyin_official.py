"""Explicit approved Douyin Open Platform video search, no web signing.

Contract: https://developer.open-douyin.com/docs/resource/zh-CN/dop/develop/openapi/douyin-search-capability/aweme-dy-video-search
No token exchange/refresh, cookies, redirects, pagination, download or paid fallback.
"""
import copy,inspect,json,os,re
from datetime import datetime,timezone
from pathlib import Path
import httpx
from .bilibili import SourceError
from .native_platform_config import bound_configuration, UNBOUND
from .storage import now

SCOPE='aweme.dy.video_search'
ENDPOINT='https://open.douyin.com/dy_open_api/v1/search/video/'

def configuration():
 bound=bound_configuration('douyin')
 if bound is not UNBOUND:
  if not bound:raise SourceError('unconfigured','Official Douyin configuration is unavailable.')
  return bound
 return external_configuration()

def external_configuration():
 try:
  path=Path(os.environ.get('RESEARCH_DOUYIN_OFFICIAL_CONFIG',''))
  if not path.is_absolute() or not path.is_file() or path.stat().st_size>16384:raise ValueError()
  data=json.loads(path.read_text(encoding='utf-8-sig'))
  fields={'enabled','app_id','approved_scopes','client_token_file','device_id','expires_at','free_quota_confirmed','no_automatic_billing'}
  if not isinstance(data,dict) or set(data)!=fields or data['enabled'] is not True or data['free_quota_confirmed'] is not True or data['no_automatic_billing'] is not True:raise ValueError()
  if not isinstance(data['app_id'],str) or not re.fullmatch(r'[A-Za-z0-9_-]{3,100}',data['app_id']):raise ValueError()
  if not isinstance(data['approved_scopes'],list) or SCOPE not in data['approved_scopes']:raise ValueError()
  device=data['device_id']
  if not isinstance(device,str) or not re.fullmatch(r'[1-9]\d{0,18}',device) or int(device)>2**63-1:raise ValueError()
  expiry=datetime.fromisoformat(data['expires_at'].replace('Z','+00:00'))
  if expiry.tzinfo is None:raise ValueError()
  if expiry<=datetime.now(timezone.utc):raise SourceError('expired','Douyin client token expired; replace the server-side reference.')
  token_path=Path(data['client_token_file'])
  if not token_path.is_absolute() or not token_path.is_file() or token_path.stat().st_size>4096:raise ValueError()
  token=token_path.read_text(encoding='utf-8').strip()
  if not token or not all(33<=ord(c)<=126 for c in token):raise ValueError()
  return {**data,'token':token}
 except (OSError,ValueError,KeyError,TypeError,AttributeError):
  raise SourceError('unconfigured','Explicit approved Douyin search scope, unexpired client token, assigned device ID and confirmed free-only quota are required; values withheld.') from None

def configuration_status():
 try:configuration();state='unverified'
 except SourceError:state='unconfigured'
 return {'status':state,'verified':False,'network_checked':False,'access_mode':'official_api','native_search':True,
         'required_scope':SCOPE,'request_accounting':'per_http_request','web_signing_used':False,
         'capabilities':{'search':True,'metadata':True,'description':False,'full_text':False,'media_download':False,'subtitles':False,'comments':False},
         'content_scope':'官方视频搜索首屏基础信息（标题、作者、时间）；不读取平台提取文本、视频或字幕',
         'note':'需应用获批抖音视频垂搜权限、有效client_token和明确免费配额；不自动开通、刷新令牌或转为付费。'}

class NativeDouyinOfficial:
 manages_request_events=True
 configuration_status=staticmethod(configuration_status)
 def __init__(self,transport=None,request_event=None):
  self.transport=transport;self.request_event=request_event;self.config=configuration();self.candidates={};self.blocked=None
 async def search(self,query,limit=3):
  if not isinstance(query,str) or not query.strip() or len(query)>300 or any(ord(c)<32 for c in query) or type(limit) is not int or not 1<=limit<=5:raise ValueError('Invalid Douyin search query')
  if self.blocked:raise SourceError(self.blocked,'Douyin channel stopped; no retry or token refresh.')
  if datetime.fromisoformat(self.config['expires_at'].replace('Z','+00:00'))<=datetime.now(timezone.utc):raise SourceError('expired','Douyin client token expired; no automatic refresh.')
  if self.request_event:
   pending=self.request_event(operation='search',query=query,url=ENDPOINT)
   if inspect.isawaitable(pending):await pending
  try:
   async with httpx.AsyncClient(transport=self.transport,trust_env=False,follow_redirects=False,timeout=15) as client:
    async with client.stream('GET',ENDPOINT,params={'keyword':query,'count':limit,'device_id':self.config['device_id'],'cursor':0,'publish_time':0,'sort_type':0},headers={'access-token':self.config['token'],'content-type':'application/json'}) as response:
     if response.status_code==429:self.blocked='rate_limited';raise SourceError(self.blocked,'Douyin quota/rate limit reached; no retry.')
     if response.status_code in (401,403):self.blocked='unconfigured';raise SourceError(self.blocked,'Douyin authorization rejected; no refresh.')
     if response.status_code!=200:raise SourceError('failed','Douyin endpoint did not return success.')
     body=bytearray()
     async for chunk in response.aiter_bytes():
      body.extend(chunk)
      if len(body)>2_000_000:raise SourceError('failed','Douyin metadata response exceeded bound.')
   if self.config['token'].encode() in body:raise SourceError('failed','Sensitive response was withheld.')
   payload=json.loads(body)
   if not isinstance(payload,dict) or type(payload.get('err_no')) is not int:raise ValueError()
   code=payload['err_no']
   if code in (28003017,):self.blocked='rate_limited';raise SourceError(self.blocked,'Douyin free quota exhausted; no paid fallback.')
   if code in (28001003,28001008,28001014,28001016,28001018,28001019):self.blocked='unconfigured';raise SourceError(self.blocked,'Douyin token or application permission unavailable.')
   if code!=0:raise SourceError('failed','Douyin API rejected the request; no retry.')
   rows=payload['data']['data']['video_list']
   if not isinstance(rows,list) or len(rows)>100:raise ValueError()
   docs=[]
   for row in rows[:limit]:
    doc=self._record(row,query);self.candidates[(query,doc['original_id'])]=doc;docs.append({**copy.deepcopy(doc),'content':'','read_depth':'metadata'})
   return docs
  except SourceError:raise
  except httpx.HTTPError:raise SourceError('network_error','Douyin official API transport failed; no automatic retry.') from None
  except (ValueError,TypeError,KeyError,AttributeError):raise SourceError('failed','Unexpected Douyin official metadata response.') from None
 async def fetch(self,identity,query):
  doc=self.candidates.get((query,identity))
  if doc is None:raise SourceError('blocked','Only this query\'s official search result can be read.')
  return {**copy.deepcopy(doc),'content_prefetched':True,'fetch_http_requests':0}
 def _record(self,row,query):
  if not isinstance(row,dict) or not isinstance(row.get('item_id'),str) or not re.fullmatch(r'\d{5,30}',row['item_id']):raise ValueError()
  identity=row['item_id'];url='https://www.douyin.com/video/'+identity
  if row.get('link') not in (None,url,url+'/'):raise ValueError()
  def clean(value,limit):return value[:limit] if isinstance(value,str) else ''
  title=clean(row.get('title'),1000)
  stamp=row.get('create_time');published=None
  if type(stamp) is int:
   try:published=datetime.fromtimestamp(stamp,tz=timezone.utc).isoformat()
   except (ValueError,OverflowError,OSError):pass
  thumbnail=None
  if isinstance(row.get('cover'),str) and row['cover'].startswith('https://'):
   from .web import validate_url
   try:thumbnail=validate_url(row['cover'])
   except SourceError:pass
  return {'thumbnail_url':thumbnail,'thumbnail_may_expire':bool(thumbnail),'thumbnail_fetched':False,'platform':'douyin','original_id':identity,'url':url,'title':title,'author':clean(row.get('nickname'),500),'published_at':published,'fetched_at':now(),'query':query,'content':'','description':'','read_depth':'metadata','metadata_only':True,'usable_body':False,'content_kind':'video_metadata','content_truncated':False,'video_content_read':False,'transcript_read':False,'comments_read':False,'provenance':'douyin_open_platform_video_search','access_mode':'official_api','request_accounting':'per_http_request','text_origin':'video_title_only','high_quality_text_used':False,'backend_version':'douyin-official-search-v1'}

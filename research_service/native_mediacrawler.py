"""Explicit local MediaCrawler client operations, never the bulk crawler entrypoint."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from datetime import datetime, timezone
from .bilibili import SourceError
from .source_images import social_image_candidate
from .native_platform_config import UNBOUND, bound_configuration
from .storage import now
from .native_social_tools import ACCOUNTING, safe_text, failure_status

PLATFORMS={'bilibili':('bilibili','BilibiliClient'),'douyin':('douyin','DouYinClient'),'xiaohongshu':('xhs','XiaoHongShuClient'),'zhihu':('zhihu','ZhiHuClient')}
ROOT=Path(__file__).resolve().parents[1]
SESSION_IMPORTS = {'bilibili': ('SESSDATA', 'https://www.bilibili.com/'),
                   'xiaohongshu': ('web_session', 'https://www.xiaohongshu.com/explore'),
                   'zhihu': ('z_c0', 'https://www.zhihu.com/signin')}
MAX_SESSION_BYTES = 65536


def runtime_configuration(platform):
    try:
        path=Path(os.environ.get('RESEARCH_MEDIACRAWLER_CONFIG',''))
        if not path.is_absolute() or not path.is_file() or path.stat().st_size>32768: raise ValueError()
        data=json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(data,dict) or not isinstance(data.get('sessions'),dict): raise ValueError()
        if set(data)-{'enabled','checkout','python','commit','sessions'} or data.get('enabled') is not True: raise ValueError()
        checkout,python=map(Path,(data['checkout'],data['python']))
        if not checkout.is_absolute() or not python.is_absolute() or not python.is_file(): raise ValueError()
        if not re.fullmatch('[0-9a-f]{40}',data['commit']): raise ValueError()
        code=checkout/'media_platform'/PLATFORMS[platform][0]/'client.py'
        if not code.is_file(): raise ValueError()
        flags={'creationflags':subprocess.CREATE_NO_WINDOW} if os.name=='nt' else {}
        head=subprocess.run(['git','-C',str(checkout),'rev-parse','HEAD'],capture_output=True,text=True,timeout=3,**flags)
        dirty=subprocess.run(['git','-C',str(checkout),'status','--porcelain','--untracked-files=no'],capture_output=True,text=True,timeout=3,**flags)
        if head.returncode or head.stdout.strip()!=data['commit'] or dirty.returncode or dirty.stdout.strip(): raise ValueError()
        return {'checkout':str(checkout),'python':str(python),'commit':data['commit']}, data['sessions'].get(platform)
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):
        raise SourceError('unconfigured','Explicit clean MediaCrawler checkout and interpreter are required.') from None


def validate_session(state, platform=None):
    if not isinstance(state, dict) or set(state) - {'cookies', 'local_storage', 'user_agent'}:
        raise ValueError('invalid session fields')
    cookies, storage, agent = state.get('cookies'), state.get('local_storage', {}), state.get('user_agent', '')
    if not isinstance(cookies, dict) or not cookies or not isinstance(storage, dict) or not isinstance(agent, str):
        raise ValueError('invalid session types')
    if len(agent) > 1000 or any(c in agent for c in '\r\n'):
        raise ValueError('invalid user agent')
    if any(not isinstance(k, str) or not isinstance(v, str) or any(c in k + v for c in '\r\n;') for k, v in cookies.items()):
        raise ValueError('invalid session cookie')
    if platform and not cookies.get(SESSION_IMPORTS[platform][0], '').strip():
        raise ValueError('missing session for this platform')
    if platform == 'zhihu' and not cookies.get('d_c0', '').strip():
        raise ValueError('missing platform device cookie')
    if platform and any(not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", name)
                        or any(ord(c) < 32 or ord(c) > 126 for c in value) for name, value in cookies.items()):
        raise ValueError('invalid HTTP cookie')
    return {'cookies': cookies, 'local_storage': storage, 'user_agent': agent}


def external_configuration(platform):
    runtime, reference = runtime_configuration(platform)
    try:
        session = Path(reference)
        if not session.is_absolute() or not session.is_file() or session.stat().st_size > MAX_SESSION_BYTES:
            raise ValueError('invalid session reference')
        state = validate_session(json.loads(session.read_text(encoding='utf-8-sig')))
        return {**runtime, 'session_state': state}
    except (OSError, ValueError, TypeError):
        raise SourceError('unconfigured', 'An explicit authorized MediaCrawler session file is required.') from None


def configuration(platform):
    bound = bound_configuration(platform)
    if bound is UNBOUND:
        return external_configuration(platform)
    if not bound:
        raise SourceError('unconfigured', 'The configured MediaCrawler session is unavailable.')
    return bound

def configuration_status(platform):
    if platform == 'douyin':
        return {'status':'unconfigured','verified':False,'network_checked':False,'request_accounting':ACCOUNTING,
                'reason':'browser_signing_unavailable','access_mode':'web_client_unavailable',
                'blockers':['documented_web_signing_not_available','browser_state_export_not_enabled'],
                'official_route':{'module':'native_douyin_official','configuration_env':'RESEARCH_DOUYIN_OFFICIAL_CONFIG','implicit_fallback':False},
                'note':'网页客户端不运行签名仿造；官方垂搜需独立申请应用权限和显式配置，不由会话Cookie解锁。','capabilities':{'search':False,'description':False,'comments':False,'media_download':False,'subtitles':False}}
    try: configuration(platform); state='unverified'
    except SourceError: state='unconfigured'
    return {'status':state,'verified':False,'network_checked':False,'request_accounting':ACCOUNTING,
            'capabilities':{'search':True,'description':platform in ('bilibili','douyin'),'post_text':platform in ('xiaohongshu','zhihu'),'comments':False,'media_download':False,'subtitles':False},
            'dependency_check':'configured_checkout_only_runtime_import_not_yet_verified'}

async def run_mediacrawler(payload):
    process=job=None
    env={k:v for k,v in os.environ.items() if k.upper() in ('SYSTEMROOT','WINDIR','TEMP','TMP','PATH','USERPROFILE','LOCALAPPDATA','APPDATA','SYSTEMDRIVE','USERNAME','PATHEXT')}
    env.update(PYTHONUTF8='1',PYTHONIOENCODING='utf-8')
    try:
        kwargs={'creationflags':subprocess.CREATE_NO_WINDOW} if os.name=='nt' else {}
        process=await asyncio.create_subprocess_exec(payload['configuration']['python'],'-m','research_service.native_mediacrawler',cwd=str(ROOT),env=env,stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.DEVNULL,**kwargs)
        if os.name=='nt':
            from .owned_job import OwnedJob
            job=OwnedJob();job.attach(process)
        async with asyncio.timeout(60):
            process.stdin.write(json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode()+b'\n');await process.stdin.drain();process.stdin.close()
            body=bytearray()
            while chunk:=await process.stdout.read(65536):
                body.extend(chunk)
                if len(body)>1000000: raise SourceError('failed','MediaCrawler metadata response is too large.')
            await process.wait()
        result=json.loads(body)
        if not result.get('ok'): raise SourceError(result.get('status','failed'),'MediaCrawler operation unavailable; no retry, login or fallback.')
        return result['result']
    except asyncio.CancelledError: raise
    except SourceError: raise
    except TimeoutError: raise SourceError('network_error','MediaCrawler operation timed out; no automatic replay.') from None
    except Exception:
        status = 'runtime_unavailable' if payload.get('operation') == 'authorize' else 'unconfigured'
        raise SourceError(status, 'MediaCrawler runtime could not execute the configured client.') from None
    finally:
        if job: job.close()
        if process and process.returncode is None:
            try: process.kill()
            except ProcessLookupError: pass
            await process.wait()

class NativeMediaCrawler:
    def __init__(self,platform,runner=None):
        if platform not in PLATFORMS: raise ValueError('Unsupported MediaCrawler platform')
        self.platform=platform;self.runner=runner or run_mediacrawler;self.candidates={}
    def configuration_status(self): return configuration_status(self.platform)
    async def _run(self,operation,**fields):
        if self.platform == 'douyin' and self.runner is run_mediacrawler:
            raise SourceError('unconfigured','Douyin browser signing is unavailable in this metadata-only runtime.')
        return await self.runner({'platform':self.platform,'operation':operation,'configuration':configuration(self.platform),**fields})
    async def verify_session(self):
        result = await self._run('authorize')
        if result is not True:
            raise SourceError('login_required', 'MediaCrawler session was not accepted.')
        return True
    async def search(self,query,limit=3):
        if not isinstance(query,str) or not query.strip() or len(query)>300 or type(limit) is not int or not 1<=limit<=5: raise ValueError('Invalid MediaCrawler query')
        rows=await self._run('search',query=query,limit=limit)
        if not isinstance(rows,list) or len(rows)>5: raise SourceError('failed','Invalid MediaCrawler result shape.')
        docs=[]
        for row in rows:
            doc=self._record(row,query,False);self.candidates[(query,doc['original_id'])]=row;docs.append(doc)
        return docs
    async def fetch(self,identity,query):
        candidate=self.candidates.get((query,identity))
        if candidate is None: raise SourceError('blocked','MediaCrawler detail must match a searched identity and query.')
        row=await self._run('read',query=query,candidate=candidate)
        doc=self._record(row,query,True)
        if doc['original_id']!=identity: raise SourceError('failed','MediaCrawler detail identity mismatch.')
        return doc
    def _record(self,row,query,read):
        identity=str(row.get('id',''));platform=self.platform
        pattern={'bilibili':r'BV[A-Za-z0-9]{10}','douyin':r'\d{5,30}','xiaohongshu':r'[0-9a-f]{24}','zhihu':r'(?:answer|article):\d{1,30}'}[platform]
        if not re.fullmatch(pattern,identity): raise SourceError('failed','Invalid MediaCrawler content identity.')
        if platform=='zhihu':
            kind,value=identity.split(':');url='https://www.zhihu.com/answer/'+value if kind=='answer' else 'https://zhuanlan.zhihu.com/p/'+value
        else: url={'bilibili':'https://www.bilibili.com/video/','douyin':'https://www.douyin.com/video/','xiaohongshu':'https://www.xiaohongshu.com/explore/'}[platform]+identity
        title=safe_text(row.get('title'),1000);content=safe_text(row.get('content'),30000)
        if read and not content.strip(): raise SourceError('no_content','No readable post text or video description was returned.')
        video=platform in ('bilibili','douyin')
        thumbnail=None
        if isinstance(row.get('thumbnail_url'),str):
            from .web import validate_url
            raw=row['thumbnail_url']
            try:thumbnail=validate_url('https:'+raw if raw.startswith('//') else raw)
            except SourceError:pass
        images = {}
        if read and platform == 'xiaohongshu' and isinstance(row.get('note_images'), list):
            kind = 'video_cover' if row.get('video_note') is True else 'post_image'
            for variants in row['note_images'][:12]:
                if not isinstance(variants, list):
                    continue
                for raw in variants[:8]:
                    candidate = social_image_candidate(platform, url, identity, raw, kind)
                    if candidate:
                        images[candidate['asset_id']] = candidate
                        break
        return dict(platform=platform,original_id=identity,url=url,title=title,author=safe_text(row.get('author'),500),published_at=row.get('published_at'),fetched_at=now(),query=query,content=content if read else '',description=content,read_depth=('description' if video else 'post_text') if read else 'metadata',content_kind='video_metadata' if video else 'social_post',content_truncated=bool(row.get('truncated')),video_content_read=False,transcript_read=False,comments_read=False,thumbnail_url=thumbnail,image_candidates=list(images.values()),request_accounting=ACCOUNTING,provenance='mediacrawler_explicit_local_client',backend_version='mediacrawler-client-v1')

def note_asset_variants(note):
    images = note.get('image_list') or note.get('imageList') or []
    if note.get('type') == 'video':
        images = [note['cover']] if isinstance(note.get('cover'), dict) else images[:1] if isinstance(images, list) else []
    if not isinstance(images, list):
        return []
    variants = []
    for image in images[:12]:
        if not isinstance(image, dict):
            continue
        urls = [image.get('url_default'), image.get('url'), image.get('url_pre')]
        info = image.get('info_list') or image.get('infoList')
        if isinstance(info, list):
            urls.extend(entry.get('url') for entry in info[:5] if isinstance(entry, dict))
        variants.append([url for url in urls if isinstance(url, str) and len(url) <= 4096])
    return variants


async def _client_operation(payload):
    """Load only explicit checkout; replace retrying request methods, not parsers/signers."""
    import importlib
    import types
    from urllib.parse import urlsplit
    from bs4 import BeautifulSoup
    import httpx
    platform=payload['platform'];configured=payload['configuration']
    if platform=='douyin':raise SourceError('unconfigured','Douyin web-client signing is not an authorized runtime path; use an explicitly configured official search adapter.')
    sys.path.insert(0,configured['checkout'])
    os.chdir(configured['checkout'])
    state = configured.get('session_state')
    if state is None:
        state = json.loads(Path(configured['session']).read_text(encoding='utf-8'))
    cookies=state['cookies'];storage=state.get('local_storage',{})
    class SessionValues:
        async def evaluate(self,script,*args):
            if script.strip()=='() => window.localStorage': return dict(storage)
            raise SourceError('unconfigured','This client requires browser signing not configured for the metadata-only runner.')
    module,cls=PLATFORMS[platform]
    try: client_type=getattr(importlib.import_module('media_platform.'+module+'.client'),cls)
    except (ImportError,AttributeError):
        status = 'runtime_unavailable' if payload['operation'] == 'authorize' else 'unconfigured'
        raise SourceError(status, 'Configured MediaCrawler checkout dependencies/API are unavailable.') from None
    origin={'bilibili':'https://www.bilibili.com','douyin':'https://www.douyin.com','xiaohongshu':'https://www.xiaohongshu.com','zhihu':'https://www.zhihu.com'}[platform]
    cookie='; '.join(k+'='+v for k,v in cookies.items())
    headers={'User-Agent':state.get('user_agent') or 'Mozilla/5.0','Cookie':cookie,'cookie':cookie,'Origin':origin,'Referer':origin+'/'}
    if platform == 'xiaohongshu':
        headers['Content-Type'] = 'application/json;charset=UTF-8'
    elif platform == 'zhihu':
        # Required API context used by the pinned upstream client constructor.
        headers.update({'x-api-version':'3.0.91','x-app-za':'OS=Web',
                        'x-requested-with':'fetch','x-zse-93':'101_3_3.0'})
    client=client_type(headers=headers,playwright_page=SessionValues(),cookie_dict=cookies,proxy=None,proxy_ip_pool=None)
    allowed={
      'bilibili':{'api.bilibili.com':('/x/web-interface/nav','/x/web-interface/wbi/search/type','/x/web-interface/view/detail')},
      'douyin':{'www.douyin.com':('/aweme/v1/web/general/search/single/','/aweme/v1/web/aweme/detail/')},
      'xiaohongshu':{'edith.xiaohongshu.com':('/api/sns/web/v1/search/notes','/api/sns/web/v1/feed')},
      'zhihu':{'www.zhihu.com':('/api/v4/search_v3','/question/'),'zhuanlan.zhihu.com':('/p/',)},
    }[platform]
    authorization = payload['operation'] == 'authorize'
    if authorization:
        if platform == 'bilibili':
            allowed = {'api.bilibili.com': ('/x/web-interface/nav',)}
        elif platform == 'xiaohongshu':
            allowed = {'edith.xiaohongshu.com': ('/api/sns/web/v1/user/selfinfo',)}
        elif platform == 'zhihu':
            allowed = {'www.zhihu.com': ('/api/v4/me',)}
        else:
            raise SourceError('blocked', 'This MediaCrawler route has no session probe.')
    allowed_method = 'POST' if platform == 'xiaohongshu' and not authorization else 'GET'
    seen=set()
    async def request(_self,method,url,**kwargs):
        parsed=urlsplit(url);path=parsed.path
        matches=any(path==prefix or (prefix in ('/question/','/p/') and path.startswith(prefix)) for prefix in allowed.get(parsed.hostname,()))
        if parsed.scheme!='https' or parsed.username or parsed.password or parsed.port not in (None,443) or not matches: raise SourceError('blocked','MediaCrawler request outside metadata endpoint allowlist.')
        if method.upper() != allowed_method: raise SourceError('blocked','MediaCrawler write operation is not allowed.')
        if path in seen or len(seen)>=3: raise SourceError('blocked','MediaCrawler retry or operation budget exceeded.')
        seen.add(path);return_response=kwargs.pop('return_response',False)
        kwargs={k:v for k,v in kwargs.items() if k in ('params','data','json','headers')}
        if 'headers' in kwargs:
            # Client helpers use both Cookie and cookie; HTTP treats them alike.
            # Send one field instead of duplicating the entire session header.
            kwargs['headers']={key.lower():value for key,value in kwargs['headers'].items()}
        async with httpx.AsyncClient(trust_env=False,follow_redirects=False,timeout=20) as http:
            async with http.stream(method,url,**kwargs) as response:
                if response.status_code==429: raise SourceError('rate_limited','MediaCrawler platform throttled the request.')
                if response.status_code==401: raise SourceError('unconfigured','MediaCrawler session was rejected.')
                if response.status_code==403:
                    # Login can remain valid while a search endpoint denies access.
                    raise SourceError('unconfigured' if authorization else 'blocked',
                                      'MediaCrawler authorization was rejected.' if authorization else 'MediaCrawler content access was denied; no fallback or retry.')
                if response.status_code!=200: raise SourceError('failed','MediaCrawler endpoint did not return success.')
                body=bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body)>2000000: raise SourceError('failed','MediaCrawler response exceeds fixed size.')
        if return_response: return body.decode('utf-8',errors='replace')
        data=json.loads(body)
        code=data.get('code',data.get('status_code',0))
        if code in (-352,-412,300011,300012): raise SourceError('rate_limited','MediaCrawler platform limited the request.')
        if code not in (0,None) or data.get('success') is False or data.get('error'): raise SourceError('unconfigured','MediaCrawler platform rejected the authorized request.')
        return data.get('data',{}) if platform in ('bilibili','xiaohongshu') else data
    client.request=types.MethodType(request,client)
    if authorization:
        if platform == 'bilibili':
            data = await client.get('/x/web-interface/nav', enable_params_sign=False)
            authenticated = data.get('isLogin') if isinstance(data, dict) else None
        elif platform == 'xiaohongshu':
            data = await client.get('/api/sns/web/v1/user/selfinfo', params={})
            result = data.get('result') if isinstance(data, dict) else None
            authenticated = result.get('success') if isinstance(result, dict) else None
        else:
            data = await client.get('/api/v4/me')
            authenticated = isinstance(data, dict) and bool(data.get('uid') and data.get('name'))
        if type(authenticated) is not bool:
            raise SourceError('failed', 'Unexpected MediaCrawler session response.')
        return authenticated
    def plain(value,limit=30000): return BeautifulSoup(value,'html.parser').get_text(' ',strip=True)[:limit] if isinstance(value,str) else ''
    def row(value):
        if hasattr(value,'model_dump'): value=value.model_dump()
        if not isinstance(value,dict): raise SourceError('failed','Unexpected MediaCrawler item.')
        if platform=='bilibili':
            value=value.get('View',value);identity=value.get('bvid');title=value.get('title');content=value.get('desc') or value.get('description');author=(value.get('owner') or {}).get('name') or value.get('author');stamp=value.get('pubdate')
        elif platform=='douyin':
            value=value.get('aweme_info',value);identity=value.get('aweme_id');title=content=value.get('desc');author=(value.get('author') or {}).get('nickname');stamp=value.get('create_time')
        elif platform=='xiaohongshu':
            identity=value.get('id') or value.get('note_id');token=value.get('xsec_token');value=value.get('note_card',value);identity=identity or value.get('note_id');title=value.get('display_title') or value.get('title');content=value.get('desc');author=(value.get('user') or {}).get('nickname');stamp=value.get('time');
        else:
            url=value.get('content_url') or value.get('url','');kind='article' if '/p/' in url else 'answer';identity=kind+':'+str(value.get('content_id') or value.get('id',''));title=value.get('title');content=value.get('content_text') or value.get('content');author=value.get('nickname') or value.get('author');stamp=value.get('created_time')
        published=None
        if isinstance(stamp,(int,float)):
            try: published=datetime.fromtimestamp(stamp/1000 if stamp>100000000000 else stamp,tz=timezone.utc).isoformat()
            except (ValueError,OverflowError,OSError): pass
        thumbnail = value.get('pic') if platform == 'bilibili' else None
        if platform == 'douyin':
            urls = ((value.get('video') or {}).get('cover') or {}).get('url_list') or []
            thumbnail = urls[0] if urls and isinstance(urls[0],str) else None
        result={'thumbnail_url':thumbnail,'id':str(identity or ''),'title':plain(title,1000),'content':plain(content),'author':plain(author,500),'published_at':published,'truncated':isinstance(content,str) and len(content)>30000}
        if platform=='xiaohongshu':
            result['xsec_token']=token or value.get('xsec_token','')
            if payload['operation'] == 'read':
                result['video_note'] = value.get('type') == 'video'
                result['note_images'] = note_asset_variants(value)
        if platform=='zhihu': result['question_id']=str(value.get('question_id') or (re.search(r'/question/(\d+)/',url).group(1) if re.search(r'/question/(\d+)/',url) else ''))
        return result
    if payload['operation']=='search':
        query=payload['query'];limit=payload['limit']
        if platform=='bilibili': rows=(await client.search_video_by_keyword(query,page=1,page_size=limit)).get('result',[])
        elif platform=='douyin': rows=(await client.search_info_by_keyword(query,offset=0)).get('data',[])
        elif platform=='xiaohongshu':
            # Upstream's supported first-page size is 20. Result limit is local;
            # sending page_size=1 can produce a successful but empty response.
            response = await client.get_note_by_keyword(query,page=1,page_size=20)
            if not isinstance(response,dict) or not isinstance(response.get('items'),list):
                raise SourceError('failed','Unexpected MediaCrawler search envelope.')
            rows=response['items']
        else: rows=await client.get_note_by_keyword(query,page=1,page_size=limit)
        if not isinstance(rows,list): raise SourceError('failed','Unexpected MediaCrawler search list.')
        selected=[]
        patterns={'bilibili':r'BV[A-Za-z0-9]{10}','douyin':r'\d{5,30}','xiaohongshu':r'[0-9a-f]{24}','zhihu':r'(?:answer|article):\d{1,30}'}
        for item in rows[:500]:
            if not isinstance(item,dict) and not hasattr(item,'model_dump'): continue
            candidate=row(item)
            if not re.fullmatch(patterns[platform],candidate['id']): continue
            selected.append(candidate)
            if len(selected)==limit: break
        if rows and not selected:
            raise SourceError('no_content','Search returned no supported content cards; not an empty platform search.')
        return selected
    candidate=payload['candidate'];identity=candidate['id']
    if platform=='bilibili': value=await client.get_video_info(bvid=identity)
    elif platform=='douyin': value=await client.get_video_by_id(identity)
    elif platform=='xiaohongshu':
        value=await client.get_note_by_id(identity,'pc_search',candidate.get('xsec_token',''))
        value={**value,'id':identity}
    else:
        kind,identity_value=identity.split(':')
        value=await client.get_article_info(identity_value) if kind=='article' else await client.get_answer_info(candidate.get('question_id',''),identity_value)
    return row(value)

if __name__=='__main__':
    from contextlib import redirect_stdout
    result={'ok':False,'status':'failed'}
    try:
        line=sys.stdin.buffer.readline(100000)
        payload=json.loads(line)
        with redirect_stdout(sys.stderr): result={'ok':True,'result':asyncio.run(_client_operation(payload))}
    except BaseException as exc:
        runtime_missing = type(exc).__name__ == 'RuntimeUnavailableError' and type(exc).__module__.startswith('execjs.')
        result={'ok':False,'status':'runtime_unavailable' if runtime_missing else failure_status(exc)}
    print(json.dumps(result,ensure_ascii=False))

"""Explicitly budgeted source images. No browser hotlinks or visual-analysis claims."""
import asyncio
import copy
import hashlib
import io
import os
import uuid
import re
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit, urlunsplit
from .web import Web, validate_url, MAX_BYTES
from .bilibili import SourceError
from .storage import now


IMAGE_CHROME = re.compile(
    r'(?:^|[^a-z])(?:logo|icons?|favicon|avatar|tracker|spacer|wechat|qrcode|placeholder|jiucuo)(?:[^a-z]|$)'
    r'|二维码|购买样品|在线客服|网站纠错|网站标识|政府网站找错|纠错图标', re.I)


def is_image_chrome(url, description=''):
    return IMAGE_CHROME.search(unquote(urlsplit(url).path) + ' ' + description) is not None


def image_candidate(document_id, source_url, url, kind, caption=''):
    return {'asset_id': hashlib.sha256((document_id + '\n' + url).encode()).hexdigest(),
            'document_id': document_id, 'source_url': source_url, 'url': url, 'kind': kind,
            'caption': str(caption)[:300], 'status': 'discovered', 'visual_analysis': False}


def social_image_candidate(platform, source_url, identity, raw, kind):
    routes = {'bilibili': ('www.bilibili.com', '/video/', r'BV[A-Za-z0-9]{10}', 'hdslb.com'),
              'xiaohongshu': ('www.xiaohongshu.com', '/explore/', r'[0-9a-f]{24}', 'xhscdn.com')}
    if platform not in routes or not isinstance(raw, str) or not isinstance(identity, str):
        return None
    host, prefix, identity_pattern, cdn = routes[platform]
    if not re.fullmatch(identity_pattern, identity):
        return None
    try:
        source_url = validate_url(source_url)
        source = urlsplit(source_url)
        url = validate_url('https:' + raw if raw.startswith('//') else raw)
        media = urlsplit(url)
    except SourceError:
        return None
    if (source.hostname != host or source.path.rstrip('/') != prefix + identity or
            not media.hostname.endswith('.' + cdn) or is_image_chrome(url)):
        return None
    if media.scheme == 'http':
        url = urlunsplit(('https', media.hostname, media.path, media.query, ''))
    return image_candidate(f'{platform}:{identity}', source_url, url, kind)


def candidates(soup, page_url, document_id):
    preferred = soup.select('figure img, main img, article img, [class*="content"] img, [class*="detail"] img')
    nodes = {id(node): node for node in preferred + soup.select('img, meta[property="og:image"]')}
    scored = {}
    for order, node in enumerate(nodes.values()):
        if order >= 200:
            break
        if node.find_parent(['nav', 'header', 'footer', 'button']):
            continue
        raw = node.get('content') if node.name == 'meta' else (node.get('data-original') or node.get('data-lazy-src') or node.get('data-actualsrc') or node.get('data-src') or node.get('src'))
        srcset = node.get('data-srcset') or node.get('srcset')
        if isinstance(srcset, str):
            # Wix/CDN transformation URLs contain commas. Descriptors, rather
            # than raw commas, delimit usable srcset candidates.
            choices = re.findall(r'(?:^|,\s*)(\S+)\s+(\d+(?:\.\d+)?[wx])(?=\s*(?:,|$))', srcset)
            choices = [part for part in choices if len(part[0]) <= 2000]
            if choices:
                def resolution(part):
                    match = re.fullmatch(r'(\d+(?:\.\d+)?)(w|x)', part[1]) if len(part) > 1 else None
                    return float(match[1]) if match else 0
                raw = max(choices, key=resolution)[0]
        if not isinstance(raw,str) or len(raw)>2000 or re.search(r'(?:\{|%7b)(?:width|height)(?:\}|%7d)', raw, re.I):
            continue
        labels = [str(node.get(attr) or '') for attr in ('alt', 'title', 'aria-label', 'id')]
        for container in (node, *list(node.parents)[:3]):
            labels.extend(container.get('class') or [])
            labels.append(str(container.get('id') or ''))
        if any(str(node.get(dim,'')).isdigit() and int(node[dim])<80 for dim in ('width','height')):
            continue
        try:
            url = validate_url(urljoin(page_url,raw))
        except SourceError:
            continue
        if is_image_chrome(url, ' '.join(labels)):
            continue
        figure = node.find_parent('figure')
        figure_caption = figure.find('figcaption') if figure else None
        caption = figure_caption.get_text(' ', strip=True) if figure_caption else node.get('alt') or node.get('title', '')
        candidate = image_candidate(document_id, page_url, url, 'page_figure', caption)
        score = (8 if figure else 0) + (4 if node.find_parent(['main', 'article']) else 0) + (2 if str(caption).strip() else 0) + (2 if figure_caption else 0)
        if re.search(r'(?:blur|thumb|thumbnail|w_\d{1,2},|h_\d{1,2},)', raw, re.I):
            score -= 4
        entry = (-score, order, candidate)
        if url not in scored or entry[:2] < scored[url][:2]:
            scored[url] = entry
    return [item[2] for item in sorted(scored.values(), key=lambda item: item[:2])[:12]]


def raster(body, content_type):
    try:
        from PIL import Image
    except ImportError:
        raise SourceError('unconfigured','Pillow raster decoder is not installed.') from None
    expected = {'image/png':'PNG','image/jpeg':'JPEG','image/webp':'WEBP'}.get(content_type.split(';')[0].strip().lower())
    if not expected or len(body)>MAX_BYTES:
        raise SourceError('unsupported_image','Only bounded PNG/JPEG/WebP images are supported.')
    try:
        with Image.open(io.BytesIO(body)) as image:
            if image.format != expected or image.width*image.height>4_000_000 or min(image.size)<32 or getattr(image,'n_frames',1)!=1:
                raise ValueError('Image dimensions/format not allowed')
            image.load()
            output=io.BytesIO()
            mode = 'RGBA' if 'A' in image.getbands() or 'transparency' in image.info else 'RGB'
            image.convert(mode).save(output,format='PNG')
            clean=output.getvalue()
            if len(clean)>MAX_BYTES:
                raise ValueError('Reencoded image too large')
            return clean,image.width,image.height
    except Exception:
        raise SourceError('invalid_image','Image failed bounded raster decoding.') from None


def cache_dir(store):
    return Path(store.path).parent / (Path(store.path).name+'.images')


def start_discovery(service,task_id,document_id,expected_revision,budget):
    task=service.store.get(task_id)
    if budget!=1 or task['revision_id']!=expected_revision or task['status'] in ('queued','running','waiting_for_input') or task_id in service.workers:
        raise SourceError('conflict','Task changed or active; explicit one-request budget required.')
    doc=next((d for d in task['documents'] if d['document_id']==document_id and d.get('platform')=='web'),None)
    if not doc:
        raise SourceError('not_found','Saved web document required.')
    url=validate_url(doc['url'])
    prior=copy.deepcopy(task);prior.pop('revisions',None)
    task.setdefault('revisions',[]).append(prior)
    task['report_origin_revision']=task.get('report_origin_revision',task.get('codex_run',{}).get('revision_id',task['revision_id']))
    task['revision_id']+=1;task['brief']['max_source_calls']+=1;task['calls_reserved']+=1
    task['source_runs'].append({'platform':'web','operation':'image_discover','status':'reserved','provider_requests':0,
        'requested_url':url,'document_id':document_id,'source_revision':task['revision_id'],'started_at':now(),'retries':0})
    task['status']='queued';service.store.save(task)
    async def worker():
        current=service.store.get(task_id);run=current['source_runs'][-1]
        try:
            current['status']='running';run.update(status='running',provider_requests=1);service.store.save(current)
            client=Web(network_backend=service.web.network_backend)
            result=await client.fetch(url,current['brief']['query'])
            saved=next(d for d in current['documents'] if d['document_id']==document_id)
            saved['image_candidates']=[{**c,'document_id':document_id,'source_revision':current['revision_id']} for c in result.get('image_candidates',[])]
            saved['image_discovery']={'fetched_at':result['fetched_at'],'response_sha256':result['raw']['response_sha256'],
                'source_revision':current['revision_id'],'not_same_snapshot':True,'visual_analysis':False}
            run.update(status='success',result_count=len(saved['image_candidates']),response_sha256=result['raw']['response_sha256'])
            current['status']='partial'
        except asyncio.CancelledError:
            current['status']='cancelled';run['status']='unknown'
        except Exception as exc:
            current['status']='partial';run.update(status=exc.status if isinstance(exc,SourceError) else 'image_discovery_failed',result_count=0)
        finally:
            run['finished_at']=now();service.store.save(current);service.workers.pop(task_id,None)
    service.workers[task_id]=asyncio.create_task(worker())
    return task


def start_image(service,task_id,asset_id,expected_revision,budget):
    task=service.store.get(task_id)
    if budget != 1 or task['revision_id']!=expected_revision or task['status'] in ('queued','running','waiting_for_input') or task_id in service.workers:
        raise SourceError('conflict','Task changed or active; explicit one-image budget required.')
    chosen=next((c for d in task['documents'] for c in d.get('image_candidates',[]) if c.get('asset_id')==asset_id and c.get('document_id')==d['document_id'] and c.get('source_url')==d['url']),None)
    if not chosen:
        raise SourceError('not_found','No saved candidate. Explicitly reread legacy source first.')
    if any(a.get('asset_id')==asset_id and a.get('status')=='cached' for a in task.get('source_images',[])):
        return task
    if len(task.get('source_images',[]))>=10:
        raise SourceError('quota_exhausted','Task image limit reached.')
    url=validate_url(chosen['url'])
    prior=copy.deepcopy(task);prior.pop('revisions',None)
    task['report_origin_revision']=task.get('report_origin_revision',task.get('codex_run',{}).get('revision_id',task['revision_id']))
    task.setdefault('revisions',[]).append(prior);task['revision_id']+=1
    task['brief']['max_source_calls']+=1
    task['calls_reserved']+=1
    run={'platform':'web','operation':'image_fetch','status':'reserved','provider_requests':0,'requested_url':url,
         'source_revision':task['revision_id'],'started_at':now(),'retries':0,'request_accounting':'one_reserved_GET_no_redirect_retry'}
    task['source_runs'].append(run)
    asset={**chosen,'status':'reserved','revision_id':task['revision_id'],'source_revision':expected_revision,'visual_analysis':False}
    task.setdefault('source_images',[]).append(asset)
    task['status']='queued';service.store.save(task)
    async def worker():
        current=service.store.get(task_id);record=current['source_runs'][-1];entry=current['source_images'][-1]
        try:
            current['status']='running';record.update(status='running',provider_requests=1);service.store.save(current)
            client=Web(network_backend=service.web.network_backend)
            async with asyncio.timeout(25):
                status,headers,body=await client._single(url)
            if status!=200:
                raise SourceError('redirect_required' if 300<=status<400 else 'http_error','Image response not accepted; no redirect/retry.')
            clean,width,height=raster(body,headers.get('content-type',''))
            digest=hashlib.sha256(clean).hexdigest();directory=cache_dir(service.store);directory.mkdir(parents=True,exist_ok=True)
            target=directory/(digest+'.png');temp=directory/(digest+'.'+uuid.uuid4().hex+'.tmp')
            temp.write_bytes(clean);os.replace(temp,target)
            entry.update(status='cached',sha256=digest,width=width,height=height,mime_type='image/png',bytes=len(clean))
            record.update(status='success',result_count=1)
            current['status']='partial'
        except asyncio.CancelledError:
            current['status']='cancelled';entry['status']='cancelled';record['status']='unknown'
        except Exception as exc:
            current['status']='partial';entry.update(status='failed',error=exc.status if isinstance(exc,SourceError) else 'image_read_failed')
            record.update(status=entry['error'],result_count=0)
        finally:
            record['finished_at']=now();service.store.save(current);service.workers.pop(task_id,None)
    service.workers[task_id]=asyncio.create_task(worker())
    return task

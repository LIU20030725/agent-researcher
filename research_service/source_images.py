"""Explicitly budgeted source images. No browser hotlinks or visual-analysis claims."""
import asyncio
import copy
import hashlib
import io
import os
import uuid
from pathlib import Path
from urllib.parse import urljoin
from .web import Web, validate_url, MAX_BYTES
from .bilibili import SourceError
from .storage import now


def candidates(soup, page_url, document_id):
    result, seen = [], set()
    for node in soup.select('figure img, main img, article img, meta[property="og:image"]')[:30]:
        raw = node.get('content') if node.name == 'meta' else node.get('src')
        if not isinstance(raw,str) or len(raw)>2000:
            continue
        try:
            url = validate_url(urljoin(page_url,raw))
        except SourceError:
            continue
        if url in seen:
            continue
        seen.add(url)
        figure = node.find_parent('figure')
        caption = figure.find('figcaption').get_text(' ',strip=True) if figure and figure.find('figcaption') else node.get('alt','')
        result.append({'asset_id':hashlib.sha256((document_id+'\n'+url).encode()).hexdigest(),
            'document_id':document_id,'source_url':page_url,'url':url,'kind':'page_figure',
            'caption':str(caption)[:300],'status':'discovered','visual_analysis':False})
        if len(result)==3:
            break
    return result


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
            image.convert('RGB').save(output,format='PNG')
            clean=output.getvalue()
            if len(clean)>MAX_BYTES:
                raise ValueError('Reencoded image too large')
            return clean,image.width,image.height
    except Exception:
        raise SourceError('invalid_image','Image failed bounded raster decoding.') from None


def cache_dir(store):
    return Path(store.path).parent / (Path(store.path).name+'.images')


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

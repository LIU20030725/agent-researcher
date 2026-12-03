"""Attach bounded, source-bound visuals before publishing a completed report."""
import asyncio
import hashlib
import io
import re
from collections import Counter
from urllib.parse import unquote, urlsplit

from .native_images import FetchNativeImage, automatic_image_url
from .native_report_visuals import SaveReportVisuals
from .native_report_quality import visuals_requested
from .native_research import NativeConflict
from .native_visual_comparison import comparison_specs, needs_price_or_parameter_evidence, price_evidence_specs, visual_sections
from .native_visual_limits import MAX_IMAGE, extended_visuals
from .native_visual_quantity import quantity_specs


_IMAGE_DEADLINE = 6
_REPORT_VISUAL_LIMITS = {'brief': 3, 'research_report': 5}
_INTRO_BLOCKS = {'p', 'ul', 'ol'}
_DECORATION = re.compile(r'logo|icon|avatar|sprite|placeholder|banner|watermark|qrcode|jiucuo|二维码|头像|广告|客服|页眉|纠错', re.I)
_FIGURE_HINT = re.compile(r'图|照片|结构|示意|架构|流程|型号|外观|设备|产品|原理|figure|diagram|schematic|product|architecture|assembly|photo|costmap|rviz|map|frame', re.I)
_GENERIC = re.compile(r'^(?:figure|image|img|photo|picture|图|图片|插图|图像)[\s_.-]*(?:alt text|\d*)$', re.I)
_DETAIL_HEADING = re.compile(r'比较|对比|结构|方案|评估|系统|验证|design|evaluation|comparison|architecture|validation', re.I)
_GENERIC_TERMS = {'the', 'and', 'for', 'with', 'from', 'this', 'that', 'image', 'photo', 'figure',
                  '图片', '图像', '插图', '配图', '示意', '照片', '本文'}


def _request_key(*parts):
    return hashlib.sha256('\n'.join(parts).encode('utf-8')).hexdigest()[:32]


def _tokens(text):
    text = text.casefold()
    words = set(re.findall(r'[a-z0-9][a-z0-9+.]{2,}', text))
    for phrase in re.findall(r'[\u3400-\u9fff]+', text):
        words.update(phrase[index:index + 2] for index in range(len(phrase) - 1))
    return words


def _filename_support(path, words, text):
    if _tokens(path) & words:
        return True
    if re.search(r'(?:^|[_.-])frames?(?:$|[_.-])', path, re.I):
        return bool(re.search(r'坐标系|坐标变换|coordinate frames?|\bTF\b', text, re.I))
    if re.search(r'(?:^|[_.-])maps?(?:$|[_.-])', path, re.I):
        return bool(re.search(r'地图|建图|栅格|occupancy grid|mapping', text, re.I))
    return False


def _block_topics(block, sources, *, substantive=False):
    refs = {sources[link['href']]['url'] for link in block.find_all('a', href=True) if link['href'] in sources}
    if substantive:
        if block.name not in (_INTRO_BLOCKS | {'blockquote', 'table'}) or 'native-report-note' in block.get('class', []):
            return '', set(), set()
        text = ' '.join(part.strip() for part in block.find_all(string=True) if not part.find_parent('a'))
        words = _tokens(text) - _GENERIC_TERMS
        return text, words, refs if len(words) >= 5 else set()
    text = block.get_text(' ', strip=True)
    return text, _tokens(text), refs


def _local_support(candidate, topic):
    text, words, _ = topic
    caption = str(candidate.get('caption') or '').strip()
    if caption and not _GENERIC.fullmatch(caption):
        return len(_tokens(caption) & words)
    path = unquote(urlsplit(candidate['url']).path).rsplit('/', 1)[-1].rsplit('.', 1)[0]
    return int(bool(_FIGURE_HINT.search(path)) and _filename_support(path, words, text))


def _rank_candidates(sections, candidates, *, require_local_support=False):
    ranked = []
    body_assets = set()
    for index, (heading, blocks, sources) in enumerate(sections):
        topics = [_block_topics(block, sources, substantive=require_local_support) for block in blocks]
        cited = set().union(*(topic[2] for topic in topics))
        section_text = heading + ' ' + ' '.join(block.get_text(' ', strip=True) for block in blocks)[:8_000]
        section_words = _tokens(section_text)
        title_words = _tokens(heading)
        for candidate in candidates:
            source_url = candidate['source_url']
            if source_url not in sources or sources[source_url]['url'] not in cited:
                continue
            caption = str(candidate.get('caption') or '').strip()
            image_url = urlsplit(candidate['url'])
            if image_url.path.lower().endswith(('.svg', '.gif', '.ico', '.avif', '.mp4')):
                continue
            path = image_url.path.rsplit('/', 1)[-1].rsplit('.', 1)[0]
            if _DECORATION.search(caption + ' ' + path):
                continue
            support = len(_tokens(caption) & section_words)
            heading_overlap = len(_tokens(caption) & title_words)
            kind = candidate.get('kind')
            if kind in ('video_cover', 'post_image'):
                rank = 2 + min(5, support) + heading_overlap
            elif caption and not _GENERIC.fullmatch(caption) and (support or _FIGURE_HINT.search(caption)):
                rank = 7 + min(6, support) + heading_overlap
            elif not caption and image_url.hostname == urlsplit(source_url).hostname and _FIGURE_HINT.search(path) and _filename_support(path, section_words, section_text):
                rank = 4
            else:
                continue
            canonical = sources[source_url]['url']
            local_support = max((_local_support(candidate, topic) for topic in topics if canonical in topic[2]), default=0)
            if require_local_support and not local_support:
                continue
            if index and local_support:
                body_assets.add(automatic_image_url(candidate['url']))
            rank += min(6, local_support) + (2 if _DETAIL_HEADING.search(heading) else 0) - (10 if index == 0 and len(sections) > 1 else 0)
            ranked.append((-rank, len(ranked), index, heading, candidate))
    return [(heading, candidate) for _, _, index, heading, candidate in sorted(ranked)
            if index or automatic_image_url(candidate['url']) not in body_assets]


def _image_position(candidate, blocks, sources):
    if len(blocks) > 1:
        canonical = sources[candidate['source_url']]['url']
        topics = [_block_topics(block, sources) for block in blocks]
        matches = [_local_support(candidate, topic) if canonical in topic[2] else 0 for topic in topics]
        if matches[-1] > max(matches[:-1]):
            return 'section_end'
    return 'after_intro'


def _inspect_raster(data):
    """Check decoded detail and reject small or effectively blank images."""
    from PIL import Image, ImageStat

    if len(data) > MAX_IMAGE:
        return False
    with Image.open(io.BytesIO(data)) as original:
        longer, shorter = max(original.size), min(original.size)
        if shorter < 160 or longer / shorter > 4:
            return False
        sample = original.convert('RGBA')
        sample.thumbnail((120, 120))
        background = Image.new('RGBA', sample.size, 'white')
        background.alpha_composite(sample)
        return max(ImageStat.Stat(background.convert('RGB')).stddev) >= 8


def _section_visual_slots(sections, ranked, report_type):
    eligible = {heading for heading, _ in ranked}
    slots = {}
    for heading, blocks, _ in sections:
        if heading not in eligible:
            continue
        prose = [block for block in blocks if block.name in (_INTRO_BLOCKS | {'blockquote'}) and 'native-report-note' not in block.get('class', [])]
        length = sum(len(block.get_text(' ', strip=True)) for block in prose)
        slots[heading] = 1 + int(length >= 1_200 and report_type != 'brief')
        if report_type == 'deep' and length >= 2_400 and len(prose) >= 2 and blocks[0] == prose[0] and blocks[0].name in _INTRO_BLOCKS:
            slots[heading] += 1
    return slots


def _usable_history(candidate, previous):
    fetch_url = automatic_image_url(candidate['url'])
    return not previous or any(record['status'] == 'cached' for record in previous) or all(
        record['status'] == 'failed' and record.get('error') == 'redirect_required' and
        (record.get('fetch_url') or record['candidate']['url']) != fetch_url
        for record in previous)


def _candidate_family(candidate):
    return unquote(urlsplit(candidate['url']).path).rsplit('/', 1)[-1].casefold()


async def _candidate_image(images, task, candidate, previous):
    task_id, asset_id = task['task_id'], candidate['asset_id']
    fetch_url = automatic_image_url(candidate['url'])
    request_parts = (task_id, task['plan_hash'], asset_id)
    if fetch_url != candidate['url']:
        request_parts += (fetch_url,)
    key = _request_key('report-image-v1', *request_parts)
    owned = None
    try:
        for record in previous:
            if record['status'] != 'cached':
                continue
            identity = record['image_request_id']
            try:
                if _inspect_raster(images.content(identity)):
                    return record
            except (KeyError, OSError):
                continue
            return None
        if not _usable_history(candidate, previous):
            return None
        record = images.start_automatic(task_id, asset_id, FetchNativeImage(expected_plan_hash=task['plan_hash'], idempotency_key=key, confirmed=True))
        identity = record['image_request_id']
        worker = images.workers.get(identity)
        if worker is not None and record['request']['idempotency_key'] == key:
            owned = identity
            async with asyncio.timeout(_IMAGE_DEADLINE):
                await asyncio.shield(worker)
        record = images.get(identity)
        if record['status'] == 'cached' and _inspect_raster(images.content(identity)):
            return record
    except (KeyError, OSError, NativeConflict):
        return None
    except TimeoutError:
        if owned:
            await images.cancel(owned)
        return None
    except asyncio.CancelledError:
        if owned:
            await images.cancel(owned)
        raise
    return None


def _image_spec(task, heading, candidate, record, position):
    english = task['plan'].get('language') == 'english'
    kind = candidate.get('kind')
    scope = ({'video_cover': 'Video cover', 'post_image': 'Image from the post'} if english else {'video_cover': '视频封面', 'post_image': '原帖配图'}).get(kind)
    caption = str(candidate.get('caption') or '').strip()
    source = next((source for source in task['sources'] if candidate['source_url'] in (source['url'], source.get('representative_url'), *(source.get('aliases') or []))), {})
    title = scope or caption or source.get('title') or ('Source figure' if english else '原文配图')
    return {'kind': 'image', 'heading': heading, 'position': position, 'title': title[:180],
            'caption': (caption or str(source.get('title') or ''))[:300] if scope else '',
            'source_urls': [candidate['source_url']], 'image_request_id': record['image_request_id']}


async def collect_report_visuals(visuals, task):
    plan = task['plan']
    if not visuals_requested(plan):
        return {'outcome': 'opted_out'}
    task_id = task['task_id']
    manifest = visuals.get(task_id)
    if manifest['revision'] != 0:
        return {'outcome': 'existing_edition', 'saved_count': len(manifest['items']), 'saved_kinds': sorted({item['kind'] for item in manifest['items']})}
    sections = list(visual_sections(task))
    inventory = visuals.images.list(task_id)
    history = {}
    for record in inventory['requests']:
        history.setdefault(record['asset_id'], []).append(record)
    extended = extended_visuals(plan.get('report_type'))
    ranked = _rank_candidates(sections, inventory['candidates'], require_local_support=extended)
    specs, digests, attempted, attempted_urls = [], set(), set(), set()
    section_counts, section_attempts, used_sources = Counter(), Counter(), set()
    english = plan.get('language') == 'english'
    for quantity in quantity_specs(task, sections):
        if not section_counts[quantity['heading']]:
            specs.append(quantity)
            section_counts[quantity['heading']] += 1
        if not extended:
            break
    for evidence in price_evidence_specs(task, sections):
        if not section_counts[evidence['heading']]:
            specs.append({'kind': 'comparison', 'heading': evidence['heading'], 'position': 'after_intro',
                          'title': evidence['column'], 'source_urls': evidence['source_urls'],
                          'caption': 'Each quotation retains its own object and definition.' if english else '各卡片保留原文涉及的对象和价格口径。'})
            section_counts[evidence['heading']] += 1
        if not extended:
            break
    if not specs and needs_price_or_parameter_evidence(task):
        ranked = [(heading, candidate) for heading, candidate in ranked if candidate.get('kind') != 'video_cover']
    ranked_count = len({candidate['asset_id'] for _, candidate in ranked})
    ranked = [(heading, candidate) for heading, candidate in ranked if _usable_history(candidate, history.get(candidate['asset_id'], []))]
    section_limits = _section_visual_slots(sections, ranked, plan.get('report_type'))
    total_limit = min(_REPORT_VISUAL_LIMITS.get(plan.get('report_type'), 5), max(3, sum(section_limits.values())))
    read_limit = total_limit * 2 if total_limit > 3 else 4
    source_lookup = sections[0][2] if sections else {}
    section_blocks = {heading: blocks for heading, blocks, _ in sections}
    loop = asyncio.get_running_loop()
    deadline = loop.time() + min(36, 16 + 2 * (read_limit - 4))
    tried_families = Counter()
    while extended or (len(specs) < total_limit and len(attempted) < read_limit and loop.time() < deadline):
        if visuals.native.get(task_id).get('pause_requested'):
            break
        chosen, batch_headings, batch_sources, batch_families = [], set(), set(), set()
        ordered = sorted(ranked, key=lambda entry: (
            section_counts[entry[0]], tried_families[_candidate_family(entry[1])], section_attempts[entry[0]],
            source_lookup[entry[1]['source_url']]['url'] in used_sources,
            automatic_image_url(entry[1]['url']) != entry[1]['url']))
        for heading, candidate in ordered:
            asset_id, source_url = candidate['asset_id'], candidate['source_url']
            canonical_source = source_lookup[source_url]['url']
            fetch_url = automatic_image_url(candidate['url'])
            family = _candidate_family(candidate)
            if (asset_id in attempted or fetch_url in attempted_urls or
                    section_counts[heading] >= section_limits[heading] or heading in batch_headings or canonical_source in batch_sources or family in batch_families):
                continue
            if extended and section_attempts[heading] >= max(4, section_limits[heading] * 2):
                continue
            if not extended and canonical_source in used_sources and total_limit == 3 and section_limits[heading] == 1:
                continue
            attempted.add(asset_id)
            attempted_urls.add(fetch_url)
            section_attempts[heading] += 1
            tried_families[family] += 1
            batch_headings.add(heading)
            batch_sources.add(canonical_source)
            batch_families.add(family)
            chosen.append((heading, candidate))
            if len(chosen) == 2 or (not extended and (len(attempted) == read_limit or len(chosen) == total_limit - len(specs))):
                break
        if not chosen:
            break
        workers = [asyncio.create_task(_candidate_image(visuals.images, task, candidate, history.get(candidate['asset_id'], []))) for _, candidate in chosen]
        try:
            await asyncio.wait(workers, timeout=_IMAGE_DEADLINE + 1 if extended else max(0, deadline - loop.time()))
            for (heading, candidate), worker in zip(chosen, workers):
                if worker.done() and not worker.cancelled():
                    record = worker.result()
                    if record and record['sha256'] not in digests:
                        position = _image_position(candidate, section_blocks[heading], source_lookup)
                        specs.append(_image_spec(task, heading, candidate, record, position))
                        digests.add(record['sha256'])
                        section_counts[heading] += 1
                        used_sources.add(source_lookup[candidate['source_url']]['url'])
        finally:
            for worker in workers:
                if not worker.done():
                    worker.cancel()
            await asyncio.gather(*workers, return_exceptions=True)

    if extended or not specs:
        for comparison in comparison_specs(task, sections=sections):
            if section_counts[comparison['heading']]:
                continue
            specs.append({'kind': 'comparison', 'heading': comparison['heading'], 'position': 'after_intro',
                          'title': comparison['column'], 'source_urls': comparison['source_urls'],
                          'caption': 'Grouped by shared conditions from the cited comparison.' if english else '按已引用对比中的共同条件归组。'})
            section_counts[comparison['heading']] += 1
            if not extended:
                break
    if specs:
        by_heading = {}
        for spec in specs:
            by_heading.setdefault(spec['heading'], []).append(spec)
        for heading, blocks, _ in sections:
            placed = by_heading.get(heading, [])
            if len(placed) == 3:
                positions = ('after_heading', 'after_intro', 'section_end')
            elif len(placed) == 2:
                positions = ('after_heading' if len(blocks) == 1 else 'after_intro', 'section_end')
            else:
                continue
            for spec, position in zip(placed, positions):
                spec['position'] = position
        visuals.save_automatic(task_id, SaveReportVisuals(
            expected_plan_hash=manifest['plan_hash'], expected_report_hash=manifest['report_hash'], expected_revision=manifest['revision'],
            idempotency_key=_request_key('report-visuals-v1', task_id, manifest['report_hash']), confirmed=True, items=specs))
    known_requests = {record['image_request_id'] for record in inventory['requests']}
    new_gets = sum(record.get('request_attempts', 0) for record in visuals.images.list(task_id)['requests']
                   if record.get('origin') == 'report_automatic' and record['image_request_id'] not in known_requests)
    outcome = 'saved' if specs else 'no_usable_asset' if ranked_count else 'no_matching_candidates' if inventory['candidates'] else 'no_candidates'
    return {'outcome': outcome, 'candidate_count': len(inventory['candidates']), 'ranked_count': ranked_count,
            'filtered_count': len(inventory['candidates']) - ranked_count, 'considered_count': len(attempted),
            'image_get_count': new_gets, 'saved_count': len(specs), 'saved_kinds': sorted({item['kind'] for item in specs})}

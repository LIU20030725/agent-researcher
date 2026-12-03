"""Explicit local report snapshots: no network, no credentials, no overwrites."""
import base64
import html
import json
import os
from pathlib import Path
import re
import tempfile
import uuid

from .native_pdf_export import _url
from .native_visual_limits import extended_visuals, visual_bundle_bytes

class StorageError(ValueError):
    pass


def directory(value, create=False):
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise StorageError('storage_invalid_path')
    p = Path(value)
    if not p.is_absolute() or value.startswith(('\\\\', '//')) or '..' in p.parts:
        raise StorageError('storage_invalid_path')
    for part in (p, *p.parents):
        if part.is_symlink() or (hasattr(part, 'is_junction') and part.is_junction()):
            raise StorageError('storage_redirected_path')
    if os.name == 'nt':
        import ctypes
        if ctypes.windll.kernel32.GetDriveTypeW(str(p.anchor)) != 3:
            raise StorageError('storage_local_drive_required')
    if create and not p.exists():
        try:
            p.mkdir(parents=True, exist_ok=True)
        except OSError:
            raise StorageError('storage_not_writable') from None
    if not p.is_dir():
        raise StorageError('storage_directory_missing')
    return p.resolve(strict=True)


def validate_directory(value):
    p = directory(value, create=True)
    try:
        with tempfile.TemporaryFile(dir=p):
            pass
    except OSError:
        raise StorageError('storage_not_writable') from None
    return str(p)


def render_html(report, title, sources, pictures, visuals=(), *, report_type='research_report'):
    import markdown
    from bs4 import BeautifulSoup
    from .native_pdf_diagram import parse_diagram, diagram_png
    from .native_report_numbering import number_soup_headings, NUMBERED_REPORT_CSS
    from .native_report_notes import mark_report_notes, REPORT_NOTE_CSS
    diagrams = []
    visual_bytes = sum(len(item['data']) for item in (visuals or ()))
    extended = extended_visuals(report_type)
    def diagram(match):
        nonlocal visual_bytes
        parsed = parse_diagram(match.group(1), sources)
        if parsed is None or (not extended and len(diagrams) >= 12):
            return '\n\n'
        data = diagram_png(parsed)
        visual_bytes += len(data)
        if extended and visual_bytes > visual_bundle_bytes(report_type):
            raise StorageError('storage_visuals_too_large')
        diagrams.append((data, parsed['title'], parsed['source_urls']))
        return '\n\nREPORTDIAGRAM'+str(len(diagrams)-1)+'END\n\n'
    report = re.sub(r'^```research-diagram[ \t]*\r?\n([\s\S]*?)^```[ \t]*$', diagram, report, flags=re.M)
    soup = BeautifulSoup(markdown.markdown(report, extensions=['tables', 'fenced_code']), 'html.parser')
    allowed = {'p','h1','h2','h3','h4','h5','h6','ul','ol','li','table','thead','tbody','tr','th','td','blockquote','pre','code','strong','em','b','i','br','hr','a','del'}
    nav, heading_index, deep_heading_index = [], 0, 0
    known = {url for source in sources for url in [source.get('url'), source.get('representative_url'), *(source.get('aliases') or [])] if isinstance(url, str)}
    for tag in list(soup.find_all(True)):
        if tag.parent is None:
            continue
        if tag.name in ('script','style','iframe','object','embed','svg','math','img','link','meta','base','form','input'):
            tag.decompose()
            continue
        if tag.name not in allowed:
            tag.unwrap()
            continue
        href = _url(tag.get('href')) if tag.name == 'a' else None
        tag.attrs = {}
        if href:
            tag['href'] = href
            tag['rel'] = 'noreferrer'
            if href in known:
                tag['class'] = ['native-citation']
        if tag.name in ('h1','h2','h3','h4','h5','h6') and not tag.find_parent(['pre','code']):
            anchor = 'section-' + str(heading_index) if tag.name in ('h1','h2','h3','h4') else 'section-deep-' + str(deep_heading_index)
            tag['id'] = anchor
            if tag.name in ('h1','h2','h3','h4'):
                heading_index += 1
            else:
                deep_heading_index += 1
    mark_report_notes(soup)
    for entry in number_soup_headings(soup, title):
        if entry.get('id') and not entry['is_appendix']:
            nav.append('<a class="level-'+str(entry['logical_depth'])+'" href="#'+entry['id']+'">'+html.escape(entry['display_text'])+'</a>')
    def figure(data, caption, urls=()):
        links = ' '.join(f'<a class="native-citation" href="{html.escape(url, quote=True)}">来源{index}</a>'
                         for index, url in enumerate(urls, 1))
        label = html.escape(caption, quote=True)
        return ('<figure><img alt="'+label+'" src="data:image/png;base64,'+base64.b64encode(data).decode('ascii')+
                '"><figcaption>'+label+(' · '+links if links else '')+'</figcaption></figure>')
    for index, (data, caption, urls) in enumerate(diagrams):
        marker = soup.find('p', string='REPORTDIAGRAM'+str(index)+'END')
        if marker:
            marker.replace_with(BeautifulSoup(figure(data, caption, urls), 'html.parser'))
    if visuals:
        from .native_visual_render import insert_visuals, data_image
        insert_visuals(soup, visuals, data_image)
    figures = ''.join(figure(data, caption) for data, caption in pictures) if not visuals else ''
    refs = ''.join('<li><a rel="noreferrer" href="'+html.escape(s['url'], quote=True)+'">'+html.escape(str(s.get('title') or s['url']))+'</a></li>' for s in sources if s.get('url'))
    document = '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src &#39;none&#39;; img-src data:; style-src &#39;unsafe-inline&#39;"><title>'+html.escape(title)+'</title><style>body{margin:0;background:#f6f1e5;color:#29251e;font:16px/1.8 system-ui,sans-serif;display:flex}nav{width:240px;padding:24px;position:sticky;top:0;height:95vh;overflow:auto;flex-shrink:0}nav a{display:block;color:#765d39;text-decoration:none}.level-3,.level-4{padding-left:16px}main{max-width:1040px;min-width:0;padding:32px;flex:1}h1,h2,h3{font-family:serif}table{border-collapse:collapse;display:block;overflow:auto;max-width:100%}th,td{border:1px solid #cfc3aa;padding:8px;min-width:100px}img{max-width:100%}pre{overflow:auto;background:#eee5d3;padding:16px}a{color:#9b462a}figure{margin:24px 0}figcaption,.source-list{font-size:.875em;color:#6f665d;line-height:1.6}.native-citation{font-size:.875em;color:#6f665d}figcaption a,.source-list a{font-size:inherit;color:inherit}.native-citation:hover,.native-citation:focus,figcaption a:hover,figcaption a:focus{color:#433b33;text-decoration:underline}@media(max-width:700px){body{display:block}nav{position:static;width:auto;height:auto;max-height:240px}main{padding:18px}}</style><nav>'+''.join(nav)+'</nav><main>'+str(soup)+figures+'<h2>资料来源</h2><ol class="source-list">'+refs+'</ol></main></html>'
    return document.replace('</style>', NUMBERED_REPORT_CSS+REPORT_NOTE_CSS+'</style>', 1)


def snapshot(native, node, task, destination):
    parent = directory(destination)
    report = task.get('report', '')
    if not report.strip() or task.get('status') != 'completed':
        raise StorageError('storage_report_unavailable')
    if len(report.encode('utf-8')) > 2_000_000:
        raise StorageError('storage_report_too_large')
    plan_keys = ('query','purpose','region','date_from','date_to','hard_conditions','exclusions','outline','outline_tree',
                 'sources','report_type','include_visuals','language','research_role','role_focus')
    plan = {key: task['plan'][key] for key in plan_keys if key in task['plan']}
    source_keys = ('title','platform','content','read_depth','published_at','retrieved_at')
    sources = []
    for source in task.get('sources', []):
        item = {key: source[key] for key in source_keys if key in source}
        item['url'] = _url(source.get('url'))
        sources.append(item)
    pictures = []
    manager = getattr(native, 'visuals', None)
    visuals = manager.bundle(task['task_id']) if manager else []
    images = getattr(native, 'images', None)
    if images and not visuals:
        rows = native.store.db.execute('SELECT data FROM native_image_requests WHERE task_id=?', (task['task_id'],)).fetchall()
        for row in rows:
            item = json.loads(row[0])
            if item.get('status') != 'cached' or item.get('origin') == 'report_automatic' or len(pictures) >= 12:
                continue
            try:
                data = images.content(item['image_request_id'])
                if data.startswith(b'\x89PNG\r\n\x1a\n') and len(data) <= 2 * 1024 * 1024:
                    pictures.append((data, str(item.get('caption') or '来源配图')))
            except (KeyError, OSError):
                continue
    title = re.sub(r'[^\w\u4e00-\u9fff-]+', '-', node['title'])[:40].strip('-') or 'research'
    name = title + '-' + node['node_id'][:8] + '-v' + str(task.get('node_version') or 1) + '-' + task['task_id'][:8] + '-' + uuid.uuid4().hex[:12]
    staging = Path(tempfile.mkdtemp(prefix='.agent-researcher-', dir=parent))
    try:
        from .native_visual_render import markdown_with_visuals
        from .native_report_numbering import number_markdown
        export_markdown = markdown_with_visuals(report, visuals, lambda item: 'visual-' + item['visual_id'] + '.png') if visuals else report
        export_markdown = number_markdown(export_markdown, node['title'])
        files = {'report.md': export_markdown, 'report.html': render_html(report, node['title'], sources, pictures, visuals=visuals, report_type=plan.get('report_type')),
                 'plan.json': json.dumps(plan, ensure_ascii=False, indent=2),
                 'sources.json': json.dumps(sources, ensure_ascii=False, indent=2),
                 'visuals.json': json.dumps([{key: value for key, value in item.items() if key != 'data'} for item in visuals], ensure_ascii=False, indent=2)}
        for item in visuals:
            with (staging / ('visual-' + item['visual_id'] + '.png')).open('xb') as handle:
                handle.write(item['data'])
        for index, (data, _) in enumerate(pictures):
            with (staging / ('image-'+str(index)+'.png')).open('xb') as handle:
                handle.write(data)
        for filename, content in files.items():
            with (staging / filename).open('x', encoding='utf-8') as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
        if directory(destination) != parent:
            raise StorageError('storage_redirected_path')
        target = parent / name
        if target.exists():
            raise StorageError('storage_destination_exists')
        os.rename(staging, target)
        return str(target)
    except OSError:
        # Keep an incomplete private staging directory for inspection; never delete user files.
        raise StorageError('storage_write_failed') from None

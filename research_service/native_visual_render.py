"""Insert server-validated visual PNGs at the same headings in HTML and PDF."""
import base64
import html
import re


def source_image_provenance(language):
    if language == 'english':
        return 'Image from the cited source. Any screenshots reflect the version shown there.'
    return '原文配图。截图所示版本以原文为准。'


def insert_visuals(soup, visuals, image_url, *, language='chinese'):
    from bs4 import BeautifulSoup
    anchors = list(soup.find_all(re.compile(r'^h[1-6]$')))
    after = {}
    for item in visuals:
        target = next((tag for tag in anchors if tag.get('data-native-heading-raw', tag.get_text()).strip() == item['heading']), None)
        if not target:
            continue
        figure = _figure(item, image_url(item), BeautifulSoup, language)
        if item['position'] == 'section_end':
            following = next((tag for tag in target.find_all_next(re.compile(r'^h[1-6]$')) if int(tag.name[1]) <= int(target.name[1])), None)
            if following:
                following.insert_before(figure)
            else:
                soup.append(figure)
        else:
            if item['position'] == 'after_intro':
                intro = target.find_next_sibling()
                while intro and intro.has_attr('data-report-visual'):
                    intro = intro.find_next_sibling()
                if intro and intro.name in ('p', 'ul', 'ol') and not intro.has_attr('data-report-diagram-slot') and 'native-report-note' not in intro.get('class', []):
                    target = intro
            after.get(id(target), target).insert_after(figure)
            after[id(target)] = figure
    return soup


def _figure(item, src, parser, language):
    text = html.escape
    refs = '；'.join('<a href="' + text(url, quote=True) + '" rel="noreferrer">来源' + str(index+1) + '</a>' for index, url in enumerate(item['source_urls']))
    conditions = item.get('comparability_note') or ''
    provenance = source_image_provenance(language) if item['kind'] == 'image' else ''
    caption = ''.join('<br>' + text(line) for line in [item.get('caption'), conditions, provenance] if line)
    return parser('<figure data-report-visual="' + text(item['visual_id'], quote=True) + '"><img src="' + text(src, quote=True) + '" alt="' + text(item['title'], quote=True) + '"><figcaption>' + text(item['title']) + caption + '<br>' + refs + '</figcaption></figure>', 'html.parser').figure


def data_image(item):
    return 'data:image/png;base64,' + base64.b64encode(item['data']).decode('ascii')


def markdown_with_visuals(report, visuals, image_url):
    import markdown
    from bs4 import BeautifulSoup
    from .native_report_notes import mark_report_notes
    lines = report.splitlines(keepends=True)
    sections, fence = [], None
    for index, line in enumerate(lines):
        marker = re.match(r'^\s*(`{3,}|~{3,})', line)
        if marker:
            if fence and marker[1][0] == fence:
                fence = None
            elif fence is None:
                fence = marker[1][0]
            continue
        if fence:
            continue
        match = re.match(r'^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$', line.strip('\r\n'))
        if match:
            value = BeautifulSoup(markdown.markdown(match[2]), 'html.parser').get_text().strip()
            sections.append((index, index+1, len(match[1]), value))
        elif index+1 < len(lines) and line.strip() and re.fullmatch(r' {0,3}(=+|-+)\s*', lines[index+1].strip('\r\n')):
            value = BeautifulSoup(markdown.markdown(line.strip()), 'html.parser').get_text().strip()
            sections.append((index, index+2, 1 if lines[index+1].lstrip().startswith('=') else 2, value))
    inserts = {}
    def plain(value):
        value = html.escape(str(value), quote=False).replace('\r', ' ').replace('\n', ' ')
        return re.sub(r'([\\`*_{}\[\]()#+.!|>~\-])', r'\\\1', value)
    for item in visuals:
        found = next((section for section in sections if section[3] == item['heading']), None)
        if not found:
            continue
        point = found[1]
        if item['position'] == 'section_end':
            point = next((section[0] for section in sections if section[0] > found[0] and section[2] <= found[2]), len(lines))
        elif item['position'] == 'after_intro':
            boundary = next((section[0] for section in sections if section[0] > found[0]), len(lines))
            start = next((index for index in range(point, boundary) if lines[index].strip()), boundary)
            end = next((index for index in range(start, boundary) if not lines[index].strip()), boundary)
            if start < end and re.match(r'^ {0,3}(?:[-*+] |\d+\. )', lines[start]):
                for index in range(end, boundary):
                    line = lines[index]
                    if not line.strip():
                        continue
                    if not re.match(r'^(?: {0,3}(?:[-*+] |\d+\. )| {4,}|\t)', line):
                        break
                    end = index + 1
            candidate = BeautifulSoup(markdown.markdown(''.join(lines[start:end]), extensions=['tables', 'fenced_code']), 'html.parser')
            mark_report_notes(candidate)
            blocks = candidate.find_all(recursive=False)
            if len(blocks) == 1 and blocks[0].name in ('p', 'ul', 'ol') and 'native-report-note' not in blocks[0].get('class', []):
                point = end
        title = plain(item['title'])
        text = '\n\n![' + title + '](' + image_url(item) + ')\n\n**' + title + '**'
        if item.get('caption'):
            text += '\n\n' + plain(item['caption'])
        if item.get('comparability_note'):
            text += '\n\n' + plain(item['comparability_note'])
        from urllib.parse import quote
        text += '\n\n' + '；'.join('[来源' + str(index+1) + '](' + quote(url, safe=':/?&=%#@+,-._~') + ')' for index, url in enumerate(item['source_urls'])) + '\n\n'
        inserts.setdefault(point, []).append(text)
    return ''.join(''.join(inserts.get(index, [])) + line for index, line in enumerate(lines)) + ''.join(inserts.get(len(lines), []))

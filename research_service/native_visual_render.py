"""Insert server-validated visual PNGs at the same headings in HTML and PDF."""
import base64
import html
import re


def insert_visuals(soup, visuals, image_url):
    from bs4 import BeautifulSoup
    anchors = list(soup.find_all(re.compile(r'^h[1-6]$')))
    for item in reversed([item for item in visuals if item['position'] == 'after_heading']):
        target = next((tag for tag in anchors if tag.get('data-native-heading-raw', tag.get_text()).strip() == item['heading']), None)
        if target:
            target.insert_after(_figure(item, image_url(item), BeautifulSoup))
    for item in (item for item in visuals if item['position'] == 'section_end'):
        target = next((tag for tag in anchors if tag.get('data-native-heading-raw', tag.get_text()).strip() == item['heading']), None)
        if not target:
            continue
        following = next((tag for tag in target.find_all_next(re.compile(r'^h[1-6]$')) if int(tag.name[1]) <= int(target.name[1])), None)
        if following:
            following.insert_before(_figure(item, image_url(item), BeautifulSoup))
        else:
            soup.append(_figure(item, image_url(item), BeautifulSoup))
    return soup


def _figure(item, src, parser):
    text = html.escape
    refs = '；'.join('<a href="' + text(url, quote=True) + '" rel="noreferrer">来源' + str(index+1) + '</a>' for index, url in enumerate(item['source_urls']))
    conditions = item.get('comparability_note') or ''
    caption = text(item.get('caption') or '') + ('<br>' + text(conditions) if conditions else '')
    return parser('<figure data-report-visual="' + text(item['visual_id'], quote=True) + '"><p><strong>' + text(item['title']) + '</strong></p><img src="' + text(src, quote=True) + '" alt="' + text(item['title'], quote=True) + '"><figcaption>' + caption + '<br>' + refs + '</figcaption></figure>', 'html.parser').figure


def data_image(item):
    return 'data:image/png;base64,' + base64.b64encode(item['data']).decode('ascii')


def markdown_with_visuals(report, visuals, image_url):
    import markdown
    from bs4 import BeautifulSoup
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
        point = found[1] if item['position'] == 'after_heading' else next((section[0] for section in sections if section[0] > found[0] and section[2] <= found[2]), len(lines))
        title = plain(item['title'])
        text = '\n\n![' + title + '](' + image_url(item) + ')\n\n**' + title + '**\n\n' + plain(item.get('caption', ''))
        if item.get('comparability_note'):
            text += '\n\n' + plain(item['comparability_note'])
        from urllib.parse import quote
        text += '\n\n' + '；'.join('[来源' + str(index+1) + '](' + quote(url, safe=':/?&=%#@+,-._~') + ')' for index, url in enumerate(item['source_urls'])) + '\n\n'
        inserts.setdefault(point, []).append(text)
    return ''.join(''.join(inserts.get(index, [])) + line for index, line in enumerate(lines)) + ''.join(inserts.get(len(lines), []))

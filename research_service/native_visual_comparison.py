"""Derive a local visual summary from literal, cited comparison cells."""
from collections import Counter
import re

from .native_report_notes import mark_report_notes


_HEADING = re.compile(r'^h[1-6]$')
_APPENDIX = re.compile(r'^(?:资料来源|参考文献|参考资料|来源与|来源覆盖|sources\b|references\b|bibliography\b)', re.I)
_AUXILIARY = re.compile(r'来源|引用|证据|链接|备注|source|reference|citation|link|notes?', re.I)
_CATEGORY = re.compile(r'场景|条件|分类|类型|等级|是否|支持|状态|status|scenario|condition|category|class|type|support', re.I)
_MONEY = re.compile(r'(?:\d+(?:[,.]\d+)*|[一二两三四五六七八九十百千]+)\s*(?:元|块(?:钱)?|人民币|美元|英镑|欧元|yuan\b|dollars?\b|pounds?\b|euros?\b)|(?:[¥￥$€£]|\b(?:CNY|RMB|USD)\s*)\s*\d', re.I)
_PRICE_TOPIC = re.compile(r'预算|报价|挂牌|成交|价格|定价|标价|采购|参数|销量|交易|budget|asking|quote|transaction|price|parameter|sales', re.I)
_UNCERTAIN = re.compile(r'尚未|未见|未找到|未证实|无公开|无法验证|不能确认|预计|猜测|假设|\b(?:unconfirmed|unverified|estimated|expected|no evidence)\b', re.I)
_TYPES = (
    ('transaction', re.compile(r'成交价|成交金额|实付金额|以.{1,14}成交|已成交|transaction price|sold for|purchase completed', re.I), '原文称成交金额', 'Reported completed sale'),
    ('asking', re.compile(r'挂牌(?:价|金额)|公开报价|起拍价|报价为|标价|要价|asking price|listed at|quote is', re.I), '挂牌或报价', 'Asking price or quote'),
    ('budget', re.compile(r'预算|\bbudget\b', re.I), '预算口径', 'Budget figure'),
    ('reported_price', re.compile(r'价格|价钱|提到.{0,8}元|\bprice\b', re.I), '原文提及的价格', 'Price mentioned by source'),
)


def visual_sections(task):
    import markdown
    from bs4 import BeautifulSoup

    sources = {}
    for source in task['sources']:
        if not source.get('content'):
            continue
        for url in [source['url'], source.get('representative_url'), *(source.get('aliases') or [])]:
            if isinstance(url, str):
                sources[url] = source

    soup = BeautifulSoup(markdown.markdown(task['report'], extensions=['tables', 'fenced_code']), 'html.parser')
    mark_report_notes(soup)
    headings = soup.find_all(_HEADING)
    counts = Counter(heading.get_text().strip() for heading in headings)
    for heading in headings:
        name = heading.get_text().strip()
        if not name or len(name) > 500 or counts[name] != 1 or _APPENDIX.match(name):
            continue
        blocks = []
        for block in heading.next_siblings:
            if not getattr(block, 'name', None):
                continue
            if _HEADING.fullmatch(block.name):
                break
            blocks.append(block)
        yield name, blocks, sources


def comparison_specs(task, sections=None):
    for heading, blocks, sources in visual_sections(task) if sections is None else sections:
        for table in (block for block in blocks if block.name == 'table'):
            head = table.find('thead')
            body = table.find('tbody')
            if not head or not body:
                continue
            columns = [cell.get_text(' ', strip=True) for cell in head.find_all('th')]
            if len(columns) < 2 or _AUXILIARY.search(columns[0]):
                continue
            rows = [(row.find_all('td', recursive=False), [link['href'] for link in row.find_all('a', href=True) if link['href'] in sources]) for row in body.find_all('tr', recursive=False)]
            for index, column in enumerate(columns[1:], 1):
                if not column or len(column) > 26 or _AUXILIARY.search(column) or not _CATEGORY.search(column):
                    continue
                selected = {}
                for cells, urls in rows:
                    if len(cells) <= index or not urls:
                        continue
                    label, value = (cells[cell].get_text(' ', strip=True) for cell in (0, index))
                    if not 1 <= len(label) <= 22 or not 1 <= len(value) <= 22:
                        continue
                    if value.strip('—- /') in ('', '未知', '未公开', '未查到', 'unknown', 'N/A'):
                        continue
                    selected.setdefault(label, (value, urls))
                pairs = list(selected.items())[:4]
                groups = {}
                for label, (value, _) in pairs:
                    groups.setdefault(value, []).append(label)
                if len(groups) != 2 or len(pairs) < 3:
                    continue
                refs = list(dict.fromkeys(url for _, (_, urls) in pairs for url in urls))
                if len(refs) > 12:
                    continue
                yield {'heading': heading, 'column': column, 'source_urls': refs,
                       'groups': groups}
                break


def _price_quotes(source, english):
    sources = [source.get('title', ''), source['content']]
    for text in sources:
        for passage in re.split(r'[。！？；\r\n!?;]', text or ''):
            quote = passage.strip()
            if not 8 <= len(quote) <= 116 or not _MONEY.search(quote) or _UNCERTAIN.search(quote):
                continue
            for kind, pattern, zh_label, en_label in _TYPES:
                if pattern.search(quote):
                    yield {'kind': kind, 'label': en_label if english else zh_label, 'quote': quote,
                           'source_url': source['url']}
                    break


def _shows_price_evidence(blocks, sources):
    from .native_pdf_diagram import parse_diagram

    for block in blocks:
        for code in block.select('code.language-research-diagram'):
            diagram = parse_diagram(code.get_text(), sources)
            if not diagram:
                continue
            labels = diagram['title'] + ' ' + ' '.join(node['label'] for node in diagram['nodes'])
            if sum(pattern.search(labels) is not None for _, pattern, _, _ in _TYPES) >= 2:
                return True
    return False


def price_evidence_specs(task, sections=None):
    """Compare evidence types without normalizing prices across objects or dates."""
    sections = list(visual_sections(task) if sections is None else sections)
    if any(_shows_price_evidence(blocks, task['sources']) for _, blocks, _ in sections):
        return
    english = task['plan'].get('language') == 'english'
    eligible = []
    for index, (heading, blocks, sources) in enumerate(sections):
        urls = dict.fromkeys(sources[link['href']]['url'] for block in blocks
                            for link in block.find_all('a', href=True) if link['href'] in sources)
        candidates = [card for url in urls for card in _price_quotes(sources[url], english)]
        cards, seen_types, seen_sources = [], set(), set()
        for card in candidates:
            if card['kind'] in seen_types or card['source_url'] in seen_sources:
                continue
            cards.append(card)
            seen_types.add(card['kind'])
            seen_sources.add(card['source_url'])
            if len(cards) == 3:
                break
        if len(cards) >= 2:
            # Prefer the section where the reader will compare the definitions.
            rank = (2 if re.search(r'对比|比较|口径|样本|comparison|evidence', heading, re.I) else 0) + (1 if _PRICE_TOPIC.search(heading) else 0)
            eligible.append((-rank, not bool(index), index, heading, cards))
    for _, _, _, heading, cards in sorted(eligible):
        yield {'heading': heading, 'column': 'Types of price evidence' if english else '价格证据口径',
               'source_urls': [card['source_url'] for card in cards], 'evidence_cards': cards}


def needs_price_or_parameter_evidence(task):
    plan = task['plan']
    text = '\n'.join([plan.get('query', ''), plan.get('purpose', ''), *(plan.get('hard_conditions') or [])])
    return _PRICE_TOPIC.search(text) is not None or _PRICE_TOPIC.search(task['report'][:9_000]) is not None


def comparison_png(spec):
    import pymupdf

    doc = pymupdf.open()
    try:
        if 'evidence_cards' in spec:
            cards = spec['evidence_cards']
            # At a 354px mobile content width each quoted character remains about 15px.
            width = 360
            line_width = 20
            quote_lines = [[quote[start:start + line_width] for start in range(0, len(quote), line_width)]
                           for quote in ('“' + card['quote'] + '”' for card in cards)]
            heights = [48 + 22 * len(lines) for lines in quote_lines]
            height = 54 + sum(card_height + 10 for card_height in heights)
            page = doc.new_page(width=width, height=height)
            page.draw_rect(page.rect, color=None, fill=(.98, .97, .94))
            page.insert_text((14, 31), spec['column'], fontname='china-s', fontsize=20, color=(.28, .23, .18))
            top = 45
            for index, (card, lines, card_height) in enumerate(zip(cards, quote_lines, heights)):
                page.draw_rect((10, top, width - 10, top + card_height), color=None, fill=(1, .995, .98))
                page.draw_line((12, top + 8), (12, top + 29), color=(.29, .48, .42), width=3)
                page.insert_text((21, top + 24), f'{index + 1} · ' + card['label'], fontname='china-s', fontsize=16)
                for line, text in enumerate(lines):
                    page.insert_text((21, top + 49 + line * 22), text, fontname='china-s', fontsize=15)
                top += card_height + 10
            return page.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False).tobytes('png')
        groups = spec['groups']
        height = 130 + max(map(len, groups.values())) * 34
        page = doc.new_page(width=640, height=height)
        page.draw_rect(page.rect, color=None, fill=(.98, .97, .94))
        page.insert_text((24, 34), spec['column'], fontname='china-s', fontsize=18, color=(.28, .23, .18))

        def write_label(text, x, baseline, fontsize):
            for line, start in enumerate(range(0, len(text), 17)):
                page.insert_text((x, baseline + line * (fontsize + 2)), text[start:start + 17], fontname='china-s', fontsize=fontsize)

        for index, (category, entries) in enumerate(groups.items()):
            x = 24 + index * 304
            page.draw_rect((x, 55, x + 288, height - 22), color=None, fill=(1, .995, .98))
            page.draw_rect((x, 55, x + 288, 100), color=None, fill=(.89, .85, .78))
            write_label(category, x + 12, 73, 14)
            for row, name in enumerate(entries):
                top = 108 + row * 34
                page.draw_circle((x + 16, top + 10), 3, fill=(.61, .31, .22), color=None)
                write_label(name, x + 27, top + 14, 13)
        return page.get_pixmap(alpha=False).tobytes('png')
    finally:
        doc.close()

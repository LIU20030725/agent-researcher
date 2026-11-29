"""Presentation-only chapter numbers; saved reports and heading IDs stay intact."""
import re


_PREFIX = re.compile(r'^(?:第[零〇一二三四五六七八九十百千两0-9]+[章节篇部]\s*|[零〇一二三四五六七八九十百千两]+[、．.]\s*|[0-9]{1,3}(?:\.[0-9]{1,3})+(?:[、．.)）]\s*|\s+|(?=[\u3400-\u9fff]))|[0-9]{1,3}[、)）]\s*|[0-9]{1,3}\.\s+)')
_APPENDICES = {'资料来源', '资料来源与读取范围'}


def split_heading_prefix(text):
    value = str(text or '')
    leading = len(value) - len(value.lstrip())
    if re.match(r'^\d+(?:\.\d+)+(?=伏|毫米|厘米|微米|纳米|米|牛顿|瓦|安培|欧姆|赫兹|摄氏|度|秒|分钟|小时|毫克|千克|克|吨|元|美元|人民币|英寸|比特|字节)', value[leading:]):
        return value.strip(), 0
    match = _PREFIX.match(value[leading:])
    count = leading + match.end() if match else 0
    return value[count:].strip(), count


def chinese_number(value):
    digits = '零一二三四五六七八九'
    if value < 10:
        return digits[value]
    if value < 100:
        return ('' if value < 20 else digits[value // 10]) + '十' + (digits[value % 10] if value % 10 else '')
    if value < 1000:
        rest = value % 100
        return digits[value // 100] + '百' + (('零' if rest < 10 else '一' if rest < 20 else '') + chinese_number(rest) if rest else '')
    return str(value)


def numbered_headings(items, title=''):
    """Compress skipped HTML levels into the actual parent/child hierarchy."""
    result, stack, counters = [], [], []
    clean_title = split_heading_prefix(title)[0]
    for index, item in enumerate(items):
        raw, level = str(item['text']), int(item['level'])
        clean, removed = split_heading_prefix(raw)
        is_title = index == 0 and level == 1 and bool(clean_title) and clean == clean_title
        is_appendix = bool(item.get('appendix'))
        if is_title or is_appendix:
            depth, prefix = 0, ''
        else:
            while stack and stack[-1] >= level:
                stack.pop()
            stack.append(level)
            depth = len(stack)
            counters = counters[:depth] + [0] * max(0, depth-len(counters))
            counters[depth-1] += 1
            prefix = chinese_number(counters[0]) + '、' if depth == 1 else '.'.join(map(str, counters)) + ' '
        result.append({**item, 'text': raw, 'clean_text': clean, 'display_text': prefix+clean,
                       'logical_depth': depth, 'prefix': prefix, 'prefix_length': removed,
                       'is_title': is_title, 'is_appendix': is_appendix})
    return result


def number_soup_headings(root, title='', *, fresh=False):
    """Mutate heading children only; preserve inline markup and existing anchors."""
    from bs4 import NavigableString
    tags = [tag for tag in root.find_all(re.compile(r'^h[1-6]$')) if not tag.find_parent(['pre', 'code'])]
    entries = []
    for index, tag in enumerate(tags):
        old = tag.get('data-native-heading-raw') if not fresh else None
        raw = old if isinstance(old, str) else tag.get_text()
        appendix = tag.get('data-native-appendix') == 'true' or (index == len(tags)-1 and split_heading_prefix(raw)[0] in _APPENDICES)
        entries.append({'text': raw, 'level': int(tag.name[1]), 'id': tag.get('id'), 'appendix': appendix})
    numbered = numbered_headings(entries, title)
    for tag, item in zip(tags, numbered):
        had_raw = not fresh and tag.has_attr('data-native-heading-raw')
        if not fresh:
            for old in list(tag.find_all(attrs={'data-native-heading-number': True})):
                old.decompose()
        if not had_raw and item['prefix_length']:
            remaining = item['prefix_length']
            for node in list(tag.descendants):
                if not isinstance(node, NavigableString) or not remaining:
                    continue
                value = str(node)
                count = min(remaining, len(value))
                node.replace_with(value[count:])
                remaining -= count
        tag['data-native-heading-raw'] = item['text']
        tag['data-native-heading-depth'] = str(item['logical_depth'])
        classes = [name for name in tag.get('class', []) if not name.startswith('native-heading-depth-') and name != 'native-report-title']
        if item['is_title']:
            classes.append('native-report-title')
        elif item['logical_depth']:
            classes.append('native-heading-depth-' + str(item['logical_depth']))
        if classes:
            tag['class'] = classes
        if item['prefix']:
            prefix = root.new_tag('span') if hasattr(root, 'new_tag') and callable(root.new_tag) else None
            if prefix is None:
                from bs4 import BeautifulSoup
                prefix = BeautifulSoup('', 'html.parser').new_tag('span')
            prefix['data-native-heading-number'] = 'true'
            prefix.string = item['prefix']
            tag.insert(0, prefix)
    return numbered


NUMBERED_REPORT_CSS = '.native-heading-depth-1{font-size:1.8em;line-height:1.3;margin-top:1.8em;font-weight:600}.native-heading-depth-2{font-size:1.45em;line-height:1.35;margin-top:1.7em;font-weight:600}.native-heading-depth-3{font-size:1.2em;line-height:1.4;margin-top:1.5em;font-weight:600}.native-heading-depth-4,.native-heading-depth-5,.native-heading-depth-6{font-size:1.05em;line-height:1.4;font-weight:600}.native-report-title{font-size:2.1em}nav .level-1{font-size:16px;font-weight:600}nav .level-2{font-size:14px;padding-left:12px}nav .level-3{font-size:13px;padding-left:24px}nav .level-4{font-size:12px;padding-left:36px}nav .level-5{font-size:12px;padding-left:48px}nav .level-6{font-size:12px;padding-left:60px}'


def number_markdown(report, title=''):
    """Number only Markdown headings, leaving fenced code and inline markup intact."""
    import markdown
    from bs4 import BeautifulSoup
    lines, sections, fence = report.splitlines(keepends=True), [], None
    for index, line in enumerate(lines):
        marker = re.match(r'^ {0,3}(`{3,}|~{3,})', line)
        if marker:
            if fence and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not line[marker.end():].strip():
                fence = None
            elif fence is None:
                fence = marker[1]
            continue
        if fence:
            continue
        if re.match(r'^(?: {4}|\t)', line):
            continue
        match = re.match(r'^( {0,3}#{1,6}[ \t]+)(.+?)([ \t]+#+[ \t]*)?(\r?\n)?$', line)
        if match:
            inline = match[2]
            sections.append({'index': index, 'start': len(match[1]), 'inline': inline,
                             'text': BeautifulSoup(markdown.markdown('### '+inline), 'html.parser').get_text().strip(),
                             'level': len(match[1].strip())})
        elif line.strip() and index+1 < len(lines) and re.fullmatch(r' {0,3}(=+|-+)[ \t]*(?:\r?\n)?', lines[index+1]):
            inline = line.strip('\r\n')
            sections.append({'index': index, 'start': 0, 'inline': inline,
                             'text': BeautifulSoup(markdown.markdown('### '+inline), 'html.parser').get_text().strip(),
                             'level': 1 if lines[index+1].lstrip().startswith('=') else 2})
    if sections and split_heading_prefix(sections[-1]['text'])[0] in _APPENDICES:
        sections[-1]['appendix'] = True
    for section, number in zip(sections, numbered_headings(sections, title)):
        if not number['prefix'] and not number['prefix_length']:
            continue
        inline = section['inline']
        if number['prefix_length']:
            old = section['text'][:number['prefix_length']]
            position = inline.find(old)
            if position >= 0 and not re.sub(r'[\s*_~\[]', '', inline[:position]):
                inline = inline[:position] + inline[position+len(old):]
            else:
                # A prefix split across an inline link is already visible; do
                # not destroy its markup or add a second prefix.
                continue
        line = lines[section['index']]
        start = section['start']
        lines[section['index']] = line[:start] + number['prefix'] + inline + line[start+len(section['inline']):]
    return ''.join(lines)

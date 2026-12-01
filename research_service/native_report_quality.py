"""Local checks for new Native Markdown reports and their visible opening brief."""
from decimal import Decimal
import re
import unicodedata

from markdown_it import MarkdownIt


BRIEF_LABELS = {
    'chinese': ('判断', '暂定判断', '适用条件或缺口', '下一步'),
    'english': ('Answer', 'Partial answer', 'Conditions or gaps', 'Next step'),
}
REFERENCE_HEADINGS = {'references', 'sources', 'bibliography', '参考文献', '资料来源', '资料来源与读取范围'}
FRAMEWORK_HEADINGS = REFERENCE_HEADINGS | {'table of contents', '目录', 'conclusion', '结论'}
PLACEHOLDERS = {'todo', 'tbd', 'n/a', 'placeholder', '待填写', '待补充', '待定', '—', '-'}
MEASUREMENT = re.compile(r'([+-]?\d+(?:\.\d+)?)\s*([%°\w/·µμ]+)')
CONFLICT_DISCLOSURE = re.compile(r'冲突|矛盾|有分歧|\bconflict(?:ing)?\b|\bdisagree\b', re.IGNORECASE)


def brief_instructions(language):
    answer, partial, conditions, next_step = BRIEF_LABELS[language]
    return (
        f'Start with one Markdown H1 title and immediately follow it with three short Markdown bullets, '
        f'before the table of contents or any chapter. Use the exact bold lead labels **{answer}**, '
        f'**{conditions}**, and **{next_step}** in that order, with useful text after each label. '
        f'Use **{partial}** instead of **{answer}** when evidence supports only part of the answer. '
        'State the direct answer to the confirmed question in the first bullet. Include a short, clickable '
        'Markdown citation to a supplied original in the answer or conditions bullet. The second bullet '
        'identifies the most important conditions or evidence gaps. The last bullet names the next concrete '
        'decision or verification and what its result would resolve. Do not use placeholders.\n'
    )


def _normalized(value):
    return ' '.join(unicodedata.normalize('NFC', value).split())


def _text(token, *, omit_links=False):
    text, in_link = [], False
    for part in token.children or []:
        if part.type in ('link_open', 'link_close'):
            in_link = part.type == 'link_open'
        elif part.type in ('softbreak', 'hardbreak'):
            text.append(' ')
        elif part.type in ('text', 'code_inline') and not (omit_links and in_link):
            text.append(part.content)
    return ''.join(text).strip()


def _citations(token, canonical):
    result = []
    for part in token.children or []:
        if part.type == 'link_open' and (url := canonical.get(part.attrGet('href'))):
            result.append(url)
    return result


def _outline_paths(plan):
    def visit(nodes, ancestors=()):
        for node in nodes:
            path = (*ancestors, _normalized(node['title']))
            yield path
            yield from visit(node.get('children', []), path)

    return list(visit(plan.get('outline_tree') or [{'title': title} for title in plan['outline']]))


def _opening_brief(tokens, canonical, labels):
    """Recognize labels only in the opening top-level list, outside headings and quotes."""
    opening = tokens[3:] if tokens and tokens[0].tag == 'h1' and tokens[0].type == 'heading_open' else tokens
    if not opening or opening[0].type != 'bullet_list_open':
        return [], set(), False, False
    end = next(index for index, token in enumerate(opening) if token.type == 'bullet_list_close' and token.level == 0)
    rows, placeholders, cited = [], set(), False
    other_bullets = False
    for token in opening[1:end]:
        if token.type != 'inline' or token.level != 3:
            continue
        match = re.match(r'^\*\*([^*]+)\*\*', token.content)
        if not match or match[1] not in labels:
            other_bullets = True
            continue
        label = match[1]
        rows.append(label)
        content = _text(token, omit_links=True).removeprefix(label).strip(' \t:：.。*_')
        # A link label alone is not a direct research answer.
        if not content or content.casefold() in PLACEHOLDERS:
            placeholders.add(label)
        if label in labels[:3] and _citations(token, canonical):
            cited = True
    return rows, placeholders, cited, other_bullets


def _table_warnings(tokens):
    """Flag duplicate columns and narrowly comparable rows for manual review."""
    warnings, values = set(), {}
    header, row = False, []
    for index, token in enumerate(tokens):
        if token.type == 'table_open':
            values = {}
        elif token.type == 'thead_open':
            header = True
        elif token.type == 'thead_close':
            header = False
        elif token.type == 'tr_open':
            row = []
        elif token.type == 'inline' and tokens[index - 1].type in ('th_open', 'td_open'):
            row.append(_normalized(_text(token, omit_links=True)))
        elif token.type == 'tr_close' and header:
            headings = [cell.casefold() for cell in row if cell]
            if len(headings) != len(set(headings)):
                warnings.add('report_duplicate_table_columns')
        elif token.type == 'tr_close' and len(row) >= 3 and all(row):
            if any(CONFLICT_DISCLOSURE.search(cell) for cell in row):
                continue
            for column, cell in enumerate(row[1:], 1):
                measure = MEASUREMENT.fullmatch(cell)
                if not measure or not any(char.isalpha() or char in '%°' for char in measure[2]):
                    continue
                key = (column, measure[2], *row[:column], *row[column + 1:])
                value = Decimal(measure[1])
                if values.setdefault(key, value) != value:
                    warnings.add('report_possible_table_conflict')
    return warnings


def assess_report_quality(report, plan, sources):
    """Return bounded diagnostics and a blocker only for provable contract defects."""
    parser = MarkdownIt('commonmark', {'html': False}).enable('table')
    tokens = parser.parse(report)
    canonical = {parser.normalizeLink(alias): url for url, source in sources.items() for alias in source.get('aliases', [])}
    canonical.update({parser.normalizeLink(url): url for url in sources})
    expected = _outline_paths(plan)
    expected_titles = {path[-1] for path in expected}
    headings, active_path, paragraphs = [], [], {}
    appendix, body_citations, warnings = None, [], set()
    for index, token in enumerate(tokens):
        if token.type == 'heading_open' and token.level == 0:
            title = _normalized(_text(tokens[index + 1]))
            level = int(token.tag[1])
            if level >= 2 and title.casefold() in REFERENCE_HEADINGS and title not in expected_titles:
                appendix = level
            elif appendix is not None and level <= appendix:
                appendix = None
            if level >= 2 and appendix is None:
                while active_path and active_path[-1][0] >= level:
                    active_path.pop()
                active_path.append((level, title))
                if title in expected_titles or (level == 2 and title.casefold() not in FRAMEWORK_HEADINGS):
                    headings.append(tuple(active_path))
        if appendix is not None or token.type != 'inline' or tokens[index - 1].type == 'heading_open':
            continue
        citations = _citations(token, canonical)
        body_citations.extend(citations)
        if len(citations) > 4:
            warnings.add('report_dense_citations')
        if token.level == 1 and active_path and tokens[index - 1].type == 'paragraph_open':
            text = _normalized(_text(token, omit_links=True)).casefold()
            if len(text) >= 120:
                section = tuple(active_path)
                if paragraphs.setdefault(text, section) != section:
                    warnings.add('report_repeated_passage')
    warnings.update(_table_warnings(tokens))

    labels = BRIEF_LABELS[plan['language']]
    rows, placeholders, brief_cited, other_bullets = _opening_brief(tokens, canonical, labels)
    issues, blocker = [], None
    if not tokens or tokens[0].type != 'heading_open' or tokens[0].tag != 'h1':
        issues.append('report_title_missing')
    has_answer = any(label in labels[:2] and label not in placeholders for label in rows)
    if not has_answer:
        issues.append('report_opening_answer_missing_or_incomplete')
    if not has_answer or rows[0] not in labels[:2] or rows[1:] != list(labels[2:]) or placeholders or other_bullets:
        issues.append('report_opening_brief_incomplete')
    if not body_citations or (has_answer and not brief_cited):
        issues.append('report_inline_evidence_missing')
    if headings != [tuple(enumerate(path, 2)) for path in expected]:
        issues.append('report_confirmed_outline_mismatch')
    # Earlier Markdown responses have no explicit brief. Record the problems
    # without changing their worker protocol or the historical report read path.
    if rows and not body_citations:
        blocker = 'report_missing_source_citations'
    elif rows and not has_answer and not other_bullets:
        blocker = 'report_missing_core_answer'

    return {'status': 'needs_revision' if issues else 'partial' if rows[0] == labels[1] else 'checked',
            'issues': issues, 'warnings': sorted(warnings),
            'cited_source_urls': list(dict.fromkeys(body_citations))}, blocker

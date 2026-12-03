"""Local checks for new Native Markdown reports and their visible opening brief."""
from decimal import Decimal
from pathlib import Path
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
REQUIREMENT_CLAUSES = re.compile(r'[，,；;。！？!?\n]+')
REQUIREMENT_ACTION = re.compile(r'^(?:请(?:重点)?\s*)?(?:给出|明确|列出|说明|量化|提供|比较|对比|include\b|specify\b|define\b|estimate\b)\s*', re.I)
SELECTION_QUESTION = re.compile(r'(?:怎么选|如何选择|如何取舍|哪个好)$')
QUANTITATIVE_THRESHOLD = re.compile(r'(?:定量|量化)阈值|quantitative threshold', re.I)
QUANTITATIVE_VALUE = re.compile(r'(?:达到|超过|低于|高于|不少于|不超过|至少|最多|[≥≤<>]=?|at least|at most)\s*\d|\d\s*%', re.I)
EVIDENCE_GAP = re.compile(r'资料不足|证据不足|暂无|尚无|待核|待定|待验证|待补|未(?:记录|披露|取得|给出)|'
                          r'无法(?:确认|判断|比较|估计)|\b(?:unknown|unavailable|insufficient|not (?:reported|disclosed)|tbd)\b', re.I)
TABLE_REQUEST = re.compile(r'用.{0,16}表格|提供.{0,16}表格|表格呈现|\b(?:use|include|provide)\b.{0,32}\btable\b', re.I)
EDITORIAL_REFERENCES = Path(__file__).resolve().parents[1] / 'skills/research/references'
EVIDENCE_SCOPE_INSTRUCTIONS = (
    'For exact numerical claims, cite the supplied original next to the claim and identify its supporting passage, '
    'abstract, table, figure or code line. Preserve the metric, units, statistic, sample and scenario when they affect '
    'interpretation. Attribute results from an abstract to its authors. Omit an exact value when the supplied evidence '
    'supports only a qualitative claim. Cite versioned defaults, interfaces and behaviors to the corresponding version, '
    'release tag, commit or documented environment. Keep branches, mirrors, releases and benchmark scenarios distinct. '
    'Do not assign an unreported version to a result or turn a relative name into an absolute one without evidence.\n'
)
_TEXT_ONLY = re.compile(r'(?:不要|无需|不用|禁止|不需要|不加)(?:任何)?(?:插图|图片|配图|图表)|'
                        r'(?:不含|不附)(?:插图|图片|配图|图表)|(?:纯|仅)\s*(?:文字|文本)|'
                        r'\b(?:text.only|no (?:images|figures|visuals|illustrations))\b', re.I)


def visuals_requested(plan):
    constraints = [plan.get('query', ''), plan.get('purpose', ''),
                   *(plan.get('hard_conditions') or []), *(plan.get('exclusions') or [])]
    return plan.get('include_visuals') is not False and not _TEXT_ONLY.search('\n'.join(constraints))


def editorial_instructions(language):
    if language != 'chinese':
        return ''
    report_rules = (EDITORIAL_REFERENCES / 'report-writing-zh.md').read_text(encoding='utf-8').strip()
    upstream = (EDITORIAL_REFERENCES / 'humanizer-zh/SKILL.md').read_text(encoding='utf-8')
    # Use the licensed skill body through its editorial workflow and output rules.
    # Front matter refers to host tools, and the teaching examples are outside the evidence set.
    skill_body = upstream.partition('\n# Humanizer-zh\n')[2]
    upstream_rules, examples_marker, _ = skill_body.partition('\n## 模式的使用方式\n')
    if not report_rules or not upstream_rules.strip() or not examples_marker:
        raise ValueError('editorial_guidance_missing')
    return ('Humanizer-zh 编辑方法适用于本次报告的正文。若通用方法与研究报告的交付规则有差异，'
            '以其后的中文研究报告编校规范及已确认的交付要求为准。\n'
            + upstream_rules.strip() + '\n\n' + report_rules + '\n')


def presentation_instructions(*, include_diagrams=True):
    return (
        'Use distinct prose paragraphs separated by a blank Markdown line, one main idea per paragraph. '
        'Put substantive side-by-side comparisons in a Markdown table inside the matching confirmed chapter. '
        'Use short column headings and cite original evidence beside the relevant rows. For missing values '
        'identify the exact evidence gap. Do not invent numbers or substitute a table of links for a decision table. '
        + ('Use a source-linked research-diagram only when the available evidence supports the relationships. '
           'Do not invent or hotlink Markdown images. Verified source images are attached separately.\n'
           if include_diagrams else 'Use text and requested tables. Omit images and research-diagram blocks.\n')
    )


def brief_instructions(language, *, include_diagrams=True):
    answer, partial, conditions, next_step = BRIEF_LABELS[language]
    return (
        f'Start with one Markdown H1 title and immediately follow it with three short Markdown bullets, '
        f'before the table of contents or any chapter. Use the exact bold lead labels **{answer}**, '
        f'**{conditions}**, and **{next_step}** in that order, with useful text after each label. '
        f'Use **{partial}** instead of **{answer}** when evidence supports only part of the answer. '
        'State the direct answer to the confirmed question in the first bullet. Include a short, clickable '
        'Markdown citation to a supplied original in the answer or conditions bullet. The second bullet '
        'identifies the most important conditions or evidence gaps. The last bullet names the next concrete '
        'decision or verification and what its result would resolve. In the confirmed chapters, directly address '
        'each named comparison option and explicit deliverable. Cite the supporting original in the relevant '
        'paragraph or table row. State evidence gaps at the specific requirement they affect. Do not use placeholders.\n'
        + presentation_instructions(include_diagrams=include_diagrams)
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


def _comparison_terms(query):
    for clause in re.split(r'[：:，,。！？!?；;\n]+', query):
        clause = clause.strip()
        comparison = re.match(r'^(?:请\s*)?(?:比较|对比|compare\b)\s*', clause, flags=re.I)
        subject = SELECTION_QUESTION.sub('', clause[comparison.end():] if comparison else clause).strip()
        pair = re.split(r'\s+(?:vs\.?|versus)\s+', subject, maxsplit=1, flags=re.I)
        if len(pair) == 1 and (SELECTION_QUESTION.search(clause) or comparison and '的' not in subject and '、' not in subject):
            pair = re.split(r'与|和|还是|[/／]|\s+and\s+', subject, maxsplit=1, flags=re.I)
        terms = [part.strip(' \t“”"‘’「」.') for part in pair]
        if len(terms) == 2 and all(2 <= len(term) <= 65 and '、' not in term for term in terms):
            return terms
    return []


def _requirement_terms(value):
    terms = [REQUIREMENT_ACTION.sub('', clause.strip()).strip('。“”"「」') for clause in REQUIREMENT_CLAUSES.split(value)]
    expanded = []
    for term in terms:
        if '、' in term and (threshold := QUANTITATIVE_THRESHOLD.search(term)):
            outcomes = term[:threshold.start()].removesuffix('的')
            expanded.extend(re.split(r'、|或', outcomes))
        else:
            expanded.append(term)
    return list(dict.fromkeys(term.strip() for term in expanded if len(term.strip()) >= 2))


def _question_dimensions(query):
    for clause in re.split(r'[：:]|[，,；;。]', query):
        clause = clause.strip(' ？?！!')
        if not REQUIREMENT_ACTION.match(clause):
            continue
        if _comparison_terms(clause):
            continue
        term_list = REQUIREMENT_ACTION.sub('', clause)
        if '、' in term_list and '的' in term_list:
            term_list = term_list.split('的', 1)[-1]
        if QUANTITATIVE_THRESHOLD.search(term_list):
            yield clause
            continue
        for value in re.split(r'、|与|和', term_list):
            yield from _requirement_terms(value.strip('？?！!'))


def _match_text(value):
    value = unicodedata.normalize('NFKC', value).casefold()
    value = re.sub(r'(?<=[\u3400-\u9fff])\s+|\s+(?=[\u3400-\u9fff])', '', value)
    return ' '.join(value.split())


def _requirement_coverage(query, conditions, passages):
    # Evidence of textual coverage only. Unknown phrasing remains reviewable
    # without pretending a lexical check verified the research conclusion.
    def assess(kind, label, terms):
        if not terms:
            return {'kind': kind, 'text': label, 'status': 'unassessed', 'reason': 'no_checkable_terms', 'locations': []}
        normalized = [_match_text(term) for term in terms]
        patterns = []
        for term in normalized:
            # Preserve boundaries of Latin words and model identifiers.
            prefix = r'(?<![a-z0-9])' if term[0].isascii() and term[0].isalnum() else ''
            suffix = r'(?![a-z0-9])' if term[-1].isascii() and term[-1].isalnum() else ''
            patterns.append(re.compile(prefix + re.escape(term) + suffix))
        matches = []
        for passage in passages:
            hits = {index for index, pattern in enumerate(patterns) if pattern.search(passage['match_text'])}
            if hits:
                matches.append((passage, hits))
        quantitative = kind == 'requirement' and QUANTITATIVE_THRESHOLD.search(label)
        substantive = []
        for passage, hits in matches:
            answering = passage['answering_text']
            hits = {index for index in hits if patterns[index].search(answering)}
            remainder = answering
            for index in hits:
                remainder = patterns[index].sub('', remainder)
            if hits and len(re.sub(r'[\W_]+', '', remainder)) >= 4 and (not quantitative or QUANTITATIVE_VALUE.search(remainder)):
                substantive.append((passage, hits))
        supported = [(p, flags) for p, flags in substantive if p['source_urls']]
        full = set(range(len(normalized)))
        located = supported
        if kind == 'question' and len(full) > 1:
            # Do not combine unrelated mentions from different chapters into a comparison.
            sections = {}
            for passage, hits in supported:
                sections.setdefault(passage['heading_index'], []).append((passage, hits))
            compared = next((group for group in sections.values() if set().union(*(hits for _, hits in group)) == full), [])
            linked = bool(compared)
            located = compared or supported
        else:
            linked = set().union(*(flags for _, flags in supported)) == full
        if linked:
            status, reason = 'addressed', 'linked_passage'
        elif substantive:
            status, reason = 'partial', 'incomplete_or_uncited'
        elif matches:
            status, reason = 'unsupported', 'gap_or_mention_only'
        else:
            status, reason = 'unsupported', 'no_matching_passage'
        locations = []
        for passage, flags in sorted(located or substantive or matches, key=lambda item: -len(item[1])):
            location = {key: passage[key] for key in ('heading_index', 'heading', 'excerpt', 'source_urls')}
            if location not in locations:
                locations.append(location)
            if len(locations) == 2:
                break
        return {'kind': kind, 'text': label, 'status': status, 'reason': reason, 'locations': locations}

    rows = []
    explicit_terms = _comparison_terms(query)
    dimensions = list(dict.fromkeys(_question_dimensions(query)))[:12]
    dimension_terms = list(dict.fromkeys(term for dimension in dimensions for term in _requirement_terms(dimension)))
    if query:
        rows.append(assess('question', query, explicit_terms or dimension_terms))
    rows.extend(assess('requirement', value, _requirement_terms(value)) for value in dimensions)
    rows.extend(assess('requirement', value, _requirement_terms(value)) for value in conditions if value not in dimensions)
    return rows


def assess_report_quality(report, plan, sources):
    """Return bounded diagnostics and a blocker only for provable contract defects."""
    parser = MarkdownIt('commonmark', {'html': False}).enable('table')
    tokens = parser.parse(report)
    canonical = {parser.normalizeLink(alias): url for url, source in sources.items() for alias in source.get('aliases', [])}
    canonical.update({parser.normalizeLink(url): url for url in sources})
    expected = _outline_paths(plan)
    from .native_report_length import ProseLength
    length = ProseLength(plan, expected)
    expected_titles = {path[-1] for path in expected}
    headings, active_path, paragraphs = [], [], {}
    appendix, body_citations, warnings = None, [], set()
    passages, heading_index, passage_heading = [], -1, (-1, '')
    table_header, row_cells, row_citations, quote_depth = [], [], [], 0
    has_body_table = False

    def record_passage(text, citations):
        text = _normalized(text)
        if text:
            answering = ' '.join(clause for clause in re.split(r'[。！？!?；;｜]|(?<=\.)\s+', text)
                                 if not EVIDENCE_GAP.search(clause))
            passages.append({'heading_index': passage_heading[0], 'heading': passage_heading[1], 'excerpt': text[:240],
                             'match_text': _match_text(text), 'answering_text': _match_text(answering),
                             'source_urls': list(dict.fromkeys(citations))[:5]})

    for index, token in enumerate(tokens):
        if token.type == 'heading_open':
            heading_index += 1
        if token.type == 'heading_open' and token.level == 0:
            title = _normalized(_text(tokens[index + 1]))
            level = int(token.tag[1])
            passage_heading = (heading_index, title)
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
        if token.type == 'blockquote_open':
            quote_depth += 1
        elif token.type == 'blockquote_close':
            quote_depth -= 1
        if appendix is not None:
            continue
        if token.type == 'table_open':
            table_header = []
        if token.type == 'tr_open':
            row_cells, row_citations = [], []
        elif token.type == 'tr_close' and row_cells and not quote_depth:
            if not table_header:
                table_header = row_cells
            else:
                has_body_table = True
                record_passage(' ｜ '.join(f'{column}：{cell}' if column else cell
                                         for column, cell in zip(table_header, row_cells) if cell), row_citations)
        if token.type != 'inline' or tokens[index - 1].type == 'heading_open':
            continue
        previous = tokens[index - 1].type
        citations = _citations(token, canonical)
        content = _text(token, omit_links=True)
        if not quote_depth:
            if previous in ('th_open', 'td_open'):
                if previous == 'td_open':
                    length.add(tuple(title for _, title in active_path), content)
                row_cells.append(content)
                row_citations.extend(citations)
            else:
                for label in BRIEF_LABELS[plan['language']]:
                    if token.content.startswith(f'**{label}**'):
                        content = content.removeprefix(label).lstrip('：: ')
                        break
                length.add(tuple(title for _, title in active_path), content)
                record_passage(content, citations)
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
    requests = [plan.get('query', ''), plan.get('purpose', ''), *plan.get('hard_conditions', [])]
    if any(TABLE_REQUEST.search(value) for value in requests) and not has_body_table:
        issues.append('report_requested_table_missing')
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
    coverage = _requirement_coverage(plan.get('query', ''), plan.get('hard_conditions', []), passages)
    if any(row['status'] in ('partial', 'unsupported') for row in coverage):
        issues.append('report_confirmed_requirements_need_review')
    # Earlier Markdown responses have no explicit brief. Record the problems
    # without changing their worker protocol or the historical report read path.
    if rows and not body_citations:
        blocker = 'report_missing_source_citations'
    elif rows and not has_answer and not other_bullets:
        blocker = 'report_missing_core_answer'

    quality = {'status': 'needs_revision' if issues else 'partial' if rows[0] == labels[1] else 'checked',
               'issues': issues, 'warnings': sorted(warnings),
               'cited_source_urls': list(dict.fromkeys(body_citations))}
    length_result = length.result()
    if length_result:
        quality['prose_length'] = length_result
        if not length_result['met']:
            issues.append('report_prose_length_below_minimum')
            quality['status'] = 'needs_revision'
    if coverage:
        quality['requirement_coverage'] = coverage
    return quality, blocker

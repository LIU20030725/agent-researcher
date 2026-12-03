"""Derive visualizable thresholds from a single cited saved-source clause."""
from decimal import Decimal
import re

from .native_visual_comparison import visual_sections


_NUMBER = r'\d{1,3}(?:\.\d{1,6})?'
_PERCENT = re.compile(rf'(?<![\d.])({_NUMBER})\s*[%％]')
_MIN = r'不低于|不得低于|至少|≥|>='
_MAX = r'不高于|不得高于|至多|≤|<='
_MEASURE_CLAUSE = re.compile(
    r'(?:^|(?<=[。！？;；\n]))[ \t]*(?:\d+(?:\.\d+)*[.、]?[ \t]+)?'
    r'(?P<measure>[\u3400-\u9fff]{2,18})[ \t]*[：:][ \t]*(?P<conditions>[^。！？;；\r\n]{1,360})')


def _threshold_sets(content):
    for clause in _MEASURE_CLAUSE.finditer(content):
        measure = clause['measure']
        pattern = re.compile(rf'(?P<label>[\u3400-\u9fffA-Za-z0-9 _-]{{1,24}}?)\s*{re.escape(measure)}\s*'
                             rf'(?P<op>{_MIN}|{_MAX})\s*(?P<value>{_NUMBER})\s*[%％]')
        evidence = [part.strip() for part in re.split('[，,、]', clause['conditions'])]
        if not 2 <= len(evidence) <= 4:
            continue
        matches = [pattern.fullmatch(part) for part in evidence]
        if not all(matches):
            continue
        labels = [match['label'].strip() for match in matches]
        values = [Decimal(match['value']) for match in matches]
        minimum = [bool(re.fullmatch(_MIN, match['op'])) for match in matches]
        if (not all(labels) or len(set(labels)) != len(labels) or len(set(values)) < 2
                or any(value > 100 for value in values) or len(set(minimum)) != 1):
            continue
        yield measure, ('最低' if minimum[0] else '最高'), list(zip(labels, values, evidence))


def quantity_specs(task, sections=None):
    """Require exact values and the named measure in the cited report block."""
    seen = set()
    for heading, blocks, sources in visual_sections(task) if sections is None else sections:
        for block in blocks:
            evidence_by_url = {}
            # Combine rows only when each gives the same saved citation.
            passages = block.find_all('tr') if block.name == 'table' else [block]
            for passage in passages:
                text = passage.get_text(' ', strip=True)
                if _PERCENT.search(text):
                    for url in dict.fromkeys(link['href'] for link in passage.find_all('a', href=True) if link['href'] in sources):
                        evidence_by_url.setdefault(url, []).append(text)
            for url, fragments in evidence_by_url.items():
                text = '\n'.join(fragments)
                percentages = {Decimal(value) for value in _PERCENT.findall(text)}
                if len(percentages) < 2:
                    continue
                for measure, endpoint, data in _threshold_sets(sources[url]['content']):
                    signature = (sources[url]['url'], measure, tuple(data))
                    if signature in seen or measure not in text or not all(value in percentages for _, value, _ in data):
                        continue
                    seen.add(signature)
                    levels = '，'.join(f'{label} {value:f}%' for label, value, _ in data)
                    yield {'kind': 'bar', 'heading': heading, 'position': 'after_intro',
                           'title': f'{measure}的{endpoint}要求', 'measure': measure, 'unit': '%',
                           'caption': f'{levels}。测试方法与实测结果需另行核对。',
                           'comparability_note': f'同一原文在同一条款中规定的{endpoint}门槛，按各自适用条件列示。',
                           'source_urls': [url], 'rows': [{'label': label, 'value': float(value), 'source_url': url,
                                                         'evidence_text': quote} for label, value, quote in data]}

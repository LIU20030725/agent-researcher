"""Effective prose length for Chinese detailed and deep reports."""
import re
import unicodedata

LIMITS = {'detailed_report': (3000, 300), 'deep': (5000, 500)}
SUPPLEMENT = {'目录', '术语表', '缩略语表', '参考文献', '资料来源', '参考资料', '附录', '参考来源',
              'table of contents', 'glossary', 'references', 'sources', 'bibliography'}
LATIN_OR_HAN = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff\U00020000-\U0002fa1f]|[A-Za-z0-9]+(?:[.\-][A-Za-z0-9]+)*')
URL = re.compile(r'https?://[^\s<>）】]+')
SENTENCE = re.compile(r'[。！？!?；;\n]+|(?<=\.)\s+')

def length_instructions(plan):
    limits = LIMITS.get(plan.get('report_type'))
    if not limits or plan.get('language', 'chinese') != 'chinese':
        return ''
    total, leaf = limits
    return (f'中文有效正文至少 {total} 字，每个实质性末级子题至少 {leaf} 字。先规划各节的取证和篇幅；'
            '每节回答具体问题，交代来源、依据和实际含义，深度档追查机制、适用边界、冲突或替代方案。'
            '用有证据的表格、实例和比较展开。目录、术语表、引文列表、重复摘要不能充抵。'
            '材料不足时写明具体缺口并保留限定，禁止填充套话、编造事实或报告字数。\n')

class ProseLength:
    def __init__(self, plan, paths):
        self.limits = LIMITS.get(plan.get('report_type')) if plan.get('language') == 'chinese' else None
        self.paths = set(paths)
        parents = {p[:-1] for p in paths}
        self.counts = {p: 0 for p in paths if p not in parents and not self.supplement(p)}
        self.seen = set()
        self.total = 0

    @staticmethod
    def supplement(path):
        return any(name.casefold() in SUPPLEMENT for name in path)

    def add(self, path, text):
        if not self.limits or not path or self.supplement(path):
            return
        # An extra subheading can refine an existing leaf. Unknown root sections
        # and introductory summaries do not earn credit for confirmed work.
        while path and path not in self.paths:
            path = path[:-1]
        if not path:
            return
        for sentence in SENTENCE.split(URL.sub('', unicodedata.normalize('NFKC', text))):
            units = LATIN_OR_HAN.findall(sentence)
            key = ' '.join(units).casefold()
            if not units or key in self.seen:
                continue
            self.seen.add(key)
            self.total += len(units)
            if path in self.counts:
                self.counts[path] += len(units)

    def result(self):
        if not self.limits or not self.counts:
            return None
        total, minimum = self.limits
        required = max(total, minimum * len(self.counts))
        leaves = [{'path': list(p), 'units': n, 'minimum': minimum} for p, n in self.counts.items()]
        return {'units': self.total, 'minimum': required, 'leaves': leaves,
                'met': self.total >= required and all(row['units'] >= minimum for row in leaves)}
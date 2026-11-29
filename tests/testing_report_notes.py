"""Local note semantics and preservation checks; no network, models or database."""
from pathlib import Path
from bs4 import BeautifulSoup
from research_service.native_report_notes import mark_report_notes, REPORT_NOTE_CSS
from research_service.native_project_storage import render_html

root = Path(__file__).resolve().parents[1]
soup = BeautifulSoup((root/'reports/joint-motor-report-v3-20261129.html').read_text(encoding='utf-8-sig'), 'html.parser')
before = (soup.get_text(), [str(i) for i in soup.select('figure')], [str(i) for i in soup.select('table')], [h.get('id') for h in soup.select('[data-native-heading-raw]')], [a.get('href') for a in soup.select('a')])
assert mark_report_notes(soup) == 2
assert [p.get_text()[:8] for p in soup.select('.native-report-note')] == ['研究时间窗口为2','文献元数据校注：']
once = str(soup); mark_report_notes(soup); assert once == str(soup)
after = (soup.get_text(), [str(i) for i in soup.select('figure')], [str(i) for i in soup.select('table')], [h.get('id') for h in soup.select('[data-native-heading-raw]')], [a.get('href') for a in soup.select('a')])
assert before == after
assert len(soup.select('figure[data-report-visual]')) == 7 and len(soup.select('table')) == 13 and len(soup.select('[data-native-heading-raw][id]')) == 24

fixture = '''# 结果

> 口径说明：仅引用已读取来源。[来源](https://example.org)

> 扭矩不能满足要求，因此不推荐。

以下为保存页面中的价格与规格，不是当前有效报价。

需要保留四种区别：已读、未读、未知和失败。

研究时间窗口为近五年。

| 型号 | 关键限制 |
|---|---|
| A | 研究时间窗口为近五年，额定扭矩不能混为峰值 |
'''
rendered = BeautifulSoup(render_html(fixture, '报告', [], []), 'html.parser')
assert len(rendered.select('.native-report-note')) == 2
assert rendered.select_one('blockquote.native-report-note a')['href'] == 'https://example.org'
assert not rendered.select_one('table .native-report-note')
assert not [p for p in rendered.select('p.native-report-note') if p.get_text().startswith(('以下为','需要保留','扭矩'))]
assert 'font-size:inherit;color:inherit' in REPORT_NOTE_CSS
from research_service.native_pdf_export import render_native_pdf
import pymupdf
pdf = pymupdf.open(stream=render_native_pdf('NORMAL_BODY\n\n> 备注：DATE_NOTE [LINK](https://example.org)', '报告', [{'url':'https://example.org','title':'来源'}]), filetype='pdf')
spans = [span for page in pdf for block in page.get_text('dict')['blocks'] if 'lines' in block for line in block['lines'] for span in line['spans']]
normal = next(span for span in spans if 'NORMAL_BODY' in span['text'])
note = next(span for span in spans if 'DATE_NOTE' in span['text'])
link = next(span for span in spans if 'LINK' in span['text'])
assert note['size'] < normal['size'] and abs(link['size']-note['size']) < .01
assert note['color'] == link['color'] == int('6f665d',16)
print('PASS: exactly 2 actual remarks; 24 anchors/7 figures/13 tables/text/links unchanged; explicit notes only; decisive limits stay normal; no nested citation shrink')

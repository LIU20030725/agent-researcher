"""Offline presentation contracts: actual saved report, no database or source calls."""
import base64
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import markdown
from bs4 import BeautifulSoup
from research_service.native_report_numbering import number_soup_headings, number_markdown, split_heading_prefix
from research_service.native_project_storage import render_html, snapshot
from research_service.native_pdf_export import render_native_pdf

ROOT = Path(__file__).resolve().parents[1]
task = json.loads((ROOT/'work/joint-motor-review-0218-completed.json').read_text(encoding='utf-8-sig'))
manifest = json.loads((ROOT/'work/joint-motor-visuals-0219-saved.json').read_text(encoding='utf-8-sig'))
before = BeautifulSoup((ROOT/'work/joint-motor-v3-before-numbering.html').read_text(encoding='utf-8-sig'), 'html.parser')
bundle = [{**item, 'data': base64.b64decode(before.select_one('[data-report-visual="'+item['visual_id']+'"] img')['src'].split(',',1)[1])} for item in manifest['items']]
raw = task['report']; title = task['plan']['query']
assert hashlib.sha256(raw.encode()).hexdigest() == '938eb2f906145398a1cc5a31ee067eacc24fd9834caedb7668701dc29794398f'
html = render_html(raw, title, task['sources'], [], visuals=bundle)
doc = BeautifulSoup(html, 'html.parser')
heads = doc.select('main [data-native-heading-raw]'); links = doc.select('nav a')
assert len(heads) == len(links) == 24
assert all(link['href'] == '#'+head['id'] and link.get_text() == head.get_text() for link, head in zip(links, heads))
assert [h['id'] for h in heads] == ['section-'+str(i) for i in range(24)]
assert len(doc.select('figure[data-report-visual]')) == 7
assert [hashlib.sha256(base64.b64decode(img['src'].split(',',1)[1])).hexdigest() for img in doc.select('figure[data-report-visual] img')] == [hashlib.sha256(i['data']).hexdigest() for i in bundle]
canonical = BeautifulSoup(markdown.markdown(raw, extensions=['tables','fenced_code']), 'html.parser')
assert [t.get_text() for t in doc.select('main table')] == [t.get_text() for t in canonical.select('table')]
assert len(doc.select('table')) == 13
assert doc.select('main h2')[-1].get_text() == '资料来源'
assert heads[0].get_text().startswith('一、') and heads[-2].get_text().startswith('六、')

edge = BeautifulSoup('<h1 id="t"><strong>一、报告</strong></h1><h2 id="a">1.1调研范围</h2><h4 id="b"><em>1.1.1材料</em></h4><h2 id="c">1.5mm 公差</h2><pre><h2>代码</h2></pre><h2>资料来源</h2>', 'html.parser')
number_soup_headings(edge, '报告'); once = str(edge); number_soup_headings(edge, '报告')
assert str(edge) == once
assert edge.select_one('#t').get_text() == '报告' and edge.select_one('#t strong')
assert edge.select_one('#a').get_text() == '一、调研范围'
assert edge.select_one('#b').get_text() == '1.1 材料' and edge.select_one('#b em')
assert edge.select_one('#c').get_text() == '二、1.5mm 公差'
assert edge.select_one('pre h2').get_text() == '代码'
for technical in ['3D 结构','1.5mm 公差','3.3V 电源','3.3伏供电','1.5毫米材料']:
    assert split_heading_prefix(technical)[1] == 0
md = '# **一、报告**\n\n## 1.1调研范围\n\n#### **1.1.1材料**\n\n```md\n# 不编号\n```\n\n## 资料来源\n'
numbered = number_markdown(md, '报告')
assert number_markdown('# 1. 报告\n\n## 1. 子章\n','报告') == '# 报告\n\n## 一、子章\n'
assert numbered == number_markdown(numbered, '报告')
assert '# **报告**' in numbered and '## 一、调研范围' in numbered and '#### 1.1 **材料**' in numbered
assert '```md\n# 不编号\n```' in numbered and numbered.endswith('## 资料来源\n')
ids = BeautifulSoup(render_html('# A\n\n##### Deep\n\n## B','标题',[],[]),'html.parser')
assert [h['id'] for h in ids.select('main [data-native-heading-raw]')] == ['section-0','section-deep-0','section-1']

with tempfile.TemporaryDirectory(dir=ROOT/'work') as destination:
    native = SimpleNamespace(visuals=SimpleNamespace(bundle=lambda _:bundle), images=None)
    target = Path(snapshot(native, {'node_id':'a'*32,'title':title}, task, destination))
    assert len(list(target.glob('visual-*.png'))) == 7
    assert len(BeautifulSoup((target/'report.html').read_text(encoding='utf-8'),'html.parser').select('figure[data-report-visual]')) == 7
    assert '# 一、' in (target/'report.md').read_text(encoding='utf-8')
    assert raw == task['report']
import pymupdf
pdf = pymupdf.open(stream=render_native_pdf(raw,title,task['sources'],visuals=bundle),filetype='pdf')
text = ''.join(page.get_text() for page in pdf)
assert '一、' in text and '1.2.1' in text and '六、' in text
assert sum(len(page.get_images()) for page in pdf) >= 7
print(json.dumps({'passed':['actual24 anchors and TOC','7 inline PNG hashes','13 unchanged tables','title and appendix','idempotence and inline markup','code and technical terms','deep legacy anchors','snapshot HTML/MD/PNG','PDF numbered chapters and images'], 'pages':len(pdf)},ensure_ascii=False))

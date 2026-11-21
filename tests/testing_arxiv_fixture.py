"""Inspect the leader's recorded response, not application/live acceptance."""
import hashlib
import html
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
path=ROOT/'reports/leader-arxiv-probe.xml'
raw=path.read_bytes()
feed=ET.fromstring(raw)
ns={'a':'http://www.w3.org/2005/Atom'}
entries=[]
for node in feed.findall('a:entry',ns):
    text=lambda tag: node.findtext('a:'+tag,default='',namespaces=ns)
    identifier=text('id').rsplit('/',1)[-1]
    assert re.fullmatch(r'\d{4}\.\d{4,5}v\d+',identifier),identifier
    for key in ('published','updated'):
        assert datetime.fromisoformat(text(key).replace('Z','+00:00')).tzinfo
    assert text('summary') and text('title')
    entries.append(dict(original_id=identifier,published_at=text('published'),updated_at=text('updated'),read_depth='abstract',full_text_read=False))
assert len(entries)==2
record=dict(evidence_type='recorded_fixture_inspection',source='reports/leader-arxiv-probe.xml',sha256=hashlib.sha256(raw).hexdigest(),inspected_at=datetime.now(timezone.utc).isoformat(),feed_updated=feed.findtext('a:updated',namespaces=ns),entries=entries,application_tests_executed=0,remote_calls=0,verdict='fixture fields verified; application integration pending')
(ROOT/'reports/testing-004-arxiv-fixture.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
doc='<!doctype html><html lang="zh"><meta charset="utf-8"><title>Testing 004 arXiv录制样本</title><style>body{font:16px/1.7 system-ui;margin:32px}pre{white-space:pre-wrap}</style><h1>arXiv录制样本检查</h1><p>此响应来自leader此前单次API探测；本轮没有网络调用，也没有运行应用arXiv适配器。不能计入应用live通过次数。</p><p>复现：.venv/Scripts/python.exe tests/testing_arxiv_fixture.py。预期：2条有效带版本论文ID，published/updated有时区，标题摘要非空。实际：全部符合。无已复现产品缺陷。</p><pre>'+html.escape(json.dumps(record,ensure_ascii=False,indent=2))+'</pre><h2>适配验收边界</h2><p>保留论文版本号与原链接；entry published是发表时间，feed updated是响应级时间，不得互换。fetched_at须在实际请求完成后另记。当前仅取得摘要，不能标全文或PDF已读。适配器交付后将录制XML注入实际解析入口验证映射、空结果与异常结构；之后另做一次明确限额的应用端到端真实调用。</p></html>'
(ROOT/'reports/testing-004.html').write_text(doc,encoding='utf-8')
status_path=ROOT/'coordination/testing-status.json'
status=json.loads(status_path.read_text(encoding='utf-8-sig'))
status['arxiv_fixture_check']=record
status['latest_supplement']='reports/testing-004.html'
status_path.write_text(json.dumps(status,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(record,ensure_ascii=False,indent=2))

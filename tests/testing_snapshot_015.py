"""Snapshot regression, retaining reports 009/011/012/013 unchanged."""
import hashlib,html,io,json,unittest
from datetime import datetime,timezone
from pathlib import Path
from testing_evidence_011 import EvidenceTests,task,materialize
from testing_supplement_012 import Supplement
from testing_launcher_013 import LauncherTests
from testing_isolation_009 import Isolation
ROOT=Path(__file__).resolve().parents[1]

class ExtractionSemantics(unittest.TestCase):
    def test_extraction_changes_hash_without_rewriting_file_sha(self):
        data=materialize(task());doc=data['documents'][0];original_sha=doc['sha256'];old_hash=doc['content_hash']
        doc['segments']=[{'page':1,'text':'A different extraction of the same file'}]
        doc['description']=doc['segments'][0]['text'];materialize(data)
        self.assertEqual(doc['sha256'],original_sha)
        self.assertNotEqual(doc['content_hash'],old_hash)
    def test_truncated_line_locator_matches_quote_length(self):
        data=task();doc=data['documents'][1];text='row\n'*500
        doc['segments']=[{'line_start':10,'line_end':509,'text':text}];doc['description']=text
        materialize(data)
        entries=[e for e in data['evidence'] if e['document_id']==doc['document_id'] and e['locator'].get('line_start')==10]
        self.assertTrue(entries)
        for e in entries:
            self.assertLessEqual(len(e['quote']),1200)
            self.assertEqual(e['locator']['line_end'],10+len(e['quote'].splitlines())-1)
            self.assertEqual(e['quote'],text[e['locator']['start']:e['locator']['end']])

if __name__=='__main__':
    paths=list((ROOT/'research_service').glob('*.py'))
    before={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    results=[];logs=[]
    for label,klass in [('011 evidence',EvidenceTests),('hash and truncated locator semantics',ExtractionSemantics),('012 supplemental budget',Supplement),('013 launcher',LauncherTests),('009 source isolation',Isolation)]:
        stream=io.StringIO();r=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(klass))
        results.append({'suite':label,'run':r.testsRun,'failures':len(r.failures),'errors':len(r.errors),'skipped':len(r.skipped)})
        logs.append({'suite':label,'execution':stream.getvalue()})
    after={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'research_service').glob('*.py')}
    data=dict(role='testing',iteration=15,updated_at=datetime.now(timezone.utc).isoformat(),state='current_snapshot_regression',stability_author_declared=False,source_hashes_before=before,source_hashes_after=after,source_stable_during_run=before==after,suites=results,total_run=sum(r['run'] for r in results),total_failures=sum(r['failures']+r['errors'] for r in results),report='reports/testing-015.html',prior_reports_retained=['reports/testing-009.html','reports/testing-011.html','reports/testing-012.html','reports/testing-013.html'],real_network_calls=0,real_model_calls=0,release_verdict='not_ready',scope_notes=['current disk snapshot only, not author-stable release','source sha256 is original bytes; content_hash describes normalized extracted data including segments','page/line tests evaluated independently of content hash','Bilibili raw-field module not tested and not a blocker for these suites'])
    evidence={'result':data,'executions':logs}
    (ROOT/'reports/testing-015-evidence.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
    doc='<!doctype html><html lang="zh"><meta charset="utf-8"><title>Testing 015 Snapshot regressions</title><style>body{font:15px/1.7 system-ui;margin:32px}pre{white-space:pre-wrap}</style><h1>当前源码快照：证据、补搜、启动器与来源隔离回归</h1><p>复现：.venv/Scripts/python.exe tests/testing_snapshot_015.py。实际模块/临时SQLite，网络和进程创建边界使用替身。009/011/012/013历史报告不覆盖。没有编码稳定发布信号，本结论仅针对记录的源码快照。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre><h2>独立判定与语义</h2><p>content_hash按当前实现是规范化提取资料哈希，原文件sha256单独保留；同一文件不同提取结果可有不同content_hash，不能据此判定原文件摘要错误。页引用、行引用、截断行末均有独立断言，不因哈希通过自动关闭。专利本轮1次预算应完全不启动需要2次HTTP的操作。launcher面对404占用不启动替代进程；旧服务活动任务不被误杀。</p>'
    for entry in logs:doc+='<h2>'+html.escape(entry['suite'])+'</h2><pre>'+html.escape(entry['execution'])+'</pre>'
    doc+='<p>失败项保留open，全部通过仅表示本次回归关闭对应可复现问题；不覆盖UI端到端、真实平台、真实模型或最终插件安装发布。</p></html>'
    (ROOT/'reports/testing-015.html').write_text(doc,encoding='utf-8')
    (ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in data.items() if not k.startswith('source_hashes')},ensure_ascii=False,indent=2))
    for entry in logs:
        if 'FAILED' in entry['execution']:print(entry['execution'])

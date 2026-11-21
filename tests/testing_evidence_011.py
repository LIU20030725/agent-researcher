import copy,hashlib,html,io,json,sys,tempfile,unittest
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from research_service.evidence import materialize
from research_service.storage import Store
from research_service.service import ResearchService
from research_service.models import ResearchBrief,Revision

def local(identifier,text,segments):
    digest=hashlib.sha256(text.encode()).hexdigest()
    return dict(document_id='local:'+identifier,original_id=digest,sha256=digest,platform='local',url='local://'+digest,title=identifier,description=text,read_depth='full_text',raw=None,segments=segments)
def task():
    return dict(documents=[local('a','PAGE_ONE\nPAGE_TWO',[{'page':1,'text':'PAGE_ONE'},{'page':2,'text':'PAGE_TWO'}]),local('b','line four\nline five',[{'line_start':4,'line_end':5,'text':'line four\nline five'}])],brief={'hard_conditions':['local deployment'],'exclusions':[]},revision_id=1)

class EvidenceTests(unittest.TestCase):
    def test_different_local_contents_have_distinct_hashes(self):
        data=materialize(task())
        self.assertEqual(len({d['content_hash'] for d in data['documents']}),2)
    def test_repeat_materialization_stable(self):
        data=materialize(task());before=copy.deepcopy(data)
        materialize(data);self.assertEqual(data,before)
    def test_source_sha256_preserved(self):
        data=task();hashes=[d['sha256'] for d in data['documents']]
        materialize(data);self.assertEqual([d['sha256'] for d in data['documents']],hashes)
    def test_changed_content_changes_hash(self):
        data=materialize(task());before=data['documents'][0]['content_hash']
        data['documents'][0]['description']='CHANGED';data['documents'][0]['segments']=[{'page':1,'text':'CHANGED'}]
        materialize(data);self.assertNotEqual(data['documents'][0]['content_hash'],before)
    def test_page_quotes_resolve_to_matching_segment(self):
        data=materialize(task());evidence=[e for e in data['evidence'] if e['document_id']=='local:a']
        for page,text in [(1,'PAGE_ONE'),(2,'PAGE_TWO')]:
            matches=[e for e in evidence if e['locator'].get('page')==page]
            self.assertTrue(matches,f'Missing page {page} evidence')
            for e in matches:self.assertIn(e['quote'],text)
    def test_line_quotes_resolve_to_matching_segment(self):
        data=materialize(task());evidence=[e for e in data['evidence'] if e['document_id']=='local:b']
        matches=[e for e in evidence if e['locator'].get('line_start')==4 and e['locator'].get('line_end')==5]
        self.assertTrue(matches,'Missing line-range evidence')
        for e in matches:self.assertIn(e['quote'],'line four\nline five')
    def test_revision_keeps_content_hash_and_source_sha(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=Store(str(Path(tmp)/'db.sqlite'))
            try:
                t=store.create(ResearchBrief(query='fixture').model_dump());t.update(documents=task()['documents'],status='completed')
                materialize(t);store.save(t)
                before=[(d['content_hash'],d['sha256'],d['evidence_ids']) for d in t['documents']]
                revised=ResearchService(store).revise(t['task_id'],Revision(hard_conditions=['offline']))
                self.assertEqual([(d['content_hash'],d['sha256'],d['evidence_ids']) for d in revised['documents']],before)
                self.assertEqual(revised['revision_id'],2)
            finally:store.db.close()

if __name__=='__main__':
    paths=[ROOT/'research_service/evidence.py',ROOT/'research_service/service.py']
    before={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    stream=io.StringIO();r=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(EvidenceTests))
    after={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    data=dict(role='testing',iteration=11,updated_at=datetime.now(timezone.utc).isoformat(),run=r.testsRun,failures=len(r.failures)+len(r.errors),source_hashes_before=before,source_hashes_after=after,source_stable=before==after,report='reports/testing-011.html',remote_calls=0,real_user_files_read=0,release_verdict='not_ready')
    (ROOT/'reports/testing-011-evidence.json').write_text(json.dumps({'result':data,'unittest':stream.getvalue(),'materialized_sample':materialize(task())},ensure_ascii=False,indent=2),encoding='utf-8')
    doc='<!doctype html><html lang="zh"><meta charset="utf-8"><title>Testing 011</title><style>body{font:15px/1.7 system-ui;margin:32px}pre{white-space:pre-wrap}</style><h1>本地内容哈希与引用回归</h1><p>复现：.venv/Scripts/python.exe tests/testing_evidence_011.py。纯合成资料；实际materialize、ResearchService.revise和临时SQLite。预期不同内容不同哈希、内容更新哈希变化、重复与条件修订保持证据稳定、原sha256不变、页/行定位指向相应片段。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre><pre>'+html.escape(stream.getvalue())+'</pre><p>失败项P1 open；此轮不是UI点击定位或模型语义证据验证。样本与实际物化结果见testing-011-evidence.json。没有真实用户文件读取或应用源码修改。</p></html>'
    (ROOT/'reports/testing-011.html').write_text(doc,encoding='utf-8')
    (ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(data,ensure_ascii=False,indent=2));print(stream.getvalue())

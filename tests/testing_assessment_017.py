import copy,hashlib,html,io,json,sys,unittest
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from research_service.assessment import build_assessment_messages,validate_assessment_output,unknown_assessments,AssessmentInputError,MAX_OUTPUT_BYTES

def fixtures():
    brief={'hard_conditions':['local deployment','license known']}
    docs=[{'document_id':key,'platform':'local','read_depth':'full_text','description':'Runs locally. License MIT.','segments':[{'page':1,'text':'Runs locally. License MIT.'}]} for key in ('d1','d2')]
    refs=[{'evidence_id':'e'+str(i+1),'document_id':doc['document_id'],'quote':doc['description'],'locator':{'field':'description','start':0,'end':len(doc['description'])},'read_depth':'full_text'} for i,doc in enumerate(docs)]
    output={'schema_version':1,'assessments':[{'document_id':doc['document_id'],'conditions':[{'condition_id':f'c{i:03d}','status':'supported','reason':'Fixture citation only','evidence_ids':[refs[j]['evidence_id']]} for i in range(2)]} for j,doc in enumerate(docs)]}
    return brief,docs,refs,output

class AssessmentTests(unittest.TestCase):
    def setUp(self):self.brief,self.docs,self.refs,self.output=fixtures()
    def validate(self,output=None,**kw):
        return validate_assessment_output(json.dumps(self.output if output is None else output),self.brief,self.docs,self.refs,**kw)
    def cells(self,result):return [c for row in result['assessments'] for c in row['conditions']]
    def test_full_matrix_valid_but_not_fact_verified(self):
        result=self.validate();self.assertTrue(result['coverage_complete']);self.assertEqual(result['accepted_cells'],4)
        self.assertFalse(result['fact_verified']);self.assertTrue(all(not c['fact_verified'] for c in self.cells(result)))
    def test_missing_rows_and_conditions_retained_unknown(self):
        self.output['assessments']=self.output['assessments'][:1];self.output['assessments'][0]['conditions']=[]
        result=self.validate();self.assertEqual(len(self.cells(result)),4);self.assertTrue(all(c['status']=='unknown' for c in self.cells(result)))
    def test_forged_and_cross_document_ids_rejected(self):
        for identity in ('madeup','e2'):
            self.output['assessments'][0]['conditions'][0]['evidence_ids']=[identity]
            result=self.validate();self.assertEqual(result['assessments'][0]['conditions'][0]['status'],'unknown')
    def test_bad_quote_offset_and_depth_rejected(self):
        for change in ({'quote':'invented'},{'locator':{'field':'description','start':1,'end':26}},{'read_depth':'metadata'}):
            _,_,refs,_=fixtures();refs[0].update(change)
            result=validate_assessment_output(json.dumps(self.output),self.brief,self.docs,refs)
            self.assertEqual(result['assessments'][0]['conditions'][0]['status'],'unknown')
    def test_video_metadata_cannot_support_content(self):
        self.docs[0].update(platform='bilibili',read_depth='description');self.refs[0]['read_depth']='description'
        result=self.validate();self.assertEqual(result['assessments'][0]['conditions'][0]['status'],'unknown')
    def test_patent_abstract_cannot_support_claims(self):
        self.docs[0].update(platform='patents',read_depth='abstract');self.refs[0]['read_depth']='abstract'
        result=self.validate(condition_requirements={'c000':'patent_claims'})
        self.assertEqual(result['assessments'][0]['conditions'][0]['status'],'unknown')
    def test_model_cannot_downgrade_required_basis(self):
        self.output['assessments'][0]['conditions'][0]['required_basis']='source_statement'
        result=self.validate();cell=result['assessments'][0]['conditions'][0]
        self.assertEqual(cell['status'],'unknown');self.assertEqual(cell['required_basis'],'content')
    def test_invalid_and_oversized_json_keeps_full_matrix(self):
        for text in ('{','```json\n{}\n```','{"schema_version":1,"schema_version":1,"assessments":[]}','{"schema_version":NaN,"assessments":[]}','x'*(MAX_OUTPUT_BYTES+1),'['*2000):
            result=validate_assessment_output(text,self.brief,self.docs,self.refs)
            self.assertEqual(len(self.cells(result)),4);self.assertTrue(all(c['status']=='unknown' for c in self.cells(result)))
    def test_duplicate_rows_fail_closed(self):
        self.output['assessments'].append(copy.deepcopy(self.output['assessments'][0]))
        result=self.validate();self.assertFalse(result['coverage_complete'])
        self.assertTrue(all(c['status']=='unknown' for c in result['assessments'][0]['conditions']))
    def test_oversized_reason_rejected(self):
        self.output['assessments'][0]['conditions'][0]['reason']='x'*801
        self.assertEqual(self.validate()['assessments'][0]['conditions'][0]['status'],'unknown')
    def test_input_not_mutated_and_prompt_data_has_two_roles(self):
        before=copy.deepcopy((self.brief,self.docs,self.refs));messages=build_assessment_messages(self.brief,self.docs,self.refs)
        self.validate();self.assertEqual((self.brief,self.docs,self.refs),before)
        self.assertEqual([m['role'] for m in messages],['system','user']);json.loads(messages[1]['content'])
    def test_input_limits_do_not_silently_drop_conditions(self):
        with self.assertRaises(AssessmentInputError):build_assessment_messages({'hard_conditions':['x']*31},self.docs,self.refs)
    def test_legal_conclusion_always_unknown(self):
        result=self.validate(condition_requirements={'c000':'legal_conclusion'})
        self.assertTrue(all(row['conditions'][0]['status']=='unknown' for row in result['assessments']))
    def test_no_model_fallback_complete_unknown(self):
        result=unknown_assessments(self.brief,self.docs,self.refs)
        self.assertEqual(len(self.cells(result)),4);self.assertTrue(all(c['status']=='unknown' for c in self.cells(result)))
    def test_forged_page_locator_rejected(self):
        self.refs[0]['locator'].update(field='segments[0].text',page=99)
        result=self.validate()
        self.assertEqual(result['assessments'][0]['conditions'][0]['status'],'unknown','Quote matches page 1 segment but locator falsely claims page 99')

if __name__=='__main__':
    source=ROOT/'research_service/assessment.py';before=hashlib.sha256(source.read_bytes()).hexdigest()
    stream=io.StringIO();r=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(AssessmentTests));after=hashlib.sha256(source.read_bytes()).hexdigest()
    data=dict(role='testing',iteration=17,updated_at=datetime.now(timezone.utc).isoformat(),run=r.testsRun,failures=len(r.failures)+len(r.errors),source_hash_before=before,source_hash_after=after,source_stable=before==after,report='reports/testing-017.html',network_calls=0,model_calls=0,release_verdict='not_ready',limits=['pure validation only; worker budget/error fallback integration not tested','valid schema/provenance is not verified semantic truth'])
    (ROOT/'reports/testing-017-evidence.json').write_text(json.dumps({'result':data,'unittest':stream.getvalue()},ensure_ascii=False,indent=2),encoding='utf-8')
    doc='<!doctype html><html lang="zh"><meta charset="utf-8"><title>Testing 017</title><style>body{font:15px/1.7 system-ui;margin:32px}pre{white-space:pre-wrap}</style><h1>条件矩阵与证据校验独立测试</h1><p>复现：.venv/Scripts/python.exe tests/testing_assessment_017.py。实际纯函数模块，合成资料/模型JSON，没有模型或网络。覆盖完整矩阵、缺失/重复、伪造/跨文档引用、quote/offset/read_depth、视频简介、专利摘要、法律结论、模型降级依据、无效/超长JSON、输入不变及unknown回退。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre><pre>'+html.escape(stream.getvalue())+'</pre><p>页引用伪造测试是防御性输入校验：当前可信materialize会生成正确页码，但若上游证据对象页码被污染，验证器应拒绝。失败不代表模型可直接修改只含evidence_ids的输出中的页码，也不证明当前UI存在该攻击路径；若此断言失败，记录P2防御缺口open。worker预算与失败回退待集成后另验，不能用此纯函数测试替代。</p></html>'
    (ROOT/'reports/testing-017.html').write_text(doc,encoding='utf-8');(ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(data,ensure_ascii=False,indent=2));print(stream.getvalue())

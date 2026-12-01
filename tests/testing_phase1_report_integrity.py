"""Fixed report labels and cross-language chapter evidence; real GPTR, offline."""
import asyncio,hashlib,html,json,sys,traceback
from unittest.mock import patch
import testing_phase1_worker as f
from research_service.native_worker import localize_report_framework
from offline_transport_guard import deny_external_network
ROOT=f.ROOT;ctx=f.ctx;checks=[];network=[];captured={};trace=[]
ABSTRACT='In this paper, to address the sensitivity and durability trade-off of Vision-based Tactile Sensor (VTSs), we introduce a hyper-sensitive and high-fidelity VTS called HySenSe. We demonstrate that by solely changing one step during the fabrication of the gel layer of the GelSight sensor (as the most well-known VTS), we can substantially improve its sensitivity and durability. Our experimental results clearly demonstrate the outperformance of the HySenSe compared with a similar GelSight sensor in detecting textural details of various objects under identical experimental conditions and low interaction forces (<= 1.5 N).'
A='https://arxiv.org/abs/2211.04571';B='https://example.org/engineering'
def profile(frame,event,arg):
    if event=='call' and frame.f_code.co_name=='shared_evidence':
        researcher=frame.f_locals['self']
        if researcher.query=='工程耐久与应用限制':captured['second_original_context']=str(researcher.context)
    if event=='call' and frame.f_code.co_name in ('select_context','keyword_context','rank_pages') and 'gpt_researcher' in frame.f_code.co_filename:
        trace.append(frame.f_code.co_name)
class Client(f.Client):
    async def complete(self,model,prompt,search=False):
        stage = 'search' if search else 'source_translation' if prompt.startswith('Convert this research question') else 'model'
        captured.setdefault('calls',[]).append(stage)
        if search:
            ctx['searches'].append(prompt)
            return {'sources':[{'url':A if '凝胶制造优化' in prompt else B,'title':'HySenSe tactile sensor' if '凝胶制造优化' in prompt else 'Engineering reliability','snippet':'fixture metadata'}]}
        if 'Construct a list of subtopics' in prompt:return json.dumps({'subtopics':[{'task':'凝胶制造优化'},{'task':'工程耐久与应用限制'}]})
        if 'construct a detailed report on the subtopic:' in prompt:
            captured.setdefault('chapters',[]).append(prompt)
            return '## 章节'+str(len(captured['chapters']))+'\n摘要支持定性改善，未提供定量耐久寿命。[HySenSe]('+A+')'
        if 'Write the conclusion:' in prompt:
            captured['conclusion']=prompt
            return '## Conclusion\n摘要支持定性改善，定量寿命仍不明确。[HySenSe]('+A+')'
        return await super().complete(model,prompt,search)
class Web:
    async def fetch(self,url,query):
        ctx['read_urls'].append(url);ctx['successful_urls'].append(url)
        return {'url':url,'title':'HySenSe: A Hyper-Sensitive and High-Fidelity Vision-Based Tactile Sensor' if url==A else 'Engineering reliability','platform':'web','read_depth':'abstract','content':ABSTRACT if url==A else 'Engineering note: assembly dimensions and integration interface only. No material wear measurements are given.'}
class ArxivNoHits:
    async def request(self, params):
        return []
def labels():
    text='## Table of Contents\r\n## Conclusion\r\n## References\r\n'
    assert localize_report_framework(text,'chinese')=='## 目录\r\n## 结论\r\n## 参考文献\r\n'
    assert localize_report_framework(text,'english')==text
    preserved='# Conclusion\n### References\n## Conclusion of experiment\n> ## Conclusion\n    ## References\n[References](https://example.org/References)\nSource title: Conclusion\n'
    assert localize_report_framework(preserved,'chinese')==preserved
    fence='````markdown\n## Conclusion\n```\n## References\n````\n## Conclusion\n~~~\n## References\n~~~\n'
    assert localize_report_framework(fence,'chinese')==fence.replace('````\n## Conclusion\n','````\n## 结论\n')
    unclosed='~~~\n## Conclusion\n## References\n'
    assert localize_report_framework(unclosed,'chinese')==unclosed
    checks.append({'name':'framework_labels','status':'pass','variants':['chinese','english','CRLF','source_originals','nested_long_fence','unclosed_fence','indented_and_quoted']})
async def cross_evidence():
    ctx.clear();ctx.update(mode='detailed',prompts=[],searches=[],read_urls=[],successful_urls=[],arxiv=[],unhandled=[],events=[])
    # Platform isolation requires explicit arXiv selection for the known arXiv
    # URL returned by the general web fixture. The arXiv search itself has no hits.
    plan={'query':'机器人触觉器件技术调研','outline':['技术方案','工程限制'],'sources':['web','arxiv'],'report_type':'detailed_report','language':'chinese'}
    def event(name,**fields):ctx['events'].append({'event':name,**fields})
    result=await f.execute({'plan':plan,'model':'fixture-model'},event,client_factory=Client,web_factory=Web,arxiv_factory=ArxivNoHits)
    assert ABSTRACT not in captured['second_original_context'],'fixture not dispersed: local B already held A'
    assert len(captured['chapters'])==2
    assert ABSTRACT in captured['chapters'][1] and ABSTRACT in captured['conclusion']
    assert 'abstract' in captured['chapters'][1] and A in captured['conclusion']
    assert 'Never fill missing comparison evidence with model memory' in captured['chapters'][1]
    assert '## 结论' in result['report'] and '## 参考文献' in result['report'] and '## Conclusion' not in result['report']
    shared=[e for e in ctx['events'] if e['event']=='shared_evidence_selected']
    assert len(shared)==3 and all(e['selected_sources']==2 for e in shared),shared
    assert trace and not ctx['unhandled']
    # Agent + initial planning + subtopics + intro + two planning/draft/write
    # sequences + conclusion = 11 existing native model stages, no new reviewer.
    assert captured['calls'].count('model')==11,captured['calls']
    checks.append({'name':'cross_language_distributed_evidence','status':'pass','later_local_context_lacked_hysense':True,'later_prompt_and_conclusion_contain_exact_007_abstract':True,'source_scope':'abstract','shared_events':shared,'native_selection_calls':len(trace),'fixture_model_calls':captured['calls'].count('model'),'fixture_search_calls':captured['calls'].count('search'),'limitation':'Prompts preserve original qualitative claim and abstract scope; fixture prose is not live-model semantic validation.'})
async def main():
    for name,fn in [('framework_labels',None),('cross_language_distributed_evidence',cross_evidence)]:
        try:
            if fn:await asyncio.wait_for(fn(),20)
            else:labels()
        except BaseException as e:checks.append({'name':name,'status':'fail','error':str(e),'traceback':traceback.format_exc()[-4000:]})
with deny_external_network(network),patch('asyncio.create_subprocess_exec',side_effect=AssertionError('process forbidden')):
    sys.setprofile(profile)
    try:asyncio.run(main())
    finally:sys.setprofile(None)
result={'scope':'actual GPTR detailed report and original keyword selection with external fixtures; no live quality claim','checks':checks,'network_attempts':network,'source_sha256':hashlib.sha256((ROOT/'research_service/native_worker.py').read_bytes()).hexdigest()}
out=ROOT/'reports/testing-phase1-report-integrity'
out.with_suffix('.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
out.with_suffix('.html').write_text('<!doctype html><meta charset="utf-8"><h1>Report framework and distributed evidence</h1><pre>'+html.escape(json.dumps(result,ensure_ascii=False,indent=2))+'</pre>',encoding='utf-8')
print(json.dumps(result,ensure_ascii=False));sys.exit(int(bool(network) or any(c['status']=='fail' for c in checks)))

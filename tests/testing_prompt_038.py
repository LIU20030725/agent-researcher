import asyncio,copy,hashlib,html,json,os,subprocess,sys,tempfile
from pathlib import Path
from unittest.mock import patch
import testing_worker_020 as base
import testing_worker_025 as resume_test
from research_service.gptr import safe_source_payload
ROOT=base.ROOT
def run(d,kind,tone,budget):
    d.mkdir();task=base.make_task();task['brief'].update(query='QUERY_SENTINEL fixture research',hard_conditions=['CONDITION_SENTINEL'],outline=['OUTLINE_SENTINEL'],report_type=kind,tone=tone,max_results=1,query_domains=['example.com'])
    task['documents'][1]=dict(document_id='web:one',platform='web',read_depth='snippet',title='fixture research web',url='https://sub.example.com/a',description='WEB_CONTEXT_SENTINEL fixture research')
    path=d/('a'*32+'-1.jsonl');capture=d/'capture.jsonl';audit=d/'audit.jsonl';payload=safe_source_payload(task);payload.update(model={**base.CONFIG,'max_model_calls':budget},ledger_path=str(path))
    env={k:v for k,v in os.environ.items() if k.upper() in ('PATH','SYSTEMROOT','WINDIR','TEMP','TMP')};env.update(PYTHONPATH=str(ROOT/'tests/prompt_worker_harness'),PYTHONIOENCODING='utf-8',RESEARCH_WORKER_KEY='TEST_ONLY',TEST_LEDGER=str(path),TEST_AUDIT=str(audit),TEST_MODE='success',TEST_CAPTURE=str(capture))
    p=subprocess.run([sys.executable,'-m','research_service.gptr_worker'],cwd=ROOT,input=json.dumps(payload).encode(),capture_output=True,env=env,timeout=60)
    result=json.loads(p.stdout);calls=[json.loads(x) for x in capture.read_text(encoding='utf-8').splitlines()] if capture.exists() else []
    report_calls=[c for c in calls if c['native_prompts'] and not any('You assess research hard conditions' in m.get('content','') for m in c['messages'])]
    base.check(kind+tone+' final report dispatched',len(report_calls)==1,{'all_calls':len(calls),'report_calls':len(report_calls),'ok':result.get('ok')})
    if report_calls:
        c=report_calls[0];text=json.dumps(c['messages'],ensure_ascii=False);native=c['native_prompts'][-1]
        expected='generate_resource_report_prompt' if kind=='resource_report' else 'generate_report_prompt'
        base.check(kind+tone+' original native template preserved',native['function']==expected and any(native['text']==m.get('content') for m in c['messages']),{'function':native['function'],'file':native['file']})
        markers=['QUERY_SENTINEL','CONDITION_SENTINEL','OUTLINE_SENTINEL',tone,'Cite original source URLs','Video metadata is not transcript evidence','abstracts are not patent claims or full papers','Mark each unsupported hard condition unknown','WEB_CONTEXT_SENTINEL','CLAIM_SENTINEL']
        base.check(kind+tone+' requirements tone evidence and both sources in FINAL request',all(s in text for s in markers),{'missing':[s for s in markers if s not in text]})
    coverage=result.get('retrieval_coverage',{});selected={i for r in coverage.get('runs',[]) for i in r.get('selected_ids',[])}
    base.check(kind+tone+' per-source1 does not truncate global2',selected=={'patent:one','web:one'} and coverage.get('global_candidate_limit')==2 and coverage.get('per_source_collection_limit')==1,coverage)
    base.check(kind+tone+' budget unchanged',len(calls)==min(3,budget) and (budget!=2 or result.get('assessment_run',{}).get('status')=='skipped_budget'),{'dispatches':len(calls),'budget':budget,'assessment_status':result.get('assessment_run',{}).get('status')})
    return {'kind':kind,'tone':tone,'budget':budget,'result':result,'captured_calls':calls}
if __name__=='__main__':
    paths=list((ROOT/'research_service').glob('*.py'))+[ROOT/'upstream/gpt_researcher/prompts.py',ROOT/'upstream/gpt_researcher/actions/report_generation.py'];before={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    details=[]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        d=Path(td)
        for i,(kind,tone,budget) in enumerate([('research_report','Objective',4),('resource_report','Analytical',4),('resource_report','Formal',2)]):details.append(run(d/str(i),kind,tone,budget))
        (d/'resume').mkdir();details.append(asyncio.run(resume_test.resume(d/'resume')))
    after={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    data=dict(role='testing',iteration=38,records=base.records,source_stable=before==after,hashes_before=before,hashes_after=after,report='reports/testing-038.html',release_verdict='not_ready',limits=['Actual GPTR subprocess and final mocked model HTTP; native prompt functions observed via profiler, never replaced','Both sources present in final request proves visibility only, not semantic correctness','No UI end-to-end in this round; application modules and runtime prompt paths captured','Child socket/DNS hard deny inherited; no real model or source'])
    (ROOT/'reports/testing-038-evidence.json').write_text(json.dumps(dict(result=data,details=details),ensure_ascii=False,indent=2),encoding='utf-8')
    (ROOT/'reports/testing-038.html').write_text('<!doctype html><meta charset="utf-8"><h1>030设计执行：真实原生prompt与Tone</h1><p>复现：.venv/Scripts/python.exe tests/testing_prompt_038.py。预期真实最终模型请求完整保留原生模板，需求/语气/证据约束同时存在，预算不增，仅评估报告不变。失败open；所有捕获仅合成数据。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre>',encoding='utf-8')
    (ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(data['records'],ensure_ascii=False,indent=2));print('stable',before==after)


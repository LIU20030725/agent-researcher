import copy,hashlib,html,json,os,subprocess,sys,time,uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from research_service.models import ResearchBrief
from research_service.evidence import materialize
from research_service import gptr
from research_service.storage import Store
from research_service.bilibili import SourceError
records=[]
def check(name,ok,actual=None):records.append(dict(name=name,status='pass' if ok else 'fail',actual=actual))
def lines(path):return [json.loads(s) for s in path.read_text(encoding='utf-8').splitlines()] if path.exists() else []
task=dict(task_id='f'*32,revision_id=1,brief=ResearchBrief(query='离线模拟/验收夹具 Deep fixture research',report_type='deep',hard_conditions=['evidence required']).model_dump(),documents=[dict(document_id='source-one',platform='web',url='https://example.com/offline-source',title='fixture research',description='SOURCE_PRIVATE_SENTINEL synthetic public evidence '*30,read_depth='page_text')],evidence=[],revisions=[],gaps=[],report='',source_runs=[],calls_reserved=0,status='running',model_run={'status':'running'})
materialize(task)
def case(base,mode,cap=10,bytecap=250000):
    d=base/mode;d.mkdir();ledger=d/(task['task_id']+'-1.jsonl');payload=gptr.safe_source_payload(task);payload.update(source_task_id=task['task_id'],source_revision_id=1,ledger_path=str(ledger),model=dict(base_url='https://model.test.invalid/v1',model='fixture-only-model',max_model_calls=cap,max_output_tokens=512,max_total_input_bytes=bytecap))
    env={k:v for k,v in os.environ.items() if k.upper() in ('PATH','SYSTEMROOT','WINDIR','TEMP','TMP')};env.update(PYTHONPATH=str(ROOT/'tests/deep_worker_harness'),PYTHONIOENCODING='utf-8',RESEARCH_WORKER_KEY='TEST_ONLY',TEST_DIR=str(d),TEST_LEDGER=str(ledger),TEST_MODE=mode)
    p=subprocess.Popen([sys.executable,'-m','research_service.gptr_worker'],cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env)
    if mode=='kill':
        p.stdin.write(json.dumps(payload).encode());p.stdin.close();p.stdin=None;deadline=time.monotonic()+65
        while time.monotonic()<deadline and p.poll() is None:
            if len(lines(d/'calls.jsonl'))==10:break
            time.sleep(.05)
        p.kill();out,err=p.communicate(timeout=10);result={'ok':False,'killed':True}
    else:out,err=p.communicate(json.dumps(payload).encode(),timeout=90);result=json.loads(out)
    calls=lines(d/'calls.jsonl');trace=lines(d/'trace.jsonl');tasklog=lines(d/'tasks.jsonl');(d/'result.json').write_text(json.dumps(result,ensure_ascii=False),encoding='utf-8');(d/'stderr.txt').write_bytes(err)
    journal=lines(ledger);latest={r['index']:r for r in journal};full=ledger.with_suffix('.report.json').exists();draft=json.loads(ledger.with_suffix('.draft.json').read_text(encoding='utf-8')) if ledger.with_suffix('.draft.json').exists() else None
    check(mode+' no network embedding or diagnostic leaks',not (d/'forbidden.jsonl').exists() and b'PRIVATE_' not in err,{'calls':len(calls),'stderr_bytes':len(err)})
    if mode!='kill':check(mode+' no pending branch at return',bool(tasklog) and tasklog[-1]['pending']==0,tasklog[-1] if tasklog else None)
    if mode=='success':
        check('original recursion2/1 then1/2 and4 researchers',{(r['depth'],r['breadth']) for r in trace if r['function']=='deep_research'}=={(2,1),(1,2)} and sum(r['function']=='__init__' and r['file'].endswith('/agent.py') for r in trace)==4)
        check('original parsers and Deep final prompt actually called',all(any(r['function']==n for r in trace) for n in ['_handle_deep_research','run','parse_search_queries_response','parse_follow_up_questions_response','parse_research_results_response','generate_deep_research_prompt']))
        check('10 shared calls complete final report assessment skipped',result.get('ok') is True and len(calls)==len(latest)==10 and full and result.get('assessment_run',{}).get('status')=='skipped_budget',{'stages':[c['record']['stage_id'] for c in calls]})
        final=json.dumps(calls[-1]['messages']);check('final request contains all leaf observations and no fake user confirmation',all(x in final for x in ['OBSERVATION_root/q1/q1','OBSERVATION_root/q1/q2','SOURCE_PRIVATE_SENTINEL','not user confirmations']))
    elif mode=='budget9':check('budget9 preflight zero dispatch',not calls and result.get('execution_status')=='budget_insufficient' and not full,result)
    elif mode=='bytes':check('bytes zero dispatch',not calls and not result.get('ok'))
    elif mode=='mixed':
        final=json.dumps(calls[-1]['messages']) if calls else ''
        check('mixed forged citations omitted and counted without source promotion',result.get('ok') is True and 'PRIVATE_FORGED_SENTINEL' not in final and 'unknown.example' not in final and all(x['omitted_unverified_count']==1 for x in draft['learnings']),{'learnings':draft.get('learnings') if draft else None})
    else:
        expected={'empty':2,'short':5,'duplicate':5,'questions':4,'forged':4,'shape':4,'ordinary':5,'transport':6,'timeout':10,'kill':10}[mode]
        check(mode+' bounded failure no false full report',len(calls)==expected and not result.get('ok') and not full,{'calls':len(calls),'full':full})
        if mode in ('ordinary','transport'):check(mode+' waiting second sibling cancelled before dispatch',tasklog[-1]['cancelled']==['LEAF_1'] and not any(c['record']['node_id']=='root/q1/q2' for c in calls),tasklog[-1])
        if mode in ('timeout','kill'):check(mode+'9 stage draft and10th unknown',draft is not None and len(draft['completed_stages'])==9 and latest[9]['status']=='unknown')
    return dict(mode=mode,directory=str(d),result=result,calls=len(calls),draft=draft)
if __name__=='__main__':
    paths=list((ROOT/'research_service').glob('*.py'))+[ROOT/'upstream/gpt_researcher/skills/deep_research.py'];before={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    base=ROOT/'tests'/('deep-042-'+uuid.uuid4().hex[:8]);base.mkdir()
    args=[('success',),('budget9',9),('empty',),('short',),('duplicate',),('questions',),('forged',),('shape',),('mixed',),('ordinary',),('transport',),('timeout',),('kill',),('bytes',10,100)]
    with ThreadPoolExecutor(max_workers=2) as pool:details=list(pool.map(lambda a:case(base,*a),args))
    killed=next(d for d in details if d['mode']=='kill');kd=Path(killed['directory']);draftfile=kd/(task['task_id']+'-1.draft.json');good=draftfile.read_bytes();value=json.loads(good);journalfile=kd/(task['task_id']+'-1.jsonl');journalgood=journalfile.read_bytes()
    variants=[('schema_version',True),('revision_id',True),('revision_id',2),('task_id','a'*32),('source_hash','wrong'),('config',{'depth':2,'breadth':True,'concurrency':1}),('report_type','detailed_report'),('complete_report',True),('resumable',True),('ledger_indices',[True]),('queries',[]),('completed_stages',value['completed_stages'][1:])]
    malformed=copy.deepcopy(value['queries']);malformed[-1]['parent_id']='root';variants.append(('queries',malformed))
    learned=copy.deepcopy(value['learnings']);learned[0]['entries'][0]['source_url']='https://unknown.example/forged';variants.append(('learnings',learned))
    learned=copy.deepcopy(value['learnings']);learned[0]['entries'][0]['text']=False;variants.append(('learnings',learned));rejected=[]
    with patch.object(gptr,'LEDGERS',kd):
        check('real Deep draft accepted with successful ledger binding',gptr.read_draft_checkpoint(task)==value)
        for key,v in variants:
            draftfile.write_text(json.dumps({**value,key:v}),encoding='utf-8');rejected.append(gptr.read_draft_checkpoint(task) is None)
        for raw in (b'{broken',b'{"schema_version":2,"schema_version":2}',b'x'*2000001):draftfile.write_bytes(raw);rejected.append(gptr.read_draft_checkpoint(task) is None)
        draftfile.write_bytes(good);journalfile.write_bytes(journalgood+b'\n'+json.dumps({'index':8,'status':'unknown'}).encode());rejected.append(gptr.read_draft_checkpoint(task) is None);journalfile.write_bytes(journalgood)
        try:gptr.assessment_resume_report({**task,'revision_id':2},task)
        except SourceError:trusted=False
        else:trusted=True
        check('Deep draft never grants complete report authorization',not trusted)
    check('strict Deep schema tree source hash ledger modes corruption rejected',all(rejected),{'variants':len(rejected)})
    store=Store(str(base/'recovery.sqlite'));store.save(copy.deepcopy(task))
    with patch.object(gptr,'LEDGERS',kd):store.recover()
    recovered=store.get(task['task_id']);store.db.close();check('SQLite recovery retains unknown and display-only Deep draft',recovered.get('stage_draft')==value and recovered['model_run']['status']=='unknown' and recovered['report']=='')
    for name,data in [('testing-042-interrupted-task.json',json.dumps(recovered,ensure_ascii=False,indent=2).encode()),('testing-042-actual-stage-draft.json',good),('testing-042-model-ledger.jsonl',journalgood)]: (ROOT/'reports'/name).write_bytes(data)
    after={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths};data=dict(role='testing',iteration=42,records=records,source_stable=before==after,hashes_before=before,hashes_after=after,artifact_directory=str(base),report='reports/testing-042.html',release_verdict='not_ready',limits=['Actual original Deep recursion/parsers with only model transport mocked; fault mode ordinary injects child conduct error without replacing normal recursion','No real model/source/embedding; synthetic fixture explicitly offline; isolated SQLite only','Local parser repairs allowed; unknown citations fail if no valid learning, mixed unknown citations omitted and counted','No claim of live model truth or quality; Detailed privacy regression separate'])
    (ROOT/'reports/testing-042-evidence.json').write_text(json.dumps(dict(result=data,details=details),ensure_ascii=False,indent=2),encoding='utf-8');(ROOT/'reports/testing-042.html').write_text('<!doctype html><meta charset="utf-8"><h1>真实Deep递归独立验收</h1><p>复现：.venv/Scripts/python.exe tests/testing_deep_042.py。失败open；真实中断阶段夹具来自fake worker，不是手造草稿。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre>',encoding='utf-8');(ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'checks':len(records),'failures':[r for r in records if r['status']!='pass'],'stable':before==after},ensure_ascii=False))

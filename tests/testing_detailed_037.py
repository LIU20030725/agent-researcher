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
def readlines(path):return [json.loads(x) for x in path.read_text(encoding='utf-8').splitlines()] if path.exists() else []
task=dict(task_id='d'*32,revision_id=1,brief=ResearchBrief(query='离线模拟/验收夹具 fixture research Detailed',report_type='detailed_report',hard_conditions=['must have evidence']).model_dump(),documents=[dict(document_id='public-fixture',platform='web',url='https://example.com/fixture',title='fixture research',description='SOURCE_PRIVATE_SENTINEL synthetic public observation. '*30,read_depth='page_text')],evidence=[],revisions=[],gaps=[],report='',source_runs=[],calls_reserved=0,status='running',model_run={'status':'running'})
materialize(task)
def case(base,name,mode='success',cap=7,bytes_limit=200000):
    d=base/name;d.mkdir();ledger=d/(task['task_id']+'-1.jsonl');payload=gptr.safe_source_payload(task);payload.update(source_task_id=task['task_id'],source_revision_id=1,model=dict(base_url='https://model.test.invalid/v1',model='fixture-only-model',max_model_calls=cap,max_output_tokens=512,max_total_input_bytes=bytes_limit),ledger_path=str(ledger))
    env={k:v for k,v in os.environ.items() if k.upper() in ('PATH','SYSTEMROOT','WINDIR','TEMP','TMP')};env.update(PYTHONPATH=str(ROOT/'tests/detailed_worker_harness'),PYTHONIOENCODING='utf-8',RESEARCH_WORKER_KEY='TEST_ONLY',TEST_DIR=str(d),TEST_LEDGER=str(ledger),TEST_MODE=mode)
    p=subprocess.Popen([sys.executable,'-m','research_service.gptr_worker'],cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env)
    if mode=='kill':
        p.stdin.write(json.dumps(payload).encode());p.stdin.close();p.stdin=None;deadline=time.monotonic()+50
        while time.monotonic()<deadline and p.poll() is None:
            if any(r['stage']=='chapter' for r in readlines(d/'calls.jsonl')):break
            time.sleep(.05)
        p.kill();out,err=p.communicate(timeout=10);result={'ok':False,'terminated':True}
    else:out,err=p.communicate(json.dumps(payload).encode(),timeout=60);result=json.loads(out)
    calls=readlines(d/'calls.jsonl');trace=readlines(d/'trace.jsonl');(d/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');(d/'stderr-synthetic-only.txt').write_bytes(err);(d/'stdout-synthetic-only.txt').write_bytes(out)
    check(name+' no source/embedding and no text leaks',not (d/'forbidden.jsonl').exists() and all(s.encode() not in err for s in ('SOURCE_PRIVATE_SENTINEL','PRIVATE_MODEL_RESPONSE_SENTINEL','PRIVATE_MODEL_ERROR_SENTINEL')),{'calls':len(calls),'stderr_bytes':len(err)})
    with patch.object(gptr,'LEDGERS',d):draft=gptr.read_draft_checkpoint(task);full=gptr.read_report_checkpoint(task);journal=gptr.read_ledger(task)
    if name=='success':
        check('original Detailed chain and actual Subtopics parser executed',all(any(x.get('function')==n and '/backend/report_type/detailed_report/' in x.get('file','') for x in trace) for n in ('run','_initial_research','_get_all_subtopics','_generate_subtopic_reports','_research_subtopic','_write_subtopic_report','_construct_detailed_report')) and any('/output_parsers/pydantic.py' in x.get('file','') and x['function']=='parse_result' for x in trace),{'methods':sorted({x['function'] for x in trace})})
        check('real keyword context string reached original agent',any(x.get('context_type')=='str' for x in trace),[x for x in trace if 'context_type' in x])
        check('one subtopic7 calls shared ledger complete report',result.get('ok') is True and len(calls)==7 and [x['stage'] for x in calls]==['planning','subtopics','introduction','planning','section_headers','chapter','conclusion'] and len(journal)==7 and all(s in result.get('report','') for s in ('INTRO_TEST','CHAPTER_TEST','CONCLUSION_TEST')) and result.get('assessment_run',{}).get('status')=='skipped_budget',{'calls':len(calls),'full':bool(full)})
    elif name=='budget6':check('N-1 budget rejects before any model request',not calls and result.get('execution_status')=='budget_insufficient',result)
    elif name=='bytes':check('input byte cap stops zero requests',not calls and result.get('ok') is False)
    elif mode in ('invalid','empty','extra','unknown'):check(name+' invalid subtopics no fake success or retry',len(calls)==2 and not result.get('ok') and full is None,{'calls':len(calls),'full':bool(full)})
    else:check(name+' interruption preserves unknown without retry/full promotion',len(calls)==(6 if mode=='kill' else 5) and journal[-1]['status']=='unknown' and full is None and draft is not None and [x['stage'] for x in draft['drafts']]==['introduction'],{'calls':len(calls),'draft':draft})
    if full is None:
        with patch.object(gptr,'LEDGERS',d):
            try:gptr.assessment_resume_report({**task,'revision_id':2},task)
            except SourceError:trusted=False
            else:trusted=True
        check(name+' draft never trusted as complete report',not trusted)
    return dict(name=name,directory=str(d),result=result,calls=len(calls),draft=draft)
if __name__=='__main__':
    paths=list((ROOT/'research_service').glob('*.py'))+[ROOT/'upstream/backend/report_type/detailed_report/detailed_report.py'];before={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    base=ROOT/'tests'/('detailed-037-'+uuid.uuid4().hex[:8]);base.mkdir()
    cases=[('success','success',7),('budget6','success',6),('invalid','invalid',7),('empty','empty',7),('extra','extra',7),('unknown','unknown',7),('error','error',7),('kill','kill',7),('bytes','success',7,100)]
    with ThreadPoolExecutor(max_workers=2) as pool:details=list(pool.map(lambda args:case(base,*args),cases))
    killed=next(x for x in details if x['name']=='kill');kd=Path(killed['directory']);draftfile=kd/(task['task_id']+'-1.draft.json');good=draftfile.read_bytes();value=json.loads(good)
    variants=[('schema_version',True),('revision_id',True),('revision_id',2),('task_id','e'*32),('source_hash','wrong'),('drafts',[{'stage':'introduction','text':False}]),('drafts',[{'stage':'introduction','text':'x'}]*4),('drafts',[{'stage':'introduction','text':'x'*2000001}]),('ledger_indices',[True])]
    rejected=[]
    with patch.object(gptr,'LEDGERS',kd):
        for key,val in variants:
            draftfile.write_text(json.dumps({**value,key:val}),encoding='utf-8');rejected.append(gptr.read_draft_checkpoint(task) is None)
        draftfile.write_bytes(b'{broken');rejected.append(gptr.read_draft_checkpoint(task) is None)
        draftfile.write_bytes(good)
    check('strict draft schema identity types lengths and corruption rejected',all(rejected),{'variants':len(rejected)})
    store=Store(str(base/'recovery.sqlite'));store.save(copy.deepcopy(task))
    with patch.object(gptr,'LEDGERS',kd):store.recover()
    recovered=store.get(task['task_id']);store.db.close();check('actual SQLite recovery keeps stage display only and unknown',recovered.get('stage_draft')==killed['draft'] and recovered['model_run']['status']=='unknown' and recovered['report']=='' and recovered['status']=='waiting_for_input',{'status':recovered['status'],'model':recovered['model_run']['status']})
    fixture=ROOT/'reports/testing-037-interrupted-task.json';fixture.write_text(json.dumps(recovered,ensure_ascii=False,indent=2),encoding='utf-8');(ROOT/'reports/testing-037-actual-stage-draft.json').write_bytes(good);(ROOT/'reports/testing-037-model-ledger.jsonl').write_bytes((kd/(task['task_id']+'-1.jsonl')).read_bytes())
    after={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths};data=dict(role='testing',iteration=37,records=records,source_stable=before==after,hashes_before=before,hashes_after=after,fixture=str(fixture),artifact_directory=str(base),report='reports/testing-037.html',release_verdict='not_ready',limits=['Actual pinned Detailed methods/parser/keyword flow; only model HTTP mocked; embedding and socket/DNS deny probes','Synthetic task query explicitly marked offline acceptance; persisted only isolated SQLite, never primary DB','Actual hard-killed worker draft preserved for root viewer; no hand-authored stage output','Deep not exercised; Summary/Resource separate regression pending in this run'])
    (ROOT/'reports/testing-037-evidence.json').write_text(json.dumps(dict(result=data,details=details),ensure_ascii=False,indent=2),encoding='utf-8');(ROOT/'reports/testing-037.html').write_text('<!doctype html><meta charset="utf-8"><h1>真实Detailed独立离线验收</h1><p>复现：.venv/Scripts/python.exe tests/testing_detailed_037.py。所有输出是离线模拟/验收夹具。失败open，完整stage/ledger保留供隔离UI。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre>',encoding='utf-8');(ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'records':records,'stable':before==after,'fixture':str(fixture)},ensure_ascii=False,indent=2))

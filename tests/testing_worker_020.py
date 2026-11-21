import copy,hashlib,html,io,json,os,subprocess,sys,tempfile,time,unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
import psutil
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from research_service.gptr import safe_source_payload,read_report_checkpoint
from research_service import gptr
from research_service.evidence import materialize
from testing_assessment_017 import AssessmentTests
CONFIG=dict(base_url='https://model.test.invalid/v1',model='fixture-only-model',api_key_env='FAKE',max_model_calls=4,max_output_tokens=512,max_total_input_bytes=100000)
records=[]
def check(name,passed,actual):records.append({'name':name,'status':'pass' if passed else 'fail','actual':actual})
def make_task():
    task={'task_id':'a'*32,'revision_id':1,'brief':{'query':'fixture research','hard_conditions':['local deployment','licensing'],'exclusions':[],'local_files':['C:/PRIVATE_PATH_SENTINEL/private.pdf'],'api_key':'SECRET_SENTINEL'},'documents':[
        {'document_id':'patent:one','platform':'patents','read_depth':'claims','title':'Patent','url':'https://example.invalid/patent','description':'Abstract','claims':['CLAIM_SENTINEL device performs inspection.'],'raw':{'api_key':'SECRET_SENTINEL','data':'RAW_SENTINEL'}},
        {'document_id':'local:one','platform':'local','read_depth':'full_text','title':'selected.pdf','url':'file:///C:/PRIVATE_PATH_SENTINEL/private.pdf','description':'Local text','segments':[{'page':1,'text':'Local text','path':'C:/PRIVATE_PATH_SENTINEL/private.pdf'}],'location':{'path':'C:/PRIVATE_PATH_SENTINEL/private.pdf'},'raw':None}]}
    materialize(task);return task
def execute(tmp,mode,budget):
    directory=tmp/mode;directory.mkdir();task=make_task();path=directory/('a'*32+'-1.jsonl');audit=directory/'audit.jsonl'
    payload=safe_source_payload(task);payload.update(model={**CONFIG,'max_model_calls':budget},ledger_path=str(path))
    env={k:v for k,v in os.environ.items() if k.upper() in ('PATH','SYSTEMROOT','WINDIR','TEMP','TMP')}
    env.update(PYTHONPATH=str(ROOT/'tests/assessment_worker_harness'),PYTHONIOENCODING='utf-8',RESEARCH_WORKER_KEY='TEST_ONLY_FAKE',TEST_LEDGER=str(path),TEST_AUDIT=str(audit),TEST_MODE=mode)
    p=subprocess.Popen([sys.executable,'-m','research_service.gptr_worker'],cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
    if mode=='kill_assessment':
        p.stdin.write(json.dumps(payload).encode());p.stdin.close();p.stdin=None
        reached=False
        for _ in range(700):
            if audit.exists() and any(json.loads(line)['assessment'] for line in audit.read_text().splitlines()):reached=True;break
            if p.poll() is not None:break
            time.sleep(.05)
        children=psutil.Process(p.pid).children(recursive=True) if p.poll() is None else []
        for child in reversed(children):
            try:child.terminate()
            except psutil.NoSuchProcess:pass
        if p.poll() is None:p.terminate()
        stdout,stderr=p.communicate(timeout=10);psutil.wait_procs(children,timeout=5)
        result={'assessment_dispatch_reached':reached,'exit_code':p.returncode}
    else:
        stdout,stderr=p.communicate(json.dumps(payload).encode(),timeout=60)
        try:result=json.loads(stdout)
        except Exception:result={'invalid_stdout':stdout.decode(errors='replace')[:300]}
    attempts=[json.loads(line) for line in audit.read_text().splitlines()] if audit.exists() else []
    with patch.object(gptr,'LEDGERS',directory):
        checkpoint=read_report_checkpoint(task);ledger=gptr.read_ledger(task)
    summary={'mode':mode,'result':result,'dispatches':attempts,'checkpoint':checkpoint,'ledger':ledger}
    check(mode+' transport privacy and shared budget',bool(attempts) and len(attempts)<=budget and all(a['durable_unknown_before_dispatch'] and not any(a[k] for k in ('private_path_present','secret_present','raw_present')) for a in attempts),{'dispatch_count':len(attempts),'budget':budget})
    check(mode+' report received real claim context',any(not a['assessment'] and a['claim_present'] for a in attempts[1:]),{'claim_seen_in_report_call':any(not a['assessment'] and a['claim_present'] for a in attempts[1:])})
    check(mode+' report checkpoint retained',checkpoint is not None and checkpoint['report'].startswith('# CHECKPOINT_REPORT_SENTINEL') and checkpoint['assessment_complete'] is False,checkpoint)
    if mode=='kill_assessment':
        check('kill after assessment dispatch keeps unknown reservation',result['assessment_dispatch_reached'] and ledger[-1]['status']=='unknown' and ledger[-1]['input_bytes_reserved']>0 and ledger[-1]['output_tokens_reserved']>0,ledger)
    else:
        expected={'success':'completed','invalid':'invalid_output','budget2':'skipped_budget'}[mode]
        run=result.get('assessment_run',{})
        check(mode+' worker assessment outcome',result.get('ok') is True and run.get('status')==expected,{'ok':result.get('ok'),'assessment_status':run.get('status')})
        cells=[c for row in run.get('result',{}).get('assessments',[]) for c in row['conditions']]
        check(mode+' complete unknown matrix preserved',len(cells)==4 and all(c['status']=='unknown' and c['fact_verified'] is False for c in cells),{'cell_count':len(cells)})
    return summary
if __name__=='__main__':
    paths=[ROOT/'research_service'/name for name in ('assessment.py','gptr.py','gptr_worker.py')]
    before={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    stream=io.StringIO();pure=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(AssessmentTests))
    check('017 independent citation regression',pure.wasSuccessful(),{'run':pure.testsRun,'failures':len(pure.failures)+len(pure.errors)})
    task=make_task();before_task=copy.deepcopy(task);safe=safe_source_payload(task);safe_text=json.dumps(safe)
    check('safe source payload metadata whitelist',all(s not in safe_text for s in ('PRIVATE_PATH_SENTINEL','SECRET_SENTINEL','RAW_SENTINEL')) and 'CLAIM_SENTINEL' in safe_text and task==before_task,{'absolute_local_metadata_removed':True,'raw_and_secret_markers_removed':all(s not in safe_text for s in ('SECRET_SENTINEL','RAW_SENTINEL'))})
    workers=[]
    with tempfile.TemporaryDirectory(prefix='assessment-test-',ignore_cleanup_errors=True) as directory:
        for mode,budget in [('success',4),('invalid',4),('budget2',2),('kill_assessment',4)]:
            try:workers.append(execute(Path(directory),mode,budget))
            except Exception as e:records.append({'name':mode,'status':'blocked','actual':type(e).__name__+': '+str(e)})
    after={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    data={'role':'testing','iteration':20,'updated_at':datetime.now(timezone.utc).isoformat(),'records':records,'source_hashes_before':before,'source_hashes_after':after,'source_stable':before==after,'report':'reports/testing-020.html','real_model_calls':0,'real_platform_calls':0,'release_verdict':'not_ready','limits':['worker-level actual subprocess only; service persistence/cancellation/resume not covered','privacy checks cover metadata fields, not arbitrary secrets intentionally contained in source text','claims reaching report prompt does not prove semantic report correctness','four fixed fake-response scenarios are not live model quality tests']}
    (ROOT/'reports/testing-020-evidence.json').write_text(json.dumps({'result':data,'pure_tests':stream.getvalue(),'worker_details':workers},ensure_ascii=False,indent=2),encoding='utf-8')
    doc='<!doctype html><html lang="zh"><meta charset="utf-8"><title>Testing 020</title><style>body{font:15px/1.7 system-ui;margin:32px}pre{white-space:pre-wrap}</style><h1>评估修复与真实worker独立复验</h1><p>复现：.venv/Scripts/python.exe tests/testing_worker_020.py。真实GPTResearcher子进程、假模型HTTP，外网socket/DNS禁止；只有Windows内部socketpair豁免。017旧失败报告保留。每次假派发先检查磁盘unknown预约。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre><h2>引用回归</h2><pre>'+html.escape(stream.getvalue())+'</pre><p>四模式：评估有效JSON、无效JSON、2次总预算导致评估跳过、评估派发后硬终止。详情含完整worker结果和磁盘checkpoint/ledger。检查点仅证明报告保存，不代表评估完成，也不代表服务恢复已经实现。失败open；blocked表示未触达目标。</p></html>'
    (ROOT/'reports/testing-020.html').write_text(doc,encoding='utf-8');(ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in data.items() if not k.startswith('source_hashes')},ensure_ascii=False,indent=2))

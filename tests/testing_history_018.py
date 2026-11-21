import hashlib,html,json,os,socket,subprocess,sys,tempfile,time
from datetime import datetime,timezone
from pathlib import Path
from urllib.request import Request,build_opener,ProxyHandler
from urllib.error import HTTPError,URLError
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from research_service.storage import Store
from research_service.models import ResearchBrief
records=[]
def check(name,expected,actual,passed,status=None):records.append(dict(name=name,status=status or ('pass' if passed else 'fail'),expected=expected,actual=actual))

def request(base,path,data=None):
    try:
        with build_opener(ProxyHandler({})).open(Request(base+path,data=json.dumps(data).encode() if data is not None else None,headers={'Content-Type':'application/json'}),timeout=5) as response:
            return response.status,json.loads(response.read())
    except HTTPError as e:return e.code,e.read().decode()

def start(tmp,db,port,number):
    env={k:v for k,v in os.environ.items() if k.upper() in ('PATH','SYSTEMROOT','WINDIR','TEMP','TMP')}
    env.update(RESEARCH_DB=str(db),PYTHONPATH=str(ROOT/'tests/local_server_harness'),PYTHONIOENCODING='utf-8',TEST_EXTERNAL_ATTEMPTS=str(tmp/'external-attempts.txt'))
    log=(tmp/f'server-{number}.log').open('wb')
    p=subprocess.Popen([sys.executable,'-m','uvicorn','research_service.app:app','--host','127.0.0.1','--port',str(port)],cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=log,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
    base=f'http://127.0.0.1:{port}'
    try:
        for _ in range(100):
            if p.poll() is not None:raise RuntimeError('Isolated test server failed startup')
            try:
                code,health=request(base,'/health')
                if code==200:return p,log,base,health
            except (OSError,URLError):pass
            time.sleep(.1)
        raise TimeoutError('Isolated server startup timed out')
    except BaseException:
        p.terminate();p.wait(timeout=10);log.close();raise
def stop(p,log):
    import psutil
    try:children=psutil.Process(p.pid).children(recursive=True)
    except psutil.NoSuchProcess:children=[]
    for child in reversed(children):
        try:child.terminate()
        except psutil.NoSuchProcess:pass
    p.terminate();p.wait(timeout=10);psutil.wait_procs(children,timeout=5);log.close()
    time.sleep(.2)

if __name__=='__main__':
    before={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'research_service').glob('*.py')}
    with tempfile.TemporaryDirectory(prefix='history-test-',ignore_cleanup_errors=True) as directory:
        tmp=Path(directory);db=tmp/'research.sqlite';s=Store(str(db))
        for i in range(102):
            t=s.create(ResearchBrief(query=f'history fixture {i}',sources=['x'],max_source_calls=0).model_dump());t['status']='completed';s.save(t)
        running=s.create(ResearchBrief(query='interrupted fixture',sources=['x'],max_source_calls=0).model_dump())
        running.update(status='running',calls_reserved=2,source_runs=[{'platform':'arxiv','status':'success','result_count':1},{'platform':'arxiv','status':'running','result_count':0}],documents=[{'document_id':'fixture:kept'}],model_run={'status':'running','reserved_budget':{'max_calls':2},'ledger':[{'status':'unknown','input_bytes_reserved':100,'output_tokens_reserved':10}]})
        s.save(running);queued=s.create(ResearchBrief(query='queued fixture',sources=['x'],max_source_calls=0).model_dump())
        terminal=s.create(ResearchBrief(query='cancelled fixture',sources=['x'],max_source_calls=0).model_dump());terminal['status']='cancelled';s.save(terminal)
        s.reserve_quota('fixture-provider','fixture-period',10,2);s.db.close()
        with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        process,log,base,health=start(tmp,db,port,1)
        try:
            code,history=request(base,'/api/research');rows=history['tasks']
            check('history bounded summaries','100 unique rows newest updated first',{'code':code,'count':len(rows),'fields':list(rows[0])},code==200 and len(rows)==100 and len({r['task_id'] for r in rows})==100 and [r['updated_at'] for r in rows]==sorted([r['updated_at'] for r in rows],reverse=True) and all('documents' not in r and 'brief' not in r for r in rows))
            _,recovered=request(base,'/api/research/'+running['task_id'])
            check('startup running task recovery','waiting_for_input; success preserved; inflight unknown; no lost reservations',recovered,recovered['status']=='waiting_for_input' and [r['status'] for r in recovered['source_runs']]==['success','unknown'] and recovered['calls_reserved']==2 and recovered['documents']==running['documents'] and recovered['model_run']['status']=='unknown' and recovered['model_run']['ledger']==running['model_run']['ledger'])
            _,q=request(base,'/api/research/'+queued['task_id']);_,done=request(base,'/api/research/'+terminal['task_id'])
            check('queued and terminal states','queued waits; cancelled unchanged',{'queued':q['status'],'cancelled':done['status']},q['status']=='waiting_for_input' and done['status']=='cancelled')
            _,quota=request(base,'/api/quota');check('quota survives startup','fixture reservation 2',quota,any(v['bucket']=='fixture-provider' and v['reserved']==2 for v in quota['reservations']))
            code,new=request(base,'/api/research',{'query':'HTTP zero-budget fixture','sources':['bilibili'],'max_source_calls':0})
            for _ in range(50):
                _,newtask=request(base,'/api/research/'+new['task_id'])
                if newtask['status'] not in ('queued','running'):break
                time.sleep(.05)
            check('actual HTTP zero budget task','202 then partial with zero calls',{'create_code':code,'status':newtask['status'],'calls':newtask['calls_reserved']},code==202 and newtask['status']=='partial' and newtask['calls_reserved']==0)
            code,revision=request(base,'/api/research/'+new['task_id']+'/revise',{'hard_conditions':['offline-only']})
            _,listed=request(base,'/api/research');row=next(r for r in listed['tasks'] if r['task_id']==new['task_id'])
            check('history revision matches detail','same ID status and revision 2',row,code==200 and row['revision_id']==revision['revision_id']==2 and row['status']==revision['status'])
            code,resume=request(base,'/api/research/'+running['task_id']+'/resume',{})
            check('resume action availability','empty body rejected; explicit supplemental queries and additional budget required',{'http_status':code},False,status='not_implemented' if code in (404,405) else 'observed_not_execution_tested')
            gaps_before=recovered['gaps']
        finally:stop(process,log)
        process,log,base,health2=start(tmp,db,port,2)
        try:
            _,again=request(base,'/api/research/'+running['task_id']);_,rev_again=request(base,'/api/research/'+new['task_id']);_,history2=request(base,'/api/research')
            check('second real process startup is idempotent','same waiting gaps/counts; HTTP revision persisted',{'waiting_status':again['status'],'gaps':again['gaps'],'calls':again['calls_reserved'],'revision_id':rev_again['revision_id'],'history_rows':len(history2['tasks'])},again['status']=='waiting_for_input' and again['gaps']==gaps_before and again['calls_reserved']==2 and rev_again['revision_id']==2 and len(history2['tasks'])==100)
            attempts=(tmp/'external-attempts.txt').read_text() if (tmp/'external-attempts.txt').exists() else ''
            check('no automatic external retry','zero nonloopback dispatch attempts',{'blocked_external_attempts':len(attempts.splitlines())},not attempts)
        finally:stop(process,log)
    after={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'research_service').glob('*.py')}
    data=dict(role='testing',iteration=18,updated_at=datetime.now(timezone.utc).isoformat(),records=records,source_hashes_before=before,source_hashes_after=after,source_stable=before==after,server_builds=[health['build_hash'],health2['build_hash']],report='reports/testing-018.html',real_local_service_processes=2,real_platform_calls=0,real_model_calls=0,shared_service_restarted=False,release_verdict='not_ready',limits=['seeded interrupted database plus actual two service startups; not production power-loss simulation','recovery retains interrupted data; resume route observed but fresh continuation execution not tested','UI browser rendering not tested here','assessment module still author-owned integration in progress; excluded'])
    (ROOT/'reports/testing-018-evidence.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    doc='<!doctype html><html lang="zh"><meta charset="utf-8"><title>Testing 018</title><style>body{font:15px/1.7 system-ui;margin:32px}pre{white-space:pre-wrap}</style><h1>实际HTTP任务历史与服务重启</h1><p>复现：.venv/Scripts/python.exe tests/testing_history_018.py。临时SQLite、随机回环端口、两个实际uvicorn进程启动；只操作自建测试进程，不重启共享8765服务。子进程禁非回环网络，任务均零预算，无模型。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre><p>区别：恢复已保存状态不等于继续执行任务。当前重启将queued/running变waiting_for_input、保留未知调用和预算、不自动重试；POST resume接口已存在，空请求422；明确新来源查询及新增预算的执行流程未在本轮测试。历史列表最多100项，未覆盖更早历史的分页功能。模型预算集成待作者释放后另验。</p></html>'
    (ROOT/'reports/testing-018.html').write_text(doc,encoding='utf-8');(ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in data.items() if not k.startswith('source_hashes')},ensure_ascii=False,indent=2))

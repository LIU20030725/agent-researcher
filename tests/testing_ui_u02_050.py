"""Frozen original UI U02, actual isolated ASGI and browser; no providers."""
import hashlib,html,io,json,os,socket,subprocess,sys,time,uuid,zipfile
from pathlib import Path
from urllib.request import Request,build_opener,ProxyHandler
import testing_clarification_046 as h
sys.stdout.reconfigure(encoding='utf-8')
ROOT=h.ROOT;SNAP=ROOT/'tests/clarification-050-snapshot';RUN=Path(os.environ.get('TEST050_RUN',str(ROOT/'tests'/('clarification-050-run-'+uuid.uuid4().hex[:8]))))
def prepare():
    SNAP.mkdir(exist_ok=True)
    for args,target in [(['archive','--format=zip','1e6951e','research_service'],SNAP),(['-C','upstream','archive','--format=zip','ddd4db36208d9c8e49f3b2436efda97baecb5433','frontend'],SNAP/'upstream')]:
        target.mkdir(exist_ok=True)
        with zipfile.ZipFile(io.BytesIO(subprocess.check_output(['git',*args],cwd=ROOT))) as z:z.extractall(target)
    hashes={p.relative_to(SNAP).as_posix():h.digest(p.read_bytes()) for folder in ['research_service','upstream/frontend'] for p in (SNAP/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts}
    return dict(commit='1e6951e',hashes=hashes,root054_js_expected='f2a2dc6c5c4ebc9a1805d036076c812998a18fd8915c0e9d3d2b2dfe98902241',root054_js_matches=hashes['research_service/static/research.js']=='f2a2dc6c5c4ebc9a1805d036076c812998a18fd8915c0e9d3d2b2dfe98902241')
def child():
    h.SNAP=SNAP;a=h.boot(RUN/'server.sqlite',RUN/'events.jsonl');import uvicorn
    @a.app.middleware('http')
    async def observe(req,call_next):
        body=await req.body();h.log(RUN/'events.jsonl','http',method=req.method,path=req.url.path,origin=req.headers.get('origin'),body=body.decode() if body else '')
        response=await call_next(req);h.log(RUN/'events.jsonl','response',path=req.url.path,status=response.status_code);return response
    # Synthetic retained history fixture only; no research execution.
    t=a.store.create(h.BRIEF);t['status']='waiting_for_input';t['revision_id']=2;t['report']='Current synthetic report';old={**t,'revision_id':1,'report':'Historical synthetic report','revisions':[]};t['revisions']=[old];a.store.save(t)
    (RUN/'task.json').write_text(json.dumps(t));uvicorn.run(a.app,host='127.0.0.1',port=int(sys.argv[2]),log_level='error')
def main():
    RUN.mkdir();snapshot=prepare();assert snapshot['root054_js_matches'];sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1];sock.close();assert port not in (8765,8766);base='http://127.0.0.1:'+str(port)
    def req(path,data=None):
        with build_opener(ProxyHandler({})).open(Request(base+path,data=json.dumps(data).encode() if data is not None else None,headers={'Content-Type':'application/json'}),timeout=5) as r:return json.load(r)
    with open(RUN/'server.stderr','w',encoding='utf-8') as err:p=subprocess.Popen([sys.executable,str(Path(__file__)),'child',str(port)],cwd=ROOT,env={**os.environ,'TEST050_RUN':str(RUN),'PYTHONUTF8':'1'},stdout=subprocess.DEVNULL,stderr=err)
    result={}
    try:
        for _ in range(100):
            try:health=req('/health');break
            except Exception:
                if p.poll() is not None:raise RuntimeError((RUN/'server.stderr').read_text())
                time.sleep(.1)
        else:raise RuntimeError('startup timeout')
        blocked=req('/api/clarifications',h.draft(True));bad=h.draft();bad['brief']['source_queries']={'arxiv':' '.join(['word']*16)};invalid=req('/api/clarifications',bad);ready=req('/api/clarifications',h.draft());ready=req('/api/clarifications/'+ready['draft_id']+'/update',dict(expected_version=1,brief={**ready['brief'],'outline':['CURRENT outline']}))
        selected=RUN/'synthetic-local.txt';selected.write_text('SYNTHETIC FILE CONTENT MUST NOT BE READ')
        fixtures=dict(base=base,blocked=blocked,invalid=invalid,ready=ready,task=json.loads((RUN/'task.json').read_text()),local_file=str(selected));(RUN/'fixtures.json').write_text(json.dumps(fixtures),encoding='utf-8');before=h.rows(RUN/'server.sqlite')
        c=subprocess.run(['node',str(ROOT/'tests/testing_ui_u02_050.cjs'),str(RUN/'fixtures.json')],cwd=ROOT,capture_output=True,text=True,encoding='utf-8',timeout=180)
        result=json.loads((ROOT/'reports/testing-050-browser.json').read_text(encoding='utf-8'));result['browser_exit']=c.returncode;result['browser_stderr']=c.stderr;result['health']=health
        events=h.events(RUN/'events.jsonl');result['server_events']=events;result['worker_spy_count']=len([e for e in events if e['event']=='worker_spy']);result['network_attempts']=[e for e in events if e['event'].startswith('blocked')]
        after=h.rows(RUN/'server.sqlite');result['database_checks']=dict(original_task_row_unchanged=all(row in after['tasks'] for row in before['tasks']),draft_rows_unchanged=before['clarification_drafts']==after['clarification_drafts'],version_rows_unchanged=before['clarification_versions']==after['clarification_versions'],new_tasks=len(after['tasks'])-len(before['tasks']))
        assert result['database_checks']==dict(original_task_row_unchanged=True,draft_rows_unchanged=True,version_rows_unchanged=True,new_tasks=1)
        assert result['worker_spy_count']==1 and not result['network_attempts']
    except Exception as e:result['runner_error']=str(e)
    finally:h.stop(p)
    snapshot['unchanged']=all(h.digest((SNAP/k).read_bytes())==v for k,v in snapshot['hashes'].items());result.update(role='testing',iteration=50,snapshot=snapshot,runtime_dir=str(RUN),visual_verdict='pending independent screenshot inspection',limits=['Original pinned upstream HTML/scripts served unchanged with frozen extension; actual Uvicorn/SQLite; worker run spy only','Browser POST proxy only for exact test origin maps Origin to8765; not deployment-origin validation','One explicit synthetic direct task with0source budget/model off; no actual sources/models or main DB;8765/8766 unused','Runtime is frozen1e6951e archive, not evolving launcher/current production service'])
    write(result);print(json.dumps({k:result.get(k) for k in ['checks','database_checks','worker_spy_count','runner_error']},ensure_ascii=False,indent=2))
def write(d):
    s=json.dumps(d,ensure_ascii=False,indent=2);(ROOT/'reports/testing-050-evidence.json').write_text(s,encoding='utf-8');(ROOT/'reports/testing-050.html').write_text('<!doctype html><meta charset="utf-8"><h1>050 U02 原版UI独立验收</h1><p>复现：.venv/Scripts/python.exe tests/testing_ui_u02_050.py。固定1e6951e本地git归档，随机端口真实ASGI，原HTML/scripts保留。机械检查与截图视觉判断分列。</p>'+''.join('<p>'+html.escape(x)+'</p><img style="max-width:100%" src="'+Path(x).name+'">' for x in d.get('screenshots',[]))+'<pre>'+html.escape(s)+'</pre>',encoding='utf-8');(ROOT/'coordination/testing-status.json').write_text(s,encoding='utf-8')
if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='child':child()
    else:main()

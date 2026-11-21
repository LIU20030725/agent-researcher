"""Fixed-snapshot ASGI integration with a real, explicitly selected upstream README."""
import hashlib, io, json, os, subprocess, sys, time, zipfile
from pathlib import Path
BASE=Path(__file__).resolve().parent
ROOT=BASE.parent
WORK=BASE/'local-representative-work'
SNAP=WORK/'snapshot'
INPUT=WORK/'allowed'
PROJECT='1e6951e'
UPSTREAM='ddd4db36208d9c8e49f3b2436efda97baecb5433'

def main():
    sys.stdout.reconfigure(encoding='utf-8',errors='replace')
    WORK.mkdir(exist_ok=True)
    SNAP.mkdir(exist_ok=True); INPUT.mkdir(exist_ok=True)
    project_sha=subprocess.check_output(['git','rev-parse',PROJECT],cwd=ROOT,text=True).strip()
    archive=subprocess.check_output(['git','archive','--format=zip',PROJECT,'research_service'],cwd=ROOT)
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        for name in z.namelist():
            assert not name.startswith('/') and '..' not in Path(name).parts
        z.extractall(SNAP)
    content=subprocess.check_output(['git','show',UPSTREAM+':README.md'],cwd=ROOT/'upstream')
    (INPUT/'GPTResearcher-README.md').write_bytes(content)
    (WORK/'provenance.json').write_text(json.dumps({'project_commit':project_sha,'upstream_commit':UPSTREAM,'source_path':'README.md','sha256':hashlib.sha256(content).hexdigest(),'bytes':len(content)},indent=2),encoding='utf-8')
    env={k:v for k,v in os.environ.items() if k.upper() in ('SYSTEMROOT','WINDIR','TEMP','TMP')}
    env['PYTHONIOENCODING']='utf-8'
    result=subprocess.run([sys.executable,str(Path(__file__).resolve()),'child'],cwd=SNAP,env=env,capture_output=True,timeout=45)
    (BASE/'local-representative-run.txt').write_bytes(result.stdout+result.stderr)
    print(result.stdout.decode(errors='replace')); print(result.stderr.decode(errors='replace'))
    raise SystemExit(result.returncode)

def child():
    # Only this child environment changes, never the parent or running service.
    os.environ['RESEARCH_DB']=str(WORK/'isolated.sqlite3')
    os.environ['RESEARCH_LOCAL_ROOTS']=json.dumps([str(INPUT)])
    sys.path.insert(0,str(SNAP))
    import socket, threading
    attempts=[]
    def deny(*a,**k):
        attempts.append('network_attempt'); raise AssertionError('Network forbidden')
    original_connect=socket.socket.connect
    original_pair=socket.socketpair
    ipc=threading.local()
    ipc_count=[]
    def local_pair(*a,**k):
        ipc.active=True
        try: return original_pair(*a,**k)
        finally: ipc.active=False
    def guarded_connect(sock,address):
        if getattr(ipc,'active',False) and address[0] in ('127.0.0.1','::1'):
            ipc_count.append('event_loop_socketpair')
            return original_connect(sock,address)
        return deny()
    socket.socketpair=local_pair
    socket.socket.connect=guarded_connect; socket.socket.connect_ex=deny; socket.create_connection=deny; socket.getaddrinfo=deny
    from fastapi.testclient import TestClient
    import research_service.app as module
    from research_service.storage import Store
    from research_service.service import ResearchService
    assert Path(module.__file__).is_relative_to(SNAP)
    input_path=INPUT/'GPTResearcher-README.md'
    source=input_path.read_bytes(); text=source.decode('utf-8-sig')
    brief={'query':'Identify GPT Researcher research capabilities and setup from the selected project README',
        'sources':['local'],'local_files':[str(input_path)],'max_source_calls':0,'generate_report':False,
        'hard_conditions':['The selected README describes GPT Researcher research workflows']}
    with TestClient(module.app) as client:
        response=client.post('/api/research',json=brief)
        assert response.status_code==202,response.text
        task_id=response.json()['task_id']
        deadline=time.monotonic()+12
        while time.monotonic()<deadline:
            task=client.get('/api/research/'+task_id).json()
            if task['status'] not in ('queued','running'): break
            time.sleep(.05)
        assert task['status']=='completed',task
        assert task['calls_reserved']==0 and 'model_run' not in task
        assert len(task['documents'])==1
        doc=task['documents'][0]
        assert doc['sha256']==hashlib.sha256(source).hexdigest()
        assert doc['read_depth']=='full_text',doc['read_depth']
        assert doc['published_at'] is None
        assert doc['segments'][0]['text']==text
        assert doc['segments'][0]['line_start']==1
        assert doc['segments'][0]['line_end']==len(text.splitlines())
        quotes=[]
        for e in task['evidence']:
            loc=e['locator']
            if loc['field'].startswith('segments['):
                segment=doc['segments'][int(loc['field'].split('[')[1].split(']')[0])]['text']
                assert segment[loc['start']:loc['end']]==e['quote']
                expected_end=loc['line_start']+len(e['quote'].splitlines())-1
                assert loc['line_end']==expected_end
                assert '\n'.join(text.splitlines()[loc['line_start']-1:loc['line_end']]).startswith(e['quote'])
                quotes.append({'evidence_id':e['evidence_id'],'locator':loc,'quote':e['quote']})
        assert quotes
        exported=client.get('/api/research/'+task_id+'/export?format=json')
        assert exported.status_code==200 and exported.json()==task
        md=client.get('/api/research/'+task_id+'/export?format=markdown')
        assert md.status_code==200 and md.text==task['report']
        assert 'no model synthesis' in md.text
        (BASE/'local-representative-export.json').write_text(exported.text,encoding='utf-8')
        (BASE/'local-representative-export.md').write_text(md.text,encoding='utf-8')
    module.store.db.close()
    module.store=Store(WORK/'isolated.sqlite3'); module.service=ResearchService(module.store)
    with TestClient(module.app) as client:
        reopened=client.get('/api/research/'+task_id).json()
        assert reopened==task
        assert client.get('/api/research/'+task_id+'/export?format=json').json()==task
        assert client.get('/api/research/'+task_id+'/export?format=markdown').text==md.text
    module.store.db.close()
    assert attempts==[],attempts
    result={'status':'passed','layer':'fixed-snapshot FastAPI ASGI TestClient + real ResearchService + SQLite',
        'provenance':json.loads((WORK/'provenance.json').read_text()),'task_id':task_id,'source_bytes':len(source),
        'source_lines':len(text.splitlines()),'read_depth':doc['read_depth'],'truncation':doc.get('truncation'),
        'excerpt_count':len(quotes),'excerpt_evidence':quotes,'network_attempts':0,'source_calls_reserved':0,
        'model_calls':0,'event_loop_local_ipc_connections':len(ipc_count),'reopened_identical':True,'json_export_identical':True,'markdown_export_identical':True,
        'model_reading_quality':'NOT_TESTED; S02 model synthesis acceptance remains open'}
    (BASE/'local-representative-evidence.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k!='excerpt_evidence'},ensure_ascii=False,indent=2))

if __name__=='__main__':
    child() if len(sys.argv)>1 and sys.argv[1]=='child' else main()

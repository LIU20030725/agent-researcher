"""Frozen bb95e8d launcher tests; port translation only, no main8765 access."""
import hashlib,html,http.server,io,json,os,socket,subprocess,sys,threading,time,uuid,zipfile
from pathlib import Path
from unittest.mock import patch
from urllib.request import build_opener,ProxyHandler
ROOT=Path(__file__).resolve().parents[1];RUN=ROOT/'tests'/('clarification-051-run-'+uuid.uuid4().hex[:8]);checks=[];obs={};requests=[];spawned=[]
def digest(b):return hashlib.sha256(b).hexdigest()
def port():
    s=socket.socket();s.bind(('127.0.0.1',0));p=s.getsockname()[1];s.close();assert p not in (8765,8766);return p
def check(name,fn):
    try:fn();checks.append(dict(name=name,status='pass'))
    except Exception as e:
        import traceback
        checks.append(dict(name=name,status='fail',error=str(e),traceback=traceback.format_exc()))
def snapshot(target):
    target.mkdir(parents=True)
    with zipfile.ZipFile(io.BytesIO(subprocess.check_output(['git','archive','--format=zip','bb95e8d','research_service'],cwd=ROOT))) as z:z.extractall(target)
    return {p.relative_to(target).as_posix():digest(p.read_bytes()) for p in (target/'research_service').rglob('*') if p.is_file()}
def mapping(test_port):
    opener=build_opener(ProxyHandler({}))
    class O:
        def open(self,url,*args,**kw):
            assert url=='http://127.0.0.1:8765/health',url
            requests.append(dict(requested_literal=url,actual='http://127.0.0.1:'+str(test_port)+'/health'))
            return opener.open('http://127.0.0.1:'+str(test_port)+'/health',*args,**kw)
    return lambda *args,**kwargs:O()
def fake_server(p,data,status=200):
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(status);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(json.dumps(data).encode())
        def log_message(self,*args):pass
    server=http.server.ThreadingHTTPServer(('127.0.0.1',p),H);t=threading.Thread(target=server.serve_forever,daemon=True);t.start();return server
def holder():
    import msvcrt
    lock,ready,release=map(Path,sys.argv[2:5]);lock.parent.mkdir(exist_ok=True)
    with lock.open('a+b') as f:
        f.write(b'0');f.flush();f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1);ready.touch()
        deadline=time.monotonic()+15
        while not release.exists() and time.monotonic()<deadline:time.sleep(.02)
        f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
def main():
    RUN.mkdir();a_root=RUN/'checkout-a';b_root=RUN/'checkout-b';ha=snapshot(a_root);hb=snapshot(b_root);assert ha==hb
    for k in list(os.environ):
        if any(v in k.upper() for v in ['API_KEY','ACCESS_TOKEN','PROXY']):os.environ.pop(k,None)
    sys.path.insert(0,str(a_root));from research_service import launcher as l
    from research_service.instance_identity import instance_identity,effective_database,canonical_path
    p=port();absolute_db=(a_root/'data/synthetic.sqlite').resolve();os.environ['RESEARCH_DB']='data/./synthetic.sqlite';real_popen=subprocess.Popen;actual_processes=[]
    def spawn(args,**kw):
        assert args[1:4]==['-m','uvicorn','research_service.app:app'];assert args[-2:]==['--port','8765'];assert Path(kw['cwd']).resolve()==a_root.resolve();assert Path(kw['env']['RESEARCH_DB'])==absolute_db
        mapped=[*args];mapped[-1]=str(p);kw['env']={**kw['env'],'PYTHONPATH':str(ROOT/'tests/launcher_guard_051'),'TEST051_EVENTS':str(RUN/'child-network.jsonl')}
        proc=real_popen(mapped,**kw);actual_processes.append(proc);spawned.append(dict(pid=proc.pid,original_port=8765,actual_port=p,database_argument=str(absolute_db),cwd=str(a_root),original_app='research_service.app:app'));return proc
    oldcwd=Path.cwd();caller1=RUN/'caller-one';caller2=RUN/'caller-two';caller1.mkdir();caller2.mkdir();health={}
    try:
      def cold_reuse():
        os.chdir(caller1)
        with patch.object(l,'build_opener',mapping(p)),patch.object(l.subprocess,'Popen',side_effect=spawn):
            l.ensure_service();assert absolute_db.exists();assert not (caller1/'data/synthetic.sqlite').exists();assert len(actual_processes)==1
            with build_opener(ProxyHandler({})).open('http://127.0.0.1:'+str(p)+'/health') as r:health.update(json.load(r))
            assert health['instance_id']==instance_identity(a_root,absolute_db);assert l.healthy();l.ensure_service();os.chdir(caller2);l.ensure_service();assert len(actual_processes)==1
        assert actual_processes[0].poll() is None;obs['cold_start_and_reuse']=dict(pid=actual_processes[0].pid,port=p,reuse_spawn_count=1,relative_db=str(effective_database(a_root)))
      check('actual cold uvicorn app startup same root DB reuse across two caller cwds single Popen',cold_reuse)
      def different_db():
        other=RUN/'must-not-create'/'other.sqlite';before=absolute_db.read_bytes()
        with patch.dict(os.environ,{'RESEARCH_DB':str(other)}),patch.object(l,'build_opener',mapping(p)),patch.object(l.subprocess,'Popen',side_effect=AssertionError('unexpected spawn')) as sp:
            assert not l.healthy()
            try:l.ensure_service();raise AssertionError('unexpected reuse')
            except RuntimeError as e:assert 'different/stale' in str(e)
            assert sp.call_count==0 and not other.exists() and not other.parent.exists()
        assert absolute_db.read_bytes()==before and actual_processes[0].poll() is None
      check('actual occupied service different DB rejected no Popen new DB parent or original DB mutation',different_db)
      def different_root():
        before=absolute_db.read_bytes()
        with patch.object(l,'ROOT',b_root),patch.dict(os.environ,{'RESEARCH_DB':str(absolute_db)}),patch.object(l,'build_opener',mapping(p)),patch.object(l.subprocess,'Popen',side_effect=AssertionError('unexpected spawn')) as sp:
            assert not l.healthy()
            try:l.ensure_service();raise AssertionError('unexpected reuse')
            except RuntimeError as e:assert 'different/stale' in str(e)
            assert sp.call_count==0 and not (b_root/'state').exists()
        assert absolute_db.read_bytes()==before and actual_processes[0].poll() is None;obs['root_comparison']=dict(same_code_hashes=True,different_identity=instance_identity(a_root,absolute_db)!=instance_identity(b_root,absolute_db),root_override='launcher ROOT redirected to exact second archive; same real occupied HTTP service')
      check('same code different checkout same DB rejected no spawn state creation or original process kill',different_root)
      def old_health():
        data={k:v for k,v in health.items() if k!='instance_id'};q=port();server=fake_server(q,data)
        try:
            with patch.object(l,'build_opener',mapping(q)),patch.object(l.subprocess,'Popen',side_effect=AssertionError('unexpected spawn')) as sp:
                assert not l.healthy()
                try:l.ensure_service();raise AssertionError('old health reused')
                except RuntimeError as e:assert 'different/stale' in str(e)
                assert sp.call_count==0
        finally:server.shutdown();server.server_close()
      check('real HTTP legacy health lacking instance_id rejected zero spawn',old_health)
      def privacy_canonical():
        expected=instance_identity(a_root,absolute_db);serialized=json.dumps(health);assert set(health)=={'status','mode','paid_sources','build_hash','instance_id','ui_build_hash','upstream_commit'};assert len(health['instance_id'])==64
        for secret in [str(a_root),str(absolute_db),'SYNTHETIC_SECRET_SENTINEL',str(a_root).replace('\\','/')]:assert secret not in serialized
        with patch.dict(os.environ,{'RESEARCH_DB':'data/../data/synthetic.sqlite','MODEL_NAME':'SYNTHETIC_SECRET_SENTINEL','OPENAI_API_KEY':'SYNTHETIC_SECRET_SENTINEL'}):assert effective_database(a_root)==absolute_db and instance_identity(a_root,effective_database(a_root))==expected
        if os.name=='nt':assert canonical_path(str(a_root).upper())==canonical_path(a_root)
        obs['full_health']=health;obs['privacy_note']='Exact health keys and full response inspected; only opaque hash, no paths/credentials/config. Identity is not authentication.'
      check('full real health no raw paths secrets or config and relative dot case normalization identity stable',privacy_canonical)
      def race():
        race_root=RUN/'race-root';snapshot(race_root);(race_root/'state').mkdir();ready=RUN/'lock.ready';release=RUN/'lock.release';lp=real_popen([sys.executable,str(Path(__file__).resolve()),'holder',str(race_root/'state/startup.lock'),str(ready),str(release)],cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        servers=[];q=port();original_sleep=time.sleep;retry=[]
        try:
            deadline=time.monotonic()+10
            while not ready.exists():
                if time.monotonic()>deadline:raise AssertionError('holder timeout')
                original_sleep(.03)
            def sleeping(seconds):
                if not retry:
                    retry.append('observed failed byte-lock attempt');servers.append(fake_server(q,{'status':'ok','instance_id':'foreign'}));release.touch()
                original_sleep(seconds)
            no_db=race_root/'uncreated/db.sqlite'
            with patch.object(l,'ROOT',race_root),patch.dict(os.environ,{'RESEARCH_DB':str(no_db)}),patch.object(l,'build_opener',mapping(q)),patch.object(l.subprocess,'Popen',side_effect=AssertionError('spawn after occupation')) as sp,patch.object(l.time,'sleep',side_effect=sleeping):
                try:l.ensure_service();raise AssertionError('foreign service accepted after lock')
                except RuntimeError as e:assert 'different/stale' in str(e)
                assert retry and sp.call_count==0 and not no_db.exists();assert not (race_root/'state/service.log').exists()
            obs['lock_race']=dict(actual_separate_holder_pid=lp.pid,observed_lock_wait=True,foreign_http_started_while_waiting=True,rejected_after_lock=True,popen_calls=0,new_db=False)
        finally:
            release.touch()
            try:lp.wait(timeout=5)
            except subprocess.TimeoutExpired:lp.kill();lp.wait()
            for server in servers:server.shutdown();server.server_close()
      check('real separate process startup lock contention then newly occupied port rechecked before spawn',race)
      def no_external():
        ev=[json.loads(x) for x in (RUN/'child-network.jsonl').read_text().splitlines()];assert any(x['kind']=='guard_loaded' for x in ev);assert not any(x['kind'].startswith('blocked') for x in ev);obs['child_network_events']=ev;assert all(':8765/' not in x['actual'] and ':8766/' not in x['actual'] for x in requests)
      check('child fence active zero external attempts all actual HTTP on isolated ports',no_external)
    finally:
      os.chdir(oldcwd)
      for proc in actual_processes:
        if proc.poll() is None:proc.kill()
        proc.wait(timeout=10)
    unchanged=all(digest((a_root/k).read_bytes())==v and digest((b_root/k).read_bytes())==v for k,v in ha.items())
    d=dict(role='testing',iteration=51,snapshot=dict(commit='bb95e8d',handoff='8c8567d',hashes=ha,unchanged=unchanged),checks=checks,observations=obs,launcher_http_requests=requests,spawned=spawned,runtime_dir=str(RUN),limits=['Production source unchanged. Runtime test seams translate only literal health URL8765 to chosen loopback port and real Popen --port argument; actual original uvicorn research_service.app:app and lifespan/Store/identity run unchanged','Different-root case binds launcher ROOT to second byte-identical checkout; does not install/launch a second MCP plugin','Lock race uses actual Windows byte lock held by separate test process and a real foreign HTTP listener; legacy health is controlled HTTP fixture','No primary8765/8766 contact or deployment, no source/model tasks; no claim of authentication or all environment-config identity','All spawned test Uvicorn/lock-holder PIDs terminated; production service untouched'])
    s=json.dumps(d,ensure_ascii=False,indent=2);(ROOT/'reports/testing-051-evidence.json').write_text(s,encoding='utf-8');(ROOT/'reports/testing-051.html').write_text('<!doctype html><meta charset="utf-8"><h1>051 launcher实例身份P1独立验收</h1><p>复现：.venv/Scripts/python.exe tests/testing_launcher_051.py。固定bb95e8d本地归档、真实uvicorn/health/启动锁；仅测试边界映射随机端口，未部署/访问主8765。逐项通过数及局限如下。</p><pre>'+html.escape(s)+'</pre>',encoding='utf-8');(ROOT/'coordination/testing-status.json').write_text(s,encoding='utf-8');sys.stdout.reconfigure(encoding='utf-8');print(json.dumps(dict(checks=checks,snapshot_unchanged=unchanged),ensure_ascii=False,indent=2))
if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='holder':holder()
    else:main()

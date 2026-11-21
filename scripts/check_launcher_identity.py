import os,sys,json,hashlib,io,tempfile,shutil,socket,subprocess,time
from pathlib import Path
from unittest.mock import patch
from urllib.request import build_opener,ProxyHandler
ROOT=Path.cwd();sys.path.insert(0,str(ROOT))
import research_service.launcher as launcher
from research_service.instance_identity import effective_database,instance_identity,canonical_path
checks=[];records=[];children=[];real_open=build_opener(ProxyHandler({}));real_popen=subprocess.Popen
with tempfile.TemporaryDirectory(dir=ROOT/'work') as temp:
 root=Path(temp)/'checkout A';other=Path(temp)/'checkout B';root.mkdir();other.mkdir()
 for dest in [root,other]:shutil.copytree(ROOT/'research_service',dest/'research_service',ignore=shutil.ignore_patterns('__pycache__'))
 code=hashlib.sha256(b''.join(p.read_bytes() for p in sorted((root/'research_service').glob('*.py')))).hexdigest()
 def health(identity):return dict(status='ok',upstream_commit='ddd4db36208d9c8e49f3b2436efda97baecb5433',build_hash=code,instance_id=identity)
 class MockOpener:
  def __init__(self,data):self.data=data
  def open(self,*args,**kw):return io.BytesIO(json.dumps(self.data).encode())
 env={**os.environ};env.pop('RESEARCH_DB',None)
 with patch.dict(os.environ,env,clear=True),patch.object(launcher,'ROOT',root):
  db=effective_database(root);good=health(instance_identity(root,db))
  variants=[('same root/db',good,True),('different checkout same code',health(instance_identity(other,effective_database(other))),False),('same root different db',health(instance_identity(root,root/'other.db')),False),('same db different root',health(instance_identity(other,db)),False),('legacy missing instance',{k:v for k,v in good.items() if k!='instance_id'},False),('wrong code',{**good,'build_hash':'0'*64},False),('wrong identity type',{**good,'instance_id':True},False)]
  for name,data,expected in variants:
   with patch.object(launcher,'build_opener',return_value=MockOpener(data)),patch.object(launcher.subprocess,'Popen',side_effect=AssertionError('unexpected spawn')) as spawn:
    assert launcher.healthy()==expected
    if expected:launcher.ensure_service()
    else:
     try:launcher.ensure_service();raise AssertionError('mismatch accepted')
     except RuntimeError as exc:assert 'no process was killed' in str(exc)
    assert spawn.call_count==0
   records.append(dict(case=name,healthy=expected,spawn=0))
  checks.append('seven actual healthy/ensure_service mocked-response identity/code cases; mismatches refuse with zero spawn')
  with patch.dict(os.environ,{'RESEARCH_DB':'state/../state/custom.sqlite3'}):
   prior=Path.cwd();os.chdir(other)
   try:assert effective_database(root)==(root/'state/custom.sqlite3').resolve()
   finally:os.chdir(prior)
   assert instance_identity(root/'./',effective_database(root))==instance_identity(root,root/'state/custom.sqlite3')
   if os.name=='nt':assert instance_identity(str(root).swapcase(),str(effective_database(root)).swapcase())==instance_identity(root,effective_database(root))
  checks.append('relative database anchored to checkout across caller cwd; dot/case normalization')
  identity=instance_identity(root,db)
  with patch.dict(os.environ,{'OPENAI_API_KEY':'SYNTHETIC_SECRET_NOT_FOR_HEALTH','RESEARCH_MODEL_CONFIG':'SYNTHETIC_CONFIG_NOT_FOR_ID'}):assert instance_identity(root,db)==identity
  checks.append('identity contains only root/database/version, independent of credentials/model config')
  with patch.object(launcher,'healthy',return_value=False),patch.object(launcher,'refuse_occupied_service',side_effect=[None,RuntimeError('occupied after lock')]),patch.object(launcher.subprocess,'Popen',side_effect=AssertionError('race spawn')):
   try:launcher.ensure_service();raise AssertionError('occupied lock race ignored')
   except RuntimeError as exc:assert 'occupied after lock' in str(exc)
  checks.append('occupied-port check repeated after startup lock, before spawn')
 # Real uvicorn process at an isolated dynamically allocated loopback port, never 8765.
 sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1];sock.close();assert port!=8765
 (root/'fixture_app.py').write_text("import asyncio,signal\nfrom research_service.app import app\n@app.get('/fixture-stop')\nasync def stop():\n asyncio.get_running_loop().call_later(.1,signal.raise_signal,signal.SIGINT)\n return {'ok':True}\n",encoding='utf-8')
 class MappedOpener:
  def open(self,url,**kwargs):
   assert url=='http://127.0.0.1:8765/health',url
   return real_open.open(f'http://127.0.0.1:{port}/health',**kwargs)
 def launch(args,**kwargs):
  assert args[1:]==['-m','uvicorn','research_service.app:app','--host','127.0.0.1','--port','8765'],args
  args=list(args);args[3]='fixture_app:app';args[-1]=str(port)
  process=real_popen(args,**kwargs);children.append(process);return process
 try:
  with patch.dict(os.environ,{'RESEARCH_DB':'state/identity-fixture.sqlite3'}),patch.object(launcher,'ROOT',root),patch.object(launcher,'build_opener',return_value=MappedOpener()),patch.object(launcher.subprocess,'Popen',side_effect=launch) as spawn:
   prior=Path.cwd();os.chdir(other)
   try:launcher.ensure_service()
   finally:os.chdir(prior)
   assert len(children)==1 and launcher.healthy();launcher.ensure_service();assert len(children)==1
   with real_open.open(f'http://127.0.0.1:{port}/health') as response:live=json.load(response)
   expected_db=(root/'state/identity-fixture.sqlite3').resolve();assert expected_db.is_file();assert not (other/'state/identity-fixture.sqlite3').exists();assert live['instance_id']==instance_identity(root,expected_db)
   encoded=json.dumps(live);assert str(root) not in encoded and str(expected_db) not in encoded and 'SYNTHETIC_SECRET' not in encoded;assert set(live)=={'status','mode','paid_sources','build_hash','instance_id','ui_build_hash','upstream_commit'}
   checks.append('real uvicorn launch from unrelated cwd creates correct relative DB, matching health allows reuse with one process')
   for label,newroot,dbvalue in [('different database',root,'state/another.sqlite3'),('different checkout same database',other,str(expected_db))]:
    with patch.object(launcher,'ROOT',newroot),patch.dict(os.environ,{'RESEARCH_DB':dbvalue}):
     assert not launcher.healthy()
     try:launcher.ensure_service();raise AssertionError('live mismatch accepted')
     except RuntimeError as exc:assert 'no process was killed' in str(exc)
    assert len(children)==1 and children[0].poll() is None
   assert not (root/'state/another.sqlite3').exists();checks.append('real occupied service rejects different DB/root without spawn, kill, database creation or port change')
   checks.append('real health exposes opaque identity only; no raw paths or credential/config fields')
   records.append(dict(real_loopback_port=port,live_health=live,processes_started=len(children),production_port_accessed=False))
 finally:
  if children:
   try:
    with real_open.open(f'http://127.0.0.1:{port}/fixture-stop',timeout=3):pass
   except Exception:pass
   for child in children:child.wait(timeout=15)
result=dict(checks=checks,count=len(checks),records=records,main_service_8765_accessed=False,source_calls=0,model_calls=0,transport_note='Unit cases mock health JSON. Live cases only map launcher health URL and Popen port/app wrapper to temporary loopback fixture; real uvicorn loads copied actual app/identity code. Fixture adds graceful SIGINT stop route, never production.')
Path('work/coding-launcher-identity.json').write_text(json.dumps(result,indent=2));print(len(checks),'launcher identity contract groups passed')

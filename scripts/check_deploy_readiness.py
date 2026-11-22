import json,hashlib,sqlite3,subprocess,sys,datetime
from pathlib import Path
from urllib.request import build_opener,ProxyHandler
sys.path.insert(0,str(Path.cwd()))
from research_service.instance_identity import instance_identity
from research_service import launcher
root=Path.cwd();target=subprocess.check_output(['git','rev-parse','1a1fafa'],text=True).strip();opener=build_opener(ProxyHandler({}))
def get(path):
 with opener.open('http://127.0.0.1:8765'+path,timeout=5) as r:return json.load(r)
def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
health=get('/health');listing=get('/api/research');rows=listing['tasks'] if isinstance(listing,dict) else listing
base=json.loads(Path('reports/leader-deploy-preservation-055.json').read_text(encoding='utf-8'))
selected=[]
for old in base['before']['selected_tasks']:
 t=get('/api/research/'+old['task_id']);selected.append({'task_id':t['task_id'],'status':t['status'],'canonical_sha256':digest(t),'root055_unchanged':digest(t)==old['full_response_sha256']})
db=root/'state/research.sqlite3';con=sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)
alltasks=[json.loads(r[0]) for r in con.execute('select data from tasks')];active=[{'task_id':t['task_id'],'status':t['status']} for t in alltasks if t['status'] in ('queued','running')]
dbmatch=all(digest(next(t for t in alltasks if t['task_id']==r['task_id']))==digest(get('/api/research/'+r['task_id'])) for r in rows)
pending=con.execute("select count(*) from clarification_outbox where state='prepared'").fetchone()[0];con.close()
paths=subprocess.check_output(['git','ls-tree','-r','--name-only',target,'--','research_service','plugins','.mcp.json','pyproject.toml','requirements.lock.txt','requirements.gptr.lock.txt','upstream.lock.json'],text=True,encoding='utf-8').splitlines();manifest=[]
for f in paths:
 p=root/f;expected=subprocess.check_output(['git','rev-parse',target+':'+f],text=True).strip();actual=subprocess.check_output(['git','hash-object','--path='+f,f],text=True).strip();manifest.append({'path':f,'git_blob':expected,'matches_target':expected==actual,'disk_sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
cache=Path('C:/Users/liuchengji/.codex/plugins/cache/research-codex-local/codex-research-local/0.1.0/.mcp.json');installed=json.loads(cache.read_text(encoding='utf-8'));packaged=json.loads(Path('plugins/codex-research-local/.mcp.json').read_text(encoding='utf-8'))
r={'checked_at':datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(),'target_commit':target,'health_before':health,'expected_after':{'build_hash':hashlib.sha256(b''.join(p.read_bytes() for p in sorted((root/'research_service').glob('*.py')))).hexdigest(),'ui_build_hash':hashlib.sha256((root/'research_service/static/research.js').read_bytes()).hexdigest(),'instance_id':instance_identity(root,db),'upstream_commit':subprocess.check_output(['git','-C','upstream','rev-parse','HEAD'],text=True).strip()},'tasks':{'api_list_count':len(rows),'db_total':len(alltasks),'active_all_db':active,'api_list_matches_default_database':dbmatch,'prepared_launch_count':pending,'root055_selected':selected},'launcher':{'installed_config_matches_package':installed==packaged,'installed_config':installed,'loaded_module':str(Path(launcher.__file__).resolve()),'healthy_now_read_only':launcher.healthy(),'ensure_service_called':False},'manifest':manifest,'all_runtime_paths_match_target':all(x['matches_target'] for x in manifest),'runtime_diff':subprocess.check_output(['git','diff',target,'--name-only','--','research_service','plugins','.mcp.json','pyproject.toml','requirements.lock.txt','requirements.gptr.lock.txt','upstream.lock.json'],text=True),'upstream_dirty':subprocess.check_output(['git','-C','upstream','status','--porcelain'],text=True),'service_mutations':0,'restart':False,'source_calls':0,'model_calls':0,'x_credentials_read':False}
Path('work/coding-deploy-preflight.json').write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({k:r[k] for k in ['target_commit','health_before','expected_after','tasks','all_runtime_paths_match_target','runtime_diff','upstream_dirty']},ensure_ascii=False,indent=2))

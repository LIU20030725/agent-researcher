"""Local distribution and source inventory only; no package imports/network."""
import importlib.metadata as m,json,hashlib,re,subprocess
from pathlib import Path
root=Path(__file__).resolve().parents[1];locks={}
for name in ['requirements.lock.txt','requirements.gptr.lock.txt']:
 for line in (root/name).read_text().splitlines():
  if line.strip() and not line.startswith('#'):
   pkg,v=line.split('==');locks[pkg]=(v,name)
optional={name:Path.home()/('AppData/Local/pipx/pipx/venvs/'+env+'/Lib/site-packages') for name,env in [('bilibili-cli','bilibili-cli'),('bilibili-api-python','bilibili-cli'),('twitter-cli','twitter-cli'),('xclienttransaction','twitter-cli')]}
def norm(x):return re.sub('[-_.]+','-',x).lower()
def file(p):return dict(path=str(p.resolve()),sha256=hashlib.sha256(p.read_bytes()).hexdigest(),bytes=p.stat().st_size)
records=[]
for name in list(locks)+['gpt-researcher','codex-research-service']+list(optional):
 try:d=next(d for d in m.distributions(path=[str(optional[name])]) if norm(d.metadata['Name'])==norm(name)) if name in optional else m.distribution(name)
 except (m.PackageNotFoundError,StopIteration):records.append(dict(name=name,found=False));continue
 md=d.metadata;licenses=[]
 for f in d.files or []:
  if re.search(r'(^|/)(licenses?|licen[sc]e(?:[._-].*)?|notice(?:[._-].*)?|copying(?:[._-].*)?)($|/)',str(f),re.I):
   p=Path(d.locate_file(f))
   if p.is_file():licenses.append(file(p)|{'first_300_chars':p.read_text(encoding='utf-8',errors='replace')[:300]})
 meta=Path(d._path)/'METADATA'
 if not meta.exists():meta=Path(d._path)/'PKG-INFO'
 records.append(dict(name=name,found=True,version=d.version,locked_version=locks.get(name,(None,None))[0],lock_file=locks.get(name,(None,None))[1],environment='optional_pipx' if name in optional else 'project_venv',metadata=file(meta) if meta.exists() else None,license_expression=md.get('License-Expression'),license_metadata=(md.get('License') or '')[:1500],license_classifiers=[x for x in md.get_all('Classifier',[]) if x.startswith('License')],license_files=licenses,requires_python=md.get('Requires-Python'),requires_dist=md.get_all('Requires-Dist',[]),project_urls=md.get_all('Project-URL',[])))
sources=[root/p for p in ['README.md','pyproject.toml','requirements.lock.txt','requirements.gptr.lock.txt','upstream.lock.json','upstream/LICENSE','upstream/README.md','upstream/pyproject.toml','upstream/frontend/index.html','upstream/frontend/scripts.js','upstream/gpt_researcher/agent.py','upstream/gpt_researcher/scraper/utils.py']]
sources+=list((root/'research_service').glob('*.py'))+list((root/'upstream/frontend/vendor').rglob('*'))
for name,base in optional.items():
 package={'bilibili-api-python':'bilibili_api','bilibili-cli':'bilibili_cli','twitter-cli':'twitter_cli','xclienttransaction':'x_client_transaction'}[name]
 sources+=list((base/package).glob('*.py'))
 if name=='bilibili-api-python':sources += [base/package/'utils/network.py']
records_by_name={r['name']:r for r in records}
data=dict(project_head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip(),upstream_head=subprocess.check_output(['git','-C','upstream','rev-parse','HEAD'],cwd=root,text=True).strip(),upstream_tracked_status=subprocess.check_output(['git','-C','upstream','status','--porcelain','--untracked-files=no'],cwd=root,text=True).strip(),sources=[file(p) for p in sources if p.is_file()],distributions=records,network_calls=0,credential_access=False)
(root/'reports/dependency-provenance-raw.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
for name in ['gpt-researcher','fastapi','uvicorn','mcp','pydantic','httpx','httpcore','beautifulsoup4','lxml','tzdata','pymupdf','langchain-core','bilibili-cli','bilibili-api-python','twitter-cli','xclienttransaction']:
 r=records_by_name.get(name,{});print(json.dumps({k:r.get(k) for k in ['name','version','license_expression','license_metadata','license_classifiers']},ensure_ascii=True))

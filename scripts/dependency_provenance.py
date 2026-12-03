"""Strict local dependency/source provenance. No network or package installation."""
import hashlib,json,re,subprocess,sys,tomllib
from pathlib import Path
LOCKS=('requirements.lock.txt','requirements.gptr.lock.txt','requirements.build.lock.txt','requirements.artifacts.lock.txt')
UV_VERSION='0.11.21'
PIN='ddd4db36208d9c8e49f3b2436efda97baecb5433'
PATCHED_PIN='add18cdd5e3efbd8da61b0ceaa306918ed6726b5'
PATCHED_TREE='36f902c23e0e4b89bfa5109f01e89190397a5811'
UPSTREAM_REPOSITORY='https://github.com/assafelovic/gpt-researcher.git'
PATCH_PATH='patches/gpt-researcher-native-provider-retry.patch'
PATCH_SHA256='06dd89759829ee9d2ae4d3a6cfee1cac47d48dbe32f9ea05416dc8b10832da5d'

def upstream_patch(root):
    lock=json.loads((root/'upstream.lock.json').read_text(encoding='utf-8-sig'))
    expected={
        'repository':UPSTREAM_REPOSITORY,
        'checkout':'upstream',
        'commit':PIN,
        'base_commit':PIN,
        'patched_commit':PATCHED_PIN,
        'patched_tree':PATCHED_TREE,
        'patch':{'path':PATCH_PATH,'sha256':PATCH_SHA256},
    }
    if any(lock.get(key)!=value for key,value in expected.items()):
        raise ValueError('Wrong upstream lock pins')
    path=root/PATCH_PATH
    if not path.is_file() or not path.resolve().is_relative_to(root):
        raise ValueError('Missing/redirected upstream patch')
    patch=path.read_bytes()
    if hashlib.sha256(patch).hexdigest()!=PATCH_SHA256:
        raise ValueError('Upstream patch digest mismatch')
    return patch

def validate_upstream(root, *, checkout=None):
    root=Path(root).resolve()
    upstream=checkout or root/'upstream'
    upstream_patch(root)
    def git(*args):
        return subprocess.check_output(['git','--no-replace-objects','-C',str(upstream),*args],encoding='utf-8').strip()
    if upstream.resolve()!=upstream or Path(git('rev-parse','--show-toplevel')).resolve()!=upstream:
        raise ValueError('Upstream must be its own Git root')
    if git('status','--porcelain','--untracked-files=no'):
        raise ValueError('Modified tracked upstream')
    head=git('rev-parse','HEAD')
    # Read the actual commit object so shallow history and grafts cannot affect the check.
    headers=git('cat-file','commit',head).split('\n\n',1)[0].splitlines()
    parents=[line for line in headers if line.startswith('parent ')]
    if parents!=['parent '+PIN] or headers[0]!='tree '+PATCHED_TREE:
        raise ValueError('Upstream HEAD must directly apply the locked patch to the public base')
    return {'base_commit':PIN,'patched_commit':head,'patch':{'path':PATCH_PATH,'sha256':PATCH_SHA256}}

def validate_source_checkout(root):
 root=Path(root).resolve()
 if Path(subprocess.check_output(['git','-C',str(root),'rev-parse','--show-toplevel'],text=True,encoding='utf-8').strip()).resolve()!=root:raise ValueError('Selected checkout must be its Git root')
 validate_upstream(root)
 for name in ('research_service/__init__.py','research_service/launcher.py','upstream/gpt_researcher/__init__.py','upstream/frontend/index.html'):
  p=root/name
  if not p.is_file() or not p.resolve().is_relative_to(root):raise ValueError('Missing/redirected build source: '+name)

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def normalized(name):return re.sub(r'[-_.]+','-',name).lower()
def pins(root):
 result={}
 for name in LOCKS[:3]:
  for line in (root/name).read_text(encoding='utf-8-sig').splitlines():
   if not line.strip() or line.lstrip().startswith('#'):continue
   match=re.fullmatch(r'([\w.-]+)==([^\s]+)',line.strip())
   if not match:raise ValueError('Non-exact pin: '+name)
   package,version=match.groups();package=normalized(package)
   if package in result and result[package]!=version:raise ValueError('Conflicting pin: '+package)
   result[package]=version
 artifacts={}
 text=(root/LOCKS[3]).read_text(encoding='utf-8-sig').replace('\\\n',' ')
 for line in text.splitlines():
  line=line.strip()
  if not line or line.startswith('#'):continue
  match=re.fullmatch(r'([\w.-]+)==([^\s]+)((?:\s+--hash=sha256:[a-f0-9]{64})+)',line)
  if not match:raise ValueError('Missing or malformed distribution hash')
  name,version,_=match.groups();name=normalized(name)
  if name in artifacts:raise ValueError('Duplicate hash lock entry')
  artifacts[name]=version
 if result!=artifacts:raise ValueError('Artifact lock does not exactly match all version/build pins')
 build_artifacts={}
 for line in (root/'requirements.build.artifacts.lock.txt').read_text(encoding='utf-8-sig').replace('\\\n',' ').splitlines():
  line=line.strip()
  if not line or line.startswith('#'):continue
  match=re.fullmatch(r'([\w.-]+)==([^\s]+)((?:\s+--hash=sha256:[a-f0-9]{64})+)',line)
  if not match:raise ValueError('Missing/malformed build distribution hash')
  name,version,_=match.groups();name=normalized(name)
  if name in build_artifacts:raise ValueError('Duplicate build hash entry')
  build_artifacts[name]=version
 build_pins={}
 for line in (root/'requirements.build.lock.txt').read_text(encoding='utf-8-sig').splitlines():
  if line.strip() and not line.startswith('#'):
   n,v=line.strip().split('==');build_pins[normalized(n)]=v
 if build_pins!={'setuptools':'84.2.1','poetry-core':'2.5.0'}:raise ValueError('Unexpected build pins')
 if build_artifacts!=build_pins:raise ValueError('Build hash lock mismatch')
 project=tomllib.loads((root/'pyproject.toml').read_text(encoding='utf-8'))
 if project['build-system']['requires']!=['setuptools=='+result['setuptools']]:raise ValueError('Project build backend not exactly constrained')
 if result.get('poetry-core')!='2.5.0':raise ValueError('Unsupported upstream build constraint')
 return result

def source_files(root):
 files=set(LOCKS)|{'requirements.build.artifacts.lock.txt'}|{'pyproject.toml','upstream.lock.json','.codex-plugin/plugin.json','scripts/install_local.py','scripts/rebuild_local.py','scripts/dependency_provenance.py','scripts/package_plugin.py','scripts/prepare-media-runtime.ps1','patches/gpt-researcher-native-provider-retry.patch'}
 for folder in ('research_service','skills','assets'):
  files.update(p.relative_to(root).as_posix() for p in (root/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc')
 tracked=subprocess.check_output(['git','-C',str(root/'upstream'),'ls-files','-z']).decode().split('\0')
 files.update('upstream/'+p for p in tracked if p)
 result={}
 for name in sorted(files):
  p=root/name
  if not p.is_file() or not p.resolve().is_relative_to(root):raise ValueError('Missing/redirected source: '+name)
  result[name]=sha(p)
 return result

def environment():
 import importlib.metadata as metadata,platform
 prefix=Path(sys.prefix).resolve();distributions={};parents={};all_files={}
 for dist in metadata.distributions():
  name=normalized(dist.metadata['Name'])
  if name in distributions:raise ValueError('Duplicate installed distribution: '+name)
  files={}
  for relative in dist.files or []:
   if str(relative).endswith('.pyc'):continue
   raw=Path(dist.locate_file(relative));parent=raw.parent
   if parent not in parents:parents[parent]=parent.resolve()
   p=parents[parent]/raw.name
   if p.is_symlink():p=p.resolve()
   if not p.is_relative_to(prefix) or not p.is_file():raise ValueError('Missing/outside environment package file: '+name)
   key=p.relative_to(prefix).as_posix();digest=all_files.get(key) or sha(p);files[key]=digest;all_files[key]=digest
  if not files:raise ValueError('No installed file inventory: '+name)
  distributions[name]={'version':dist.version,'files':len(files),'files_sha256':hashlib.sha256(json.dumps(files,sort_keys=True).encode()).hexdigest()}
 for p in (prefix/'Lib/site-packages').rglob('*'):
  if p.is_file() and p.suffix!='.pyc' and '__pycache__' not in p.parts:
   key=p.relative_to(prefix).as_posix()
   if key not in all_files:
    if not p.resolve().is_relative_to(prefix):raise ValueError('Redirected unrecorded environment file')
    all_files[key]=sha(p)
 return {'installed_tree_sha256':hashlib.sha256(json.dumps(all_files,sort_keys=True).encode()).hexdigest(),'python':platform.python_version(),'platform':sys.platform,'machine':platform.machine(),'distributions':distributions}

def verify_versions(snapshot,expected):
 actual={k:v['version'] for k,v in snapshot['distributions'].items()}
 if actual!=expected:raise ValueError('Installed distribution set/version differs from exact dependency contract')

if __name__=='__main__':print(json.dumps(environment(),sort_keys=True))

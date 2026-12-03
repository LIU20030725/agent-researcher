"""Prepare a Windows local marketplace for an explicitly selected ready checkout.

No downloads, package installs, user-config writes, service starts or data deletes.
Existing output is only accepted byte-identically; changed output needs a new path.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

from dependency_provenance import pins, source_files, verify_versions, sha, validate_upstream

PIN = 'ddd4db36208d9c8e49f3b2436efda97baecb5433'
PROBE = r'''
import sys, json, socket, importlib.util, importlib.metadata as m
from pathlib import Path
def denied(*a, **k): raise RuntimeError('Installer probe networking disabled')
socket.socket.connect=denied; socket.socket.connect_ex=denied; socket.getaddrinfo=denied
requirements=json.loads(sys.stdin.read())
problems=[]
for name, expected in requirements.items():
    try: actual=m.version(name)
    except m.PackageNotFoundError: actual=None
    if actual != expected: problems.append(name + ': expected ' + expected + ', found ' + str(actual))
origins={}
for module in ('research_service','gpt_researcher'):
    spec=importlib.util.find_spec(module)
    origins[module]=spec.origin if spec else None
entry=any(e.name=='codex_saved' and e.value=='research_service.gptr_worker:SavedEvidenceRetriever' for e in m.entry_points(group='gpt_researcher.retrievers'))
print(json.dumps({'python':list(sys.version_info[:3]),'prefix':sys.prefix,'base_prefix':sys.base_prefix,'origins':origins,'dependency_errors':problems,'saved_retriever_entrypoint':entry}))
'''


class InstallError(ValueError):
    pass


def run(command, *, cwd, input=None, timeout=60):
    env={k:v for k,v in os.environ.items() if k.upper() in ('PATH','SYSTEMROOT','WINDIR','TEMP','TMP','SYSTEMDRIVE')}
    try:
        result=subprocess.run(command,cwd=cwd,env=env,input=input,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        raise InstallError('Could not run required local tool: '+str(command[0])) from None
    if result.returncode:
        raise InstallError('Local check failed: '+str(command[0])+' (exit '+str(result.returncode)+'). Verify executable and checkout; diagnostic output withheld.')
    return result.stdout.strip()


def validate_checkout(checkout, python=None):
    checkout=Path(checkout).resolve(strict=True)
    if not checkout.is_dir(): raise InstallError('Checkout must be an existing directory.')
    git=shutil.which('git')
    if not git: raise InstallError('Git is required for local upstream verification.')
    top=Path(run([git,'-C',str(checkout),'rev-parse','--show-toplevel'],cwd=checkout)).resolve()
    if top != checkout: raise InstallError('Selected checkout must be its own Git working-tree root.')
    needed=['upstream.lock.json','requirements.gptr.lock.txt','requirements.lock.txt','pyproject.toml',
            '.codex-plugin/plugin.json','skills/research/SKILL.md','research_service/launcher.py',
            'upstream/frontend/index.html','upstream/gpt_researcher/__init__.py']
    for relative in needed:
        file=checkout/relative
        if not file.is_file() or not file.resolve().is_relative_to(checkout):
            raise InstallError('Required checkout file missing/outside checkout: '+relative)
    try: upstream_provenance=validate_upstream(checkout)
    except ValueError as exc: raise InstallError(str(exc)) from None
    upstream=checkout/'upstream'
    python=Path(python).resolve(strict=True) if python else (checkout/'.venv/Scripts/python.exe').resolve(strict=True)
    if not python.is_file(): raise InstallError('Selected Python executable is missing.')
    requirements={}
    for lockfile in ('requirements.lock.txt','requirements.gptr.lock.txt'):
        for line in (checkout/lockfile).read_text(encoding='utf-8-sig').splitlines():
            line=line.strip()
            if not line or line.startswith('#'):continue
            match=re.fullmatch(r'([A-Za-z0-9_.-]+)==([^\s]+)',line)
            if not match: raise InstallError('Unsupported dependency lock entry in '+lockfile)
            name,version=match.groups()
            if name in requirements and requirements[name]!=version: raise InstallError('Conflicting dependency pins: '+name)
            requirements[name]=version
    try:
        requirements = pins(checkout)
    except ValueError as exc:
        raise InstallError(str(exc)) from None
    requirements.update({'gpt-researcher':'0.17.0','codex-research-service':'0.1.0'})
    info=json.loads(run([str(python),'-I','-c',PROBE],cwd=checkout,input=json.dumps(requirements)))
    if info['python'][:2]<[3,12]: raise InstallError('Python 3.12 or newer is required.')
    if Path(info['prefix']).resolve()==Path(info['base_prefix']).resolve():
        raise InstallError('Choose a prepared virtual environment, not a global Python installation.')
    if info['dependency_errors']:
        raise InstallError('Dependencies are not ready: '+'; '.join(info['dependency_errors'][:12])+'. Prepare this venv explicitly from the locks; installer downloads nothing.')
    for module,expected in [('research_service',checkout/'research_service/__init__.py'),('gpt_researcher',upstream/'gpt_researcher/__init__.py')]:
        found=info['origins'].get(module)
        if not found or Path(found).resolve()!=expected.resolve():
            raise InstallError(module+' resolves outside the selected checkout. Install the selected checkout editable into its venv; no package was changed.')
    if not info['saved_retriever_entrypoint']: raise InstallError('Saved-evidence retriever entry point is missing; reinstall the selected project editable.')
    receipt_path=python.parent.parent/'research-build-record.json'
    if not receipt_path.is_file(): raise InstallError('Missing verified rebuild receipt; explicitly run scripts/rebuild_local.py into a new venv. Installer downloads nothing.')
    receipt=json.loads(receipt_path.read_text(encoding='utf-8-sig'))
    upstream_commit=upstream_provenance['patched_commit']
    if receipt.get('schema_version')!=1 or receipt.get('upstream_commit')!=upstream_commit or Path(receipt.get('checkout','')).resolve()!=checkout or Path(receipt.get('venv','')).resolve()!=python.parent.parent:
        raise InstallError('Build receipt identity mismatch.')
    if receipt.get('source_files')!=source_files(checkout):raise InstallError('Source/lock/build files changed since verified rebuild; rebuild explicitly.')
    snapshot=json.loads(run([str(python),'-I',str(checkout/'scripts/dependency_provenance.py')],cwd=checkout,timeout=600))
    try: verify_versions(snapshot,requirements)
    except ValueError as exc: raise InstallError(str(exc)) from None
    if snapshot!=receipt.get('environment'):raise InstallError('Installed dependency files changed since verified rebuild.')
    return {'build_record':receipt,'build_record_sha256':sha(receipt_path),'checkout':str(checkout),'python':str(python),'upstream_commit':upstream_commit,'upstream_provenance':upstream_provenance,'python_version':info['python'],'dependencies_checked':len(requirements)}


def service_binding(service_url=None, db=None):
    """Explicit non-secret service identity; never starts or probes a service."""
    if bool(service_url) != bool(db):
        raise InstallError('--service-url and --db must be supplied together.')
    if not service_url: return {}
    try:
        url=urlsplit(service_url)
        valid=(url.scheme=='http' and url.hostname=='127.0.0.1'
               and url.port and not url.username and not url.password
               and url.path in ('','/') and not url.query and not url.fragment)
    except ValueError: valid=False
    if not valid: raise InstallError('Service URL must be an explicit HTTP loopback IP and port, without credentials/path/query.')
    raw=str(db)
    if raw.startswith(('\\\\','//')) or ':' in raw[2:]:
        raise InstallError('Database must be a local file, without UNC/device paths or alternate streams.')
    database=Path(db)
    if not database.is_absolute() or not database.is_file():
        raise InstallError('Database must be an existing absolute file path; nothing is created.')
    return {'RESEARCH_SERVICE_URL':service_url.rstrip('/'),'RESEARCH_DB':str(database.resolve(strict=True))}


def content_for(check):
    root=Path(check['checkout']);prefix='plugins/codex-research-local/'
    manifest=json.loads((root/'.codex-plugin/plugin.json').read_text(encoding='utf-8-sig'))
    if manifest.get('name')!='codex-research-local' or manifest.get('mcpServers')!='./.mcp.json' or manifest.get('skills')!='./skills/':
        raise InstallError('Unsupported plugin manifest wiring.')
    def encoded(value):return (json.dumps(value,ensure_ascii=False,indent=2)+'\n').encode('utf-8')
    server={'command':check['python'],'args':['-m','research_service.launcher']}
    if check.get('service_env'):
        binding=check['service_env']
        server['env']=service_binding(binding.get('RESEARCH_SERVICE_URL'),binding.get('RESEARCH_DB'))
    files={prefix+'.codex-plugin/plugin.json':encoded(manifest),
           prefix+'skills/research/SKILL.md':(root/'skills/research/SKILL.md').read_bytes(),
           prefix+'.mcp.json':encoded({'mcpServers':{'codex-research-local':server}}),
           '.agents/plugins/marketplace.json':encoded({'name':'research-codex-prepared','interface':{'displayName':'Agent Researcher 本地插件'},'plugins':[{'name':'codex-research-local','source':{'source':'local','path':'./plugins/codex-research-local'},'policy':{'installation':'AVAILABLE','authentication':'ON_INSTALL'},'category':'Productivity'}]})}
    from package_plugin import source_snapshot
    files.update({prefix+k:v for k,v in source_snapshot(root).items()})
    record={'schema_version':1,'kind':'local-checkout-reference-not-standalone',**check,
            'files':{k:hashlib.sha256(v).hexdigest() for k,v in files.items()},'state_policy':'state stays in checkout; never copied or deleted'}
    files['local-install-record.json']=encoded(record)
    return files


def prepare(check, output):
    output=Path(output).absolute()
    if output.is_symlink() or (hasattr(output,'is_junction') and output.is_junction()):raise InstallError('Output cannot be a symlink or junction.')
    output=output.resolve()
    files=content_for(check)
    if output.exists():
        if not output.is_dir(): raise InstallError('Output already exists and is not a generated directory.')
        expected_dirs={Path('.')}
        for name in files:
            expected_dirs.update(Path(name).parents)
        actual=set()
        for directory in sorted(expected_dirs,key=lambda p:len(p.parts)):
            here=output/directory
            if not here.is_dir() or here.is_symlink() or (hasattr(here,'is_junction') and here.is_junction()):
                raise InstallError('Existing output contains missing or redirected directories; nothing overwritten.')
            for entry in here.iterdir():
                relative=entry.relative_to(output)
                if entry.is_symlink() or (hasattr(entry,'is_junction') and entry.is_junction()):
                    raise InstallError('Existing output contains redirected entries; nothing overwritten.')
                if entry.is_dir():
                    if relative not in expected_dirs:raise InstallError('Existing output contains user/unrecognized directories; nothing overwritten.')
                else:actual.add(relative.as_posix())
        if actual==set(files) and all((output/name).read_bytes()==value for name,value in files.items()):
            return {'status':'unchanged','output':str(output),'checkout':check['checkout'],'data_preserved':True}
        raise InstallError('Output already exists with different/unrecognized content. Nothing overwritten; choose a new empty output path.')
    if not output.parent.is_dir(): raise InstallError('Output parent must already exist; choose an explicit local destination.')
    # A new sibling staging directory contains only fixed generated files. Rename
    # on Windows refuses an existing destination, including a concurrent creator.
    staging=Path(tempfile.mkdtemp(prefix='.research-package-',dir=output.parent))
    try:
        for name,value in files.items():
            dest=staging/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(value)
        os.rename(staging,output)
    except Exception:
        # Do not recursively remove a computed path on failure; preserve staging
        # for inspection rather than risk deleting unrelated data.
        raise InstallError('Could not publish new output; no existing target overwritten. Inspect generated staging: '+str(staging)) from None
    return {'status':'created','output':str(output),'checkout':check['checkout'],'data_preserved':True}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--checkout',required=True,help='Existing target Git checkout, never created/overwritten')
    parser.add_argument('--python',help='Prepared target virtualenv Python; default target/.venv/Scripts/python.exe')
    parser.add_argument('--output',help='New local marketplace directory; existing output accepted only byte-identically')
    parser.add_argument('--check-only',action='store_true',help='Validate without writing any package')
    parser.add_argument('--service-url',help='Explicit existing HTTP loopback service; requires --db')
    parser.add_argument('--db',help='Existing absolute database path; requires --service-url')
    args=parser.parse_args(argv)
    try:
        if os.name!='nt':raise InstallError('This local installer currently supports Windows only.')
        if not args.check_only and not args.output:raise InstallError('--output is required unless --check-only is used.')
        binding=service_binding(args.service_url,args.db)
        checked=validate_checkout(args.checkout,args.python)
        if binding: checked['service_env']=binding
        result={'status':'ready',**checked} if args.check_only else prepare(checked,args.output)
        print(json.dumps(result,ensure_ascii=True));return 0
    except (InstallError,OSError,ValueError,KeyError) as exc:
        print('Local installation refused: '+str(exc),file=sys.stderr);return 2


if __name__=='__main__':raise SystemExit(main())

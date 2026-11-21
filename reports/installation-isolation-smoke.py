"""Run only with the new isolated Python; no source/model requests or listeners."""
import asyncio,hashlib,importlib.metadata as metadata,json,os,socket,sys
from pathlib import Path
work=Path(os.environ['ISOLATION_WORK']).resolve();snapshot=work/'snapshot';venv=work/'venv'
assert Path(sys.prefix).resolve()==venv
assert os.environ['RESEARCH_DB']==str(work/'smoke.sqlite3')
loop=asyncio.new_event_loop();asyncio.set_event_loop(loop)
attempts=[]
def deny(*args,**kwargs):
    attempts.append('blocked_network_attempt')
    raise RuntimeError('Isolation smoke: real network prohibited')
socket.socket.connect=deny;socket.socket.connect_ex=deny;socket.getaddrinfo=deny
requirements={}
for name in ['requirements.lock.txt','requirements.gptr.lock.txt']:
    for line in (snapshot/name).read_text().splitlines():
        if line.strip() and not line.startswith('#'):
            package,version=line.split('==');requirements[package]=version
requirements.update({'gpt-researcher':'0.17.0','codex-research-service':'0.1.0'})
errors=[]
for package,version in requirements.items():
    try:actual=metadata.version(package)
    except metadata.PackageNotFoundError:actual=None
    if actual!=version:errors.append(dict(package=package,expected=version,actual=actual))
assert not errors,errors
import research_service,gpt_researcher,httpx,fastapi,mcp
from gpt_researcher import GPTResearcher
origins={m.__name__:str(Path(m.__file__).resolve()) for m in [research_service,gpt_researcher,httpx,fastapi,mcp]}
assert Path(research_service.__file__).resolve()==snapshot/'research_service/__init__.py'
assert Path(gpt_researcher.__file__).resolve()==snapshot/'upstream/gpt_researcher/__init__.py'
for module in [httpx,fastapi,mcp]:assert Path(module.__file__).resolve().is_relative_to(venv)
for path in sys.path:
    if 'site-packages' in path:assert Path(path).resolve().is_relative_to(venv),path
pth={p.name:p.read_text(encoding='utf-8',errors='replace') for p in (venv/'Lib/site-packages').glob('*.pth')}
assert 'shared.pth' not in pth
assert not any('research-codex\\.venv' in text or 'research-codex/.venv' in text for text in pth.values())
entries=[e.value for e in metadata.entry_points(group='gpt_researcher.retrievers') if e.name=='codex_saved']
assert entries==['research_service.gptr_worker:SavedEvidenceRetriever'],entries
from research_service.app import app,store
from research_service.mcp_server import mcp as server
async def smoke():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://localhost') as client:
        health=await client.get('/health');page=await client.get('/')
        assert health.status_code==200 and health.json()['status']=='ok'
        assert page.status_code==200 and '<html' in page.text.lower()
        tools=await server.list_tools()
        assert any(t.name=='create_research' for t in tools)
        return dict(health=health.json(),ui_status=page.status_code,mcp_tools=[t.name for t in tools])
try:result=loop.run_until_complete(smoke())
finally:store.db.close();loop.close()
result.update(python=sys.version,prefix=sys.prefix,base_prefix=sys.base_prefix,requirements_checked=len(requirements),dependency_errors=errors,origins=origins,sys_path=sys.path,pth=pth,saved_retriever_entrypoint=entries,network_attempts=attempts,listener_started=False,db=str(work/'smoke.sqlite3'))
(work/'smoke.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(result,ensure_ascii=True,indent=2))

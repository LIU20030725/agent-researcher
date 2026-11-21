"""Installed package origins and real MCP stdio protocol; never launches HTTP."""
import asyncio,hashlib,importlib.metadata as metadata,json,os,socket,sys,traceback
from pathlib import Path
WORK=Path(os.environ['PACKAGE_WORK']).resolve();target=WORK/'目标项目 中文';venv=target/'.venv'
assert Path(sys.prefix).resolve()==venv
attempts=[];original_connect=socket.socket.connect
def guard_connect(sock,address):
    if isinstance(address,tuple) and address[0] in ('127.0.0.1','::1') and any(f.name=='_fallback_socketpair' for f in traceback.extract_stack()):return original_connect(sock,address)
    attempts.append('denied_connect');raise RuntimeError('No real network allowed')
def deny(*a,**k):attempts.append('denied_network');raise RuntimeError('No real network allowed')
socket.socket.connect=guard_connect;socket.socket.connect_ex=deny;socket.getaddrinfo=deny
import research_service,gpt_researcher,httpx
from research_service import launcher
assert launcher.ROOT.resolve()==target
assert Path(research_service.__file__).resolve()==target/'research_service/__init__.py'
assert Path(gpt_researcher.__file__).resolve()==target/'upstream/gpt_researcher/__init__.py'
assert Path(httpx.__file__).resolve().is_relative_to(venv)
for entry in sys.path:
    if 'site-packages' in entry:assert Path(entry).resolve().is_relative_to(venv)
pth={p.name:p.read_text(encoding='utf-8',errors='replace') for p in (venv/'Lib/site-packages').glob('*.pth')};assert 'shared.pth' not in pth
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
server_code=r'''
import socket,traceback
original=socket.socket.connect
def guard(s,a):
 if isinstance(a,tuple) and a[0] in ('127.0.0.1','::1') and any(f.name=='_fallback_socketpair' for f in traceback.extract_stack()):return original(s,a)
 raise RuntimeError('stdio smoke external network prohibited')
def deny(*a,**k):raise RuntimeError('stdio smoke external network prohibited')
socket.socket.connect=guard;socket.socket.connect_ex=deny;socket.getaddrinfo=deny
from research_service.mcp_server import mcp
mcp.run(transport='stdio')
'''
async def main():
    env={k:v for k,v in os.environ.items() if k.upper() in ('PATH','SYSTEMROOT','WINDIR','TEMP','TMP','SYSTEMDRIVE')}
    env.update(PYTHONIOENCODING='utf-8',PYTHONNOUSERSITE='1',LITELLM_LOCAL_MODEL_COST_MAP='True',HF_HUB_OFFLINE='1')
    params=StdioServerParameters(command=sys.executable,args=['-I','-c',server_code],env=env,cwd=str(WORK/'调用目录 中文'))
    async with stdio_client(params) as (read,write):
        async with ClientSession(read,write) as session:
            initialized=await session.initialize();listed=await session.list_tools()
            names=[t.name for t in listed.tools];assert len(names)==13,names
            return dict(server=initialized.serverInfo.model_dump(),protocol=initialized.protocolVersion,tools=names)
result=asyncio.run(main())
assert not attempts,attempts
result.update(prefix=sys.prefix,base_prefix=sys.base_prefix,sys_path=sys.path,pth=pth,launcher_root=str(launcher.ROOT),research_service_origin=research_service.__file__,gptr_origin=gpt_researcher.__file__,real_network_attempts=attempts,listeners_started=False,launcher_ensure_service_called=False,stdio_entry='research_service.mcp_server.mcp.run; generated launcher not started because it owns 8765',shared_pth=False)
(WORK/'stdio-smoke.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(result,ensure_ascii=True,indent=2))

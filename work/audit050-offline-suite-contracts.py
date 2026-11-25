"""Pure soak CLI and in-process MCP registration/dispatch checks; no service."""
import argparse,ast,asyncio,json,os,re,sys
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
from offline_transport_guard import deny_external_network
attempts=[]
with deny_external_network(attempts),patch.dict(os.environ,{},clear=True),patch('subprocess.Popen',side_effect=AssertionError('process forbidden')):
    tree=ast.parse((ROOT/'work/audit050-soak.py').read_text())
    node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='safe_build_id')
    ns={'re':re,'argparse':argparse};exec(compile(ast.Module(body=[node],type_ignores=[]),'soak-validator','exec'),ns)
    for value in ('r5twq5ByXuir5lOezCBlr','new_051-build'):assert ns['safe_build_id'](value)==value
    for value in ('','../x','a/b','x?y','x#y','x\\y','x\n','中文','a'*129):
        try:ns['safe_build_id'](value)
        except argparse.ArgumentTypeError:pass
        else:raise AssertionError(value)
    import research_service.mcp_server as m
    async def verify():
        definitions={t.name:t for t in await m.mcp.list_tools()}
        assert definitions['get_native_research'].annotations.readOnlyHint is True
        assert definitions['fetch_native_image'].annotations.openWorldHint is True
        assert definitions['list_native_images'].annotations.readOnlyHint is True
        calls=[]
        def request(path,data=None):calls.append((path,data));return {'task_id':'a'*32,'status':'completed'}
        with patch.object(m,'request',request):
            for bad in ('../x','A'*32,'a'*31,'a'*32+'\n',123,None):
                before=len(calls)
                try:await m.mcp.call_tool('get_native_research',{'task_id':bad})
                except Exception:pass
                assert len(calls)==before
            await m.mcp.call_tool('get_native_research',{'task_id':'a'*32})
            assert calls==[('/api/native/tasks/'+'a'*32,None)]
            await m.mcp.call_tool('list_native_images',{'task_id':'a'*32})
            assert calls[-1]==('/api/native/tasks/'+'a'*32+'/images',None)
        return len(definitions)
    count=asyncio.run(verify())
assert not attempts
record={'case':'soak_and_native_mcp_contracts','status':'pass','registered_tools':count,'network_attempts':attempts,'scope':'validator and in-process actual MCP dispatcher with request mock; no stdio/Desktop activation, no HTTP route assertion'}
with (ROOT/'work/audit050-offline-suite.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(record)+'\n')
print(json.dumps(record))

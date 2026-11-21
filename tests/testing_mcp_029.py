import asyncio,hashlib,html,io,json,unittest
from unittest.mock import patch
import testing_mcp_028 as old
from offline_transport_guard import deny_external_network
ROOT=old.ROOT
class FixedTests(old.BoundaryTests):
    async def test_invalid_types_and_lengths_zero_http(self):
        for value in (None,123,True,[],{},'a'*31,'a'*33,'A'*32,'g'*32,'a'*32+'\n'):
            for fn,args in ((old.m.get_research,()),(old.m.cancel_research,()),(old.m.revise_research,([],)),(old.m.resume_research,()),(old.m.export_results,())):
                with self.assertRaises(ValueError):await self.call(fn,value,*args)
        self.assertEqual(self.paths,[])
    async def test_actual_mcp_dispatcher_validation_and_valid_get(self):
        def invoke(name,args):return asyncio.run(old.m.mcp.call_tool(name,args))
        for value in (self.task['task_id']+'/export?format=markdown',123,None):
            try:await asyncio.to_thread(invoke,'get_research',{'task_id':value})
            except Exception as exc:old.observations.setdefault('dispatcher_rejections',[]).append(type(exc).__name__)
            self.assertEqual(self.paths,[])
        result=await asyncio.to_thread(invoke,'get_research',{'task_id':self.task['task_id']})
        self.assertEqual(len(self.paths),1)
        old.observations['dispatcher_valid_get']=str(result)[:1000]
        self.assertIn(self.task['task_id'],str(result))
    async def test_direct_http_task_constraints(self):
        rows=[]
        for bad in ('a'*31,'a'*33,'A'*32,'g'*32,'null','123','%22'+self.task['task_id']+'%22',self.task['task_id']+'%3Fquery',self.task['task_id']+'%23fragment'):
            for method,suffix,body in [('GET','',None),('GET','/export',None),('POST','/cancel',{}),('POST','/revise',{'hard_conditions':[]}),('POST','/resume',{'mode':'assessment','model_call_limit':1})]:
                r=await self.client.request(method,'/api/research/'+bad+suffix,json=body)
                rows.append({'id':bad,'suffix':suffix,'status':r.status_code});self.assertEqual(r.status_code,422)
        good=await self.client.get('/api/research/'+self.task['task_id']);self.assertEqual(good.json(),self.task)
        missing=await self.client.get('/api/research/'+'0'*32);self.assertEqual(missing.status_code,404)
        # HTTP paths decode percent encoding before routing: encoded slash plus
        # export is the export route itself, not a malformed task-id parameter.
        encoded=await self.client.get('/api/research/'+self.task['task_id']+'%2Fexport')
        self.assertEqual(encoded.status_code,200);self.assertEqual(encoded.json(),self.task)
        self.assertEqual(self.store.get(self.task['task_id']),self.task)
        old.observations['http_constraints']={'invalid_cases':len(rows),'all_422':True,'valid_200':True,'missing_valid_404':True,'encoded_slash_export':'200 expected router normalization; MCP rejects encoded slash before HTTP'}
if __name__=='__main__':
    paths=[ROOT/'research_service'/n for n in ('mcp_server.py','app.py','models.py','storage.py')];before={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    attempts=[];stream=io.StringIO()
    with deny_external_network(attempts):r=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(FixedTests))
    after={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    data=dict(role='testing',iteration=29,run=r.testsRun,failures=len(r.failures)+len(r.errors),source_stable=before==after,source_hashes_before=before,source_hashes_after=after,unmocked_network_attempts=attempts,observations=old.observations,report='reports/testing-029.html',release_verdict='not_ready',limits=['Actual MCP call_tool dispatcher and registered functions, actual ASGI routes; HTTP bridge logs captured and socket/DNS denied','No installed cache stdio attestation in this round; source snapshot tested independently','HTTP URL encoded slash normalizes to export route; TaskId validates the resulting segment, MCP rejects original injected ID','028 original failure report retained; no live source/model'])
    (ROOT/'reports/testing-029-evidence.json').write_text(json.dumps(dict(result=data,execution=stream.getvalue()),ensure_ascii=False,indent=2),encoding='utf-8')
    (ROOT/'reports/testing-029.html').write_text('<!doctype html><meta charset="utf-8"><h1>MCP P1修复独立复验</h1><p>复现：.venv/Scripts/python.exe tests/testing_mcp_029.py。复用028全部原断言，新增真实MCP dispatcher类型/参数检查和45个直接HTTP非法segment。期望非法MCP task_id零HTTP，合法读取与导出不回归。失败open；通过仅限源码快照。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre><pre>'+html.escape(stream.getvalue())+'</pre>',encoding='utf-8')
    (ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');print(stream.getvalue());print('stable',before==after,'attempts',attempts)

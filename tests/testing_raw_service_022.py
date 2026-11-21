import asyncio,hashlib,html,io,json,socket,sys,tempfile,traceback,unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch,AsyncMock
import httpx
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from research_service.service import ResearchService
from research_service.storage import Store
from research_service.models import ResearchBrief,Revision
from research_service.bilibili_raw import BilibiliRaw
from testing_supplement_012 import Supplement
from testing_isolation_009 import Isolation
network_attempts=[];observations={}
BV='BV1234567890'
NAV={'code':0,'data':{'wbi_img':{'img_url':'https://example.invalid/'+'a'*32+'.png','sub_url':'https://example.invalid/'+'b'*32+'.png'}}}
ITEM={'bvid':BV,'title':'Fixture','pubdate':1700000000,'duration':'01:00'}

class RawService(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.store=Store(str(Path(self.tmp.name)/'db.sqlite'));self.service=ResearchService(self.store);self.requests=[]
        self.handler=None
        async def transport(req):
            self.requests.append(req.url.path)
            self.assertEqual(self.store.get(self.task_id)['calls_reserved'],self.initial_used+len(self.requests),'Reservation must precede HTTP transport dispatch')
            if self.handler:return await self.handler(req)
            if req.url.path.endswith('/nav'):return httpx.Response(200,json=NAV)
            if req.url.path.endswith('/type'):return httpx.Response(200,json={'code':0,'data':{'result':[ITEM]}})
            return httpx.Response(200,json={'code':0,'data':{**ITEM,'duration':60,'desc':'detail'}})
        self.adapter=BilibiliRaw(signer_python=sys.executable,transport=httpx.MockTransport(transport))
        self.adapter._sign=AsyncMock(side_effect=lambda params:params)
        self.factory=patch('research_service.service.BilibiliRaw.from_env',return_value=self.adapter);self.factory.start()
        self.initial_used=0
    async def asyncTearDown(self):
        for tid in list(self.service.workers):await self.service.cancel(tid)
        self.factory.stop();self.store.db.close();self.tmp.cleanup()
    async def execute(self,budget):
        brief=ResearchBrief(query='fixture',max_source_calls=budget)
        self.assertEqual(brief.bilibili_backend,'raw')
        task=self.service.create(brief);self.task_id=task['task_id'];await self.service.workers[self.task_id]
        got=self.store.get(self.task_id);observations[self._testMethodName]={'http_paths':self.requests[:],'calls_reserved':got['calls_reserved'],'source_runs':got['source_runs'],'status':got['status']};return got
    async def test_zero_budget_zero_transport(self):
        got=await self.execute(0);self.assertEqual(self.requests,[]);self.assertEqual(got['calls_reserved'],0)
    async def test_one_budget_no_partial_prepare(self):
        got=await self.execute(1);self.assertEqual(self.requests,[]);self.assertEqual(got['calls_reserved'],0)
    async def test_two_budget_prepare_search_no_fetch(self):
        got=await self.execute(2);self.assertEqual(len(self.requests),2);self.assertEqual(got['calls_reserved'],2);self.assertEqual(len(got['documents']),1)
        self.assertEqual([r['operation'] for r in got['source_runs'] if 'operation'in r],['prepare_search','search'])
    async def test_three_budget_each_http_accounted(self):
        got=await self.execute(3);self.assertEqual(len(self.requests),3);self.assertEqual(got['calls_reserved'],3)
        self.assertEqual(sum(r.get('provider_requests',0) for r in got['source_runs']),3)
        self.assertTrue(all(r['backend_version']=='bilibili-public-raw-v1' for r in got['source_runs']))
        self.assertEqual(got['documents'][0]['published_at'],'2023-11-14T22:13:20Z')
    async def test_prepare_error_stops_all_followups(self):
        async def error(req):return httpx.Response(429,json={})
        self.handler=error;got=await self.execute(3)
        self.assertEqual(len(self.requests),1);self.assertEqual(got['source_runs'][0]['status'],'rate_limited');self.adapter._sign.assert_not_awaited()
    async def test_cancel_after_search_dispatch_retains_two(self):
        entered=asyncio.Event()
        async def block(req):
            if req.url.path.endswith('/nav'):return httpx.Response(200,json=NAV)
            entered.set();await asyncio.Event().wait()
        self.handler=block
        t=self.service.create(ResearchBrief(query='fixture',max_source_calls=3));self.task_id=t['task_id']
        await asyncio.wait_for(entered.wait(),2);got=await self.service.cancel(t['task_id'])
        self.assertEqual(len(self.requests),2);self.assertEqual(got['calls_reserved'],2);self.assertEqual(got['source_runs'][-1]['status'],'unknown')
    async def test_raw_supplement_one_budget_cannot_borrow_old_balance(self):
        t=self.store.create(ResearchBrief(query='fixture',max_source_calls=5).model_dump());t.update(status='completed',calls_reserved=1);self.store.save(t)
        self.initial_used=1;self.task_id=t['task_id']
        self.service.revise(t['task_id'],Revision(hard_conditions=[],supplemental_queries={'bilibili':'new'},additional_source_calls=1))
        await self.service.workers[t['task_id']];got=self.store.get(t['task_id'])
        self.assertEqual(self.requests,[]);self.assertEqual(got['revision_delta']['new_source_calls'],0)

if __name__=='__main__':
    paths=[ROOT/'research_service'/n for n in ('service.py','models.py','bilibili_raw.py')]
    before={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    original=socket.socket.connect
    def deny(*a,**kw):network_attempts.append({'type':'unmocked_socket_or_dns'});raise RuntimeError('TEST external transport forbidden')
    def connect(sock,address):
        if isinstance(address,tuple) and address[0] in ('127.0.0.1','::1') and any(f.name=='_fallback_socketpair' for f in traceback.extract_stack()):return original(sock,address)
        return deny()
    results=[];logs=[]
    with patch.object(socket.socket,'connect',new=connect),patch.object(socket.socket,'connect_ex',new=deny),patch.object(socket,'getaddrinfo',new=deny):
        for label,klass in [('explicit CLI supplement',Supplement),('explicit CLI source isolation',Isolation),('default Raw actual service + MockTransport',RawService)]:
            output=io.StringIO();r=unittest.TextTestRunner(stream=output,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(klass));results.append({'suite':label,'run':r.testsRun,'failures':len(r.failures)+len(r.errors)});logs.append({'suite':label,'log':output.getvalue()})
    after={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    data={'role':'testing','iteration':22,'updated_at':datetime.now(timezone.utc).isoformat(),'suites':results,'unmocked_network_attempts':network_attempts,'network_guard':'socket connect/connect_ex/getaddrinfo denied; Windows internal socketpair only exempted; no child network paths used','source_hashes_before':before,'source_hashes_after':after,'source_stable':before==after,'observations':observations,'report':'reports/testing-022.html','release_verdict':'not_ready','limits':['Raw signer mocked here; its actual subprocess was checked in testing-016','CLI operation counts remain distinct from HTTP counts','Tavily free-account contract and live accounts not tested']}
    (ROOT/'reports/testing-022-evidence.json').write_text(json.dumps({'result':data,'executions':logs},ensure_ascii=False,indent=2),encoding='utf-8')
    doc='<!doctype html><html lang="zh"><meta charset="utf-8"><title>Testing 022</title><style>body{font:15px/1.7 system-ui;margin:32px}pre{white-space:pre-wrap}</style><h1>默认Raw与显式CLI预算回归</h1><p>复现：.venv/Scripts/python.exe tests/testing_raw_service_022.py。旧CLI测试显式bilibili_backend=cli，不再依赖默认值。默认Raw路径使用实际service和BilibiliRaw，在httpx传输出口计数，并在每次派发时核对持久化预留。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre>'
    for log in logs:doc+='<h2>'+html.escape(log['suite'])+'</h2><pre>'+html.escape(log['log'])+'</pre>'
    doc+='<p>全程统一拒绝未mock的socket/DNS；未模拟外网尝试为零才成立，不能只依赖常量声明。原CLI已保留，但不声称其操作数等于HTTP数。失败open，当前快照不是发布验收。</p></html>'
    (ROOT/'reports/testing-022.html').write_text(doc,encoding='utf-8');(ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in data.items() if k not in ('source_hashes_before','source_hashes_after','observations')},ensure_ascii=False,indent=2))
    for log in logs:
        if 'FAILED' in log['log']:print(log['log'])

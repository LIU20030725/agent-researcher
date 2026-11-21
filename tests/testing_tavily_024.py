import asyncio,copy,hashlib,html,io,json,sys,tempfile,unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch,AsyncMock
import httpx
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from research_service.tavily import Tavily
from research_service.bilibili import SourceError
from research_service.service import ResearchService
from research_service.storage import Store
from research_service.models import ResearchBrief
from offline_transport_guard import deny_external_network
USAGE={'account':{'current_plan':'Researcher','plan_usage':999,'plan_limit':1000,'paygo_usage':0,'paygo_limit':0},'key':{'usage':0,'limit':1}}
observations={}
class TavilyTests(unittest.IsolatedAsyncioTestCase):
    async def test_null_key_limit_uses_account_remaining(self):
        v=copy.deepcopy(USAGE);v['key']['limit']=None
        t,requests=self.api(v);p=await t.preflight()
        self.assertEqual(p['free_remaining_observed'],1)
        v['account']['plan_usage']=1000
        t,requests=self.api(v)
        with self.assertRaises(SourceError) as e:await t.preflight()
        self.assertEqual(e.exception.status,'quota_exhausted')
    async def test_missing_or_invalid_key_limit_rejected(self):
        for value in ('MISSING',-1,True):
            v=copy.deepcopy(USAGE)
            if value=='MISSING':del v['key']['limit']
            else:v['key']['limit']=value
            t,requests=self.api(v)
            with self.assertRaises(SourceError):await t.preflight()
            self.assertEqual(len(requests),1)
    async def test_paygo_null_not_zero(self):
        for key in ('paygo_usage','paygo_limit'):
            v=copy.deepcopy(USAGE);v['account'][key]=None
            t,requests=self.api(v)
            with self.assertRaises(SourceError):await t.preflight()
            self.assertEqual(len(requests),1)
    def api(self,usage=None,search_status=200):
        requests=[]
        def handler(req):
            requests.append(req)
            return httpx.Response(200 if req.url.path=='/usage' else search_status,json=(USAGE if usage is None else usage) if req.url.path=='/usage' else {'results':[]})
        return Tavily(api_key='TEST_ONLY',enabled=True,free_only=True,paygo_disabled=True,transport=httpx.MockTransport(handler)),requests
    async def test_unconfigured_zero_http(self):
        t,requests=self.api();t.enabled=False
        with self.assertRaises(SourceError):await t.preflight()
        self.assertEqual(requests,[])
    async def test_missing_fields_paygo_and_paid_plan_rejected(self):
        variants=[]
        for key in ('paygo_usage','paygo_limit'):
            v=copy.deepcopy(USAGE);v['account'][key]=1;variants.append(v)
            v=copy.deepcopy(USAGE);del v['account'][key];variants.append(v)
        v=copy.deepcopy(USAGE);v['account']['current_plan']='Paid';variants.append(v)
        for value in variants:
            t,requests=self.api(value)
            with self.assertRaises(SourceError) as e:await t.preflight()
            self.assertEqual(e.exception.status,'unconfigured');self.assertEqual([r.url.path for r in requests],['/usage'])
    async def test_basic_flags_and_two_distinct_http(self):
        t,requests=self.api();permit=await t.preflight();self.assertEqual(len(requests),1)
        await t.search('fixture',permit=permit['permit']);self.assertEqual(len(requests),2)
        body=json.loads(requests[1].content)
        self.assertEqual(body,dict(query='fixture',max_results=2,topic='general',search_depth='basic',auto_parameters=False,include_answer=False,include_raw_content=False,include_images=False,include_usage=True))
        self.assertEqual([r.method for r in requests],['GET','POST'])
        observations['basic_request_body']=body
    async def test_single_permit_concurrent_use_one_dispatch(self):
        t,requests=self.api();permit=await t.preflight()
        results=await asyncio.gather(t.search('q',permit=permit['permit']),t.search('q',permit=permit['permit']),return_exceptions=True)
        self.assertEqual(sum(isinstance(r,SourceError) for r in results),1);self.assertEqual(len(requests),2)
    async def test_expired_permit_zero_search(self):
        t,requests=self.api()
        with patch('research_service.tavily.time.monotonic',return_value=100):permit=await t.preflight()
        with patch('research_service.tavily.time.monotonic',return_value=131):
            with self.assertRaises(SourceError):await t.search('q',permit=permit['permit'])
        self.assertEqual(len(requests),1)
    async def test_concurrent_permits_do_not_overreserve_last_credit(self):
        t,requests=self.api()
        permits=await asyncio.gather(t.preflight(),t.preflight(),return_exceptions=True)
        successful=[p for p in permits if isinstance(p,dict)]
        self.assertGreaterEqual(len(successful),1,'Fixture must authorize at least one permit')
        observations['one_observed_credit_concurrent_preflights']={'usage_requests':len(requests),'permits_issued':len(successful)}
        self.assertLessEqual(len(successful),1,'Both permits authorize the same last observed free credit')
    async def test_sequential_permits_do_not_overreserve_last_credit(self):
        t,requests=self.api();await t.preflight()
        with self.assertRaises(SourceError):await t.preflight()
    async def test_search_quota_failure_no_retry(self):
        t,requests=self.api(search_status=432);permit=await t.preflight()
        with self.assertRaises(SourceError) as e:await t.search('q',permit=permit['permit'])
        self.assertEqual(e.exception.status,'quota_exhausted');self.assertEqual(len(requests),2)

class ServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.store=Store(str(Path(self.tmp.name)/'db.sqlite'));self.service=ResearchService(self.store);self.requests=[]
        def handler(req):
            task=self.store.get(self.task_id);self.requests.append({'path':req.url.path,'calls_reserved_at_dispatch':task['calls_reserved'],'quota_at_dispatch':self.store.quota_status()})
            self.assertEqual(task['calls_reserved'],len(self.requests))
            return httpx.Response(200,json=USAGE if req.url.path=='/usage' else {'results':[]})
        self.service.tavily=Tavily(api_key='TEST_ONLY',enabled=True,free_only=True,paygo_disabled=True,transport=httpx.MockTransport(handler))
        self.service.web.search=AsyncMock();self.service.web.fetch=AsyncMock()
    async def asyncTearDown(self):self.store.db.close();self.tmp.cleanup()
    async def run_task(self,budget):
        t=self.service.create(ResearchBrief(query='fixture',sources=['web'],web_backend='tavily',max_source_calls=budget));self.task_id=t['task_id']
        await self.service.workers[t['task_id']];return self.store.get(t['task_id'])
    async def test_one_budget_no_usage_request(self):
        got=await self.run_task(1);self.assertEqual(self.requests,[]);self.assertEqual(got['calls_reserved'],0);self.service.web.search.assert_not_awaited()
    async def test_two_budget_persist_before_usage_and_search(self):
        got=await self.run_task(2);self.assertEqual(len(self.requests),2);self.assertEqual(got['calls_reserved'],2)
        self.assertEqual(self.requests[0]['quota_at_dispatch'],[])
        self.assertTrue(any(q['bucket']=='tavily:basic_search' and q['reserved']==1 for q in self.requests[1]['quota_at_dispatch']))
        self.service.web.search.assert_not_awaited();self.service.web.fetch.assert_not_awaited()
        observations['service_persistent_dispatches']=self.requests
    async def test_local_quota_exhausted_blocks_search_no_fallback(self):
        self.store.reserve_quota('tavily:basic_search','verified-reset-not-yet-available',1000,1000)
        got=await self.run_task(2);self.assertEqual(len(self.requests),1);self.assertEqual(got['calls_reserved'],1)
        self.service.web.search.assert_not_awaited();self.service.web.fetch.assert_not_awaited()
    async def test_missing_config_zero_dispatch_no_fallback(self):
        self.service.tavily.enabled=False;got=await self.run_task(2)
        self.assertEqual(self.requests,[]);self.assertEqual(got['calls_reserved'],0);self.service.web.search.assert_not_awaited()

if __name__=='__main__':
    paths=[ROOT/'research_service/tavily.py',ROOT/'research_service/service.py'];before={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    attempts=[];stream=io.StringIO()
    with deny_external_network(attempts):
        r=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(TavilyTests),unittest.defaultTestLoader.loadTestsFromTestCase(ServiceTests)]))
    after={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    data={'role':'testing','iteration':24,'updated_at':datetime.now(timezone.utc).isoformat(),'run':r.testsRun,'failures':len(r.failures)+len(r.errors),'source_hashes_before':before,'source_hashes_after':after,'source_stable':before==after,'unmocked_network_attempts':attempts,'observations':observations,'report':'reports/testing-024.html','release_verdict':'not_ready','usage_contract_authority':'synthetic fixtures; key.limit=null contract from reports/tavily-audit-initial.html; PAYGO switch not verified','limits':['adapter/service offline budget checks only','no account key read or live usage/search request','one-credit fixtures test reservation consistency, not official account schema correctness']}
    (ROOT/'reports/testing-024-evidence.json').write_text(json.dumps({'result':data,'execution':stream.getvalue()},ensure_ascii=False,indent=2),encoding='utf-8')
    doc='<!doctype html><html lang="zh"><meta charset="utf-8"><title>Testing 024</title><style>body{font:15px/1.7 system-ui;margin:32px}pre{white-space:pre-wrap}</style><h1>Tavily免费预算与许可独立测试</h1><p>复现：.venv/Scripts/python.exe tests/testing_tavily_024.py。实际适配器/服务/SQLite，httpx.MockTransport；统一socket/DNS拒绝未mock外网。合成usage采用Researcher账户；key.limit=null契约依据独立官方审计。023首轮Free夹具遭拒，不能把初轮失败归因实现。PAYGO开关并未由usage权威确认。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre><pre>'+html.escape(stream.getvalue())+'</pre><p>若1次可用额度发出2份有效许可，是P1本地预留一致性问题，表示可能重复使用同一余额快照，不证明已产生实际费用。每次usage检查也应占任务HTTP预算，search credit需独立持久化；测试包含无fallback。失败open；源码变化则仅作当前快照参考。</p></html>'
    (ROOT/'reports/testing-024.html').write_text(doc,encoding='utf-8');(ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(data,ensure_ascii=False,indent=2));print(stream.getvalue())


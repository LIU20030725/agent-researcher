"""Actual adapter fault injection; live probe is separately opt-in (--live)."""
import asyncio
import hashlib
import html
import io
import json
import sys
import tempfile
import time
import unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch,AsyncMock
import httpx

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from research_service.arxiv import Arxiv
from research_service.bilibili import SourceError
from research_service.service import ResearchService
from research_service.storage import Store
from research_service.models import ResearchBrief
FEED='<feed xmlns="http://www.w3.org/2005/Atom">{}</feed>'
def entry(identifier='2406.16308v1',dates=True):
    return '<entry><id>https://arxiv.org/abs/'+identifier+'</id><title>Test</title><summary>Abstract only</summary>'+('<published>2024-06-24T04:17:03Z</published>' if dates else '')+'</entry>'
observations={}

class Client:
    def __init__(self,response=None,handler=None): self.response=response;self.handler=handler;self.calls=[]
    async def __aenter__(self): return self
    async def __aexit__(self,*args): pass
    async def get(self,*args,**kw):
        self.calls.append(kw)
        if self.handler: return await self.handler(*args,**kw)
        return self.response

def client(code=200,body=None): return Client(httpx.Response(code,content=(FEED.format('') if body is None else body).encode()))

class ArxivTests(unittest.IsolatedAsyncioTestCase):
    async def query(self,c):
        with patch('research_service.arxiv.httpx.AsyncClient',return_value=c): return await Arxiv().search('anomaly detection')

    async def test_429_is_rate_limited_no_retry(self):
        c=client(429)
        with self.assertRaises(SourceError) as caught: await self.query(c)
        self.assertEqual(caught.exception.status,'rate_limited');self.assertEqual(len(c.calls),1)

    async def test_error_atom_200_not_empty(self):
        c=client(body=FEED.format('<entry><id>http://arxiv.org/api/errors#incorrect_id_format</id></entry>'))
        with self.assertRaises(SourceError) as caught: await self.query(c)
        self.assertEqual(caught.exception.status,'failed')

    async def test_nonatom_rejected(self):
        with self.assertRaises(SourceError): await self.query(client(body='<html>not Atom</html>'))

    async def test_malformed_xml_rejected(self):
        with self.assertRaises(SourceError): await self.query(client(body='<feed'))

    async def test_empty_feed_success(self): self.assertEqual(await self.query(client()),[])

    async def test_missing_date_explicit_unknown(self):
        docs=await self.query(client(body=FEED.format(entry(dates=False))))
        self.assertIsNone(docs[0]['published_at']); self.assertTrue(docs[0]['fetched_at'])
        self.assertEqual(docs[0]['read_depth'],'abstract')

    async def test_recorded_response_actual_parser(self):
        c=client(body=(ROOT/'reports/leader-arxiv-probe.xml').read_text(encoding='utf-8'))
        docs=await self.query(c)
        self.assertEqual([d['original_id'] for d in docs],['2406.16308v1','1610.06761v1'])
        self.assertEqual(docs[0]['published_at'],'2024-06-24T04:17:03Z')

    async def test_search_rejects_invalid_returned_id(self):
        docs=await self.query(client(body=FEED.format(entry('not-a-paper?x=1'))))
        observations['invalid_id_result']=docs
        self.assertEqual(docs,[],'Invalid returned ID must not become a document')

    async def test_fetch_rejects_input_before_network(self):
        c=client()
        with patch('research_service.arxiv.httpx.AsyncClient',return_value=c):
            with self.assertRaises(ValueError): await Arxiv().fetch('not-a-paper','q')
        self.assertEqual(c.calls,[])

    async def test_fetch_matches_requested_id(self):
        with patch('research_service.arxiv.httpx.AsyncClient',return_value=client(body=FEED.format(entry('1610.06761v1')))):
            with self.assertRaises(SourceError): await Arxiv().fetch('2406.16308v1','q')

    async def test_two_tasks_share_rate_and_concurrency_limit(self):
        active=0; peak=0; starts=[]
        async def handler(*a,**kw):
            nonlocal active,peak
            starts.append(time.monotonic());active+=1;peak=max(peak,active)
            await asyncio.sleep(.05)
            active-=1
            return httpx.Response(200,content=FEED.format('').encode())
        c=Client(handler=handler)
        with tempfile.TemporaryDirectory() as tmp:
            store=Store(str(Path(tmp)/'test.sqlite'))
            try:
                service=ResearchService(store)
                with patch('research_service.arxiv.httpx.AsyncClient',return_value=c):
                    tasks=[service.create(ResearchBrief(query='anomaly detection',sources=['arxiv'],max_source_calls=1)) for _ in range(2)]
                    workers=[service.workers[t['task_id']] for t in tasks]
                    await asyncio.wait_for(asyncio.gather(*workers),12)
                gap=starts[1]-starts[0]
                observations['cross_task_limit']={'peak_connections':peak,'start_gap_seconds':gap,'task_count':2,'each_task_budget':1}
                self.assertTrue(peak==1 and gap>=2.95,observations['cross_task_limit'])
            finally: store.db.close()

    async def test_cancel_stops_http_and_next_source(self):
        begun=asyncio.Event();cancelled=asyncio.Event()
        async def handler(*args,**kw):
            begun.set()
            try: await asyncio.Event().wait()
            except asyncio.CancelledError: cancelled.set();raise
        with tempfile.TemporaryDirectory() as tmp:
            s=Store(str(Path(tmp)/'test.sqlite'))
            try:
                service=ResearchService(s);service.source.search=AsyncMock()
                with patch('research_service.arxiv.httpx.AsyncClient',return_value=Client(handler=handler)):
                    task=service.create(ResearchBrief(query='q',sources=['arxiv','bilibili']))
                    await asyncio.wait_for(begun.wait(),3)
                    got=await service.cancel(task['task_id'])
                self.assertEqual(got['status'],'cancelled');self.assertTrue(cancelled.is_set());service.source.search.assert_not_called()
            finally: s.db.close()

    async def test_cancel_queued_task_never_dispatches_or_consumes_call(self):
        started=asyncio.Event(); requests=[]
        async def handler(*args,**kw):
            requests.append(kw['params']['search_query']); started.set()
            await asyncio.Event().wait()
        with tempfile.TemporaryDirectory() as tmp:
            s=Store(str(Path(tmp)/'test.sqlite'))
            try:
                service=ResearchService(s)
                with patch('research_service.arxiv.httpx.AsyncClient',return_value=Client(handler=handler)):
                    first=service.create(ResearchBrief(query='first',sources=['arxiv'],max_source_calls=1))
                    await asyncio.wait_for(started.wait(),4)
                    second=service.create(ResearchBrief(query='second',sources=['arxiv'],max_source_calls=1))
                    await asyncio.sleep(.1)
                    got=await service.cancel(second['task_id'])
                    await service.cancel(first['task_id'])
                observations['queued_cancel']={'requests':requests,'cancelled_status':got['status'],'calls_reserved':got['calls_reserved']}
                self.assertEqual((len(requests),got['calls_reserved'],got['status']),(1,0,'cancelled'),observations['queued_cancel'])
            finally: s.db.close()

    async def test_question_query_is_not_one_exact_phrase(self):
        question='Which anomaly detection methods support local industrial inspection with fewer than 100 normal images?'
        c=client()
        with patch('research_service.arxiv.httpx.AsyncClient',return_value=c): await Arxiv().search(question)
        actual=c.calls[0]['params']['search_query'];observations['technical_query']=actual
        self.assertNotEqual(actual,'all:"'+question+'"','Question currently forwarded as one phrase; no query planning')

async def live_pair():
    # Two sequential calls, never a concurrency stress test against real arXiv.
    rows=[]
    for query in ['Which anomaly detection methods support local industrial inspection with fewer than 100 normal images?','anomaly detection']:
        await asyncio.sleep(3.2)
        start=time.monotonic()
        try:
            docs=await Arxiv().search(query,2)
            rows.append(dict(query=query,status='success' if docs else 'empty',result_count=len(docs),ids=[d['original_id'] for d in docs],elapsed=time.monotonic()-start))
        except SourceError as exc:
            rows.append(dict(query=query,status=exc.status,error=exc.message,elapsed=time.monotonic()-start))
            if exc.status=='rate_limited': break
    return rows

if __name__=='__main__':
    before={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'research_service').glob('*.py')}
    stream=io.StringIO();result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(ArxivTests))
    live=asyncio.run(live_pair()) if '--live' in sys.argv else []
    data=dict(role='testing',iteration=5,updated_at=datetime.now(timezone.utc).isoformat(),offline_run=result.testsRun,offline_failures=len(result.failures)+len(result.errors),observations=observations,live_adapter_probes=live,live_scope='direct actual adapter only; not HTTP application end-to-end',source_hashes=before,report='reports/testing-005.html',release_verdict='not_ready')
    evidence=stream.getvalue()
    (ROOT/'reports/testing-005-evidence.json').write_text(json.dumps({'result':data,'unittest':evidence},ensure_ascii=False,indent=2),encoding='utf-8')
    doc='<!doctype html><html lang="zh"><meta charset="utf-8"><title>Testing 005</title><style>body{font:15px/1.7 system-ui;margin:32px}pre{white-space:pre-wrap}</style><h1>第五轮：实际arXiv适配器、任务并发与查询</h1><p>复现：.venv/Scripts/python.exe tests/testing_arxiv_005.py；加 --live 才会调用远端。故障注入使用实际Arxiv/ResearchService，模拟HTTP传输。无模型费用、Cookie或账号写入。</p><h2>官方依据</h2><p><a href="https://info.arxiv.org/help/api/tou.html">arXiv API Terms of Use，2026-11-21核查</a>：legacy API请求至少间隔3秒，单连接；限制适用于控制下机器总体，单任务预算不能替代全局限速。</p><p><a href="https://info.arxiv.org/help/api/user-manual.html">官方用户手册</a>：双引号形成词组查询，可用字段与布尔组合。应由规划层将技术问句转为适当英文检索短词，保留完整需求供条件判断；不能把没有规划的精确问句空结果解释为领域无论文。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre><h2>可复现步骤、预期与实际</h2><pre>'+html.escape(evidence)+'</pre><h2>分级和限制</h2><p>跨任务并发/间隔失败：P1 open；非法返回ID及fetch身份不匹配：P1 open；整句词组查询：P1查询规划缺口，离线仅证明发送语义，真实对照见live_adapter_probes。缺日期应保留未知，不能编造。取消通过仅证明模拟HTTP协程取消及不启动下一来源，不宣称撤回远端已发送请求。真实对照只代表这两个查询样本，不是总体召回率评测。应用HTTP arXiv端到端仍需另验。</p></html>'
    (ROOT/'reports/testing-005.html').write_text(doc,encoding='utf-8')
    (ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(data,ensure_ascii=False,indent=2));print(evidence)

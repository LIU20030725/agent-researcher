import asyncio,copy,hashlib,html,io,json,os,sys,tempfile,unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
import httpx
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from research_service import gptr,service as svc
from research_service.storage import Store
from research_service.models import ResearchBrief
from offline_transport_guard import deny_external_network
from testing_worker_020 import CONFIG,make_task
observations={}
class ResumeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory(ignore_cleanup_errors=True);self.d=Path(self.tmp.name)
        with patch.dict(os.environ,{'RESEARCH_DB':str(self.d/'import.sqlite')}):
            import research_service.app as appmod
        self.appmod=appmod;self.store=Store(str(self.d/'actual.sqlite'));self.service=svc.ResearchService(self.store)
        self.patches=[patch.object(appmod,'store',self.store),patch.object(appmod,'service',self.service),patch.object(gptr,'LEDGERS',self.d),patch.object(svc,'model_config',return_value=(CONFIG,'TEST_ONLY'))]
        for p in self.patches:p.start()
        self.client=httpx.AsyncClient(transport=httpx.ASGITransport(app=appmod.app),base_url='http://testserver')
        self.oldreport='# Saved report\r\n中文 original\n'
    async def asyncTearDown(self):
        for ident in list(self.service.workers):await self.service.cancel(ident)
        await self.client.aclose()
        for p in reversed(self.patches):p.stop()
        self.store.db.close();self.tmp.cleanup()
    def seed(self,checkpoint=True,success=False):
        t=self.store.create(ResearchBrief(query='fixture research',sources=['web'],hard_conditions=['local deployment'],max_source_calls=3).model_dump())
        t.update(status='waiting_for_input',documents=make_task()['documents'],report=self.oldreport if success else 'interrupted fallback',calls_reserved=2,source_runs=[dict(platform='web',status='unknown',result_count=0)],model_run=dict(status='success' if success else 'unknown',ledger=[dict(index=0,status='unknown',input_bytes_reserved=123,output_tokens_reserved=10)]))
        self.store.save(t)
        self.oldpath=gptr.ledger_path(t);self.oldpath.write_text(json.dumps(t['model_run']['ledger'][0])+'\n');self.oldbytes=self.oldpath.read_bytes()
        if checkpoint:self.oldpath.with_suffix('.report.json').write_text(json.dumps(dict(schema_version=1,report=self.oldreport,assessment_complete=False)),encoding='utf-8')
        return t
    async def wait(self,ident):
        worker=self.service.workers.get(ident)
        if worker:await worker
        return (await self.client.get('/api/research/'+ident)).json()
    async def real_resume(self,t,body=None):
        create=asyncio.create_subprocess_exec;self.audit=self.d/'audit.jsonl'
        async def launch(*args,**kw):
            current=self.store.get(t['task_id'])
            self.assertEqual(current['model_run']['reserved_budget']['max_calls'],1)
            kw['env'].update(PYTHONPATH=str(ROOT/'tests/assessment_worker_harness'),TEST_LEDGER=str(gptr.ledger_path(current)),TEST_AUDIT=str(self.audit),TEST_MODE='success')
            return await create(*args,**kw)
        with patch.object(asyncio,'create_subprocess_exec',launch):
            response=await self.client.post('/api/research/'+t['task_id']+'/resume',json=body or dict(mode='assessment',model_call_limit=1))
            self.assertEqual(response.status_code,200,response.text)
            return await self.wait(t['task_id'])
    async def test_checkpoint_new_revision_preserves_unknown_and_bytes(self):
        t=self.seed();got=await self.real_resume(t)
        self.assertEqual(got['revision_id'],2);self.assertEqual(got['report'].encode(),self.oldreport.encode())
        self.assertEqual(got['calls_reserved'],2);self.assertEqual(got['source_runs'],t['source_runs'])
        self.assertEqual(got['revisions'][0]['model_run'],t['model_run']);self.assertEqual(self.oldpath.read_bytes(),self.oldbytes)
        self.assertEqual(got['revision_delta']['new_source_calls'],0);self.assertEqual(got['assessment_run']['source_revision'],1)
        calls=[json.loads(x) for x in self.audit.read_text().splitlines()];self.assertEqual(len(calls),1);self.assertTrue(calls[0]['assessment'])
        exported=await self.client.get('/api/research/'+t['task_id']+'/export?format=markdown');self.assertEqual(exported.content,self.oldreport.encode())
        observations['real_service_resume']={'revision':got['revision_id'],'calls_reserved':got['calls_reserved'],'model_budget':got['model_run']['reserved_budget'],'assessment_run':got['assessment_run'],'dispatches':calls}
    async def test_extra_request_fields_rejected_and_valid_resume_uses_stored_success(self):
        t=self.seed(checkpoint=False,success=True)
        body=dict(mode='assessment',model_call_limit=1,report='FORGED',prior_task={'report':'FORGED','model_run':{'status':'success'}},status='success')
        response=await self.client.post('/api/research/'+t['task_id']+'/resume',json=body)
        self.assertEqual(response.status_code,422)
        self.assertEqual({row['loc'][-1] for row in response.json()['detail'] if row['type']=='extra_forbidden'},
                         {'report','prior_task','status'})
        self.assertEqual(self.store.get(t['task_id']),t)
        got=await self.real_resume(t)
        self.assertEqual(got['report'],self.oldreport)
        observations['unknown_request_fields']='HTTP 422 for report/prior_task/status; a valid request uses the persisted report'
    async def test_untrusted_report_no_checkpoint_rejected_atomically(self):
        t=self.seed(checkpoint=False)
        r=await self.client.post('/api/research/'+t['task_id']+'/resume',json=dict(mode='assessment',model_call_limit=1,report='FORGED',prior_task={'report':'FORGED','model_run':{'status':'success'}}))
        self.assertEqual(r.status_code,422);self.assertEqual(self.store.get(t['task_id']),t)
        r=await self.client.post('/api/research/'+t['task_id']+'/resume',json=dict(mode='assessment',model_call_limit=1))
        self.assertEqual(r.status_code,409);self.assertEqual(self.store.get(t['task_id']),t)
    async def test_invalid_checkpoint_unknown_report_rejected(self):
        t=self.seed();self.oldpath.with_suffix('.report.json').write_text('{bad')
        r=await self.client.post('/api/research/'+t['task_id']+'/resume',json=dict(mode='assessment',model_call_limit=1))
        self.assertEqual(r.status_code,409);self.assertEqual(self.store.get(t['task_id']),t)
    async def test_missing_budget_and_over_ceiling_rejected(self):
        t=self.seed()
        for body,expected in [(dict(mode='assessment'),422),(dict(mode='assessment',model_call_limit=5),409)]:
            r=await self.client.post('/api/research/'+t['task_id']+'/resume',json=body);self.assertEqual(r.status_code,expected)
        self.assertEqual(self.store.get(t['task_id']),t)
    async def test_duplicate_active_resume_rejected(self):
        t=self.seed();entered=asyncio.Event();release=asyncio.Event()
        async def synth(*a,**kw):
            entered.set();await release.wait();return dict(ok=True,report=self.oldreport,model_ledger=[],engine='saved_report')
        with patch.object(svc,'synthesize',synth):
            url='/api/research/'+t['task_id']+'/resume';body=dict(mode='assessment',model_call_limit=1)
            self.assertEqual((await self.client.post(url,json=body)).status_code,200);await entered.wait()
            self.assertEqual((await self.client.post(url,json=body)).status_code,409);release.set();await self.wait(t['task_id'])
    async def test_coverage_persisted_returned_as_candidates_not_verified(self):
        t=self.seed();selected=t['documents'][0]['document_id'];omitted=t['documents'][1]['document_id']
        coverage=dict(runs=[dict(query='fixture',selected_ids=[selected],omitted_ids=[omitted],strategy='query_terms_then_platform_coverage')],full_text_verified=False)
        async def synth(*a,**kw):return dict(ok=True,report='mock report',model_ledger=[],retrieval_coverage=copy.deepcopy(coverage))
        with patch.object(svc,'synthesize',synth):
            r=await self.client.post('/api/research/'+t['task_id']+'/resume',json=dict(mode='report',model_call_limit=1));self.assertEqual(r.status_code,200)
            got=await self.wait(t['task_id'])
        expected={**coverage,'never_selected_ids':[omitted]}
        self.assertEqual(got['retrieval_coverage'],expected)
        exported=(await self.client.get('/api/research/'+t['task_id']+'/export')).json();self.assertEqual(exported['retrieval_coverage'],expected)
        reopened=Store(str(self.d/'actual.sqlite'))
        try:self.assertEqual(reopened.get(t['task_id'])['retrieval_coverage'],expected)
        finally:reopened.db.close()
        self.assertTrue(any(omitted in gap for gap in got['gaps']));self.assertEqual(got['status'],'partial')
        observations['coverage']=expected
if __name__=='__main__':
    paths=list((ROOT/'research_service').glob('*.py'));before={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    attempts=[];stream=io.StringIO()
    with deny_external_network(attempts):r=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(ResumeTests))
    after={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    data=dict(role='testing',iteration=26,updated_at=datetime.now(timezone.utc).isoformat(),run=r.testsRun,failures=len(r.failures)+len(r.errors),source_stable=before==after,source_hashes_before=before,source_hashes_after=after,unmocked_network_attempts=attempts,observations=observations,report='reports/testing-026.html',release_verdict='not_ready',limits=['Actual ASGI routes, service and SQLite; two actual worker subprocesses with mocked model','Coverage test supplies synthetic worker output: validates persistence/return only, not actual context selection or semantic usage','No browser UI or live source/model validation; unexpected JSON fields are ignored, not rejected'])
    (ROOT/'reports/testing-026-evidence.json').write_text(json.dumps(dict(result=data,execution=stream.getvalue()),ensure_ascii=False,indent=2),encoding='utf-8')
    (ROOT/'reports/testing-026.html').write_text('<!doctype html><meta charset="utf-8"><h1>服务层仅评估恢复与覆盖持久化</h1><p>复现：.venv/Scripts/python.exe tests/testing_resume_026.py。期望：可信旧报告、独立新revision预算、零来源请求、旧unknown不变、候选覆盖不冒充事实核验。测试断言与实际见下。失败open；源码变化则非稳定验收。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre><pre>'+html.escape(stream.getvalue())+'</pre>',encoding='utf-8')
    (ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');print(stream.getvalue());print(json.dumps({k:v for k,v in data.items() if k not in ('source_hashes_before','source_hashes_after','observations')},ensure_ascii=False))

"""Actual native coordinator + temporary SQLite; fake child process only."""
import asyncio, hashlib, html, json, os, sys, tempfile
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from offline_transport_guard import deny_external_network
from research_service.storage import Store
from research_service.native_research import NativePlan,NativeStart,NativeResearch,NativeConflict
checks=[];network=[]

class Process:
    def __init__(self, rows, block=False):
        self.stdin=self;self.stdout=self;self.rows=iter(rows);self.returncode=None;self.block=block;self.written=b'';self.terminated=False
    def write(self,data):self.written+=data
    async def drain(self):pass
    def close(self):pass
    async def readline(self):
        if self.block:await asyncio.Event().wait()
        try:return (json.dumps(next(self.rows))+'\n').encode()
        except StopIteration:return b''
    async def wait(self):self.returncode=0;return 0
    def terminate(self):self.terminated=True;self.returncode=-1

async def run_case(mode):
    with tempfile.TemporaryDirectory(prefix='phase1-independent-') as tmp:
        store=Store(str(Path(tmp)/'isolated.sqlite'))
        calls=[];child=Process([{'event':'source_started'},{'event':'source','source':{'url':'https://example.org/source','read_depth':'full_text'}},{'event':'model_started'},{'event':'report','markdown':'# Fixture\n[Source](https://example.org/source)'}],block=mode=='cancel_running')
        async def spawn(*args,**kwargs):calls.append((args,kwargs));return child
        service=NativeResearch(store,spawn=spawn)
        plan=NativePlan(query='fixture question',outline=['Overview','Comparison'],sources=['web'])
        saved=service.create_plan(plan)
        request=NativeStart(expected_hash=saved['plan_hash'],idempotency_key='a'*32,model='fixture-model',confirmed=True)
        try:
            if mode=='snapshot':
                plan.outline.append('mutated');saved['plan']['query']='mutated'
                read=service.get_plan(saved['plan_id']);assert read['plan']['query']=='fixture question' and len(read['plan']['outline'])==2;return
            if mode=='wrong_hash':
                request.expected_hash='0'*64
                try:await service.start(saved['plan_id'],request)
                except NativeConflict:pass
                else:raise AssertionError('stale confirmation accepted')
                assert not calls and not service.workers;return
            task=await service.start(saved['plan_id'],request);tid=task['task_id']
            if mode=='cancel_queued':
                result=await service.cancel(tid)
                assert result['status']=='cancelled' and not calls;return
            if mode=='idempotency':
                again=await service.start(saved['plan_id'],request);assert again['task_id']==tid
                bad=request.model_copy(update={'model':'different-model'})
                try:await service.start(saved['plan_id'],bad)
                except NativeConflict:pass
                else:raise AssertionError('conflicting key accepted')
            if mode=='cancel_running':
                await asyncio.sleep(0)
                await service.cancel(tid)
                assert service.get(tid)['status']=='cancelled' and child.returncode is not None
                cancel=Path(calls[0][1]['env']['RESEARCH_NATIVE_CANCEL_FILE'])
                assert not cancel.parent.exists(),'private cancellation directory leaked'
                return
            await asyncio.gather(*list(service.workers.values()))
            result=service.get(tid)
            assert result['status']=='completed' and len(calls)==1
            assert result['plan_hash']==saved['plan_hash']
            assert result['source_calls']==1 and result['model_calls']==1
            assert [e['sequence'] for e in result['events']]==list(range(1,len(result['events'])+1))
            assert result['sources'][0]['url'] in result['report']
            assert json.loads(child.written)['plan']==service.get_plan(saved['plan_id'])['plan']
            assert not Path(calls[0][1]['env']['RESEARCH_NATIVE_CANCEL_FILE']).parent.exists(),'private cancellation directory leaked'
            if mode=='env':assert all('API_KEY' not in k and 'AUTH_TOKEN' not in k for k in calls[0][1]['env'])
            if mode=='recover':
                result['status']='running';service.save(result);service.recover()
                assert service.get(tid)['status']=='interrupted' and len(calls)==1
        finally:
            for worker in list(service.workers.values()):worker.cancel()
            await asyncio.gather(*list(service.workers.values()),return_exceptions=True)
            store.db.close()

async def main():
    for mode in ('snapshot','wrong_hash','idempotency','env','recover','cancel_queued','cancel_running'):
        try:await run_case(mode);checks.append({'name':mode,'status':'pass'})
        except BaseException as e:checks.append({'name':mode,'status':'fail','error':type(e).__name__+': '+str(e)})

with deny_external_network(network),patch('asyncio.create_subprocess_exec',side_effect=AssertionError('process forbidden')),patch.dict(os.environ,{'FAKE_API_KEY':'never-real'}):asyncio.run(main())
result={'scope':'actual coordinator/SQLite; fake child output; not GPTR lifecycle or ASGI acceptance','checks':checks,'network_attempts':network,'source_sha256':hashlib.sha256((ROOT/'research_service/native_research.py').read_bytes()).hexdigest()}
out=ROOT/'reports/testing-phase1-coordinator'
out.with_suffix('.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
out.with_suffix('.html').write_text('<!doctype html><meta charset="utf-8"><h1>Coordinator offline verification</h1><p>Run .venv/Scripts/python tests/testing_phase1_coordinator.py. Isolated SQLite, fake process, zero live model/source calls. Failures remain open until application fix and rerun.</p><pre>'+html.escape(json.dumps(result,ensure_ascii=False,indent=2))+'</pre>',encoding='utf-8')
print(json.dumps(result,ensure_ascii=False));sys.exit(int(bool(network) or any(c['status']=='fail' for c in checks)))

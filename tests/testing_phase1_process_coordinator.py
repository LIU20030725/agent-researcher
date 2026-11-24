"""Actual native coordinator -> actual Python/native_worker.main, fixture execution only."""
import asyncio,hashlib,html,json,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from research_service.native_research import NativeResearch,NativePlan,NativeStart
from research_service.storage import Store
checks=[]
async def case(mode):
    with tempfile.TemporaryDirectory(prefix='phase1-process-coordinator-') as tmp:
        store=Store(str(Path(tmp)/'test.sqlite'));spawned=[]
        async def spawn(*args,**kwargs):
            assert args[1:]==('-m','research_service.native_worker')
            child=await asyncio.create_subprocess_exec(sys.executable,str(ROOT/'tests/phase1_worker_process_fixture.py'),**kwargs)
            spawned.append((child,kwargs['env']['RESEARCH_NATIVE_CANCEL_FILE']))
            return child
        service=NativeResearch(store,spawn=spawn)
        plan=service.create_plan(NativePlan(query='cancel' if mode!='import' else 'import',outline=['fixture'],sources=['web']))
        task=await service.start(plan['plan_id'],NativeStart(expected_hash=plan['plan_hash'],idempotency_key='b'*32,model='fixture',confirmed=True));tid=task['task_id']
        try:
            if mode=='early_cancel':await service.cancel(tid)
            elif mode=='cancel':
                for _ in range(100):
                    if any(e['event']=='fixture_entered' for e in service.get(tid)['events']):break
                    await asyncio.sleep(.1)
                else:raise AssertionError('fixture did not start')
                await service.cancel(tid)
            else:await asyncio.wait_for(asyncio.gather(*list(service.workers.values())),15)
            current=service.get(tid)
            assert current['status']==('completed' if mode=='import' else 'cancelled'),current
            assert not service.workers
            assert current['model_calls']==current['source_calls']==0
            for process,filename in spawned:
                assert process.returncode is not None
                assert not Path(filename).parent.exists()
            return {'name':mode,'status':'pass','spawned':len(spawned),'pids':[p.pid for p,_ in spawned],'events':[e['event'] for e in current['events']]}
        finally:
            if tid in service.workers:await service.cancel(tid)
            store.db.close()
async def main():
    for mode in ('import','cancel','early_cancel'):
        try:checks.append(await case(mode))
        except BaseException as e:checks.append({'name':mode,'status':'fail','error':type(e).__name__+': '+str(e)})
asyncio.run(main())
result={'scope':'actual coordinator/SQLite and actual child Python main; execute fixture prohibits model/source/child process','checks':checks,'hashes':{p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in ['research_service/native_worker.py','research_service/native_research.py']}}
base=ROOT/'reports/testing-phase1-process-coordinator'
base.with_suffix('.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
base.with_suffix('.html').write_text('<!doctype html><meta charset="utf-8"><h1>Real coordinator process verification</h1><p>Run .venv/Scripts/python tests/testing_phase1_process_coordinator.py. Isolated database, actual own Python worker entry, fixture execution with no models/sources. Checks import completion, cooperative cancellation, pre-start cancellation and private directory cleanup. Does not create a Codex child.</p><pre>'+html.escape(json.dumps(result,ensure_ascii=False,indent=2))+'</pre>',encoding='utf-8')
print(json.dumps(result,ensure_ascii=False));sys.exit(int(any(c['status']=='fail' for c in checks)))

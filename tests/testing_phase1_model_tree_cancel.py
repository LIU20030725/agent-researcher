"""Actual coordinator -> native worker -> NativeCodex -> fake server/leaf tree."""
import asyncio,hashlib,html,json,sys,tempfile,time
from pathlib import Path
import psutil
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from research_service.native_research import NativeResearch,NativePlan,NativeStart
from research_service.storage import Store
SCRIPT=ROOT/'tests/phase1_model_tree_fixture.py'
async def case(mode):
    with tempfile.TemporaryDirectory(prefix='phase1-owned-model-tree-') as temp:
        directory=Path(temp);store=Store(str(directory/'isolated.sqlite'));spawned=[];tracked={};tid=None
        result={'name':mode,'scope':'Actual coordinator/native_worker/NativeCodex protocol; own fake app-server and model leaf; normal/bind_fail use transport-only execute fixture','status':'failed'}
        def rows():
            path=directory/'events.jsonl'
            return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()] if path.exists() else []
        async def spawn(*args,**kwargs):
            assert args[1:]==('-m','research_service.native_worker')
            kwargs['env']['PHASE1_TREE_MODE']=mode
            process=await asyncio.create_subprocess_exec(sys.executable,str(SCRIPT),'--worker',temp,**kwargs)
            spawned.append((process,kwargs['env']['RESEARCH_NATIVE_CANCEL_FILE']));return process
        service=NativeResearch(store,spawn=spawn)
        try:
            saved=service.create_plan(NativePlan(query='Local fixture cancellation',outline=['Overview'],sources=['web']))
            task=await service.start(saved['plan_id'],NativeStart(expected_hash=saved['plan_hash'],idempotency_key='e'*32,model='fixture-no-model',confirmed=True));tid=task['task_id']
            for _ in range(200):
                observed=rows()
                if mode=='cancel' and any(row['event']=='leaf_started' for row in observed) and service.get(tid)['model_calls']==1:break
                if mode!='cancel' and not service.workers:break
                await asyncio.sleep(.1)
            else:raise AssertionError('fake dispatched model tree not ready')
            for item in observed:
                for pid in (item['pid'],item.get('child_pid')):
                    if pid and psutil.pid_exists(pid):tracked[pid]=psutil.Process(pid).create_time()
            result['tracked_pids']=sorted(tracked)
            result['before_cancel']={'status':service.get(tid)['status'],'model_calls':service.get(tid)['model_calls'],'source_calls':service.get(tid)['source_calls']}
            started=time.monotonic()
            if mode=='cancel':await service.cancel(tid)
            result['cancel_seconds']=round(time.monotonic()-started,3)
            await asyncio.sleep(.3)
            current=service.get(tid);events_before=len(current['events']);dispatches_before=sum(row['event']=='turn_dispatched' for row in rows())
            await asyncio.sleep(.3)
            remaining=[]
            for pid,created in tracked.items():
                try:
                    process=psutil.Process(pid)
                    if process.create_time()==created and process.is_running():remaining.append(pid)
                except psutil.NoSuchProcess:pass
            recorded_pids=sorted({pid for row in rows() for pid in (row['pid'],row.get('child_pid')) if pid})
            for pid in recorded_pids:
                try:
                    command=psutil.Process(pid).cmdline()
                    if str(SCRIPT) in command and temp in command and pid not in remaining:remaining.append(pid)
                except psutil.NoSuchProcess:pass
            result['recorded_pids_checked']=recorded_pids
            result.update(remaining_pids=remaining,fixture_events=rows(),task_status=current['status'],model_calls=current['model_calls'],source_calls=current['source_calls'],task_events=[e['event'] for e in current['events']],dispatches=dispatches_before)
            expected={'cancel':'cancelled','normal':'completed','bind_fail':'failed'}[mode]
            assert current['status']==expected
            assert current['model_calls']==(0 if mode=='bind_fail' else 1) and current['source_calls']==0
            if mode=='cancel':assert current['events'][-1]['event']=='cancelled' and not current['report']
            if mode=='normal':assert current['report']=='fixture completion' and any(row['event']=='leaf_started' for row in rows())
            assert current==json.loads(store.db.execute('SELECT data FROM native_tasks WHERE id=?',(tid,)).fetchone()[0])
            assert events_before==len(service.get(tid)['events']) and dispatches_before==sum(row['event']=='turn_dispatched' for row in rows())==(0 if mode=='bind_fail' else 1)
            assert not service.workers
            assert all(p.returncode is not None and not Path(marker).parent.exists() for p,marker in spawned)
            assert not remaining,'owned model descendants survived cancellation: '+str(remaining)
            if mode=='cancel':assert any(row['event']=='turn_interrupted' for row in rows())
            assert all(row.get('network_attempts',0)==0 for row in rows())
            result['status']='pass'
        except BaseException as e:result['error']=type(e).__name__+': '+str(e)
        finally:
            if tid and tid in service.workers:await service.cancel(tid)
            # Clean only this test's known processes, checking identity and args.
            cleaned=[]
            for item in rows():
                for pid in (item['pid'],item.get('child_pid')):
                    if not pid:continue
                    try:
                        process=psutil.Process(pid);command=process.cmdline()
                        if str(SCRIPT) in command and temp in command:
                            process.kill();process.wait(timeout=5);cleaned.append(pid)
                    except (psutil.NoSuchProcess,psutil.ZombieProcess):pass
            result['fixture_cleanup_pids']=cleaned
            await asyncio.sleep(.2)
            cleanup_remaining=[]
            for pid,created in tracked.items():
                try:
                    if psutil.Process(pid).create_time()==created:cleanup_remaining.append(pid)
                except psutil.NoSuchProcess:pass
            result['after_fixture_cleanup_remaining_pids']=cleanup_remaining
            if cleanup_remaining:result['status']='failed'
            store.db.close()
        return result
async def main():return [await case(mode) for mode in ('cancel','normal','bind_fail')]
result={'scope':'Own local fake model tree, no real token/source calls; not actual hosted-model cancellation','checks':asyncio.run(main())}
result['hashes']={name:hashlib.sha256((ROOT/'research_service'/name).read_bytes()).hexdigest() for name in ('native_worker.py','native_research.py','native_codex.py','codex_bridge.py','owned_job.py')}
out=ROOT/'reports/testing-phase1-model-tree-cancel'
out.with_suffix('.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
out.with_suffix('.html').write_text('<!doctype html><meta charset="utf-8"><h1>Dispatched fake model process tree cancellation</h1><pre>'+html.escape(json.dumps(result,ensure_ascii=False,indent=2))+'</pre>',encoding='utf-8')
print(json.dumps(result));sys.exit(int(any(c['status']!='pass' for c in result['checks'])))

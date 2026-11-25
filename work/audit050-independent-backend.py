"""Independent bounded offline checks; no author test imports or live services."""
import asyncio, json, sys, tempfile, uuid, shutil, hashlib
from pathlib import Path
from unittest.mock import patch
import httpx
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
from offline_transport_guard import deny_external_network
from research_service.storage import Store
from research_service.native_research import NativeResearch, NativePlan, NativeStart, NativeConflict
from research_service.native_drafts import NativeDrafts, CreateNativeDraft, DraftPlan, StartNativeDraft
from research_service.native_projects import NativeProjects, ContinueInput
from research_service.native_api import NativeAPI
from research_service.native_report_branches import ReportBranches
from research_service.native_worker import report_urls

class Sink:
    def write(self, _): pass
    async def drain(self): pass
    def close(self): pass

class CleanupRace:
    def __init__(self):
        self.stdin = Sink(); self.stdout = self; self.returncode = None
        self.reading = asyncio.Event(); self.cleaning = asyncio.Event(); self.release = asyncio.Event(); self.waits = 0
    async def readline(self):
        self.reading.set(); await asyncio.Future()
    async def wait(self):
        self.waits += 1
        if self.waits == 1: raise OSError('synthetic wait unavailable')
        self.cleaning.set(); await self.release.wait()
        raise OSError('synthetic cleanup exit remains unknown')
    def terminate(self): pass

class Replay:
    def __init__(self, events):
        self.stdin = Sink(); self.stdout = self; self.returncode = 0; self.events = iter(events)
    async def readline(self):
        event = next(self.events, None)
        await asyncio.sleep(0)
        return (json.dumps(event)+'\n').encode() if event else b''
    async def wait(self): return 0

async def launch(native):
    plan = native.create_plan(NativePlan(query='Independent synthetic boundary', outline=['Evidence'], sources=['web']))
    return await native.start(plan['plan_id'], NativeStart(expected_hash=plan['plan_hash'], idempotency_key=uuid.uuid4().hex, model='synthetic', confirmed=True))

async def run(focused=False):
    results = []
    def record(name, passed, **detail): results.append(dict(case=name, passed=bool(passed), **detail))
    with tempfile.TemporaryDirectory(prefix='independent050-') as directory:
        store = Store(str(Path(directory)/'test.sqlite'))
        try:
            process = CleanupRace()
            async def spawn(*a, **kw): return process
            native = NativeResearch(store, spawn=spawn)
            projects = NativeProjects(NativeDrafts(native))
            task = await launch(native); tid = task['task_id']
            await asyncio.wait_for(process.reading.wait(), 2)
            cancel1 = asyncio.create_task(native.cancel(tid))
            await asyncio.wait_for(process.cleaning.wait(), 2)
            control_dir = native.controls[tid].parent
            cancel2 = asyncio.create_task(native.cancel(tid))
            await asyncio.sleep(0)
            await asyncio.sleep(0)
            process.release.set()
            await asyncio.wait_for(asyncio.gather(cancel1, cancel2, return_exceptions=True), 2)
            saved = native.get(tid)
            blocked = False
            try: projects.continue_task(tid, ContinueInput(idempotency_key=uuid.uuid4().hex))
            except NativeConflict: blocked = True
            record('repeated_cancel_during_unknown_process_cleanup', saved.get('worker_cleanup_pending') and blocked and (control_dir/'cancel').exists(),
                   status=saved['status'], worker_cleanup_pending=saved.get('worker_cleanup_pending'), continuation_blocked=blocked,
                   process_exit_known=process.returncode is not None, cancel_signal_retained=(control_dir/'cancel').exists())
            if control_dir.exists(): shutil.rmtree(control_dir)

            caller_process=CleanupRace()
            async def caller_spawn(*a,**kw): return caller_process
            caller_native=NativeResearch(store,spawn=caller_spawn)
            caller_projects=NativeProjects(NativeDrafts(caller_native))
            caller_task=await launch(caller_native); caller_tid=caller_task['task_id']
            await asyncio.wait_for(caller_process.reading.wait(),2)
            worker=caller_native.workers[caller_tid]
            caller_cancel=asyncio.create_task(caller_native.cancel(caller_tid))
            await asyncio.wait_for(caller_process.cleaning.wait(),2)
            caller_dir=caller_native.controls[caller_tid].parent
            caller_cancel.cancel()
            await asyncio.sleep(0); await asyncio.sleep(0)
            caller_process.release.set()
            await asyncio.wait_for(asyncio.gather(caller_cancel,worker,return_exceptions=True),2)
            caller_saved=caller_native.get(caller_tid)
            caller_blocked=False
            try: caller_projects.continue_task(caller_tid,ContinueInput(idempotency_key=uuid.uuid4().hex))
            except NativeConflict: caller_blocked=True
            record('cancel_request_disconnect_preserves_unknown_exit_barrier',caller_saved.get('worker_cleanup_pending') and caller_blocked and (caller_dir/'cancel').exists(),worker_cleanup_pending=caller_saved.get('worker_cleanup_pending'),continuation_blocked=caller_blocked,cancel_signal_retained=(caller_dir/'cancel').exists())
            if caller_dir.exists(): shutil.rmtree(caller_dir)

            if not focused:
                dispatches=[]
                async def no_dispatch(*a, **kw):
                    dispatches.append(True)
                    raise AssertionError('Cancelled queued launch must not spawn')
                queued=NativeResearch(store,spawn=no_dispatch); drafts=NativeDrafts(queued)
                draft=drafts.create(CreateNativeDraft(plan=DraftPlan(query='Concurrent replay',outline=['One'],sources=['web'])))
                request=StartNativeDraft(expected_version=1,expected_hash=draft['plan_hash'],idempotency_key=uuid.uuid4().hex,model='synthetic',confirmed=True)
                first=await drafts.start(draft['draft_id'],request)
                # Queue cancellation first, then 16 competing confirms before worker runs.
                await queued.cancel(first['task_id'])
                replayed=await asyncio.gather(*(drafts.start(draft['draft_id'],request) for _ in range(16)))
                record('concurrent_confirm_after_prestart_cancel_never_replays', all(t['task_id']==first['task_id'] and t['status']=='cancelled' for t in replayed) and not dispatches and not queued.workers, confirmations=len(replayed),spawn_count=len(dispatches))

                events=[]; branches=ReportBranches(lambda name, **fields: events.append(dict(event=name, **fields)))
                class Writer:
                    async def _write_subtopic_report(self, topic):
                        await asyncio.sleep(0.001 if topic['task']=='left' else 0)
                        return {'report': topic['task']+' [evidence](https://example.org/A_(B))'}
                def fragment(topic, markdown):
                    branches.event('research_branch_fragment', markdown=markdown, question=topic['task'], validation='pending_final_report', final_report=False)
                writer=branches.detailed_type(Writer, on_fragment=fragment)()
                topics=[dict(task=x,_native_branch_id=branches.add(x,'gptr_detailed_subtopic')) for x in ('left','right')]
                await asyncio.gather(*(writer._write_subtopic_report(t) for t in topics))
                events += [dict(event='model_started'),dict(event='model_usage',usage={'total_tokens':7}),dict(event='model_completed'),dict(event='failed',error='synthetic_final_failure')]
                async def replay(*a,**kw): return Replay(events)
                native2=NativeResearch(store,spawn=replay); task2=await launch(native2)
                await native2.workers[task2['task_id']]
                saved2=native2.get(task2['task_id']); fragments=[e for e in saved2['events'] if e['event']=='research_branch_fragment']
                expected={t['task']:t['_native_branch_id'] for t in topics}
                record('concurrent_branch_fragments_persist_with_accounting_after_failure', len(fragments)==2 and all(e['branch_id']==expected[e['question']] and e['markdown'].startswith(e['question']) for e in fragments) and saved2['status']=='failed' and saved2['report']=='' and saved2['model_calls']==1 and saved2['usage']['events']==[{'total_tokens':7}], fragment_count=len(fragments), model_calls=saved2['model_calls'])
                store.db.close(); store=Store(str(Path(directory)/'test.sqlite'))
                reread=NativeResearch(store).get(task2['task_id'])
                record('reopened_database_exact_fragment_sequences',reread['events']==saved2['events'] and [e['sequence'] for e in reread['events']]==list(range(1,len(reread['events'])+1)))

            for reason in (('stop',None,'unexpected_vendor_reason') if focused else ('stop','length','content_filter','tool_calls','function_call',None,'unexpected_vendor_reason')):
                calls=[]; emitted=[]
                def respond(request):
                    calls.append(request)
                    return httpx.Response(200,json={'choices':[{'finish_reason':reason,'message':{'content':'synthetic partial text'}}], 'usage':{'prompt_tokens':2,'completion_tokens':3,'total_tokens':5,'credential':'never-persist'}})
                async with NativeAPI({'base_url':'https://synthetic.invalid/v1','model':'synthetic','max_output_tokens':64},'synthetic-secret',lambda n,**f:emitted.append(dict(event=n,**f)),transport=httpx.MockTransport(respond)) as api:
                    accepted=False
                    try: await api.complete('synthetic','fixture'); accepted=True
                    except ValueError: pass
                    if not accepted:
                        try: await api.complete('synthetic','second fixture')
                        except ValueError: pass
                # None preserves the explicitly retained gateway compatibility; explicit unknown must fail.
                expected_accept=reason in ('stop',None)
                if reason=='unexpected_vendor_reason':
                    assert any(e.get('error_code')=='api_unknown_finish_reason' and e.get('finish_reason')=='other' for e in emitted)
                    assert 'synthetic partial text' not in json.dumps(emitted)
                record('finish_reason_'+str(reason), accepted==expected_accept and len(calls)==1 and sum(e['event']=='model_completed' for e in emitted)==int(accepted), accepted=accepted, requests=len(calls), events=emitted)
            url='https://example.org/A_(B_(C))'
            for name, text, expected_urls in [('balanced',f'[source]({url})', {url}),('forged_suffix',f'[source]({url}/forged)',{url+'/forged'}),('prose_period_preserved_ambiguous',f'Source: {url}.', {url+'.'}),('adjacent_markdown',f'[a]({url})[b](https://example.net/e)',{url,'https://example.net/e'})]:
                if focused and name=='prose_period_preserved_ambiguous': continue
                got=report_urls(text); record('citation_'+name,got==expected_urls, actual=sorted(got),expected=sorted(expected_urls))
        finally: store.db.close()
    return results

if __name__=='__main__':
    attempts=[]
    with deny_external_network(attempts), patch('asyncio.create_subprocess_exec',side_effect=AssertionError('No real process permitted')):
        rows=asyncio.run(run(focused='--focused' in sys.argv))
    hashes={name:hashlib.sha256((ROOT/'research_service'/name).read_bytes()).hexdigest() for name in ('native_research.py','native_projects.py','native_api.py','native_worker.py','native_report_branches.py')}
    output=dict(initial_freeze='e99bb37',verified_code_freeze='fd2bd97' if '--focused' in sys.argv else None,focused='--focused' in sys.argv,source_sha256=hashes,results=rows,network_attempts=attempts,scope='independent temporary SQLite / synthetic process / MockTransport, no live model or source')
    Path(__file__).with_suffix('.json').write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(output,ensure_ascii=False,indent=2))
    raise SystemExit(int(any(not row['passed'] for row in rows) or bool(attempts)))

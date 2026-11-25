"""Offline lifecycle regression: fake process protocol, actual temporary SQLite."""
import asyncio
import json
import os
import shutil
import sys
import tempfile
import uuid
from pathlib import Path
from unittest.mock import patch
import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
from offline_transport_guard import deny_external_network
from research_service.storage import Store
from research_service.native_research import NativeResearch, NativePlan, NativeStart
from research_service.native_report_chat import NativeReportChat, ReportChatRequest, report_hash
from research_service.native_drafts import NativeDrafts, CreateNativeDraft, DraftPlan, StartNativeDraft
from research_service.native_chat import NativeChat, ChatRequest
from research_service.native_projects import NativeProjects, ContinueInput, NodeInput, RedoInput, SummaryInput
from research_service.native_research import NativeConflict
from research_service.native_api import NativeAPI


class Input:
    def write(self, data): pass
    async def drain(self): pass
    def close(self): pass


class Process:
    def __init__(self, events):
        self.stdin = Input()
        self.stdout = self
        self.events = iter(events)
        self.returncode = 0

    async def readline(self):
        event = next(self.events, None)
        return b'' if event is None else (json.dumps(event) + '\n').encode()

    async def wait(self): return self.returncode


class LiveProcess(Process):
    def __init__(self):
        super().__init__([])
        self.queue = asyncio.Queue()
        self.returncode = None

    async def readline(self):
        return (json.dumps(await self.queue.get()) + '\n').encode()

    async def wait(self):
        self.returncode = 0
        return 0

    def terminate(self): self.returncode = -15


class LateProcess(LiveProcess):
    def __init__(self, payload):
        super().__init__()
        self.payload = payload
        self.reading = asyncio.Event()
        self.late = False

    async def readline(self):
        if self.late: return b''
        self.reading.set()
        try:
            await asyncio.Future()
        except asyncio.CancelledError:
            self.late = True
            return self.payload


class CleanupFailureProcess(Process):
    def __init__(self):
        super().__init__([{'event': 'failed', 'error': 'synthetic_worker_failure'}])
        self.returncode = None

    async def wait(self): raise OSError('synthetic sensitive cleanup detail')
    def terminate(self): raise OSError('synthetic sensitive cleanup detail')


async def verify():
    cases = [
        ('blank_report', [{'event': 'report', 'markdown': ' \n'}], 'failed', ''),
        ('non_string_report', [{'event': 'report', 'markdown': {'bad': 'response'}}], 'failed', ''),
        ('failed_then_report', [{'event': 'failed', 'error': 'fixture_failure'}, {'event': 'report', 'markdown': 'late'}], 'failed', ''),
        ('duplicate_report', [{'event': 'report', 'markdown': 'first'}, {'event': 'report', 'markdown': 'late'}], 'completed', 'first'),
        ('valid_report', [{'event': 'report', 'markdown': '# Saved report'}], 'completed', '# Saved report'),
    ]
    results = []
    with tempfile.TemporaryDirectory(prefix='audit050-backend-') as directory:
        store = Store(str(Path(directory) / 'isolated.sqlite3'))
        try:
            for name, events, status, report in cases:
                async def spawn(*args, **kwargs): return Process(events)
                native = NativeResearch(store, spawn=spawn)
                plan = native.create_plan(NativePlan(query='Synthetic lifecycle', outline=['Findings'], sources=['web']))
                task = await native.start(plan['plan_id'], NativeStart(expected_hash=plan['plan_hash'], idempotency_key=uuid.uuid4().hex, model='fake', confirmed=True))
                await native.workers[task['task_id']]
                saved = native.get(task['task_id'])
                passed = saved['status'] == status and saved['report'] == report
                results.append({'case': name, 'pass': passed, 'actual_status': saved['status'], 'actual_report': saved['report'], 'expected_status': status, 'expected_report': report})
            # Cancel before the coroutine first runs: its finally block cannot clean up.
            saved.update(provider='api', report='Saved synthetic report')
            native.save(saved)
            chat = NativeReportChat(native)
            turn = chat.create(saved['task_id'], ReportChatRequest(expected_report_hash=report_hash(saved['report']), idempotency_key=uuid.uuid4().hex, message='Explain'))
            worker = chat.workers[turn['turn_id']]
            await chat.cancel(turn['turn_id'])
            await asyncio.gather(worker, return_exceptions=True)
            results.append({'case': 'queued_report_chat_cancel_cleanup', 'pass': not chat.workers and chat.get(turn['turn_id'])['status'] == 'cancelled', 'remaining_workers': len(chat.workers)})
            process = LiveProcess()
            spawned = asyncio.Event()
            async def live_spawn(*args, **kwargs):
                spawned.set()
                return process
            native = NativeResearch(store, spawn=live_spawn)
            task = await native.start(plan['plan_id'], NativeStart(expected_hash=plan['plan_hash'], idempotency_key=uuid.uuid4().hex, model='fake', confirmed=True))
            identity = task['task_id']
            await spawned.wait()
            native.pause(identity)
            native.resume(identity)
            process.queue.put_nowait({'event': 'paused', 'control_seq': 1, 'inflight_operations': {'model': 9}})
            for _ in range(20):
                if any(e['event'] == 'paused' for e in native.get(identity)['events']): break
                await asyncio.sleep(0)
            state = native.get(identity)
            results.append({'case': 'stale_pause_ack_does_not_revert_resume', 'pass': state['status'] == 'running' and state['control_seq'] == 2 and 'inflight_operations' not in state})
            process.queue.put_nowait({'event': 'source', 'source': {'url': 'https://example.invalid/saved', 'content': 'Synthetic saved content'}})
            for _ in range(20):
                if native.get(identity)['sources']: break
                await asyncio.sleep(0)
            await native.cancel(identity)
            state = native.get(identity)
            results.append({'case': 'cancel_inflight_retains_saved_sources_and_cleans_worker', 'pass': state['status'] == 'cancelled' and len(state['sources']) == 1 and not native.workers and not native.controls})
            for name, payload in [('report', b'{"event":"report","markdown":"Late result after cancellation"}\n'), ('failed', b'{"event":"failed","error":"late_failure"}\n'), ('malformed', b'{invalid json\n')]:
                late = LateProcess(payload)
                async def late_spawn(*args, **kwargs): return late
                native = NativeResearch(store, spawn=late_spawn)
                task = await native.start(plan['plan_id'], NativeStart(expected_hash=plan['plan_hash'], idempotency_key=uuid.uuid4().hex, model='fake', confirmed=True))
                await late.reading.wait()
                state = await native.cancel(task['task_id'])
                results.append({'case': 'cancel_wins_transport_late_' + name, 'pass': state['status'] == 'cancelled' and state['report'] == '', 'actual_status': state['status'], 'actual_report': state['report']})
            cleanup_process = CleanupFailureProcess()
            control_paths = []
            async def cleanup_spawn(*args, **kwargs):
                control_paths.append(Path(kwargs['env']['RESEARCH_NATIVE_CONTROL_FILE']))
                return cleanup_process
            native = NativeResearch(store, spawn=cleanup_spawn)
            task = await native.start(plan['plan_id'], NativeStart(expected_hash=plan['plan_hash'], idempotency_key=uuid.uuid4().hex, model='fake', confirmed=True))
            errors = await asyncio.gather(native.workers[task['task_id']], return_exceptions=True)
            state = native.get(task['task_id'])
            blocked = False
            try:
                NativeProjects(NativeDrafts(native)).continue_task(task['task_id'], ContinueInput(idempotency_key=uuid.uuid4().hex))
            except NativeConflict: blocked = True
            results.append({'case': 'cleanup_failure_releases_handles_retains_stop_signal_blocks_continue', 'pass': not native.workers and not native.controls and control_paths[0].with_name('cancel').exists() and state.get('worker_cleanup_pending') is True and blocked, 'remaining_workers': len(native.workers), 'remaining_controls': len(native.controls), 'uncaught_exception': type(errors[0]).__name__ if isinstance(errors[0], BaseException) else None})
            shutil.rmtree(control_paths[0].parent)  # Synthetic process only; test owns this temporary fixture.
        finally:
            store.db.close()
    return results


async def verify_timeouts():
    results = []
    config = {'base_url': 'https://fixture.invalid', 'model': 'fake', 'max_output_tokens': 100}
    with tempfile.TemporaryDirectory(prefix='audit050-timeout-') as directory:
        store = Store(str(Path(directory) / 'isolated.sqlite3'))
        try:
            native = NativeResearch(store)
            drafts = NativeDrafts(native)
            draft = drafts.create(CreateNativeDraft(plan=DraftPlan(query='Synthetic', outline=['Scope'], sources=['web'])))
            draft = drafts.get(draft['draft_id'])
            for mode in ('synchronous', 'asynchronous'):
                calls = []
                class TimeoutAPI:
                    def __init__(self, config, secret, event): self.event = event
                    async def __aenter__(self): return self
                    async def __aexit__(self, *args): pass
                    def complete(self, *args, **kwargs):
                        calls.append(mode)
                        self.event('model_started', provider='api')
                        if mode == 'synchronous': raise TimeoutError('synthetic timeout')
                        async def fail():
                            await asyncio.sleep(0)
                            raise httpx.ReadTimeout('synthetic timeout')
                        return fail()
                with patch('research_service.native_chat.api_configuration', return_value=(config, 'synthetic-only')):
                    chat = NativeChat(drafts, TimeoutAPI)
                    request = ChatRequest(expected_version=draft['version'], expected_hash=draft['plan_hash'], idempotency_key=uuid.uuid4().hex, message='Synthetic question')
                    turn = chat.create(draft['draft_id'], request)
                    await chat.workers[turn['turn_id']]
                    state = chat.get(turn['turn_id'])
                    replay = chat.create(draft['draft_id'], request)
                    results.append({'case': mode + '_planning_timeout_no_retry_or_mutation', 'pass': state['status'] == 'failed' and state['outcome_unknown'] and state['proposal'] is None and drafts.get(draft['draft_id']) == draft and replay['turn_id'] == turn['turn_id'] and len(calls) == 1, 'error': state['error']})
        finally: store.db.close()
    return results


async def verify_secret_boundaries():
    results = []
    secret = 'AUDIT050-SYNTHETIC-KEY-NOT-A-CREDENTIAL'
    config = {'base_url': 'https://fixture.invalid', 'model': 'fake', 'max_output_tokens': 100}
    with tempfile.TemporaryDirectory(prefix='audit050-secrets-') as directory:
        store = Store(str(Path(directory) / 'isolated.sqlite3'))
        try:
            drafts = NativeDrafts(NativeResearch(store))
            draft = drafts.create(CreateNativeDraft(plan=DraftPlan(query='Synthetic', outline=['Scope'], sources=['web'])))
            for mode in ('http_error_body', 'credential_echo', 'transport_exception'):
                def handler(request):
                    if mode == 'http_error_body': return httpx.Response(500, text=secret)
                    if mode == 'transport_exception': raise httpx.ReadTimeout(secret)
                    return httpx.Response(200, json={'choices': [{'finish_reason': 'stop', 'message': {'content': secret}}]})
                def factory(config, credential, event): return NativeAPI(config, credential, event, transport=httpx.MockTransport(handler))
                with patch('research_service.native_chat.api_configuration', return_value=(config, secret)):
                    chat = NativeChat(drafts, factory)
                    turn = chat.create(draft['draft_id'], ChatRequest(expected_version=draft['version'], expected_hash=draft['plan_hash'], idempotency_key=uuid.uuid4().hex, message='Synthetic question'))
                    await chat.workers[turn['turn_id']]
                    state = chat.get(turn['turn_id'])
                    public_dump = json.dumps(chat.list(draft['draft_id'])) + '\n'.join(store.db.iterdump())
                    results.append({'case': mode + '_synthetic_secret_not_persisted', 'pass': state['status'] == 'failed' and secret not in public_dump, 'error': state['error']})
        finally: store.db.close()
    return results


async def verify_fixed_summary():
    with tempfile.TemporaryDirectory(prefix='audit050-summary-') as directory:
        store = Store(str(Path(directory) / 'isolated.sqlite3'))
        scripts = []
        async def spawn(*args, **kwargs): return Process(scripts.pop(0))
        try:
            native = NativeResearch(store, spawn=spawn)
            drafts = NativeDrafts(native)
            projects = NativeProjects(drafts)
            async def finish(draft, text, fail=False):
                scripts.append([{'event': 'report', 'markdown': text}] + ([{'event': 'failed', 'error': 'fixture_after_report'}] if fail else []))
                task = await drafts.start(draft['draft_id'], StartNativeDraft(expected_version=draft['version'], expected_hash=draft['plan_hash'], idempotency_key=uuid.uuid4().hex, model='fake', confirmed=True))
                await native.workers[task['task_id']]
                return native.get(task['task_id'])
            root = projects.create(NodeInput(title='Synthetic root', plan={'query': 'Root question', 'outline': ['Scope'], 'sources': ['web']}))
            await finish(root['draft'], 'Saved root report')
            child = projects.create(NodeInput(title='Synthetic child', parent_id=root['node']['node_id'], plan={'query': 'Child question', 'outline': ['Child scope']}))
            first = await finish(child['draft'], 'Saved child version ONE')
            summary = projects.summary(root['node']['node_id'], SummaryInput(children=[{'node_id': child['node']['node_id'], 'task_id': first['task_id']}], confirmed=True))
            original_context = drafts.context_for(summary['draft']['draft_id'], 1)
            redo = projects.redo(child['node']['node_id'], RedoInput(base_task_id=first['task_id']))
            second = await finish(redo['draft'], 'Saved child version TWO', fail=True)
            assert second['status'] == 'failed' and second['report'] == 'Saved child version TWO'
            detail = projects.get(child['node']['node_id'])
            assert detail['node']['latest_readable']['task_id'] == second['task_id']
            assert detail['node']['latest_readable']['status'] == 'failed'
            assert drafts.context_for(summary['draft']['draft_id'], 1) == original_context
            result = await finish(summary['draft'], 'Summary based on fixed first version')
            assert result['research_context']['inputs'][0]['task_id'] == first['task_id']
            assert result['research_context']['inputs'][0]['report'] == 'Saved child version ONE'
            assert native.get(first['task_id']) == first
            return [{'case': 'summary_freezes_child_v1_after_v2_completed_or_failed', 'pass': True}, {'case': 'report_then_failure_remains_readable_with_failed_status', 'pass': True}]
        finally: store.db.close()


async def verify_concurrent_asgi(app_module):
    a = app_module
    calls = []
    async def held(identity):
        calls.append(identity)
        await asyncio.Future()
    a.native.run = held
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=a.app), base_url='http://testserver') as client:
        response = await client.post('/api/native/nodes', json={'title': 'Concurrent synthetic', 'plan': {'query': 'Synthetic question', 'outline': ['Scope'], 'sources': ['web']}})
        assert response.status_code == 201, response.text
        project = response.json()
        draft = project['draft']
        node = project['node']['node_id']
        path = '/api/native/drafts/' + draft['draft_id']
        body = {'expected_version': draft['version'], 'expected_hash': draft['plan_hash'], 'idempotency_key': uuid.uuid4().hex, 'model': 'fake', 'confirmed': True}
        responses = await asyncio.gather(*(client.post(path + '/start', json=body) for _ in range(12)))
        assert all(r.status_code == 200 for r in responses)
        identities = {r.json()['task_id'] for r in responses}
        await asyncio.sleep(0)
        assert len(identities) == len(calls) == 1
        identity = identities.pop()
        before = a.native.get(identity)
        # Unsupported destructive operations must not detach an active task.
        deleted = await client.delete('/api/native/nodes/' + node)
        archived = await client.post('/api/native/nodes/' + node + '/archive', json={})
        assert deleted.status_code == 405 and archived.status_code == 404
        assert a.native.get(identity) == before
        detail = (await client.get('/api/native/nodes/' + node)).json()
        assert len(detail['versions']) == 1 and detail['versions'][0]['task_id'] == identity
        # A conflicting key cannot create another task for the fixed draft version.
        conflict = await client.post(path + '/start', json={**body, 'idempotency_key': uuid.uuid4().hex})
        assert conflict.status_code == 409 and len(calls) == 1
        await a.native.cancel(identity)
        restored = NativeResearch(a.store, spawn=lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError('replay forbidden')))
        restored.recover()
        replay = await client.post(path + '/start', json=body)
        assert replay.status_code == 200 and replay.json()['task_id'] == identity and replay.json()['status'] == 'cancelled' and len(calls) == 1
        # Native UI uses complete task snapshots, not SSE/cursor replay.
        a.native.event(identity, 'research_branch_fragment', markdown='Synthetic saved chapter', final_report=False, validation='pending_final_report')
        frozen = a.native.get(identity)
        for _ in range(3):
            polled = (await client.get('/api/native/tasks/' + identity)).json()
            assert polled['events'] == frozen['events']
            assert [e['sequence'] for e in polled['events']] == list(range(1, len(polled['events']) + 1))
        draft_before = a.native_drafts.get(draft['draft_id'])
        rejected = await client.post(path + '/update', headers={'Origin': 'https://attacker.invalid'}, json={'expected_version': draft_before['version'], 'actor': 'user', 'patch': {'query': 'must not write'}})
        assert rejected.status_code == 403 and a.native_drafts.get(draft['draft_id']) == draft_before
        # Reopen the same isolated database, mark only unfinished states interrupted.
        fixture_ids = []
        for status in ('running', 'paused', 'completed'):
            row = {**frozen, 'task_id': uuid.uuid4().hex, 'status': status}
            with a.store.db:
                a.store.db.execute('INSERT INTO native_tasks VALUES (?,?,?)', (row['task_id'], uuid.uuid4().hex, json.dumps(row)))
            fixture_ids.append((row['task_id'], status))
        reopened = Store(a.store.path)
        try:
            recovered = NativeResearch(reopened)
            recovered.recover()
            for fixture_id, old_status in fixture_ids:
                row = recovered.get(fixture_id)
                assert row['status'] == ('completed' if old_status == 'completed' else 'interrupted')
                assert row['events'] == frozen['events'] and row['report'] == frozen['report']
            assert not recovered.workers and len(calls) == 1
        finally: reopened.db.close()
        return [{'case': '12_concurrent_confirmations_one_fixed_task', 'pass': True}, {'case': 'unsupported_delete_archive_preserve_live_association', 'pass': True, 'delete_http': deleted.status_code, 'archive_http': archived.status_code}, {'case': 'conflicting_key_rejected_and_cancelled_confirmation_not_replayed', 'pass': True}, {'case': 'polling_event_order_snapshot_and_fragment_preserved', 'pass': True}, {'case': 'cross_origin_write_rejected_without_mutation', 'pass': True}, {'case': 'reopened_running_paused_interrupted_without_replay', 'pass': True}]


if __name__ == '__main__':
    attempts = []
    with deny_external_network(attempts), patch('asyncio.create_subprocess_exec', side_effect=AssertionError('Real subprocess prohibited')):
        results = asyncio.run(verify())
        results.extend(asyncio.run(verify_timeouts()))
        results.extend(asyncio.run(verify_secret_boundaries()))
        results.extend(asyncio.run(verify_fixed_summary()))
        with tempfile.TemporaryDirectory(prefix='audit050-asgi-') as directory, patch.dict(os.environ, {'RESEARCH_DB': str(Path(directory) / 'isolated.sqlite3')}):
            from research_service import app as a
            assert Path(a.store.path).parent == Path(directory)
            try: results.extend(asyncio.run(verify_concurrent_asgi(a)))
            finally: a.store.db.close()
    print(json.dumps({'scope': 'fake worker protocol / temporary SQLite; no live platform or model', 'results': results, 'network_attempts': attempts}, ensure_ascii=False, indent=2))
    assert not attempts and all(result['pass'] for result in results)

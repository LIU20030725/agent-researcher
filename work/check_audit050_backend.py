"""Offline lifecycle regression: fake process protocol, actual temporary SQLite."""
import asyncio
import json
import sys
import tempfile
import uuid
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
from offline_transport_guard import deny_external_network
from research_service.storage import Store
from research_service.native_research import NativeResearch, NativePlan, NativeStart
from research_service.native_report_chat import NativeReportChat, ReportChatRequest, report_hash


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
        finally:
            store.db.close()
    return results


if __name__ == '__main__':
    attempts = []
    with deny_external_network(attempts), patch('asyncio.create_subprocess_exec', side_effect=AssertionError('Real subprocess prohibited')):
        results = asyncio.run(verify())
    print(json.dumps({'scope': 'fake worker protocol / temporary SQLite; no live platform or model', 'results': results, 'network_attempts': attempts}, ensure_ascii=False, indent=2))
    assert not attempts and all(result['pass'] for result in results)

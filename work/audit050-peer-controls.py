"""Independent peer review of the post-P1 control/project fixes. Offline only."""
import asyncio
import json
import sys
import tempfile
import uuid
import hashlib
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
from offline_transport_guard import deny_external_network
from research_service.storage import Store
from research_service.native_research import NativeResearch, NativePlan, NativeStart, NativeConflict
from research_service.native_drafts import NativeDrafts, UpdateNativeDraft, StartNativeDraft
from research_service.native_projects import NativeProjects, NodeInput, SummaryInput, RedoInput


async def check():
    rows = []
    with tempfile.TemporaryDirectory(prefix='peer050-') as directory:
        store = Store(str(Path(directory) / 'isolated.sqlite3'))
        native = NativeResearch(store)
        async def hold(identity): await asyncio.Future()
        native.run = hold
        drafts = NativeDrafts(native)
        projects = NativeProjects(drafts)
        try:
            plan = native.create_plan(NativePlan(query='Peer synthetic', outline=['Scope'], sources=['web']))
            task = await native.start(plan['plan_id'], NativeStart(expected_hash=plan['plan_hash'], idempotency_key=uuid.uuid4().hex, model='synthetic', confirmed=True))
            identity = task['task_id']
            await asyncio.sleep(0)
            control = Path(directory) / 'control.json'
            control.write_text(json.dumps({'seq': 0, 'paused': False}))
            native.controls[identity] = control
            original_replace = Path.replace
            calls, delays = [], []
            def transient_replace(path, target):
                if path == control.with_suffix('.tmp'):
                    calls.append(1)
                    if len(calls) <= 3:
                        error = PermissionError('Synthetic sharing violation'); error.winerror = 32
                        raise error
                return original_replace(path, target)
            with patch.object(Path, 'replace', transient_replace), patch('research_service.native_research.time.sleep', delays.append):
                paused = native.pause(identity)
            assert len(calls) == 4 and len(delays) == 3
            assert paused['status'] == 'pausing' and paused['control_seq'] == 1
            assert json.loads(control.read_text()) == {'seq': 1, 'paused': True}
            rows.append({'case': 'three_transient_sharing_failures_publish_one_pause', 'pass': True})
            before = native.get(identity)
            original_control = control.read_bytes()
            def denied(path, target):
                error = PermissionError('Synthetic permanent denied'); error.winerror = 5
                raise error
            with patch.object(Path, 'replace', denied), patch('research_service.native_research.time.sleep', lambda delay: None):
                try: native.resume(identity)
                except NativeConflict: pass
                else: raise AssertionError('undelivered resume accepted')
            assert native.get(identity) == before and control.read_bytes() == original_control
            assert not control.with_suffix('.tmp').exists()
            resumed = native.resume(identity)
            assert resumed['control_seq'] == 2 and resumed['pause_requested'] is False
            assert [event['sequence'] for event in resumed['events']] == [1, 2]
            rows.append({'case': 'permanent_resume_failure_preserves_state_bytes_and_event_sequence', 'pass': True})
            before = native.get(identity)
            with patch.object(Path, 'write_text', side_effect=OSError('Synthetic full filesystem')):
                try: native.pause(identity)
                except NativeConflict: pass
                else: raise AssertionError('unwritten pause accepted')
            assert native.get(identity) == before
            rows.append({'case': 'control_write_failure_preserves_running_state', 'pass': True})
            await native.cancel(identity)
            native.controls.pop(identity, None)
            initial_dir = Path(directory) / 'initial-control-failure'
            initial_dir.mkdir()
            spawn_calls = []
            async def never_spawn(*args, **kwargs): spawn_calls.append(1); raise AssertionError('unexpected process')
            initial = NativeResearch(store, spawn=never_spawn)
            with patch.object(initial, '_write_control', side_effect=NativeConflict('Synthetic initial failure')), patch('research_service.native_research.tempfile.mkdtemp', return_value=str(initial_dir)):
                failed = await initial.start(plan['plan_id'], NativeStart(expected_hash=plan['plan_hash'], idempotency_key=uuid.uuid4().hex, model='synthetic', confirmed=True))
                await initial.workers[failed['task_id']]
            assert initial.get(failed['task_id'])['status'] == 'failed' and not spawn_calls
            assert not initial.workers and not initial.controls and not initial_dir.exists()
            rows.append({'case': 'initial_control_failure_fails_without_spawn_and_releases_directory', 'pass': True})

            async def finished(draft, report):
                task = await drafts.start(draft['draft_id'], StartNativeDraft(expected_version=draft['version'], expected_hash=draft['plan_hash'], idempotency_key=uuid.uuid4().hex, model='synthetic', confirmed=True))
                await asyncio.sleep(0)
                await native.cancel(task['task_id'])
                saved = native.get(task['task_id'])
                saved.update(status='completed', report=report)
                native.save(saved)
                return saved
            root = projects.create(NodeInput(title='Peer root', plan={'query': 'Fixed root question', 'outline': ['Scope'], 'sources': ['web']}))
            assert root['node']['latest_task'] is None and root['node']['pending_draft']['draft_id'] == root['draft']['draft_id']
            draft = drafts.update(root['draft']['draft_id'], UpdateNativeDraft(expected_version=1, actor='user', patch={'hard_conditions': ['H'], 'exclusions': ['E']}))
            parent = await finished(draft, 'Synthetic parent')
            current = projects.get(root['node']['node_id'])['node']
            assert current['latest_task']['task_id'] == parent['task_id'] and current['pending_draft'] is None
            child = projects.create(NodeInput(title='Peer child', parent_id=root['node']['node_id'], plan={'query': 'Child question', 'outline': ['Child']}))
            child_task = await finished(child['draft'], 'Synthetic child')
            chosen = [{'node_id': child['node']['node_id'], 'task_id': child_task['task_id']}]
            for field in ('hard_conditions', 'exclusions'):
                try: projects.summary(root['node']['node_id'], SummaryInput(children=chosen, confirmed=True, patch={field: []}))
                except NativeConflict: pass
                else: raise AssertionError('summary removed locked ' + field)
            summary = projects.summary(root['node']['node_id'], SummaryInput(children=chosen, confirmed=True))['draft']
            summary_view = projects.get(root['node']['node_id'])['node']
            assert summary_view['latest_task']['task_id'] == parent['task_id'] and summary_view['pending_draft']['draft_id'] == summary['draft_id']
            assert {'hard_conditions', 'exclusions'} <= set(summary['manual_fields'])
            try: drafts.update(summary['draft_id'], UpdateNativeDraft(expected_version=1, actor='agent', patch={'hard_conditions': [], 'exclusions': []}))
            except NativeConflict: pass
            else: raise AssertionError('agent removed summary locks')
            changed = drafts.update(summary['draft_id'], UpdateNativeDraft(expected_version=1, actor='user', patch={'hard_conditions': [], 'exclusions': []}))
            assert changed['version'] == 2 and changed['plan']['hard_conditions'] == [] and changed['plan']['exclusions'] == []
            assert native.get(parent['task_id']) == parent
            rows.append({'case': 'summary_constraints_protected_at_creation_and_agent_update_user_can_edit', 'pass': True})
            older_redo = projects.redo(root['node']['node_id'], RedoInput(base_task_id=parent['task_id']))['draft']
            assert projects.get(root['node']['node_id'])['node']['pending_draft']['draft_id'] == older_redo['draft_id']
            changed = drafts.update(summary['draft_id'], UpdateNativeDraft(expected_version=2, actor='user', patch={'purpose': 'Newest editable summary'}))
            newest = projects.get(root['node']['node_id'])['node']['pending_draft']
            assert newest['draft_id'] == summary['draft_id'] and newest['version'] == 3
            summary_task = await finished(changed, 'Synthetic fixed summary')
            view = projects.get(root['node']['node_id'])['node']
            assert view['latest_task']['task_id'] == summary_task['task_id'] and view['pending_draft'] is None
            assert view['latest_readable']['task_id'] == summary_task['task_id']
            assert native.get(parent['task_id']) == parent
            rows.append({'case': 'latest_task_and_newest_pending_revision_do_not_resurrect_older_redo', 'pass': True})
        finally:
            for identity in list(native.workers): await native.cancel(identity)
            store.db.close()
    return rows


if __name__ == '__main__':
    attempts = []
    with deny_external_network(attempts), patch('asyncio.create_subprocess_exec', side_effect=AssertionError('No real subprocess')):
        rows = asyncio.run(check())
    print(json.dumps({'results': rows, 'network_attempts': attempts, 'source_hashes': {name: hashlib.sha256((ROOT / 'research_service' / name).read_bytes()).hexdigest() for name in ('native_research.py', 'native_projects.py')}, 'scope': 'independent temporary SQLite and injected file-sharing failures; no real service or model'}, ensure_ascii=False, indent=2))
    assert not attempts

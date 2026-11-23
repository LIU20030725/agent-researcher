import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path


def now():
    return datetime.now(timezone.utc).isoformat()


class StaleTaskError(RuntimeError):
    """A caller attempted to overwrite a newer persisted task snapshot."""


class Store:
    def __init__(self, path):
        self.path = str(Path(path).resolve())
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute('CREATE TABLE IF NOT EXISTS tasks (id TEXT PRIMARY KEY, data TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS quota (bucket TEXT, period TEXT, used INTEGER NOT NULL, PRIMARY KEY(bucket, period))')
        self.db.commit()

    @staticmethod
    def new_task(brief, task_id=None):
        return dict(task_id=task_id or uuid.uuid4().hex, revision_id=1, status='queued', created_at=now(), updated_at=now(), brief=brief,
                    source_runs=[], documents=[], evidence=[], report='', gaps=[], revisions=[], calls_reserved=0)

    def create(self, brief):
        task = self.new_task(brief)
        self.save(task)
        return task

    def save(self, task):
        with self.lock:
            try:
                self.db.execute('BEGIN IMMEDIATE')
                row = self.db.execute('SELECT data FROM tasks WHERE id=?', (task['task_id'],)).fetchone()
                current = json.loads(row[0]) if row else None
                if current and current.get('_storage_version', 0) != task.get('_storage_version', 0):
                    raise StaleTaskError('Task changed; reload before retrying a mutation.')
                updated = {**task, 'updated_at': now(), '_storage_version': task.get('_storage_version', 0) + 1}
                self.db.execute('INSERT OR REPLACE INTO tasks VALUES (?,?)', (task['task_id'], json.dumps(updated, ensure_ascii=False)))
                self.db.commit()
                task.update(updated)
            except Exception:
                self.db.rollback()
                raise

    def get(self, task_id):
        with self.lock:
            row = self.db.execute('SELECT data FROM tasks WHERE id=?', (task_id,)).fetchone()
        if not row:
            raise KeyError(task_id)
        return json.loads(row[0])

    def list_tasks(self, limit=100):
        """Bounded summaries from the same durable store used by task views."""
        with self.lock:
            rows = self.db.execute(
                "SELECT data FROM tasks ORDER BY json_extract(data, '$.updated_at') DESC, id DESC LIMIT ?",
                (max(1, min(limit, 100)),)).fetchall()
        return [{**{k: t.get(k) for k in ('task_id', 'revision_id', 'status', 'created_at', 'updated_at')},
                 'query': t.get('brief', {}).get('query', '')} for t in (json.loads(r[0]) for r in rows)]

    def reserve_quota(self, bucket, period, limit, units=1, observed_used=None):
        """Conservative reservations survive errors, cancellation and restart."""
        with self.lock:
            try:
                self.db.execute('BEGIN IMMEDIATE')
                row = self.db.execute('SELECT used FROM quota WHERE bucket=? AND period=?', (bucket, period)).fetchone()
                used = row[0] if row else 0
                if observed_used is not None:
                    if type(observed_used) is not int or observed_used < 0:
                        raise ValueError('Observed quota usage must be a nonnegative integer.')
                    used = max(used, observed_used)
                if used + units > limit:
                    if observed_used is not None:
                        self.db.execute('INSERT OR REPLACE INTO quota VALUES (?,?,?)', (bucket, period, used))
                        self.db.commit()  # Retain the high-water observation even when denied.
                    else:
                        self.db.rollback()
                    return False
                self.db.execute('INSERT OR REPLACE INTO quota VALUES (?,?,?)', (bucket, period, used + units))
                self.db.commit()
                return True
            except Exception:
                self.db.rollback()
                raise

    def quota_status(self):
        with self.lock:
            return [dict(bucket=r[0], period=r[1], reserved=r[2],
                         accounting='observed_usage_high_water_plus_local_reservations' if r[0] == 'tavily:basic_search' else 'local_reservations')
                    for r in self.db.execute('SELECT bucket,period,used FROM quota').fetchall()]

    def recover(self):
        with self.lock:
            rows = self.db.execute('SELECT data FROM tasks').fetchall()
            for row in rows:
                task = json.loads(row[0])
                changed = False
                for run in task['source_runs']:
                    if run.get('platform') == 'bilibili' and run.get('backend_version') == 'bilibili-cli 0.6.2' and 'request_accounting' not in run:
                        run['provider_requests_recorded_before_correction'] = run.get('provider_requests')
                        run.update(provider_requests=None, command_operation_count=1, request_accounting='cli_operation_only; internal SDK HTTP count/retries not yet bounded')
                        changed = True
                if task['status'] in ('queued', 'running'):
                    task['status'] = 'waiting_for_input'
                    if task.get('codex_research',{}).get('status') in ('queued','running'):
                        task['codex_research'].update(status='unknown',phase='finished',error='service_restarted_no_replay')
                        for turn in task['codex_research'].get('turns',[]):
                            if turn.get('status')=='reserved':turn['status']='unknown'
                    if task.get('clarification'):
                        state = task['clarification'].get('dispatch_state')
                        task['clarification']['dispatch_state'] = 'recovered_unstarted' if state == 'unclaimed' else 'recovered_unknown'
                        task['gaps'].append('Authorized draft task retained under its fixed ID; restart never automatically dispatches or replays it.')
                    task['gaps'].append('Service restarted; unfinished calls have unknown outcome. No automatic retry.')
                    for entry in task.get('url_ingestion', []) + task.get('host_discovery_reads', []):
                        if entry['status'] == 'running':
                            entry['status'] = 'unknown'
                            entry['error'] = 'Service restarted; dispatched outcome unknown; explicit resume required.'
                        for attempt in entry.get('attempts', []):
                            if attempt['status'] == 'running':
                                attempt['status'] = 'unknown'
                    for run in task['source_runs']:
                        if run['status'] == 'running':
                            run['status'] = 'unknown'
                    if task.get('model_run', {}).get('status') == 'running':
                        task['model_run']['status'] = 'unknown'
                        from .gptr import read_report_checkpoint, read_ledger, read_draft_checkpoint
                        draft = read_draft_checkpoint(task)
                        if draft:
                            task['stage_draft'] = draft
                            task['gaps'].append('Display-only research stage draft recovered; no automatic node resume or complete-report promotion.')
                        checkpoint = read_report_checkpoint(task)
                        if checkpoint:
                            task['report'] = checkpoint['report']
                            task['model_run']['report_checkpoint_recovered'] = True
                            task['assessment_run'] = {'status': 'unknown', 'report_checkpoint': 'recovered_after_restart'}
                        journal = read_ledger(task)
                        if journal:
                            task['model_run']['ledger'] = journal
                    changed = True
                if changed:
                    self.save(task)

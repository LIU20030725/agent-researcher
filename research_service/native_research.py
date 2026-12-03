"""Persistent confirmed plans and isolated native GPT Researcher executions."""
import asyncio
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator, model_serializer

from .storage import now
from .native_errors import PUBLIC_CODES, terminal_failure
from .native_platforms import NativeSource, PLATFORM_IDS
from .native_roles import Focus, ResearchRole
from .native_depth import ReportType
from .native_model_routing import LeafModels
from .native_report_branches import outline_leaves


class OutlineNode(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    title: str = Field(min_length=1, max_length=500)
    children: list['OutlineNode'] = Field(default_factory=list, max_length=20)

    @model_validator(mode='after')
    def valid_title(self):
        if not self.title.strip():
            raise ValueError('Outline title cannot be blank.')
        return self


def validate_outline_tree(tree):
    count = 0
    def visit(nodes, depth):
        nonlocal count
        if depth > 5 and nodes:
            raise ValueError('Outline supports at most five levels.')
        for node in nodes:
            count += 1
            if count > 100:
                raise ValueError('Outline supports at most 100 nodes.')
            visit(node.children, depth + 1)
    visit(tree, 1)


class NativePlan(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    query: str = Field(min_length=1, max_length=2000)
    purpose: str = Field(default='', max_length=2000)
    region: str = Field(default='', max_length=500)
    date_from: str | None = None
    date_to: str | None = None
    hard_conditions: list[str] = Field(default_factory=list, max_length=20)
    exclusions: list[str] = Field(default_factory=list, max_length=20)
    research_role: ResearchRole | None = None
    role_focus: Focus | None = None
    outline: list[str] = Field(min_length=1, max_length=20)
    outline_tree: list[OutlineNode] | None = Field(default=None, min_length=1, max_length=20)
    sources: list[NativeSource] = Field(max_length=len(PLATFORM_IDS))
    source_domains: dict[str, list[str]] | None = None
    report_type: ReportType = 'research_report'
    include_visuals: bool | None = None
    language: Literal['chinese', 'english'] = 'chinese'
    max_results: int = Field(default=3, ge=1, le=5)
    max_parallel_agents: int | None = Field(default=None, ge=1, le=8)

    @model_validator(mode='before')
    @classmethod
    def tree_outline(cls, data):
        if isinstance(data, dict) and data.get('outline_tree') and not data.get('outline'):
            data = dict(data)
            data['outline'] = [node.title if isinstance(node, OutlineNode) else node.get('title') if isinstance(node, dict) else None for node in data['outline_tree']]
        return data

    @model_serializer(mode='wrap')
    def omit_optional_defaults(self, handler):
        data = handler(self)
        for field in ('outline_tree', 'source_domains', 'research_role', 'role_focus', 'include_visuals', 'max_parallel_agents'):
            if data.get(field) is None:
                data.pop(field, None)
        return data

    @model_validator(mode='after')
    def check(self):
        if self.report_type == 'detailed_report' and (self.max_parallel_agents or 0) > 5:
            raise ValueError('Detailed reports support at most five parallel evidence agents.')
        if not self.query.strip() or any(not x.strip() or len(x) > 500 for x in self.outline):
            raise ValueError('A query and nonempty outline are required.')
        if self.outline_tree:
            validate_outline_tree(self.outline_tree)
            if self.outline != [node.title for node in self.outline_tree]:
                raise ValueError('Outline root titles must match the legacy outline.')
        if len(set(self.sources)) != len(self.sources):
            raise ValueError('Duplicate sources.')
        if self.source_domains is not None:
            from .native_site_routes import resolve_site_route, SITE_DISCOVERY_IDS
            from .native_paper_routes import resolve_paper_route, PAPER_DISCOVERY_IDS
            if len(self.source_domains) > 7:
                raise ValueError('Too many explicit site scopes.')
            for identity, domains in self.source_domains.items():
                if identity not in set(SITE_DISCOVERY_IDS) | set(PAPER_DISCOVERY_IDS) or identity not in self.sources:
                    raise ValueError('Site scope must belong to a selected site route.')
                (resolve_paper_route if identity in PAPER_DISCOVERY_IDS else resolve_site_route)(identity, domains)
        from datetime import date
        for value in (self.date_from, self.date_to):
            if value is not None and (not __import__('re').fullmatch(r'\d{4}-\d{2}-\d{2}', value) or not date.fromisoformat(value)):
                raise ValueError('Use an ISO calendar date.')
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError('Date range is reversed.')
        if any(not x.strip() or len(x) > 1000 for x in self.hard_conditions + self.exclusions):
            raise ValueError('Invalid constraint.')
        return self


class NativeStart(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    expected_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    idempotency_key: str = Field(pattern=r'^[a-f0-9]{32}$')
    model: str = Field(min_length=1, max_length=150)
    provider: Literal['codex', 'api'] = 'codex'
    confirmed: Literal[True]
    leaf_models: LeafModels | None = None

    @model_validator(mode='after')
    def codex_leaf_pool(self):
        if self.leaf_models and (self.provider != 'codex' or len(set(self.leaf_models)) != len(self.leaf_models)):
            raise ValueError('A leaf model pool requires distinct Codex model IDs.')
        return self

    def check_leaf_plan(self, plan, context):
        if self.leaf_models and (plan['report_type'] not in ('detailed_report', 'deep')
                                 or not outline_leaves(plan) or (context or {}).get('retrieval')):
            raise NativeConflict('A leaf model pool requires fresh detailed or deep evidence collection.')


def plan_hash(plan):
    return hashlib.sha256(json.dumps(plan, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


class NativeConflict(ValueError):
    pass


class NativeResearch:
    def __init__(self, store, spawn=None):
        from .native_platform_connections import PlatformConnections
        self.store = store
        self.workers = {}
        self.controls = {}
        self._platform_configurations = {}
        self.douyin_warmup = None
        self.spawn = spawn or asyncio.create_subprocess_exec
        with store.lock:
            store.db.execute('CREATE TABLE IF NOT EXISTS native_plans (id TEXT PRIMARY KEY, data TEXT NOT NULL)')
            store.db.execute('CREATE TABLE IF NOT EXISTS native_tasks (id TEXT PRIMARY KEY, launch_key TEXT UNIQUE NOT NULL, data TEXT NOT NULL)')
            store.db.commit()
        self.platform_connections = PlatformConnections(store, active_workers=self.workers)

    def schedule_douyin_warmup(self):
        from .native_douyin_connection import read_binding, warmup

        binding = read_binding()
        if not binding or not binding['auto_start']:
            return {'scheduled': False}
        if self.platform_connections.detail('douyin')['platform'].get('access_mode') != 'browser_search':
            return {'scheduled': False}
        if self.douyin_warmup is None or self.douyin_warmup.done():
            self.douyin_warmup = asyncio.create_task(warmup())
        return {'scheduled': True}

    def create_plan(self, plan: NativePlan):
        data = plan.model_dump()
        row = {'plan_id': uuid.uuid4().hex, 'plan': data, 'plan_hash': plan_hash(data), 'created_at': now()}
        with self.store.lock:
            self.store.db.execute('INSERT INTO native_plans VALUES (?,?)', (row['plan_id'], json.dumps(row, ensure_ascii=False)))
            self.store.db.commit()
        return row

    def get_plan(self, plan_id):
        with self.store.lock:
            row = self.store.db.execute('SELECT data FROM native_plans WHERE id=?', (plan_id,)).fetchone()
        if not row:
            raise KeyError(plan_id)
        return json.loads(row[0])

    def get(self, task_id):
        with self.store.lock:
            row = self.store.db.execute('SELECT data FROM native_tasks WHERE id=?', (task_id,)).fetchone()
        if not row:
            raise KeyError(task_id)
        return json.loads(row[0])

    def save(self, task):
        task['updated_at'] = now()
        with self.store.lock:
            self.store.db.execute('UPDATE native_tasks SET data=? WHERE id=?', (json.dumps(task, ensure_ascii=False), task['task_id']))
            self.store.db.commit()

    def event(self, task_id, event, **fields):
        task = self.get(task_id)
        task['events'].append({'sequence': len(task['events']) + 1, 'time': now(), 'event': event, **fields})
        self.save(task)
        return task

    async def start(self, plan_id, request: NativeStart):
        plan = self.get_plan(plan_id)
        if plan.get('node_launch_key') and plan['node_launch_key'] != request.idempotency_key:
            raise NativeConflict('This node version has a fixed launch key.')
        if request.expected_hash != plan['plan_hash']:
            raise NativeConflict('Plan changed; confirm the saved version.')
        routing = {'leaf_models': request.leaf_models} if request.leaf_models else {}
        request.check_leaf_plan(plan['plan'], plan.get('research_context'))
        config_snapshot = None
        if request.provider == 'api':
            from .native_api import api_configuration
            config, _ = api_configuration()
            if config['model'] != request.model:
                raise NativeConflict('Selected model differs from the configured API model.')
            config_snapshot = {key: config[key] for key in ('base_url', 'model', 'max_output_tokens')}
        fingerprint = plan_hash({'plan_id': plan_id, 'hash': request.expected_hash, 'model': request.model,
                                 'provider': request.provider, 'api_config': config_snapshot, **routing,
                                 **({'context_hash': plan['context_hash']} if plan.get('context_hash') else {})})
        with self.store.lock:
            row = self.store.db.execute('SELECT data FROM native_tasks WHERE launch_key=?', (request.idempotency_key,)).fetchone()
            if plan.get('node_id') and getattr(self, 'projects', None):
                self.projects._read('native_nodes', plan['node_id'])
            if row:
                prior = json.loads(row[0])
                legacy_match = (not routing and 'provider' not in prior and request.provider == 'codex'
                    and prior.get('plan_id') == plan_id and prior.get('plan_hash') == request.expected_hash
                    and prior.get('model') == request.model and prior.get('engine') == 'gpt_researcher_native_codex'
                    and prior['launch_fingerprint'] == plan_hash({'plan_id': plan_id, 'hash': request.expected_hash, 'model': request.model}))
                if prior['launch_fingerprint'] != fingerprint and not legacy_match:
                    raise NativeConflict('Idempotency key belongs to another confirmed launch.')
                return prior
            source_bindings, platform_configurations = self.platform_connections.launch(plan['plan']['sources'])
            task = {'task_id': uuid.uuid4().hex, 'plan_id': plan_id, 'plan_hash': plan['plan_hash'],
                'plan': plan['plan'], 'model': request.model, 'provider': request.provider,
                'api_config': config_snapshot, 'engine': 'gpt_researcher_native_' + request.provider,
                'billing': 'existing_codex_chatgpt_authorization' if request.provider == 'codex' else 'configured_model_api_tokens', 'launch_fingerprint': fingerprint,
                'status': 'queued', 'created_at': now(), 'updated_at': now(), 'events': [], 'sources': [],
                'report': '', 'error': None, 'model_calls': 0, 'source_calls': 0, 'usage': None, 'estimated_cost': None, **routing}
            if source_bindings:
                task['source_bindings'] = source_bindings
            for key in ('node_id', 'node_version', 'research_context', 'context_hash', 'previous_task_id'):
                if key in plan:
                    task[key] = plan[key]
            self.store.db.execute('INSERT INTO native_tasks VALUES (?,?,?)', (task['task_id'], request.idempotency_key, json.dumps(task, ensure_ascii=False)))
            self.store.db.commit()
            self._platform_configurations[task['task_id']] = platform_configurations
        self.workers[task['task_id']] = asyncio.create_task(self.run(task['task_id']))
        self.workers[task['task_id']].add_done_callback(lambda _: self._platform_configurations.pop(task['task_id'], None))
        return task

    async def run(self, task_id):
        process = None
        cancellation = Path(tempfile.mkdtemp(prefix='research-native-cancel-'))
        cleanup_failed = False
        cancel_file = cancellation / 'cancel'
        self.controls[task_id] = cancellation / 'control.json'
        try:
            self._write_control(self.get(task_id))
            task = self.event(task_id, 'started')
            task['status'] = 'pausing' if task.get('pause_requested') else 'running'
            self.save(task)
            worker_request = {'plan': task['plan'], 'model': task['model'], 'provider': task.get('provider', 'codex')}
            if task.get('leaf_models'):
                worker_request['leaf_models'] = task['leaf_models']
            platform_configurations = self._platform_configurations.pop(task_id, None)
            if platform_configurations:
                worker_request['platform_configurations'] = platform_configurations
            if task.get('research_context'):
                worker_request.update(research_context=task['research_context'], context_hash=task['context_hash'])
            if worker_request['provider'] == 'api':
                from .native_api import api_configuration
                config, secret = api_configuration()
                if {key: config[key] for key in ('base_url', 'model', 'max_output_tokens')} != task['api_config']:
                    raise ValueError('api_configuration_changed')
                worker_request.update(api_config=config, api_secret=secret)
            env = {k: v for k, v in os.environ.items() if not any(s in k.upper() for s in ('API_KEY', 'ACCESS_TOKEN', 'AUTH_TOKEN', 'OPENAI_BASE_URL'))}
            env['PYTHONIOENCODING'] = 'utf-8'
            env['RESEARCH_NATIVE_CANCEL_FILE'] = str(cancel_file)
            env['RESEARCH_NATIVE_CONTROL_FILE'] = str(self.controls[task_id])
            process = await self.spawn(sys.executable, '-m', 'research_service.native_worker',
                cwd=str(Path(__file__).resolve().parents[1]), env=env, stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, limit=2_000_000)
            process.stdin.write((json.dumps(worker_request, ensure_ascii=False) + '\n').encode())
            worker_request.pop('api_secret', None)
            worker_request.pop('platform_configurations', None)
            platform_configurations = None
            await process.stdin.drain()
            process.stdin.close()
            completed = False
            while True:
                line = await process.stdout.readline()
                if not line:
                    break
                payload = json.loads(line)
                event = payload.pop('event')
                current = self.get(task_id)
                if event == 'report':
                    if completed or current['status'] in ('completed', 'failed', 'cancelled', 'interrupted'):
                        self.event(task_id, 'worker_event_ignored', worker_event='report', reason='terminal_report')
                        await asyncio.sleep(0)
                        continue
                    if not isinstance(payload.get('markdown'), str) or not payload['markdown'].strip():
                        raise ValueError('invalid_worker_report')
                current['events'].append({'sequence': len(current['events']) + 1, 'time': now(), 'event': event, **payload})
                if event in ('paused', 'dispatch_resumed', 'pause_inflight_updated') and current['status'] in ('queued', 'running', 'pausing', 'paused') and payload.get('control_seq') == current.get('control_seq', 0):
                    current['inflight_operations'] = payload.get('inflight_operations', {})
                    if event == 'paused' and current.get('pause_requested'):
                        current['status'] = 'paused'
                    elif event == 'dispatch_resumed' and not current.get('pause_requested'):
                        current['status'] = 'running'
                if event == 'source':
                    source = payload['source']
                    current['sources'] = [s for s in current['sources'] if s['url'] != source['url']] + [source]
                if event == 'model_started':
                    current['model_calls'] += 1
                if event == 'source_started':
                    current['source_calls'] += 1
                if event == 'model_usage':
                    current['usage'] = {'accounting': 'raw_per_turn_events_not_invoice',
                        'events': [e['usage'] for e in current['events'] if e['event'] == 'model_usage']}
                if event == 'report':
                    from .native_report_quality import visuals_requested
                    current['report'] = payload['markdown']
                    if getattr(self, 'visuals', None) and visuals_requested(current['plan']):
                        current['visual_completion_pending'] = True
                    else:
                        current['status'] = 'completed'
                    completed = True
                if event == 'failed' and current['status'] != 'cancelled':
                    current['status'] = 'failed'
                    current.pop('visual_completion_pending', None)
                    code = payload.get('error_code', payload.get('error'))
                    code = code if isinstance(code, str) and code in PUBLIC_CODES else 'native_worker_failed'
                    current.update(error=code, error_code=code, fatal=True)
                self.save(current)
                # Buffered worker output can keep readline ready for many consecutive events.
                await asyncio.sleep(0)
            code = await process.wait()
            current = self.get(task_id)
            if current['status'] != 'cancelled' and (code != 0 or not completed):
                current['status'] = 'failed'
                current['error'] = current['error'] or 'native_worker_incomplete'
                current.update(error_code=current['error'], fatal=True)
                current.pop('visual_completion_pending', None)
                self.save(current)
            elif current['status'] in ('running', 'pausing', 'paused') and current.get('visual_completion_pending'):
                from .native_auto_visuals import collect_report_visuals
                try:
                    visual_result = await collect_report_visuals(self.visuals, current)
                except Exception:
                    visual_result = {'outcome': 'failed'}
                current = self.get(task_id)
                if current['status'] in ('running', 'pausing', 'paused'):
                    current = self.event(task_id, 'visual_completion', **visual_result)
                    current['status'] = 'completed'
                    current.pop('visual_completion_pending', None)
                    self.save(current)
            elif current['status'] == 'completed' and getattr(self, 'visuals', None):
                current = self.event(task_id, 'visual_completion', outcome='opted_out')
            if current['status'] == 'completed' and getattr(self, 'projects', None):
                try:
                    self.projects.export_completed(task_id)
                except Exception:
                    # Local delivery cannot change a successfully generated report.
                    self.event(task_id, 'storage_export_failed', error='storage_write_failed')
        except asyncio.CancelledError:
            if process and process.returncode is None:
                try:
                    cancel_file.touch()
                    await asyncio.wait_for(process.wait(), 15)
                except Exception:
                    pass
            current = self.get(task_id)
            if current['status'] not in ('completed', 'failed', 'cancelled', 'interrupted'):
                current = self.event(task_id, 'cancelled')
                current['status'] = 'cancelled'
                current.pop('visual_completion_pending', None)
                self.save(current)
        except Exception as exc:
            if self.get(task_id)['status'] != 'cancelled':
                failure = terminal_failure(exc)
                current = self.event(task_id, 'failed', **failure)
                current['status'] = 'failed'
                current.update(failure)
                self.save(current)
        finally:
            try:
                if process and process.returncode is None:
                    if os.name == 'nt' and getattr(process, 'pid', None):
                        killer = await asyncio.create_subprocess_exec('taskkill', '/PID', str(process.pid), '/T', '/F',
                            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
                        await asyncio.wait_for(killer.wait(), 5)
                    else:
                        process.terminate()
                    await asyncio.wait_for(process.wait(), 5)
            except (Exception, asyncio.CancelledError):
                cleanup_failed = True
                try:
                    cancel_file.touch()
                except OSError:
                    pass
                current = self.event(task_id, 'worker_cleanup_failed', error='native_worker_cleanup_failed')
                current['worker_cleanup_pending'] = True
                if current['status'] not in ('cancelled', 'interrupted'):
                    current['status'] = 'failed'
                    current['error'] = current['error'] or 'native_worker_cleanup_failed'
                self.save(current)
            finally:
                self.workers.pop(task_id, None)
                self.controls.pop(task_id, None)
                # A possibly live worker must retain its cooperative stop signal.
                if not cleanup_failed:
                    current = self.get(task_id)
                    changed = current.pop('worker_cleanup_pending', None) is not None
                    # paused/resumed payloads are historical snapshots, not a
                    # live ledger. Only confirmed worker exit makes zero safe;
                    # a report alone may precede transport/process cleanup.
                    if process is None or process.returncode is not None:
                        if current.get('inflight_operations') != {'model': 0, 'source': 0}:
                            current['inflight_operations'] = {'model': 0, 'source': 0}
                            changed = True
                    if changed:
                        self.save(current)
                    shutil.rmtree(cancellation)

    def _write_control(self, task):
        path = self.controls.get(task['task_id'])
        if path is not None:
            temporary = path.with_suffix('.tmp')
            try:
                temporary.write_text(json.dumps({'seq': task.get('control_seq', 0), 'paused': bool(task.get('pause_requested'))}), encoding='utf-8')
                # Windows readers may briefly hold the destination without delete
                # sharing. Keep atomic publication; never truncate a live control.
                delays = (0.005, 0.01, 0.02, 0.04, 0.08)
                for attempt in range(len(delays) + 1):
                    try:
                        temporary.replace(path)
                        break
                    except PermissionError as exc:
                        if os.name != 'nt' or exc.winerror not in (5, 32, 33) or attempt == len(delays):
                            raise
                        time.sleep(delays[attempt])
            except OSError:
                raise NativeConflict('Worker control could not be delivered; the previous dispatch state was preserved. Retry the operation.') from None
            finally:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass

    def pause(self, task_id):
        task = self.get(task_id)
        if task['status'] not in ('queued', 'running', 'pausing', 'paused') or task_id not in self.workers:
            raise NativeConflict('Only a live research task can pause dispatch.')
        if task.get('pause_requested'):
            return task
        task.update(status='pausing', pause_requested=True, control_seq=task.get('control_seq', 0) + 1)
        self._write_control(task)
        task['events'].append({'sequence': len(task['events']) + 1, 'time': now(), 'event': 'pause_requested'})
        self.save(task)
        return self.get(task_id)

    def resume(self, task_id):
        task = self.get(task_id)
        if task_id not in self.workers or task['status'] not in ('pausing', 'paused', 'running'):
            raise NativeConflict('Resume requires the same live worker; interrupted tasks require explicit continuation.')
        if not task.get('pause_requested'):
            return task
        task.update(status='running', pause_requested=False, control_seq=task.get('control_seq', 0) + 1)
        self._write_control(task)
        task['events'].append({'sequence': len(task['events']) + 1, 'time': now(), 'event': 'resume_requested'})
        self.save(task)
        return self.get(task_id)

    async def cancel(self, task_id):
        current = self.get(task_id)
        worker = self.workers.get(task_id)
        if worker:
            # Persist user intent before yielding: a transport may suppress cancellation
            # and deliver a late report or failure while the worker is being stopped.
            if current['status'] in ('queued', 'running', 'pausing', 'paused'):
                current = self.event(task_id, 'cancelled')
                current['status'] = 'cancelled'
                current.pop('visual_completion_pending', None)
                self.save(current)
            control = self.controls.get(task_id)
            if control is not None:
                current['worker_cleanup_pending'] = True
                self.save(current)
                control.with_name('cancel').touch()
            if not worker.cancelling():
                worker.cancel()
            try:
                # A repeated request (or its disconnected HTTP caller) must not
                # inject another cancellation into the worker's exit cleanup.
                await asyncio.shield(worker)
            except asyncio.CancelledError:
                if not worker.done():
                    raise
            current = self.get(task_id)
            if current['status'] in ('queued', 'running', 'pausing', 'paused'):
                current = self.event(task_id, 'cancelled')
                current['status'] = 'cancelled'
                current.pop('visual_completion_pending', None)
                self.save(current)
            self.workers.pop(task_id, None)
        return self.get(task_id)

    def recover(self):
        with self.store.lock:
            rows = self.store.db.execute('SELECT data FROM native_tasks').fetchall()
        for row in rows:
            task = json.loads(row[0])
            if task['status'] in ('queued', 'running', 'pausing', 'paused'):
                task['status'] = 'interrupted'
                task.pop('visual_completion_pending', None)
                task['error'] = 'service_restarted_no_automatic_replay'
                self.save(task)

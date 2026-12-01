"""Versioned native research drafts; reads and edits never dispatch work."""
import asyncio
import copy
import json
import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator, TypeAdapter

from .native_research import NativePlan, NativeStart, NativeConflict, OutlineNode, plan_hash
from .native_context import eligible_saved_source
from .storage import now
from .native_platforms import NativeSource, PLATFORM_IDS


class DraftPlan(NativePlan):
    query: str = Field(default='', max_length=2000)
    outline: list[str] = Field(default_factory=list, max_length=20)
    sources: list[NativeSource] = Field(default_factory=list, max_length=len(PLATFORM_IDS))

    @model_validator(mode='after')
    def check(self):
        data = self.model_dump()
        data['query'] = self.query if self.query.strip() else 'Draft'
        data['outline'] = self.outline or ['Draft']
        NativePlan.model_validate(data)
        return self


class CreateNativeDraft(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    plan: DraftPlan = Field(default_factory=DraftPlan)
    origin: Literal['agent', 'user'] = 'agent'
    manual_fields: list[str] = Field(default_factory=list, max_length=20)


class UpdateNativeDraft(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    expected_version: int = Field(ge=1)
    patch: dict = Field(default_factory=dict)
    actor: Literal['agent', 'user']
    release_fields: list[str] = Field(default_factory=list, max_length=20)


class AgentUpdateNativeDraft(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    expected_version: int = Field(ge=1)
    patch: dict = Field(default_factory=dict)


class StartNativeDraft(NativeStart):
    expected_version: int = Field(ge=1)


def normalize_draft_patch(values):
    patch = dict(values)
    if patch.get('outline_tree'):
        tree = TypeAdapter(list[OutlineNode]).validate_python(patch['outline_tree'], strict=True)
        patch['outline'] = [node.title for node in tree]
    elif 'outline' in patch and 'outline_tree' not in patch:
        patch['outline_tree'] = None
    return patch


class NativeDrafts:
    def __init__(self, native):
        self.native = native
        self.store = native.store
        self.launch_lock = asyncio.Lock()
        self.projects = None
        with self.store.lock:
            self.store.db.execute('CREATE TABLE IF NOT EXISTS native_draft_versions (id TEXT, version INTEGER, data TEXT NOT NULL, PRIMARY KEY(id,version))')
            self.store.db.execute('CREATE TABLE IF NOT EXISTS native_draft_launches (id TEXT, version INTEGER, data TEXT NOT NULL, PRIMARY KEY(id,version))')
            self.store.db.commit()

    @staticmethod
    def _fields(fields):
        if len(fields) != len(set(fields)) or set(fields) - set(DraftPlan.model_fields):
            raise NativeConflict('Unknown or duplicate draft fields.')

    def _row(self, draft_id, version, plan, manual_fields, created_at, *, sources_explicit=None):
        data = plan.model_dump()
        if sources_explicit is None:
            sources_explicit = 'sources' in plan.model_fields_set
        missing = [key for key, value in (('query', data['query'].strip()), ('outline', data['outline'])) if not value]
        if not data['sources'] and not sources_explicit:
            missing.append('sources')
        return dict(draft_id=draft_id, version=version, plan=data, plan_hash=plan_hash(data),
                    manual_fields=sorted(manual_fields), provided_materials=[], created_at=created_at, updated_at=now(),
                    ready=not missing, missing_fields=missing, view_path='/native/drafts/' + draft_id)

    def _insert(self, row):
        self.store.db.execute('INSERT INTO native_draft_versions VALUES (?,?,?)',
                              (row['draft_id'], row['version'], json.dumps(row, ensure_ascii=False)))

    def create(self, request: CreateNativeDraft):
        self._fields(request.manual_fields)
        manual = set(request.manual_fields)
        if request.origin == 'user':
            manual.update(request.plan.model_fields_set)
        row = self._row(uuid.uuid4().hex, 1, request.plan, manual, now())
        with self.store.lock, self.store.db:
            self._insert(row)
        return row

    def material_sources(self, draft_id, version):
        with self.store.lock:
            row = self.store.db.execute('SELECT data FROM native_draft_versions WHERE id=? AND version=?', (draft_id, version)).fetchone()
        if not row:
            raise KeyError(draft_id)
        return json.loads(row[0]).get('provided_sources', [])

    def context_for(self, draft_id, version):
        link = self.projects.draft_link(draft_id) if self.projects else None
        context = copy.deepcopy(link.get('context')) if link and link.get('context') else None
        materials = self.material_sources(draft_id, version)
        if materials:
            context = context or {'kind': 'provided_material', 'inputs': []}
            context['inputs'].append({'node_id': link.get('node_id') if link else None, 'node_version': None,
                                      'task_id': None, 'plan_id': None, 'status': 'user_provided', 'report': '',
                                      'sources': materials, 'draft_id': draft_id, 'draft_version': version})
        return context

    def get(self, draft_id, version=None):
        with self.store.lock:
            if version is None:
                row = self.store.db.execute('SELECT data FROM native_draft_versions WHERE id=? ORDER BY version DESC LIMIT 1', (draft_id,)).fetchone()
            else:
                row = self.store.db.execute('SELECT data FROM native_draft_versions WHERE id=? AND version=?', (draft_id, version)).fetchone()
        if not row:
            raise KeyError(draft_id)
        result = json.loads(row[0])
        with self.store.lock:
            launch = self.store.db.execute('SELECT data FROM native_draft_launches WHERE id=? AND version=?', (draft_id, result['version'])).fetchone()
            if launch:
                binding = json.loads(launch[0])
                task = self.store.db.execute('SELECT data FROM native_tasks WHERE launch_key=?', (binding['request']['idempotency_key'],)).fetchone()
                result['launch'] = {'plan_id': binding['plan_id'], 'task_id': None, 'status': 'not_started', 'request': binding['request']}
                if task:
                    data = json.loads(task[0])
                    if data['plan_id'] == binding['plan_id']:
                        result['launch'].update(task_id=data['task_id'], status=data['status'])
            else:
                result['launch'] = None
        if self.projects:
            link = self.projects.draft_link(draft_id)
            if link:
                if link.get('continuation'):
                    result['continuation'] = link['continuation']
                if link.get('node_id'):
                    result['node'] = self.projects.navigation(link['node_id'])
        materials = result.pop('provided_sources', [])
        if materials:
            from .native_patent_import import material_summary
            result['provided_materials'] = [material_summary(item) for item in materials]
        else:
            result['provided_materials'] = []
        context = self.context_for(draft_id, result['version'])
        if context:
            result['context_hash'] = plan_hash(context)
            result['plan_hash'] = plan_hash({'plan': result['plan'], 'context_hash': result['context_hash']})
            result['context'] = {'kind': context['kind'], 'inputs': [
                {key: value for key, value in item.items() if key not in ('report', 'sources')} | {
                    'source_count': len(item['sources']),
                    'eligible_source_count': sum(eligible_saved_source(source, result['plan']) for source in item['sources']),
                } for item in context['inputs']]}
        return result

    def list(self):
        with self.store.lock:
            rows = self.store.db.execute('SELECT v.data FROM native_draft_versions v JOIN (SELECT id,MAX(version) version FROM native_draft_versions GROUP BY id) latest ON v.id=latest.id AND v.version=latest.version').fetchall()
        visible = []
        for row in sorted((json.loads(item[0]) for item in rows), key=lambda row: row['updated_at'], reverse=True):
            try:
                visible.append(self.get(row['draft_id']))
            except KeyError:
                continue
            if len(visible) == 100:
                break
        return {'drafts': visible}

    def update(self, draft_id, request: UpdateNativeDraft, *, accepted_constraint_fields=frozenset()):
        if set(accepted_constraint_fields) - {'hard_conditions', 'exclusions'}:
            raise NativeConflict('Only explicit constraint removals can be accepted.')
        self._fields(list(request.patch))
        self._fields(request.release_fields)
        if request.release_fields and request.actor != 'user':
            raise NativeConflict('Only the user can release manual choices.')
        with self.store.lock, self.store.db:
            prior = self.get(draft_id)
            if prior['version'] != request.expected_version:
                raise NativeConflict('Draft changed; reload before saving.')
            manual = set(prior['manual_fields'])
            patch = normalize_draft_patch(request.patch)
            if request.actor == 'agent' and any(key in manual and key not in accepted_constraint_fields and value != prior['plan'].get(key) for key, value in patch.items()):
                raise NativeConflict('Manual choices are protected; reload and preserve them.')
            plan = DraftPlan.model_validate({**prior['plan'], **patch})
            if request.actor == 'user':
                manual.update(patch)
                manual.difference_update(request.release_fields)
            sources_explicit = 'sources' in patch or 'sources' not in prior['missing_fields']
            row = self._row(draft_id, prior['version'] + 1, plan, manual, prior['created_at'],
                            sources_explicit=sources_explicit)
            materials = self.material_sources(draft_id, prior['version'])
            if materials:
                if any(item['platform'] not in row['plan']['sources'] for item in materials):
                    raise NativeConflict('Remove attached patent materials before deselecting their platform.')
                row['provided_sources'] = materials
            self._insert(row)
        return self.get(draft_id)

    async def start(self, draft_id, request: StartNativeDraft):
        # No await between snapshot validation and the durable plan/launch binding.
        async with self.launch_lock:
            with self.store.lock, self.store.db:
                self.get(draft_id)
                saved = self.store.db.execute('SELECT data FROM native_draft_launches WHERE id=? AND version=?', (draft_id, request.expected_version)).fetchone()
                signature = request.model_dump()
                if saved:
                    binding = json.loads(saved[0])
                    if binding['request'] != signature:
                        raise NativeConflict('This draft version already has a different confirmed launch.')
                else:
                    occupied = self.store.db.execute('SELECT 1 FROM native_tasks WHERE launch_key=?', (request.idempotency_key,)).fetchone()
                    reserved = self.store.db.execute('SELECT data FROM native_draft_launches').fetchall()
                    if occupied or any(json.loads(row[0])['request']['idempotency_key'] == request.idempotency_key for row in reserved):
                        raise NativeConflict('Idempotency key belongs to another confirmed launch.')
                    draft = self.get(draft_id)
                    if draft['version'] != request.expected_version or draft['plan_hash'] != request.expected_hash:
                        raise NativeConflict('Draft changed; confirm its current version.')
                    candidate_plan = dict(draft['plan'])
                    if 'sources' in draft['missing_fields']:
                        candidate_plan.pop('sources', None)
                    plan = NativePlan.model_validate(candidate_plan)
                    data = plan.model_dump()
                    frozen = dict(plan_id=uuid.uuid4().hex, plan=data, plan_hash=plan_hash(data), created_at=now(), draft_id=draft_id, draft_version=draft['version'])
                    if self.projects:
                        self.projects.bind_plan(draft_id, draft['version'], frozen, request.idempotency_key)
                    context = self.context_for(draft_id, draft['version'])
                    if context:
                        frozen['research_context'] = context
                        frozen['context_hash'] = plan_hash(context)
                        if draft.get('provided_materials'):
                            frozen['plan_hash'] = plan_hash({'plan': data, 'context_hash': frozen['context_hash']})
                    # Plan and launch binding commit together; later failures reuse this exact plan/key.
                    self.store.db.execute('INSERT INTO native_plans VALUES (?,?)', (frozen['plan_id'], json.dumps(frozen, ensure_ascii=False)))
                    binding = dict(plan_id=frozen['plan_id'], request=signature)
                    self.store.db.execute('INSERT INTO native_draft_launches VALUES (?,?,?)', (draft_id, draft['version'], json.dumps(binding, ensure_ascii=False)))
            body_data = request.model_dump(exclude={'expected_version'})
            body_data['expected_hash'] = self.native.get_plan(binding['plan_id'])['plan_hash']
            body = NativeStart.model_validate(body_data)
            task = await self.native.start(binding['plan_id'], body)
            task['draft_id'] = draft_id
            task['draft_version'] = request.expected_version
            self.native.save(task)
            return task

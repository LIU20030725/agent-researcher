"""Project paths and immutable research-version associations for native tasks."""
import json
import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from .native_context import eligible_saved_source
from .native_drafts import DraftPlan, carry_role_metadata, normalize_draft_patch
from .native_research import NativeConflict, plan_hash
from .storage import now
from .native_recovery import MAX_CONTINUATION_SOURCES, ContinuationRetrieval, validate_retrieval


class Payload(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class CategoryInput(Payload):
    title: str = Field(min_length=1, max_length=200)


class NodeInput(CategoryInput):
    category_id: str | None = None
    parent_id: str | None = None
    base_task_id: str | None = None
    plan: dict = Field(default_factory=dict)


class NodeUpdate(Payload):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    favorite: bool | None = None
    category_id: str | None = None


class ProjectStorageInput(Payload):
    storage_dir: str | None = Field(default=None, max_length=2000)


class RedoInput(Payload):
    base_task_id: str | None = None
    patch: dict = Field(default_factory=dict)
    retrieval: ContinuationRetrieval | None = None


class ContinueInput(Payload):
    idempotency_key: str = Field(pattern=r'^[a-f0-9]{32}$')
    patch: dict = Field(default_factory=dict)
    retrieval: ContinuationRetrieval | None = None


class ImportInput(Payload):
    task_id: str


class PromoteDraftInput(CategoryInput):
    category_id: str | None = None
    expected_version: int = Field(ge=1)
    expected_hash: str = Field(pattern=r'^[a-f0-9]{64}$')


class SummaryChild(Payload):
    node_id: str
    task_id: str


class SummaryInput(Payload):
    children: list[SummaryChild] = Field(min_length=1, max_length=30)
    patch: dict = Field(default_factory=dict)
    confirmed: Literal[True]


class NativeProjects:
    def __init__(self, drafts):
        self.drafts = drafts
        self.native = drafts.native
        self.native.projects = self
        self.store = drafts.store
        drafts.projects = self
        with self.store.lock:
            for sql in (
                'CREATE TABLE IF NOT EXISTS native_task_continuations (request_key TEXT PRIMARY KEY, draft_id TEXT UNIQUE NOT NULL, data TEXT NOT NULL)',
                'CREATE TABLE IF NOT EXISTS native_categories (id TEXT PRIMARY KEY, data TEXT NOT NULL)',
                'CREATE TABLE IF NOT EXISTS native_nodes (id TEXT PRIMARY KEY, data TEXT NOT NULL)',
                'CREATE TABLE IF NOT EXISTS native_node_drafts (draft_id TEXT PRIMARY KEY, node_id TEXT NOT NULL, data TEXT NOT NULL)',
                'CREATE TABLE IF NOT EXISTS native_node_versions (node_id TEXT, version INTEGER, plan_id TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY(node_id,version))',
            ):
                self.store.db.execute(sql)
            self.store.db.commit()

    def _read(self, table, identity):
        row = self.store.db.execute('SELECT data FROM ' + table + ' WHERE id=?', (identity,)).fetchone()
        if not row:
            raise KeyError(identity)
        data = json.loads(row[0])
        if table == 'native_nodes':
            root = data if data['parent_id'] is None else json.loads(self.store.db.execute('SELECT data FROM native_nodes WHERE id=?', (data['root_id'],)).fetchone()[0])
            if root.get('deleted_at'):
                raise KeyError(identity)
        return data

    def deleted(self, node):
        root = self.store.db.execute('SELECT data FROM native_nodes WHERE id=?', (node['root_id'],)).fetchone()
        return bool(root and json.loads(root[0]).get('deleted_at'))

    def delete(self, node_id):
        with self.store.lock, self.store.db:
            root = self._read('native_nodes', node_id)
            if root['parent_id'] is not None:
                raise NativeConflict('Only a root project can be deleted.')
            for node in self._nodes():
                if node['root_id'] != node_id:
                    continue
                for version in self._versions(node['node_id']):
                    if not version['task_id']:
                        continue
                    task = self.native.get(version['task_id'])
                    if task['status'] not in ('completed', 'failed', 'cancelled', 'interrupted') or task['task_id'] in self.native.workers or task.get('worker_cleanup_pending'):
                        raise NativeConflict('Project has active research; stop it and wait for cleanup before deleting.')
            root['deleted_at'] = now()
            self._save_node(root)
        return {'node_id': node_id, 'deleted': True, 'deleted_at': root['deleted_at']}

    def _nodes(self):
        return [json.loads(row[0]) for row in self.store.db.execute('SELECT data FROM native_nodes')]

    def storage(self, node_id, request):
        from .native_project_storage import validate_directory, StorageError
        with self.store.lock, self.store.db:
            root = self._read('native_nodes', node_id)
            if root['parent_id'] is not None:
                raise NativeConflict('Storage is configured on the root project.')
            try:
                value = validate_directory(request.storage_dir) if request.storage_dir is not None else None
            except StorageError:
                raise
            if value != root.get('storage_dir'):
                root['storage_export'] = None
            root['storage_dir'] = value
            self._save_node(root)
        return self.get(node_id)

    def export_storage(self, node_id, task_id=None):
        from .native_project_storage import snapshot, StorageError, validate_directory
        import re
        from pathlib import Path
        with self.store.lock:
            root = self._read('native_nodes', node_id)
            if root['parent_id'] is not None:
                raise NativeConflict('Storage is configured on the root project.')
            if not root.get('storage_dir'):
                raise NativeConflict('storage_not_configured')
            result = {'node_id': node_id, 'status': 'empty', 'saved_count': 0, 'failed_count': 0, 'updated_at': now(), 'error': None}
            try:
                title = re.sub(r'[^\w\u4e00-\u9fff-]+', '-', root['title'])[:40].strip('-') or 'project'
                destination = validate_directory(str(Path(root['storage_dir']) / (title + '-' + node_id[:8])))
                for node in self._nodes():
                    if node['root_id'] != node_id:
                        continue
                    for version in self._versions(node['node_id']):
                        if not version['has_report'] or version['status'] != 'completed' or (task_id and version['task_id'] != task_id):
                            continue
                        try:
                            task = self.native.get(version['task_id'])
                            task['node_version'] = version['version']
                            snapshot(self.native, node, task, destination)
                            result['saved_count'] += 1
                        except Exception as exc:
                            result['failed_count'] += 1
                            result['error'] = str(exc) if isinstance(exc, StorageError) else 'storage_write_failed'
            except Exception as exc:
                result['failed_count'] += 1
                result['error'] = str(exc) if isinstance(exc, StorageError) else 'storage_write_failed'
            result['status'] = ('partial' if result['saved_count'] else 'failed') if result['failed_count'] else ('saved' if result['saved_count'] else 'empty')
            root['storage_export'] = result
            with self.store.db:
                self._save_node(root)
            return result

    def export_completed(self, task_id):
        for node in self._nodes():
            if self.deleted(node):
                continue
            if any(version['task_id'] == task_id for version in self._versions(node['node_id'])):
                root = self._read('native_nodes', node['root_id'])
                if root.get('storage_dir'):
                    return self.export_storage(root['node_id'], task_id)
                return

    def _save_node(self, node):
        node['updated_at'] = now()
        self.store.db.execute('UPDATE native_nodes SET data=? WHERE id=?', (json.dumps(node, ensure_ascii=False), node['node_id']))

    @staticmethod
    def _title(title):
        if not title.strip():
            raise NativeConflict('A nonempty title is required.')
        return title.strip()

    def category(self, request, category_id=None):
        with self.store.lock, self.store.db:
            row = self._read('native_categories', category_id) if category_id else {'category_id': uuid.uuid4().hex, 'created_at': now()}
            row.update(title=self._title(request.title), updated_at=now())
            self.store.db.execute('INSERT OR REPLACE INTO native_categories VALUES (?,?)', (row['category_id'], json.dumps(row, ensure_ascii=False)))
        return row

    def delete_category(self, category_id):
        with self.store.lock, self.store.db:
            self._read('native_categories', category_id)
            moved = 0
            for node in self._nodes():
                if node['parent_id'] is None and node['category_id'] == category_id:
                    node['category_id'] = None
                    self._save_node(node)
                    moved += 1
            self.store.db.execute('DELETE FROM native_categories WHERE id=?', (category_id,))
        return {'category_id': category_id, 'deleted': True, 'moved_root_count': moved}

    def _path(self, node):
        path, visited = [], set()
        while node:
            if node['node_id'] in visited:
                raise NativeConflict('Invalid project cycle.')
            visited.add(node['node_id'])
            path.append({'node_id': node['node_id'], 'title': node['title']})
            node = self._read('native_nodes', node['parent_id']) if node['parent_id'] else None
        return list(reversed(path))

    def _versions(self, node_id):
        rows = self.store.db.execute('SELECT data FROM native_node_versions WHERE node_id=? ORDER BY version', (node_id,)).fetchall()
        result = []
        for row in rows:
            version = json.loads(row[0])
            task = None
            if version.get('imported_task_id'):
                task = self.native.get(version['imported_task_id'])
            elif version.get('launch_key'):
                stored = self.store.db.execute('SELECT data FROM native_tasks WHERE launch_key=?', (version['launch_key'],)).fetchone()
                if stored:
                    task = json.loads(stored[0])
                    if task['plan_id'] != version['plan_id']:
                        task = None
            version.update(task_id=task['task_id'] if task else None, status=task['status'] if task else 'not_started',
                           task_created_at=task.get('created_at') if task else None,
                           has_report=bool(task and task.get('report', '').strip()))
            result.append(version)
        return result

    def _summary(self, node):
        versions = self._versions(node['node_id'])
        readable = [version for version in versions if version['has_report']]
        actual = [version for version in versions if version['task_id']]
        latest_task = actual[-1] if actual else None
        consumed = {(version.get('draft_id'), version.get('draft_version')) for version in actual}
        # Read latest draft versions directly: drafts.get() calls navigation()
        # and would recursively summarize this node. No extra client requests.
        rows = self.store.db.execute('''SELECT v.data FROM native_node_drafts d
            JOIN native_draft_versions v ON v.id=d.draft_id
            WHERE d.node_id=? AND v.version=(SELECT MAX(newer.version)
                FROM native_draft_versions newer WHERE newer.id=v.id)''', (node['node_id'],)).fetchall()
        pending = []
        for row in rows:
            draft = json.loads(row[0])
            if (draft['draft_id'], draft['version']) in consumed:
                continue
            if latest_task and (not latest_task.get('task_created_at') or draft['updated_at'] <= latest_task['task_created_at']):
                continue
            pending.append(draft)
        pending_draft = max(pending, key=lambda draft: (draft['updated_at'], draft['draft_id'])) if pending else None
        root = self._read('native_nodes', node['root_id'])
        return {**node, 'category_id': root['category_id'], 'path': self._path(node),
                'storage_dir': root.get('storage_dir'), 'storage_export': root.get('storage_export'),
                'latest_readable': readable[-1] if readable else None,
                'latest_task': latest_task,
                'pending_draft': {key: pending_draft[key] for key in ('draft_id', 'version', 'created_at', 'updated_at')} if pending_draft else None,
                'inflight': [version for version in versions if version['status'] in ('queued', 'running', 'pausing', 'paused')],
                'view_path': '/native/projects/' + node['root_id'] + '?node_id=' + node['node_id']}

    def library(self, q='', category_id=None, favorites=False, recent=False):
        with self.store.lock:
            nodes = [node for node in self._nodes() if not self.deleted(node)]
            categories = [json.loads(row[0]) for row in self.store.db.execute('SELECT data FROM native_categories')]
            for category in categories:
                category['root_count'] = sum(node['parent_id'] is None and node['category_id'] == category['category_id'] for node in nodes)
            selected = []
            root_matches = {}
            by_id = {node['node_id']: node for node in nodes}
            for node in nodes:
                if not (q or favorites or recent) and node['parent_id']:
                    continue
                if favorites and not node['favorite']:
                    continue
                if recent and not node.get('last_opened_at'):
                    continue
                # The library is a collection of projects. A favorited/opened
                # child makes its root visible, not a parallel child card.
                # Search still returns each matching report with its full path.
                if not q and (favorites or recent):
                    root = by_id[node['root_id']]
                    if category_id and root['category_id'] != category_id:
                        continue
                    order = (node.get('last_opened_at') or '') if recent else node['updated_at']
                    root_matches[root['node_id']] = max(root_matches.get(root['node_id'], ''), order)
                    continue
                summary = self._summary(node)
                if category_id and summary['category_id'] != category_id:
                    continue
                if q:
                    drafts = self.store.db.execute('SELECT draft_id FROM native_node_drafts WHERE node_id=?', (node['node_id'],)).fetchall()
                    queries = [self.drafts.get(row[0])['plan']['query'] for row in drafts]
                    for version in self._versions(node['node_id']):
                        if version['task_id']:
                            saved_task = self.native.get(version['task_id'])
                            queries.extend([saved_task['plan']['query'], saved_task.get('report', '')])
                    if q.casefold() not in '\n'.join([node['title'], *queries]).casefold():
                        continue
                selected.append(summary)
            if not q and (favorites or recent):
                selected = [self._summary(by_id[identity]) for identity in root_matches]
                selected.sort(key=lambda node: root_matches[node['node_id']], reverse=True)
            else:
                selected.sort(key=lambda node: (node.get('last_opened_at') or '') if recent else node['updated_at'], reverse=True)
        return {'categories': categories, 'nodes': selected}

    def _base(self, node_id, task_id=None):
        versions = self._versions(node_id)
        candidates = [version for version in versions if version['task_id']]
        if task_id:
            candidates = [version for version in candidates if version['task_id'] == task_id]
        else:
            readable = [version for version in candidates if version['has_report']]
            candidates = readable or candidates
        if not candidates:
            raise NativeConflict('Select a fixed task belonging to this node first.')
        return self.native.get(candidates[-1]['task_id'])

    def _draft_for_task(self, task):
        frozen = self.native.get_plan(task['plan_id'])
        draft_id = task.get('draft_id') or frozen.get('draft_id')
        version = task.get('draft_version') or frozen.get('draft_version')
        return self.drafts.get(draft_id, version) if draft_id else {}

    def _manual(self, task, only=None):
        fields = self._draft_for_task(task).get('manual_fields', [])
        return [field for field in fields if only is None or field in only]

    @staticmethod
    def _protect_inherited(base, patch, manual):
        if any(field in patch and patch[field] != base['plan'].get(field) for field in manual):
            raise NativeConflict('Inherited manual choices are protected; change them in the user preview.')

    def _new_draft(self, node_id, plan, metadata=None, manual_fields=None, based_on=None):
        self._read('native_nodes', node_id)
        draft = self.drafts._row(uuid.uuid4().hex, 1, DraftPlan.model_validate(plan), manual_fields or [], now())
        if based_on:
            carry_role_metadata(draft, based_on)
        self.drafts._insert(draft)
        self.store.db.execute('INSERT INTO native_node_drafts VALUES (?,?,?)', (draft['draft_id'], node_id, json.dumps(metadata or {}, ensure_ascii=False)))
        return self.drafts.get(draft['draft_id'])

    def create(self, request: NodeInput):
        with self.store.lock, self.store.db:
            identity = uuid.uuid4().hex
            plan, metadata, manual = {}, {}, []
            if request.parent_id:
                parent = self._read('native_nodes', request.parent_id)
                if request.category_id:
                    raise NativeConflict('Child nodes inherit the root category.')
                base = self._base(parent['node_id'], request.base_task_id)
                plan = {key: base['plan'].get(key) for key in ('report_type', 'sources', 'date_from', 'date_to', 'region', 'language', 'source_domains', 'max_parallel_agents')}
                if 'include_visuals' in base['plan']:
                    plan['include_visuals'] = base['plan']['include_visuals']
                manual = self._manual(base, set(plan))
                self._protect_inherited(base, request.plan, manual)
                metadata = {'kind': 'child', 'context': {'kind': 'inherited', 'inputs': [self._snapshot(parent['node_id'], base, include_report=False)]}}
                root_id, category_id = parent['root_id'], None
            else:
                if request.base_task_id:
                    raise NativeConflict('Root creation does not inherit an unrelated task.')
                root_id, category_id = identity, request.category_id
                if category_id:
                    self._read('native_categories', category_id)
            plan.update(request.plan)
            node = dict(node_id=identity, title=self._title(request.title), parent_id=request.parent_id, root_id=root_id, category_id=category_id,
                        favorite=False, created_at=now(), updated_at=now(), last_opened_at=None)
            self.store.db.execute('INSERT INTO native_nodes VALUES (?,?)', (identity, json.dumps(node, ensure_ascii=False)))
            draft = self._new_draft(identity, plan, metadata, manual)
            return {'node': self._summary(node), 'draft': draft}

    def get(self, node_id):
        with self.store.lock:
            node = self._read('native_nodes', node_id)
            drafts = self.store.db.execute('SELECT draft_id FROM native_node_drafts WHERE node_id=?', (node_id,)).fetchall()
            return {'node': self._summary(node), 'children': [self._summary(child) for child in self._nodes() if child['parent_id'] == node_id],
                    'versions': self._versions(node_id), 'drafts': [self.drafts.get(row[0]) for row in drafts]}

    def promote_draft(self, draft_id, request: PromoteDraftInput):
        """Bind an unlaunched standalone draft to a root without copying or rewriting it."""
        signature = request.model_dump()
        with self.store.lock, self.store.db:
            link = self.draft_link(draft_id)
            if link:
                if link.get('promotion') == signature and link.get('node_id'):
                    return {'node': self._summary(self._read('native_nodes', link['node_id'])),
                            'draft': self.drafts.get(draft_id)}
                raise NativeConflict('Draft already has a project or continuation association.')
            draft = self.drafts.get(draft_id)
            if draft['version'] != request.expected_version or draft['plan_hash'] != request.expected_hash:
                raise NativeConflict('Draft changed; reload before attaching it to a project.')
            if self.store.db.execute('SELECT 1 FROM native_draft_launches WHERE id=? LIMIT 1', (draft_id,)).fetchone():
                raise NativeConflict('A launched draft cannot be attached; explicitly import its task instead.')
            if request.category_id:
                self._read('native_categories', request.category_id)
            identity = uuid.uuid4().hex
            node = dict(node_id=identity, title=self._title(request.title), parent_id=None, root_id=identity,
                        category_id=request.category_id, favorite=False, created_at=now(), updated_at=now(), last_opened_at=None)
            self.store.db.execute('INSERT INTO native_nodes VALUES (?,?)', (identity, json.dumps(node, ensure_ascii=False)))
            self.store.db.execute('INSERT INTO native_node_drafts VALUES (?,?,?)',
                                  (draft_id, identity, json.dumps({'promotion': signature}, ensure_ascii=False)))
            return {'node': self._summary(node), 'draft': self.drafts.get(draft_id)}

    def tree(self, node_id):
        with self.store.lock:
            root = self._read('native_nodes', node_id)
            return {'nodes': [self._summary(node) for node in self._nodes() if not self.deleted(node) and (node['node_id'] == root['node_id'] or any(part['node_id'] == root['node_id'] for part in self._path(node)[:-1]))]}

    def update(self, node_id, request: NodeUpdate):
        with self.store.lock, self.store.db:
            node = self._read('native_nodes', node_id)
            if 'title' in request.model_fields_set:
                node['title'] = self._title(request.title or '')
            if request.favorite is not None:
                node['favorite'] = request.favorite
            if 'category_id' in request.model_fields_set:
                if node['parent_id']:
                    raise NativeConflict('Only root projects can be assigned a category.')
                if request.category_id:
                    self._read('native_categories', request.category_id)
                node['category_id'] = request.category_id
            self._save_node(node)
            return self._summary(node)

    def open(self, node_id):
        with self.store.lock, self.store.db:
            node = self._read('native_nodes', node_id)
            node['last_opened_at'] = now()
            self._save_node(node)
            return self._summary(node)

    def redo(self, node_id, request: RedoInput):
        request = request.model_copy(update={'patch': normalize_draft_patch(request.patch)})
        with self.store.lock, self.store.db:
            node = self._read('native_nodes', node_id)
            base = self._base(node_id, request.base_task_id)
            if 'query' in request.patch and request.patch['query'] != base['plan']['query']:
                raise NativeConflict('A new research question belongs in a child node.')
            manual = self._manual(base)
            self._protect_inherited(base, request.patch, manual)
            plan = DraftPlan.model_validate({**base['plan'], **request.patch})
            candidate_plan = plan.model_dump()
            metadata = {'kind': 'redo', 'base_task_id': base['task_id']}
            if request.retrieval is not None:
                if base['status'] != 'completed' or base['task_id'] in self.native.workers or base.get('worker_cleanup_pending'):
                    raise NativeConflict('Only completed, inactive research supports saved-evidence redo.')
                try:
                    selection = validate_retrieval(request.retrieval.model_dump(), candidate_plan,
                                                   {source['url'] for source in base['sources']})
                except ValueError:
                    raise NativeConflict('continuation_retrieval_invalid') from None
                selected = [source for source in base['sources'] if source['url'] in selection.source_urls
                            and eligible_saved_source(source, candidate_plan)]
                if len(selected) != len(selection.source_urls):
                    raise NativeConflict('continuation_no_usable_sources')
                snapshot = self._snapshot(node_id, base, include_report=False)
                snapshot['sources'] = selected
                snapshot['channel_outcomes'] = [{key: event[key] for key in
                    ('event', 'platform', 'time', 'sequence', 'state', 'count', 'candidate_count', 'adopted_count',
                     'reused_count', 'scope_rejected_count', 'configuration_state', 'authorization_state',
                     'error_code', 'fatal') if key in event}
                    for event in base.get('events', []) if event.get('event') in ('platform_status', 'search_completed', 'source_failed')]
                metadata['context'] = {'kind': 'redo', 'inputs': [snapshot], 'retrieval': selection.model_dump()}
            draft = self._new_draft(node_id, candidate_plan, metadata, manual, based_on=self._draft_for_task(base))
            return {'node': self._summary(node), 'draft': draft}

    def draft_link(self, draft_id):
        row = self.store.db.execute('SELECT node_id,data FROM native_node_drafts WHERE draft_id=?', (draft_id,)).fetchone()
        continuation = self.store.db.execute('SELECT data FROM native_task_continuations WHERE draft_id=?', (draft_id,)).fetchone()
        link = {'node_id': row[0], **json.loads(row[1])} if row else None
        if continuation:
            record = json.loads(continuation[0])
            link = {**(link or record['metadata']), 'continuation': record['continuation']}
        return link

    def navigation(self, node_id):
        node = self._read('native_nodes', node_id)
        return {key: value for key, value in self._summary(node).items() if key in ('node_id', 'root_id', 'title', 'path', 'view_path')}

    def task_navigation(self, task):
        if task['status'] in ('failed', 'interrupted', 'cancelled'):
            task['continuation_sources'] = [
                source['url'] for source in task['sources'] if eligible_saved_source(source, task['plan'])
            ][:MAX_CONTINUATION_SOURCES]
        for node in self._nodes():
            if any(version['task_id'] == task['task_id'] for version in self._versions(node['node_id'])):
                task['node'] = self.navigation(node['node_id'])
                break
        return task

    def bind_plan(self, draft_id, draft_version, frozen, launch_key):
        link = self.draft_link(draft_id)
        if not link:
            return
        if link.get('context'):
            context = link['context']
            if context.get('retrieval') is not None:
                eligible = {source['url'] for item in context['inputs'] for source in item['sources']
                            if eligible_saved_source(source, frozen['plan'])}
                try:
                    validate_retrieval(context['retrieval'], frozen['plan'], eligible)
                except ValueError:
                    raise NativeConflict('continuation_retrieval_invalid') from None
            frozen['research_context'] = context
            frozen['context_hash'] = plan_hash(context)
        if link.get('kind') in ('redo', 'summary', 'continuation') and frozen['plan']['query'] != self.native.get(link['base_task_id'])['plan']['query']:
            raise NativeConflict('A new research question belongs in a child node.')
        if link.get('kind') == 'continuation':
            frozen['previous_task_id'] = link['base_task_id']
        node_id = link.get('node_id')
        if not node_id:
            return
        self._read('native_nodes', node_id)
        ordinal = self.store.db.execute('SELECT COALESCE(MAX(version),0)+1 FROM native_node_versions WHERE node_id=?', (node_id,)).fetchone()[0]
        record = dict(version=ordinal, plan_id=frozen['plan_id'], draft_id=draft_id, draft_version=draft_version, launch_key=launch_key, created_at=now())
        self.store.db.execute('INSERT INTO native_node_versions VALUES (?,?,?,?)', (node_id, ordinal, frozen['plan_id'], json.dumps(record, ensure_ascii=False)))
        frozen.update(node_id=node_id, node_version=ordinal, node_launch_key=launch_key)

    def import_task(self, node_id, request: ImportInput):
        with self.store.lock, self.store.db:
            self._read('native_nodes', node_id)
            task = self.native.get(request.task_id)
            for existing_node in self._nodes():
                if any(version['task_id'] == task['task_id'] for version in self._versions(existing_node['node_id'])):
                    if existing_node['node_id'] != node_id:
                        raise NativeConflict('Task already belongs to another node.')
                    return self.get(node_id)
            ordinal = self.store.db.execute('SELECT COALESCE(MAX(version),0)+1 FROM native_node_versions WHERE node_id=?', (node_id,)).fetchone()[0]
            record = dict(version=ordinal, plan_id=task['plan_id'], draft_id=None, draft_version=None, imported_task_id=task['task_id'], created_at=now())
            self.store.db.execute('INSERT INTO native_node_versions VALUES (?,?,?,?)', (node_id, ordinal, task['plan_id'], json.dumps(record, ensure_ascii=False)))
            return self.get(node_id)

    def continue_task(self, task_id, request: ContinueInput):
        signature = {'task_id': task_id, **request.model_dump(exclude_none=True)}
        with self.store.lock, self.store.db:
            existing = self.store.db.execute('SELECT data FROM native_task_continuations WHERE request_key=?', (request.idempotency_key,)).fetchone()
            if existing:
                record = json.loads(existing[0])
                if record['request'] != signature:
                    raise NativeConflict('Continuation key belongs to a different request.')
                return self._continuation_view(record)
            base = self.native.get(task_id)
            if task_id in self.native.workers or base.get('worker_cleanup_pending'):
                raise NativeConflict('Previous worker exit is not confirmed; continuation is blocked.')
            if base['status'] not in ('failed', 'interrupted', 'cancelled'):
                raise NativeConflict('Only stopped or interrupted research can be continued; use redo for completed research.')
            patch = normalize_draft_patch(request.patch)
            if 'query' in patch and patch['query'] != base['plan']['query']:
                raise NativeConflict('A new research question requires a new direction.')
            manual = self._manual(base)
            self._protect_inherited(base, patch, manual)
            plan = DraftPlan.model_validate({**base['plan'], **patch})
            candidate_plan = plan.model_dump()
            node_id, node_version = None, None
            for node in self._nodes():
                version = next((version for version in self._versions(node['node_id']) if version['task_id'] == task_id), None)
                if version:
                    self._read('native_nodes', node['node_id'])
                    node_id, node_version = node['node_id'], version['version']
                    break
            selected_sources = base['sources']
            retrieval = None
            if request.retrieval is not None:
                try:
                    selection = validate_retrieval(request.retrieval.model_dump(), candidate_plan,
                                                   {source['url'] for source in base['sources']})
                except ValueError:
                    raise NativeConflict('continuation_retrieval_invalid') from None
                selected_sources = [source for source in base['sources'] if source['url'] in selection.source_urls
                                    and eligible_saved_source(source, candidate_plan)]
                if len(selected_sources) != len(selection.source_urls):
                    raise NativeConflict('continuation_no_usable_sources')
                retrieval = selection.model_dump()
            coverage = [{key: event[key] for key in
                         ('event', 'platform', 'time', 'sequence', 'state', 'count', 'candidate_count', 'adopted_count',
                          'reused_count', 'scope_rejected_count', 'configuration_state', 'authorization_state',
                          'error_code', 'fatal') if key in event}
                        for event in base.get('events', []) if event.get('event') in ('platform_status', 'search_completed', 'source_failed')]
            snapshot = {'node_id': node_id, 'node_version': node_version, 'task_id': task_id, 'plan_id': base['plan_id'],
                        'report': '', 'sources': selected_sources, 'status': base['status'], 'channel_outcomes': coverage}
            metadata = {'node_id': node_id, 'kind': 'continuation', 'base_task_id': task_id,
                        'context': {'kind': 'continuation', 'inputs': [snapshot]}}
            if retrieval is not None:
                metadata['context']['retrieval'] = retrieval
            draft = self.drafts._row(uuid.uuid4().hex, 1, plan, manual, now())
            carry_role_metadata(draft, self._draft_for_task(base))
            self.drafts._insert(draft)
            if node_id:
                self.store.db.execute('INSERT INTO native_node_drafts VALUES (?,?,?)', (draft['draft_id'], node_id, json.dumps(metadata, ensure_ascii=False)))
            record = {'request': signature, 'draft_id': draft['draft_id'], 'metadata': metadata,
                      'continuation': {'previous_task_id': task_id, 'previous_status': base['status'],
                          'reused_source_count': sum(eligible_saved_source(source, candidate_plan) for source in selected_sources),
                          'unknown_requests_replayed': False, 'provider': base.get('provider', 'codex'), 'model': base['model']}}
            if retrieval is not None:
                record['continuation']['retrieval'] = retrieval
            self.store.db.execute('INSERT INTO native_task_continuations VALUES (?,?,?)', (request.idempotency_key, draft['draft_id'], json.dumps(record, ensure_ascii=False)))
            return self._continuation_view(record)

    def _continuation_view(self, record):
        node_id = record['metadata']['node_id']
        return {'draft': self.drafts.get(record['draft_id']), 'node': self._summary(self._read('native_nodes', node_id)) if node_id else None,
                'continuation': record['continuation']}

    def _snapshot(self, node_id, task, include_report):
        version = next(version['version'] for version in self._versions(node_id) if version['task_id'] == task['task_id'])
        return {'node_id': node_id, 'node_version': version, 'task_id': task['task_id'], 'plan_id': task['plan_id'],
                'report': task['report'] if include_report else '', 'sources': task['sources'], 'status': task['status']}

    def summary(self, node_id, request: SummaryInput):
        request = request.model_copy(update={'patch': normalize_draft_patch(request.patch)})
        with self.store.lock, self.store.db:
            node = self._read('native_nodes', node_id)
            base = self._base(node_id)
            snapshots, seen = [], set()
            for choice in request.children:
                child = self._read('native_nodes', choice.node_id)
                if choice.task_id in seen or not any(part['node_id'] == node_id for part in self._path(child)[:-1]):
                    raise NativeConflict('Choose distinct descendant report versions.')
                seen.add(choice.task_id)
                task = self._base(choice.node_id, choice.task_id)
                if not task.get('report', '').strip():
                    raise NativeConflict('Every summary input must have a saved report.')
                snapshots.append(self._snapshot(choice.node_id, task, include_report=True))
            metadata = {'kind': 'summary', 'base_task_id': base['task_id'], 'status': 'ready_for_confirmation', 'context': {'kind': 'summary', 'inputs': snapshots}}
            if 'query' in request.patch and request.patch['query'] != base['plan']['query']:
                raise NativeConflict('A summary is a new version of the same research question.')
            manual = self._manual(base, {'report_type', 'sources', 'date_from', 'date_to', 'region', 'language',
                                         'source_domains', 'hard_conditions', 'exclusions', 'research_role', 'role_focus', 'include_visuals', 'max_parallel_agents'})
            self._protect_inherited(base, request.patch, manual)
            draft = self._new_draft(node_id, {**base['plan'], **request.patch}, metadata, manual, based_on=self._draft_for_task(base))
            return {'node': self._summary(node), 'draft': draft, 'summary': metadata}

import asyncio
import copy
import sqlite3
import json
import os
import uuid
import hashlib
import re
from pydantic import ValidationError
from .bilibili import Bilibili, SourceError
from .bilibili_raw import BilibiliRaw
from .models import Revision
from .host_discovery import result_ids as discovery_result_ids
from .storage import now, StaleTaskError
from .arxiv import Arxiv, build_query
from .gptr import synthesize, model_config, read_ledger, read_report_checkpoint, read_draft_checkpoint, assessment_resume_report
from .assessment import unknown_assessments, AssessmentInputError
from .x import X, BACKEND_VERSION as X_VERSION
from pathlib import Path
from .youtube import YouTube, brief_date_filters
from .youtube_public import YouTubePublic, safe_diagnostics as safe_youtube_diagnostics, BACKEND_VERSION as YOUTUBE_PUBLIC_VERSION
from .patents import Patents
from .patents_public import PublicPatents, BACKEND_VERSION as PATENTS_PUBLIC_VERSION
from datetime import datetime
from zoneinfo import ZoneInfo
from .evidence import materialize
from .local import LocalFiles
from .web import Web, PublicNetworkBackend, validate_url
from .tavily import Tavily
from .source_selection import exclusion_record, filter_payload
from .clarification import ClarificationStore, Conflict, _id, execution_validation, InvalidLaunchRecord, InvalidDraft, PreparedLaunch, _json
from .domains import matches_domains


def _launch_json(encoded, code):
    """Only malformed per-record JSON/encoding/type is quarantinable here."""
    try:
        return json.loads(encoded)
    except (json.JSONDecodeError, UnicodeDecodeError, TypeError):
        raise InvalidLaunchRecord(code) from None


class ResearchService:
    def __init__(self, store):
        self.store = store
        self.workers = {}
        self.clarifications = ClarificationStore(store)
        self.source = Bilibili()
        self.arxiv = Arxiv()
        self.youtube = YouTube.from_env()
        self.patents = Patents()
        self.web = Web(network_backend=PublicNetworkBackend(proxy_url=os.environ.get('RESEARCH_WEB_PROXY')))
        self.tavily = Tavily.from_env()

    def create(self, brief):
        task = self.store.create(brief.model_dump())
        task['request_origin'] = 'direct_request'
        self.store.save(task)
        self.workers[task['task_id']] = asyncio.create_task(self.run(task['task_id']))
        return task

    def draft_view(self, draft_id, version=None):
        draft = self.clarifications.read(draft_id, version)
        draft['execution_validation'] = execution_validation(draft['brief'])
        if version is None and draft['status'] != 'consumed' and not draft['execution_validation']['valid']:
            draft['stored_status'] = draft['status']
            draft['status'] = 'needs_input'
            draft['blockers'] = list(dict.fromkeys(draft['blockers'] + [e['code'] for e in draft['execution_validation']['errors']]))
        if draft.get('launch_id'):
            with self.store.lock:
                row = self.store.db.execute('SELECT state,data FROM clarification_outbox WHERE id=?',(draft['launch_id'],)).fetchone()
                if row:
                    draft['launch_state'] = row[0]
                    if row[0] == 'materialized': draft['task_id'] = json.loads(row[1])['task_id']
                    if row[0] == 'quarantined':
                        error = self.store.db.execute('SELECT code FROM clarification_launch_errors WHERE id=?',(draft['launch_id'],)).fetchone()
                        draft['launch_error'] = error[0] if error else 'quarantined_unknown'
        changes = []
        if draft['version'] > 1:
            previous = self.clarifications.read(draft_id, draft['version'] - 1)
            for field in ('brief', 'conditions', 'questions', 'assumptions'):
                if previous[field] != draft[field]:
                    changes.append({'field': field, 'before': previous[field], 'after': draft[field]})
        return {**draft, 'version_diff': {'from_version': draft['version'] - 1, 'to_version': draft['version'], 'changes': changes},
                'view_url': f"http://127.0.0.1:8765/?draft_id={draft_id}",
                'trust_note': 'host_attested/direct_ui are client evidence channels, not independent human identity verification. ready is protocol readiness, not AI understanding or verified facts.'}

    def materialize_launch(self, launch_id):
        """Fixed task insertion + outbox ack in one transaction, no enqueue here."""
        try: _id(launch_id)
        except InvalidDraft: raise InvalidLaunchRecord('invalid_launch_id') from None
        with self.store.lock:
            db = self.store.db
            db.execute('BEGIN IMMEDIATE')
            try:
                row = db.execute('SELECT state,data FROM clarification_outbox WHERE id=?', (launch_id,)).fetchone()
                if not row: raise KeyError(launch_id)
                state, encoded = row
                if state == 'quarantined': raise Conflict('Launch quarantined; manual review required; no dispatch')
                try: launch = PreparedLaunch.model_validate(_launch_json(encoded, 'invalid_launch_json')).model_dump(exclude_unset=True)
                except ValidationError: raise InvalidLaunchRecord('invalid_launch_schema') from None
                if launch['launch_id'] != launch_id: raise InvalidLaunchRecord('launch_id_mismatch')
                existing = db.execute('SELECT data FROM tasks WHERE id=?', (launch['task_id'],)).fetchone()
                if state == 'materialized':
                    if not existing: raise Conflict('Materialized outbox has no task; manual review required')
                    task = json.loads(existing[0])
                    if task.get('clarification', {}).get('launch_id') != launch_id: raise Conflict('Launch/task identity mismatch')
                elif state == 'prepared':
                    if existing: raise InvalidLaunchRecord('fixed_task_id_collision')
                    snapshot = db.execute('SELECT data FROM clarification_versions WHERE id=? AND version=?',(launch['draft_id'],launch['draft_version'])).fetchone()
                    if not snapshot: raise InvalidLaunchRecord('missing_immutable_version')
                    card = _launch_json(snapshot[0], 'invalid_immutable_json')
                    try:
                        material = {k:card[k] for k in ('raw_request','origin','brief','conditions','questions','assumptions')}
                        valid = (card['draft_id'] == launch['draft_id'] and card['version'] == launch['draft_version']
                            and card['brief_hash'] == launch['brief_hash'] and card['brief'] == launch['brief']
                            and card['status'] == 'ready' and not card['blockers'] and bool(card['brief']['sources'])
                            and hashlib.sha256(_json(material).encode()).hexdigest() == launch['brief_hash'])
                    except (KeyError, TypeError): raise InvalidLaunchRecord('invalid_immutable_schema') from None
                    if not valid: raise InvalidLaunchRecord('immutable_snapshot_mismatch')
                    task = self.store.new_task(launch['brief'], launch['task_id'])
                    task.update(request_origin='clarification', _storage_version=1,
                        clarification=dict(launch_id=launch_id, draft_id=launch['draft_id'], draft_version=launch['draft_version'],
                            brief_hash=launch['brief_hash'], authorization=launch['authorization'], card_snapshot=card,
                            dispatch_state='unclaimed'))
                    db.execute('INSERT INTO tasks VALUES(?,?)', (task['task_id'], json.dumps(task,ensure_ascii=False)))
                    self.clarifications.mark_materialized_in_transaction(launch_id)
                else: raise Conflict('Unknown launch state')
                db.commit()
                return task
            except BaseException:
                db.rollback(); raise

    def claim_launch_dispatch(self, task_id):
        """Durable at-most-once claim across service instances before queue insertion."""
        with self.store.lock:
            db = self.store.db; db.execute('BEGIN IMMEDIATE')
            try:
                task = self.store.get(task_id)
                meta = task.get('clarification', {})
                token = None
                if task['status'] == 'queued' and meta.get('dispatch_state') == 'unclaimed':
                    token = uuid.uuid4().hex
                    meta.update(dispatch_state='claimed', dispatch_token=token)
                    task['_storage_version'] += 1; task['updated_at'] = now()
                    db.execute('UPDATE tasks SET data=? WHERE id=?', (json.dumps(task,ensure_ascii=False),task_id))
                db.commit(); return token
            except BaseException:
                db.rollback(); raise

    def enqueue_launch(self, task_id, token):
        coroutine = self.run(task_id, dispatch_claim=token)
        try:
            self.workers[task_id] = asyncio.create_task(coroutine)
        except BaseException:
            coroutine.close()
            task = self.store.get(task_id)
            task['status'] = 'waiting_for_input'
            task['clarification']['dispatch_state'] = 'enqueue_failed'
            task['gaps'].append('Authorized task committed but queue insertion failed; no automatic replay. Explicit resume required.')
            self.store.save(task)
            raise

    def start_draft(self, draft_id, request):
        launch = self.clarifications.consume(draft_id, request)
        task = self.materialize_launch(launch['launch_id'])
        token = self.claim_launch_dispatch(task['task_id'])
        if token:
            try: self.enqueue_launch(task['task_id'], token)
            except Exception:
                # Persisted fixed task is returned; retry cannot claim it again.
                pass
        task = self.store.get(task['task_id'])
        return {**task, 'view_url': f"http://127.0.0.1:8765/?task_id={task['task_id']}",
                'launch_id': launch['launch_id'], 'new_dispatch_claim': token is not None}

    def recover_prepared_launches(self):
        """Materialize authorized prepared rows only; caller then stops queued work.
        Never schedule during recovery: commit/claim/enqueue crashes retain one ID.
        """
        while True:
            pending = self.clarifications.pending_launch_ids()
            if not pending: return
            for launch_id in pending:
                try: self.materialize_launch(launch_id)
                except InvalidLaunchRecord as exc:
                    self.clarifications.quarantine_launch(launch_id, exc.code)

    async def invoke(self, task, operation, fn, platform='bilibili', query=None, quota=None, backend_version=None, requested_url=None, discovery_ids=None):
        if task['calls_reserved'] >= task['brief']['max_source_calls']:
            raise SourceError('quota_exhausted', 'Task call limit reached; no request sent.')
        if task['calls_reserved'] >= task.get('revision_call_limit', task['brief']['max_source_calls']):
            raise SourceError('quota_exhausted', 'This revision call limit reached; prior unused budget cannot be borrowed.')
        if quota and not self.store.reserve_quota(**quota):
            raise SourceError('quota_exhausted', 'Local provider quota reservation exhausted; no request sent.')
        task['calls_reserved'] += 1
        versions = {'x': X_VERSION, 'bilibili': 'bilibili-cli 0.6.2', 'arxiv': 'arxiv-atom-v1', 'youtube': 'youtube-data-v3', 'patents': 'serpapi-google-patents-v1', 'web': 'ddg-html+gptr-bs-utils-v1'}
        run = dict(platform=platform, operation=operation, query=query or task['brief']['query'], status='running', started_at=now(), backend_version=versions[platform], result_count=0, retries=0, provider_requests=1, quota_reservation=quota)
        if platform == 'bilibili' and task['brief'].get('bilibili_backend', 'cli') == 'cli':
            run.update(provider_requests=None, command_operation_count=1, request_accounting='cli_operation_only; internal SDK HTTP count/retries not yet bounded')
        elif platform == 'bilibili':
            run.update(backend_version='bilibili-public-raw-v1', request_accounting='at_most_one_http_per_reserved_operation; no_retry')
        if backend_version:
            run['backend_version'] = backend_version
            if backend_version in (YOUTUBE_PUBLIC_VERSION, PATENTS_PUBLIC_VERSION, X_VERSION):
                run['request_accounting'] = 'at_most_one_GET_per_persisted_reservation; no_retry'
        if requested_url is not None:
            run.update(requested_url=requested_url, source_revision=task['revision_id'])
        if discovery_ids is not None:
            run.update(discovery_result_ids=list(discovery_ids), discovery_trust='client_declared_not_authenticated')
        task['source_runs'].append(run)
        url_attempt = None
        tracked_urls = task.get('url_ingestion', []) if task.get('url_ingestion_revision') == task['revision_id'] else task.get('host_discovery_reads', []) if discovery_ids is not None else []
        if requested_url is not None and tracked_urls:
            entry = next(e for e in tracked_urls if e['url'] == requested_url)
            url_attempt = {'run_index': len(task['source_runs']) - 1, 'revision_id': task['revision_id'], 'status': 'running'}
            entry['attempts'].append(url_attempt)
        self.store.save(task)  # Reservation persisted before dispatch, including unknown outcomes.
        try:
            result = await fn()
            run['status'] = 'success' if result else 'empty'
            run['result_count'] = len(result) if isinstance(result, list) else 1
            if requested_url is not None and isinstance(result, dict):
                run.update(document_id=result.get('document_id'), final_url=result.get('url'))
            return result
        except SourceError as exc:
            if backend_version == YOUTUBE_PUBLIC_VERSION:
                run['diagnostics'] = safe_youtube_diagnostics(getattr(exc, 'diagnostics', None))
            run.update(status=exc.status, error=exc.message)
            raise
        except asyncio.CancelledError as exc:
            if backend_version == YOUTUBE_PUBLIC_VERSION:
                run['diagnostics'] = safe_youtube_diagnostics(getattr(exc, 'diagnostics', None))
            run.update(status='unknown', error='Cancelled after dispatch; remote request may have completed.')
            raise
        except (sqlite3.Error, StaleTaskError, MemoryError):
            run.update(status='failed', error='Storage or process integrity failure; task must stop.')
            raise
        except Exception:
            run.update(status='failed', error='Adapter response/operation failed; diagnostics withheld; no retry.')
            raise SourceError('failed', run['error']) from None
        finally:
            run['finished_at'] = now()
            if url_attempt is not None:
                url_attempt['status'] = run['status']
            self.store.save(task)

    def youtube_status(self):
        official = {'status': 'unverified' if self.youtube.configured() else 'unconfigured', 'backend_version': 'youtube-data-v3', 'paid': False, 'capabilities': ['search', 'fetch']}
        try:
            YouTubePublic.from_env()  # Configuration only; no request or credentials.
            public_status = 'unverified'
        except SourceError:
            public_status = 'unconfigured'
        public = {'status': public_status, 'backend_version': YOUTUBE_PUBLIC_VERSION, 'paid': False, 'capabilities': ['search', 'fetch'], 'read_depth': 'metadata', 'subtitle_status': 'not_requested', 'request_accounting': 'at_most_one_GET_per_persisted_reservation; no_retry', 'note': 'Explicit public selection; optional YOUTUBE_PUBLIC_PROXY; no automatic fallback or proof of live availability.'}
        return {**official, 'default_backend': 'official', 'backends': {'official': official, 'public': public}}

    def patents_status(self):
        official = self.patents.configuration_status()
        try:
            public = PublicPatents.from_env().configuration_status()
        except ValueError:
            public = {'status': 'unconfigured', 'backend_version': PATENTS_PUBLIC_VERSION}
        public.update(paid=False, request_accounting='at_most_one_GET_per_persisted_reservation; no_retry', note='Explicit patents_backend=public and PATENTS_PUBLIC_ENABLED=1; optional PATENTS_PUBLIC_PROXY; configuration is not live verification.')
        return {**official, 'default_backend': 'serpapi', 'backends': {'serpapi': official, 'public': public}}

    def x_adapter(self):
        if os.environ.get('X_ENABLED') != '1':
            raise SourceError('unconfigured', 'Experimental X is disabled; explicit X_ENABLED=1 required.')
        adapter = X.from_env()
        adapter._configured()
        if not isinstance(adapter._helper_python, str) or not Path(adapter._helper_python).is_file():
            raise SourceError('unconfigured', 'Explicit existing X_HELPER_PYTHON required; no installation or fallback.')
        return adapter

    def x_status(self):
        try:
            self.x_adapter()  # Explicit environment only, no helper execution or HTTP.
            status = 'unverified'
        except SourceError:
            status = 'unconfigured'
        return {'status': status, 'experimental': True, 'default_enabled': False, 'backend_version': X_VERSION,
                'paid': False, 'capabilities': ['prepare_home', 'prepare_script', 'search', 'fetch'],
                'request_accounting': 'one persistent reservation per HTTP; no_retry',
                'note': 'Explicit X_ENABLED=1, TWITTER_AUTH_TOKEN, TWITTER_CT0 and existing X_HELPER_PYTHON. No browser credentials, CLI, retries, query refresh or implicit pagination. Configuration is not live verification.'}

    async def specialized(self, task, source):
        query = task['brief'].get('source_queries', {}).get(source, task['brief']['query'])
        if source == 'x':
            adapter = self.x_adapter()
            if not isinstance(query, str) or not query.strip() or len(query) > 500:
                raise SourceError('failed', 'Provide a concise X source query of at most 500 characters; no request sent.')
            ceiling = min(task['brief']['max_source_calls'], task.get('revision_call_limit', task['brief']['max_source_calls']))
            if ceiling - task['calls_reserved'] < 3:
                raise SourceError('quota_exhausted', 'X requires separately reserved home, script and search calls (at least three remaining); no request sent.')
            await self.invoke(task, 'prepare_home', adapter.prepare_home, platform=source, query=query, backend_version=X_VERSION)
            await self.invoke(task, 'prepare_script', adapter.prepare_script, platform=source, query=query, backend_version=X_VERSION)
            async def search_once():
                page = await adapter.search_page(query, task['brief']['max_results'])
                task['source_runs'][-1].update(pagination='not_followed', has_next_cursor=bool(page.get('next_cursor')))
                return page['documents']
            async def call(operation, identifier=None):
                return await self.invoke(task, operation, search_once if operation == 'search' else lambda: adapter.fetch(identifier, query),
                                         platform=source, query=query, backend_version=X_VERSION)
        elif source == 'youtube' and task['brief'].get('youtube_backend', 'official') == 'public':
            adapter = YouTubePublic.from_env()  # One isolated cache for this search/detail sequence.
            async def call(operation, identifier=None):
                return await self.invoke(task, operation, lambda: adapter.search(query, task['brief']['max_results']) if operation == 'search' else adapter.fetch(identifier, query),
                                         platform=source, query=query, backend_version=YOUTUBE_PUBLIC_VERSION)
        elif source == 'youtube':
            self.youtube.require_configured()
            period = datetime.now(ZoneInfo('America/Los_Angeles')).date().isoformat()
            async def call(operation, identifier=None):
                bucket, limit = ('youtube:search_queries', 100) if operation == 'search' else ('youtube:general', 10000)
                return await self.invoke(task, operation, lambda: self.youtube.search(query, task['brief']['max_results'], **brief_date_filters(task['brief'])) if operation == 'search' else self.youtube.fetch(identifier, query),
                                         platform=source, query=query, quota=dict(bucket=bucket, period=period, limit=limit))
        elif source == 'patents' and task['brief'].get('patents_backend', 'serpapi') == 'public':
            try:
                adapter = PublicPatents.from_env()
            except ValueError:
                raise SourceError('unconfigured', 'Invalid explicit public patent configuration; no request sent.') from None
            if adapter.configuration_status()['status'] != 'unverified':
                raise SourceError('unconfigured', 'Explicit PATENTS_PUBLIC_ENABLED=1 required; no request sent.')
            async def call(operation, identifier=None):
                return await self.invoke(task, operation, lambda: adapter.search(query, task['brief']['max_results']) if operation == 'search' else adapter.fetch(identifier, query),
                                         platform=source, query=query, backend_version=PATENTS_PUBLIC_VERSION)
        else:
            if self.patents.configuration_status()['status'] != 'unverified':
                raise SourceError('unconfigured', 'Explicit confirmed free patent configuration required; no request sent.')
            async def call(operation, identifier=None):
                ceiling = min(task['brief']['max_source_calls'], task.get('revision_call_limit', task['brief']['max_source_calls']))
                if ceiling - task['calls_reserved'] < 2:
                    raise SourceError('quota_exhausted', 'Patent operation needs two HTTP calls: account check plus search/detail.')
                permit = await self.invoke(task, 'account_check', lambda: self.patents.preflight(operation), platform=source, query=query)
                # The authoritative free-plan check is per operation. This local
                # cap is deliberately lifetime-conservative until reset is verified.
                return await self.invoke(task, operation, lambda: self.patents.search(query, task['brief']['max_results'], permit=permit['permit']) if operation == 'search' else self.patents.fetch(identifier, query, permit=permit['permit']),
                                         platform=source, query=query, quota=dict(bucket='serpapi:searches', period='verified-reset-not-yet-available', limit=250))
        docs = await call('search')
        offset = len(task['documents'])
        task['documents'].extend(docs)
        for index, doc in enumerate(docs):
            task['documents'][offset + index] = await call('fetch', doc['original_id'])

    async def local_source(self, task):
        try:
            roots = json.loads(os.environ.get('RESEARCH_LOCAL_ROOTS', '[]'))
            if not isinstance(roots, list) or not roots:
                raise ValueError()
        except ValueError:
            raise SourceError('unconfigured', 'Explicit allowed local roots are required; no files read.') from None
        adapter = LocalFiles(roots)
        run = dict(platform='local', operation='load', status='running', result_count=0, provider_requests=0, bytes_read=0, backend_version='local-selected-v1')
        task['source_runs'].append(run)
        self.store.save(task)
        try:
            result = await adapter.load(task['brief'].get('local_files', []), task['brief']['query'])
            task['documents'].extend(result['documents'])
            run.update(status='partial' if result['failures'] else 'success' if result['documents'] else 'empty', result_count=len(result['documents']), bytes_read=result['bytes_read'], failures=result['failures'])
            if result['failures'] or any(d.get('gaps') for d in result['documents']):
                task['gaps'].append('Local selected files had failures, no text or bounded extraction; inspect source details.')
        except asyncio.CancelledError:
            run.update(status='unknown', error='Local read cancelled; bounded in-flight read may finish.')
            raise
        except SourceError as exc:
            run.update(status=exc.status, error=exc.message)
            raise
        except (sqlite3.Error, StaleTaskError, MemoryError):
            run.update(status='failed', error='Storage or process integrity failure; task must stop.')
            raise
        except Exception:
            run.update(status='failed', error='Selected-file adapter failed; diagnostics withheld.')
            raise SourceError('failed', run['error']) from None
        finally:
            self.store.save(task)

    async def fetch_url_entries(self, task, entries, selected):
        for url in selected:
            entry = next(e for e in entries if e['url'] == url)
            if entry['status'] == 'success':
                continue
            entry['status'] = 'running'
            try:
                ids = discovery_result_ids(task['brief'], url)
                doc = await self.invoke(task, 'fetch', lambda: self.web.fetch(url, task['brief'].get('source_queries', {}).get('web', task['brief']['query'])),
                    platform='web', query=task['brief'].get('source_queries', {}).get('web', task['brief']['query']), requested_url=url, discovery_ids=ids if ids else None)
                if ids:
                    doc.update(discovery_result_ids=ids, discovery_trust='client_declared_not_authenticated', plugin_source_revision=task['revision_id'])
                task['documents'].append(doc)
                entry.update(status='success', document_id=doc['document_id'], final_url=doc.get('url'))
                entry.pop('error', None)
            except asyncio.CancelledError:
                entry['status'] = 'unknown'
                raise
            except SourceError as exc:
                entry.update(status='pending' if exc.status == 'quota_exhausted' else 'failed', error=exc.message)
                task['gaps'].append('Selected URL ' + url + ': ' + exc.message)
                if exc.status == 'quota_exhausted':
                    break
            finally:
                self.store.save(task)

    async def web_source(self, task):
        if task.get('url_ingestion_revision') == task['revision_id']:
            return await self.fetch_url_entries(task, task['url_ingestion'], task['pending_url_ids'])
        query = task['brief'].get('source_queries', {}).get('web', task['brief']['query'])
        selected = task['brief'].get('source_urls', [])
        domains = task['brief'].get('query_domains', [])
        if selected:
            urls = [validate_url(url) for url in selected]
            if any(not matches_domains(url, domains) for url in urls):
                raise SourceError('blocked_url', 'Selected webpage is outside the explicit domain scope; no request sent.')
            if task['brief'].get('discovery_mode') == 'host_discovered':
                urls = list(dict.fromkeys(urls))
                if 'host_discovery_reads' not in task:
                    task['host_discovery_reads'] = [{'url':url, 'discovery_result_ids':discovery_result_ids(task['brief'],url), 'status':'pending', 'attempts':[]} for url in urls]
                    self.store.save(task)
                return await self.fetch_url_entries(task, task['host_discovery_reads'], urls)
            for url in urls:
                doc = await self.invoke(task, 'fetch', lambda url=url: self.web.fetch(url, query), platform='web', query=query)
                task['documents'].append(doc)
        else:
            if task['brief'].get('web_backend') == 'tavily':
                self.tavily.require_configured()
                ceiling = min(task['brief']['max_source_calls'], task.get('revision_call_limit', task['brief']['max_source_calls']))
                if ceiling - task['calls_reserved'] < 2:
                    raise SourceError('quota_exhausted', 'Tavily requires separately budgeted usage check and basic search.')
                permit = await self.invoke(task, 'free_usage_check', self.tavily.preflight, platform='web', query=query, backend_version='tavily-basic-v1')
                docs = await self.invoke(task, 'search', lambda: self.tavily.search(query, task['brief']['max_results'], permit=permit['permit'], **({'query_domains': domains} if domains else {})), platform='web', query=query, backend_version='tavily-basic-v1',
                                         quota=dict(bucket='tavily:basic_search', period='verified-reset-not-yet-available',
                                                    limit=min(1000, permit['quota_limit']), observed_used=permit['quota_observed_used']))
                task['source_runs'][-1]['usage_credits_reported'] = self.tavily.last_usage_credits
            else:
                docs = await self.invoke(task, 'search', lambda: self.web.search(query, task['brief']['max_results'], **({'query_domains': domains} if domains else {})), platform='web', query=query)
            docs = [doc for doc in docs if matches_domains(doc.get('url'), domains)]
            offset = len(task['documents'])
            task['documents'].extend(docs)
            for index, doc in enumerate(docs):
                task['documents'][offset + index] = await self.invoke(task, 'fetch', lambda doc=doc: self.web.fetch(doc['url'], query), platform='web', query=query)

    async def run(self, task_id, *, dispatch_claim=None):
        task = self.store.get(task_id)
        if dispatch_claim is not None and (task['status'] != 'queued' or task.get('clarification', {}).get('dispatch_token') != dispatch_claim):
            self.workers.pop(task_id, None)
            return
        retained_report = task['report'] if (task.get('resume_mode') == 'assessment' or task.get('url_ingestion_revision') == task['revision_id']) else None
        task['status'] = 'running'
        self.store.save(task)
        try:
            selected = task.pop('pending_sources', task['brief']['sources'])
            for source in dict.fromkeys(selected):
                if source == 'web':
                    try:
                        await self.web_source(task)
                    except SourceError as exc:
                        task['gaps'].append('web: ' + exc.message)
                        if exc.status in ('quota_exhausted', 'blocked_url', 'unconfigured'):
                            task['source_runs'].append(dict(platform=source, status=exc.status, result_count=0, provider_requests=0, error=exc.message))
                    continue
                if source == 'local':
                    try:
                        await self.local_source(task)
                    except SourceError as exc:
                        task['gaps'].append('local: ' + exc.message)
                        if not any(r['platform'] == 'local' for r in task['source_runs']):
                            task['source_runs'].append(dict(platform='local', status=exc.status, result_count=0, provider_requests=0, error=exc.message))
                    continue
                if source in ('youtube', 'patents', 'x'):
                    try:
                        await self.specialized(task, source)
                    except SourceError as exc:
                        task['gaps'].append(source + ': ' + exc.message)
                        if exc.status in ('quota_exhausted', 'unconfigured') or not any(r['platform'] == source for r in task['source_runs']):
                            task['source_runs'].append(dict(platform=source, status=exc.status, result_count=0, provider_requests=0, error=exc.message))
                    continue
                if source == 'arxiv':
                    try:
                        query = task['brief'].get('source_queries', {}).get('arxiv', task['brief']['query'])
                        build_query(query)  # Invalid planning never consumes a source call.
                        async with self.arxiv.slot():
                            docs = await self.invoke(task, 'search', lambda: self.arxiv.search(query, task['brief']['max_results'], _slot_held=True), platform='arxiv', query=query)
                        task['documents'].extend(docs)
                    except SourceError as exc:
                        task['gaps'].append('arxiv: ' + exc.message)
                        if exc.status == 'quota_exhausted' or not any(r['platform'] == 'arxiv' for r in task['source_runs']):
                            task['source_runs'].append(dict(platform=source, status=exc.status, result_count=0, error=exc.message))
                    continue
                if source != 'bilibili':
                    task['source_runs'].append(dict(platform=source, status='unconfigured', result_count=0, error='Not enabled: validated free configuration and adapter required.'))
                    task['gaps'].append(source + ': not enabled; no request sent.')
                    continue
                try:
                    query = task['brief'].get('source_queries', {}).get(source, task['brief']['query'])
                    adapter = self.source
                    if task['brief'].get('bilibili_backend', 'cli') == 'raw':
                        adapter = BilibiliRaw.from_env()  # Per-task signing state; no shared preparation.
                        from pathlib import Path
                        if not adapter.signer_python or not Path(adapter.signer_python).is_file():
                            raise SourceError('unconfigured', 'Raw Bilibili search requires explicit BILIBILI_RAW_PYTHON; no CLI fallback.')
                        ceiling = min(task['brief']['max_source_calls'], task.get('revision_call_limit', task['brief']['max_source_calls']))
                        if ceiling - task['calls_reserved'] < 2:
                            raise SourceError('quota_exhausted', 'Raw search requires separately budgeted prepare and search calls.')
                        await self.invoke(task, 'prepare_search', adapter.prepare_search, query=query)
                    docs = await self.invoke(task, 'search', lambda: adapter.search(query, task['brief']['max_results']), query=query)
                    offset = len(task['documents'])
                    task['documents'].extend(docs)
                    for i, doc in enumerate(docs):
                        task['documents'][offset + i] = await self.invoke(task, 'fetch', lambda doc=doc: adapter.fetch(doc['original_id'], query), query=query)
                except SourceError as exc:
                    task['gaps'].append('bilibili: ' + exc.message)
                    if exc.status in ('quota_exhausted', 'unconfigured'):
                        task['source_runs'].append(dict(platform='bilibili', status=exc.status, result_count=0, provider_requests=0, error=exc.message))
            task['status'] = 'partial' if task['gaps'] else 'completed'
            materialize(task)
            task['report'] = retained_report or self.report(task)
            if task['brief'].get('generate_report'):
                task['status'] = 'running'
                task['model_run'] = {'status': 'running', 'outcome': 'unknown_until_worker_returns'}
                self.store.save(task)
                try:
                    if not task['documents']:
                        raise SourceError('failed', 'No source material available for GPTR synthesis.')
                    configured = model_config()
                    if task.get('model_resume_max_calls') is not None:
                        config_copy = dict(configured[0])
                        config_copy['max_model_calls'] = min(config_copy['max_model_calls'], task['model_resume_max_calls'])
                        configured = (config_copy, configured[1])
                    config = configured[0]
                    task['model_run']['reserved_budget'] = {'max_calls': config['max_model_calls'], 'max_total_input_bytes': config['max_total_input_bytes'], 'max_total_output_tokens': config['max_model_calls'] * config['max_output_tokens']}
                    self.store.save(task)
                    if task.get('resume_mode') == 'assessment':
                        saved = self.store.get(task_id)
                        prior = next(r for r in saved['revisions'] if r['revision_id'] == saved['assessment_prior_revision'])
                        result = await synthesize(task, configured, assessment_only=True, prior_task={**prior, 'task_id': task_id})
                    else:
                        result = await synthesize(task, configured)
                    if result.get('execution_status'):
                        task['model_run']['execution_status'] = result['execution_status']
                        if result['execution_status'] == 'budget_insufficient':
                            task['gaps'].append(result['error'])
                    if result.get('source_selection') is not None:
                        task['source_selection'] = result['source_selection']
                    if result.get('retrieval_coverage') is not None:
                        task['retrieval_coverage'] = result['retrieval_coverage']
                        selected_ids = {i for r in result['retrieval_coverage'].get('runs', []) for i in r.get('selected_ids', [])}
                        eligible_ids = result['retrieval_coverage'].get('eligible_document_ids', [d['document_id'] for d in task['documents']])
                        omitted_ids = [i for i in eligible_ids if i not in selected_ids]
                        task['retrieval_coverage']['never_selected_ids'] = omitted_ids
                        if omitted_ids:
                            task['gaps'].append('Saved-source retriever omitted documents from all candidate runs: ' + ', '.join(omitted_ids))
                    if result.get('assessment_run'):
                        task['assessment_run'] = result['assessment_run']
                    task['model_run'].update(status='success' if result.get('ok') else 'failed', ledger=result.get('model_ledger', []), engine=result.get('engine', 'GPTResearcher 0.17.0'))
                    if not result.get('ok'):
                        if result.get('source_selection', {}).get('eligible_document_ids') == []:
                            task['gaps'].append('Current filters leave no eligible report sources; original saved documents remain available. No new report was generated.')
                        raise SourceError('failed', 'GPTR synthesis did not complete; collected sources retained.')
                    task['report'] = result['report']
                    if task.get('assessment_run', {}).get('status') not in (None, 'completed', 'not_applicable'):
                        task['gaps'].append('Condition assessment incomplete; retained report and unknown judgments. See assessment_run.')
                    task['status'] = 'partial' if task['gaps'] else 'completed'
                except SourceError as exc:
                    task['status'] = 'partial'
                    task['model_run']['status'] = exc.status
                    task['gaps'].append(exc.message)
                    task['report'] = retained_report or self.report(task)
        except asyncio.CancelledError:
            task['status'] = 'cancelled'
            if task.get('model_run', {}).get('status') == 'running':
                task['model_run']['status'] = 'unknown'
            task['gaps'].append('Cancelled; dispatched requests cannot be recalled.')
            task['report'] = retained_report or self.report(task)
        except Exception:
            task['status'] = 'failed'
            task['gaps'].append('Unexpected adapter failure. No retry; diagnostic payload withheld.')
            for run in task['source_runs']:
                if run['status'] == 'running':
                    run.update(status='unknown', error='Task stopped before the source outcome was confirmed.')
        finally:
            if 'revision_delta' in task:
                task['revision_delta']['new_source_calls'] = task['calls_reserved'] - task['revision_delta'].get('start_calls_reserved', task['calls_reserved'])
            if not task['report'] or task['status'] == 'failed':
                materialize(task)
                task['report'] = retained_report or self.report(task)
            if 'model_run' in task:
                draft = read_draft_checkpoint(task)
                if draft:
                    task['stage_draft'] = draft
                    if task['model_run'].get('status') != 'success':
                        task['gaps'].append('Research stage draft retained, not a complete report. No node resume; explicitly rerun with a new revision and budget.')
                journal = read_ledger(task)
                if journal:
                    task['model_run']['ledger'] = journal
                if task['model_run'].get('status') != 'success':
                    checkpoint = read_report_checkpoint(task)
                    if checkpoint:
                        task['report'] = checkpoint['report']
                        task['model_run']['report_checkpoint_recovered'] = True
                        try:
                            unknown = unknown_assessments(task['brief'], task['documents'], task.get('evidence', []))
                        except AssessmentInputError:
                            unknown = {'fact_verified': False, 'validation_status': 'not_run', 'coverage_complete': False,
                                       'assessments': [{'document_id': d['document_id'], 'conditions': [
                                           {'condition': c, 'status': 'unknown', 'fact_verified': False, 'evidence_ids': [],
                                            'reason': 'Assessment input exceeds validation bounds; retained as unknown.'}
                                           for c in task['brief'].get('hard_conditions', [])]} for d in task['documents']]}
                        task['assessment_run'] = {'status': 'unknown', 'report_checkpoint': 'recovered',
                                                  'result': unknown}
                        task['gaps'].append('Completed report recovered from this revision checkpoint; assessment outcome remains unknown; no automatic retry.')
            if task.get('url_ingestion_revision') == task['revision_id']:
                materialize(task)
                task['source_selection'] = filter_payload(task)['source_selection']
                task['source_selection']['historical_report_relationship'] = 'Original report retained unchanged; not regenerated for additional URLs/current filters.'
                if retained_report is not None:
                    task['report'] = retained_report
            if task['brief'].get('host_discovery'):
                materialize(task)
                documents = {d['document_id']:d for d in task['documents']}
                for entry in task.get('host_discovery_reads', []) + task.get('url_ingestion', []):
                    if entry.get('document_id') in documents:
                        entry['evidence_ids'] = documents[entry['document_id']].get('evidence_ids', [])
                for source_run in task['source_runs']:
                    if source_run.get('discovery_result_ids') and source_run.get('document_id') in documents:
                        source_run['evidence_ids'] = documents[source_run['document_id']].get('evidence_ids', [])
            try:
                self.store.save(task)
            finally:
                self.workers.pop(task_id, None)

    def report(self, task):
        task['source_selection'] = filter_payload(task)['source_selection']
        lines = ['# ' + task['brief']['query'], '', 'Collected source records; no model synthesis. Reading depth is listed per source.', '', '## Hard conditions (unverified)']
        lines += ['- ' + x for x in task['brief']['hard_conditions']]
        lines += ['', '## Sources', '文字排除仅匹配标题/简介，不代表语义理解；日期未知不自动排除。']
        for doc in task['documents']:
            excluded = exclusion_record(doc, task['brief'])
            reasons = []
            for reason in excluded['reasons'] if excluded else []:
                if reason['kind'] == 'excluded_literal_match':
                    reasons.append('命中排除词：' + '、'.join(reason['terms']) + '（仅标题/简介文字匹配）')
                elif reason['kind'] == 'excluded_date':
                    reasons.append('发布日期不在范围内')
                elif reason['kind'] == 'excluded_domain_scope':
                    reasons.append('不在所选网站范围')
            label = '保留原始记录但本轮排除：' + '；'.join(reasons) if excluded else '当前过滤后候选；相关性与硬条件未核实'
            lines += [f"- {doc['title']} — {doc['url']} ({doc['read_depth']}) — {label}"]
        lines += ['', '## Gaps'] + ['- ' + x for x in task['gaps']]
        return '\n'.join(lines)

    async def cancel(self, task_id):
        worker = self.workers.get(task_id)
        if worker:
            worker.cancel()
            try:
                await worker
            except asyncio.CancelledError:
                pass
            if worker.done():
                self.workers.pop(task_id,None)
        task = self.store.get(task_id)
        if task.get('codex_research',{}).get('status') in ('queued','running'):
            task['codex_research'].update(status='cancelled',phase='finished',finished_at=now())
            task['status']='cancelled'
            self.store.save(task)
        if task.get('codex_run',{}).get('status') in ('reserved','running'):
            task['codex_run'].update(status='cancelled',finished_at=now())
            task['status']='cancelled'
            self.store.save(task)
        if task['status'] in ('queued', 'running', 'waiting_for_input'):
            task['status'] = 'cancelled'
            for asset in task.get('source_images',[]):
                if asset.get('status')=='reserved':
                    asset['status']='cancelled'
            for run in task['source_runs']:
                if run.get('operation') in ('image_fetch','image_discover') and run.get('status')=='reserved':
                    run.update(status='cancelled',finished_at=now())
            self.store.save(task)
        return task

    def resume(self, task_id, resume):
        task = self.store.get(task_id)
        allowed = ('waiting_for_input', 'cancelled', 'failed', 'interrupted')
        if resume.mode in ('report', 'assessment') or (resume.mode == 'sources' and (task.get('url_ingestion') or resume.additional_source_urls)):
            allowed += ('partial',)
        if resume.mode == 'assessment':
            allowed += ('completed',)
        if task_id in self.workers or task['status'] not in allowed:
            raise ValueError('Only stopped or interrupted tasks can resume; completed tasks use explicit supplemental revision.')
        if resume.mode in ('report', 'assessment'):
            if not task['documents']:
                raise ValueError('Report resume requires already collected source material.')
            try:
                config, _ = model_config()
            except SourceError as exc:
                raise ValueError(exc.message) from None
            if resume.model_call_limit > config['max_model_calls']:
                raise ValueError('Requested model call limit exceeds configured hard ceiling.')
            envelope = None
            if resume.mode == 'assessment':
                try:
                    envelope = assessment_resume_report({**task, 'revision_id': task['revision_id'] + 1}, task)
                except SourceError as exc:
                    raise ValueError(exc.message) from None
            resumed = self.revise(task_id, Revision(hard_conditions=[]), resume_from=task['status'])
            resumed.update(pending_sources=[], model_resume_max_calls=resume.model_call_limit, status='queued', resume_mode=resume.mode)
            if envelope:
                resumed['report'] = envelope['report']
                resumed['assessment_prior_revision'] = task['revision_id']
            resumed['brief']['generate_report'] = True
            resumed['revision_delta']['resume_policy'] = 'Explicit report regeneration from saved sources; new model ledger; no source calls.'
            resumed['revision_delta']['model_call_limit'] = resume.model_call_limit
            if envelope:
                resumed['revision_delta']['resume_policy'] = 'Assessment only from trusted persisted earlier report; identical report; new ledger; no source or GPTR report regeneration.'
            self.store.save(resumed)
            self.workers[task_id] = asyncio.create_task(self.run(task_id))
            return resumed
        if not resume.supplemental_queries and not resume.additional_source_urls and not task.get('url_ingestion'):
            raise ValueError('No unfinished URL list; provide explicit new URLs or supplemental queries.')
        return self.revise(task_id, Revision(hard_conditions=[], supplemental_queries=resume.supplemental_queries, additional_source_calls=resume.additional_source_calls, additional_source_urls=resume.additional_source_urls), resume_from=task['status'], resume_urls=not resume.supplemental_queries and bool(task.get('url_ingestion')))

    def revise(self, task_id, revision, *, resume_from=None, resume_urls=False):
        task = self.store.get(task_id)
        if task_id in self.workers:
            raise ValueError('Cancel or wait for the active task before revising.')
        url_mode = bool(revision.additional_source_urls) or resume_urls
        if 'web' in revision.supplemental_queries and (task['brief'].get('source_urls') or url_mode or task.get('url_ingestion')):
            raise ValueError('Selected-URL tasks cannot use an ambiguous supplemental web query; supply additional_source_urls or resume unfinished URLs.')
        if revision.supplemental_queries and not revision.additional_source_calls:
            raise ValueError('Supplemental queries require explicit additional_source_calls.')
        if task['brief']['max_source_calls'] + revision.additional_source_calls > 100:
            raise ValueError('Task lifetime call limit is 100.')
        queue = copy.deepcopy(task.get('url_ingestion', []))
        known = {e['url'] for e in queue}
        legacy_selected = set()
        for supplied in task['brief'].get('source_urls', []):
            try: legacy_selected.add(validate_url(supplied))
            except SourceError: pass
        for doc in task['documents']:
            if doc.get('platform') != 'web' or doc.get('read_depth') not in ('page_text', 'text_excerpt'):
                continue
            body_present = any(isinstance(doc.get(field), str) and doc[field].strip() for field in ('content', 'description'))
            raw = doc.get('raw') if isinstance(doc.get('raw'), dict) else {}
            response_hash = raw.get('response_sha256')
            if not body_present or not isinstance(response_hash, str) or not re.fullmatch(r'[0-9a-fA-F]{64}', response_hash):
                continue  # Unconfirmed historical read; only explicit URL addition can retry it.
            for supplied in (doc.get('requested_url'), doc.get('url')):
                try: known.add(validate_url(supplied))
                except SourceError: pass
        accepted, ignored = [], []
        for supplied in revision.additional_source_urls:
            try: url = validate_url(supplied)
            except SourceError as exc: raise ValueError(exc.message) from None
            if not matches_domains(url, task['brief'].get('query_domains', [])):
                raise ValueError('Additional URL outside explicit domain scope; no request sent.')
            if url in known:
                existing = next((e for e in queue if e['url'] == url), None)
                reason = ('already_read' if existing['status'] == 'success' else 'already_queued; explicit resume can retry unfinished entry') if existing else 'saved_successful_body_read; explicit additional operation does not reread successful pages'
                ignored.append({'url': url, 'reason': reason})
                continue
            known.add(url); accepted.append(url)
            queue.append({'url': url, 'status': 'pending', 'origin': 'legacy_selected_unconfirmed' if url in legacy_selected else 'additional_url', 'prior_read_status': 'unconfirmed', 'added_revision': task['revision_id'] + 1, 'attempts': [], 'discovery_result_ids':discovery_result_ids(task['brief'], url)})
        if len(queue) > 100:
            raise ValueError('At most 100 additional URLs per task.')
        selected_urls = [e['url'] for e in queue if e['status'] != 'success'] if resume_urls else accepted
        if resume_urls and not selected_urls and not revision.additional_source_urls:
            raise ValueError('No unfinished URLs to resume.')
        for prior in task['revisions']:
            if not isinstance(prior.get('documents'), list) or not isinstance(prior.get('evidence'), list):
                prior['citation_snapshot_status'] = 'unknown'
        # Freeze the citation universe before any refresh or materialization.
        # A report's references resolve against this revision, never newer text.
        snapshot = copy.deepcopy({key: task.get(key) for key in (
            'task_id', 'revision_id', 'brief', 'report', 'documents', 'evidence', 'evidence_coverage', 'evidence_schema_version', 'stage_draft',
            'assessments', 'model_run', 'assessment_run', 'retrieval_coverage',
            'source_selection', 'source_groups', 'source_groups_revision_id', 'source_independence', 'source_runs', 'url_ingestion', 'pending_url_ids', 'url_ingestion_revision', 'host_discovery_reads')})
        snapshot['citation_snapshot_status'] = 'available' if isinstance(snapshot['documents'], list) and isinstance(snapshot['evidence'], list) else 'unknown'
        snapshot['citation_scope'] = {'task_id': task_id, 'revision_id': task['revision_id']}
        task['revisions'].append(snapshot)
        task.pop('stage_draft', None)
        task.pop('assessment_run', None)
        task.pop('model_run', None)
        task.pop('model_resume_max_calls', None)
        task.pop('resume_mode', None)
        task.pop('assessment_prior_revision', None)
        task.pop('retrieval_coverage', None)
        task.pop('source_selection', None)
        task.pop('pending_url_ids', None)
        task.pop('url_ingestion_revision', None)
        task['revision_id'] += 1
        if resume_from:
            task['brief']['generate_report'] = False
        task['brief']['hard_conditions'] = list(dict.fromkeys(task['brief']['hard_conditions'] + revision.hard_conditions))
        task['brief']['exclusions'] = list(dict.fromkeys(task['brief']['exclusions'] + revision.exclusions))
        task['status'] = 'partial'
        task['gaps'].append('Revision reuses saved documents; semantic condition assessment remains unverified. Supplemental search runs only when explicitly requested.')
        materialize(task)
        task['revision_delta'] = {'reused_document_ids': [d['document_id'] for d in task['documents']], 'new_source_calls': 0, 'filter_method': 'literal exclusions only; semantic condition assessment remains unknown'}
        if not url_mode:
            task['report'] = self.report(task)
        task['revision_delta']['start_calls_reserved'] = task['calls_reserved']
        if resume_from:
            task['revision_delta']['resumed_from'] = resume_from
            task['revision_delta']['resume_policy'] = 'Explicit fresh source requests only; old unknown outcomes retained; no model restart.'
        if revision.supplemental_queries or url_mode:
            if revision.supplemental_queries and not revision.additional_source_calls:
                raise ValueError('Supplemental queries require an explicit additional_source_calls budget.')
            if task['brief']['max_source_calls'] + revision.additional_source_calls > 100:
                raise ValueError('Task lifetime call limit is 100.')
            task['brief']['source_queries'] = {**task['brief'].get('source_queries', {}), **revision.supplemental_queries}
            task['brief']['sources'] = list(dict.fromkeys(task['brief']['sources'] + list(revision.supplemental_queries) + (['web'] if url_mode else [])))
            task['brief']['max_source_calls'] += revision.additional_source_calls
            task['revision_call_limit'] = task['calls_reserved'] + revision.additional_source_calls
            task['pending_sources'] = list(revision.supplemental_queries) + (['web'] if selected_urls else [])
            task['revision_delta']['supplemental_queries'] = revision.supplemental_queries
            task['status'] = 'queued' if task['pending_sources'] and revision.additional_source_calls else 'partial'
            if url_mode:
                task['url_ingestion'] = queue
                task['pending_url_ids'] = selected_urls
                task['url_ingestion_revision'] = task['revision_id']
                task['brief']['generate_report'] = False
                task['revision_delta'].update(additional_source_urls=accepted, ignored_source_urls=ignored, selected_url_work=selected_urls)
                task['source_selection'] = filter_payload(task)['source_selection']
                task['source_selection']['historical_report_relationship'] = 'Original report retained unchanged; not regenerated for additional URLs/current filters.'
        self.store.save(task)
        if task['status'] == 'queued':
            self.workers[task_id] = asyncio.create_task(self.run(task_id))
        return task

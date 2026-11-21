import asyncio
from .bilibili import Bilibili, SourceError
from .storage import now
from .arxiv import Arxiv, build_query
from .gptr import synthesize, model_config, read_ledger
from .youtube import YouTube
from .patents import Patents
from datetime import datetime
from zoneinfo import ZoneInfo
from .evidence import materialize


class ResearchService:
    def __init__(self, store):
        self.store = store
        self.workers = {}
        self.source = Bilibili()
        self.arxiv = Arxiv()
        self.youtube = YouTube.from_env()
        self.patents = Patents()

    def create(self, brief):
        task = self.store.create(brief.model_dump())
        self.workers[task['task_id']] = asyncio.create_task(self.run(task['task_id']))
        return task

    async def invoke(self, task, operation, fn, platform='bilibili', query=None, quota=None):
        if task['calls_reserved'] >= task['brief']['max_source_calls']:
            raise SourceError('quota_exhausted', 'Task call limit reached; no request sent.')
        if quota and not self.store.reserve_quota(**quota):
            raise SourceError('quota_exhausted', 'Local provider quota reservation exhausted; no request sent.')
        task['calls_reserved'] += 1
        versions = {'bilibili': 'bilibili-cli 0.6.2', 'arxiv': 'arxiv-atom-v1', 'youtube': 'youtube-data-v3', 'patents': 'serpapi-google-patents-v1'}
        run = dict(platform=platform, operation=operation, query=query or task['brief']['query'], status='running', started_at=now(), backend_version=versions[platform], result_count=0, retries=0, provider_requests=1, quota_reservation=quota)
        task['source_runs'].append(run)
        self.store.save(task)  # Reservation persisted before dispatch, including unknown outcomes.
        try:
            result = await fn()
            run['status'] = 'success' if result else 'empty'
            run['result_count'] = len(result) if isinstance(result, list) else 1
            return result
        except SourceError as exc:
            run.update(status=exc.status, error=exc.message)
            raise
        except asyncio.CancelledError:
            run.update(status='unknown', error='Cancelled after dispatch; remote request may have completed.')
            raise
        finally:
            run['finished_at'] = now()
            self.store.save(task)

    async def specialized(self, task, source):
        query = task['brief'].get('source_queries', {}).get(source, task['brief']['query'])
        if source == 'youtube':
            self.youtube.require_configured()
            period = datetime.now(ZoneInfo('America/Los_Angeles')).date().isoformat()
            async def call(operation, identifier=None):
                bucket, limit = ('youtube:search_queries', 100) if operation == 'search' else ('youtube:general', 10000)
                return await self.invoke(task, operation, lambda: self.youtube.search(query, task['brief']['max_results']) if operation == 'search' else self.youtube.fetch(identifier, query),
                                         platform=source, query=query, quota=dict(bucket=bucket, period=period, limit=limit))
        else:
            if self.patents.configuration_status()['status'] != 'unverified':
                raise SourceError('unconfigured', 'Explicit confirmed free patent configuration required; no request sent.')
            async def call(operation, identifier=None):
                if task['brief']['max_source_calls'] - task['calls_reserved'] < 2:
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

    async def run(self, task_id):
        task = self.store.get(task_id)
        task['status'] = 'running'
        self.store.save(task)
        try:
            for source in dict.fromkeys(task['brief']['sources']):
                if source in ('youtube', 'patents'):
                    try:
                        await self.specialized(task, source)
                    except SourceError as exc:
                        task['gaps'].append(source + ': ' + exc.message)
                        if exc.status in ('quota_exhausted', 'unconfigured'):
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
                    docs = await self.invoke(task, 'search', lambda: self.source.search(task['brief']['query'], task['brief']['max_results']))
                    offset = len(task['documents'])
                    task['documents'].extend(docs)
                    for i, doc in enumerate(docs):
                        task['documents'][offset + i] = await self.invoke(task, 'fetch', lambda doc=doc: self.source.fetch(doc['original_id'], task['brief']['query']))
                except SourceError as exc:
                    task['gaps'].append('bilibili: ' + exc.message)
                    if exc.status == 'quota_exhausted':
                        task['source_runs'].append(dict(platform='bilibili', status=exc.status, result_count=0, error=exc.message))
            task['status'] = 'partial' if task['gaps'] else 'completed'
            materialize(task)
            task['report'] = self.report(task)
            if task['brief'].get('generate_report'):
                task['status'] = 'running'
                task['model_run'] = {'status': 'running', 'outcome': 'unknown_until_worker_returns'}
                self.store.save(task)
                try:
                    if not task['documents']:
                        raise SourceError('failed', 'No source material available for GPTR synthesis.')
                    configured = model_config()
                    config = configured[0]
                    task['model_run']['reserved_budget'] = {'max_calls': config['max_model_calls'], 'max_total_input_bytes': config['max_total_input_bytes'], 'max_total_output_tokens': config['max_model_calls'] * config['max_output_tokens']}
                    self.store.save(task)
                    result = await synthesize(task, configured)
                    task['model_run'].update(status='success' if result.get('ok') else 'failed', ledger=result.get('model_ledger', []), engine='GPTResearcher 0.17.0')
                    if not result.get('ok'):
                        raise SourceError('failed', 'GPTR synthesis did not complete; collected sources retained.')
                    task['report'] = result['report']
                    task['status'] = 'partial' if task['gaps'] else 'completed'
                except SourceError as exc:
                    task['status'] = 'partial'
                    task['model_run']['status'] = exc.status
                    task['gaps'].append(exc.message)
                    task['report'] = self.report(task)
        except asyncio.CancelledError:
            task['status'] = 'cancelled'
            if task.get('model_run', {}).get('status') == 'running':
                task['model_run']['status'] = 'unknown'
            task['gaps'].append('Cancelled; dispatched requests cannot be recalled.')
            task['report'] = self.report(task)
        except Exception:
            task['status'] = 'failed'
            task['gaps'].append('Unexpected adapter failure. No retry; diagnostic payload withheld.')
        finally:
            if 'model_run' in task:
                journal = read_ledger(task)
                if journal:
                    task['model_run']['ledger'] = journal
            self.store.save(task)
            self.workers.pop(task_id, None)

    def report(self, task):
        lines = ['# ' + task['brief']['query'], '', 'Metadata discovery only; no model synthesis or video transcript reading.', '', '## Hard conditions (unverified)']
        lines += ['- ' + x for x in task['brief']['hard_conditions']]
        lines += ['', '## Sources']
        for doc in task['documents']:
            lines += [f"- {doc['title']} — {doc['url']} ({doc['read_depth']})"]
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
        task = self.store.get(task_id)
        if task['status'] in ('queued', 'running', 'waiting_for_input'):
            task['status'] = 'cancelled'
            self.store.save(task)
        return task

    def revise(self, task_id, revision):
        task = self.store.get(task_id)
        if task_id in self.workers:
            raise ValueError('Cancel or wait for the active task before revising.')
        task['revisions'].append(dict(revision_id=task['revision_id'], brief=task['brief'].copy(), report=task['report'], assessments=task.get('assessments', [])))
        task['revision_id'] += 1
        task['brief']['hard_conditions'] = list(dict.fromkeys(task['brief']['hard_conditions'] + revision.hard_conditions))
        task['brief']['exclusions'] = list(dict.fromkeys(task['brief']['exclusions'] + revision.exclusions))
        task['status'] = 'partial'
        task['gaps'].append('Revision reuses saved documents; condition assessment and supplemental search not yet implemented.')
        materialize(task)
        task['revision_delta'] = {'reused_document_ids': [d['document_id'] for d in task['documents']], 'new_source_calls': 0, 'filter_method': 'literal exclusions only; semantic condition assessment remains unknown'}
        task['report'] = self.report(task)
        self.store.save(task)
        return task

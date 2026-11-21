import asyncio
from .bilibili import Bilibili, SourceError
from .storage import now
from .arxiv import Arxiv


class ResearchService:
    def __init__(self, store):
        self.store = store
        self.workers = {}
        self.source = Bilibili()
        self.arxiv = Arxiv()

    def create(self, brief):
        task = self.store.create(brief.model_dump())
        self.workers[task['task_id']] = asyncio.create_task(self.run(task['task_id']))
        return task

    async def invoke(self, task, operation, fn, platform='bilibili'):
        if task['calls_reserved'] >= task['brief']['max_source_calls']:
            raise SourceError('quota_exhausted', 'Task call limit reached; no request sent.')
        task['calls_reserved'] += 1
        run = dict(platform=platform, operation=operation, query=task['brief']['query'], status='running', started_at=now(), backend_version='bilibili-cli 0.6.2' if platform == 'bilibili' else 'arxiv-atom-v1', result_count=0, retries=0)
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

    async def run(self, task_id):
        task = self.store.get(task_id)
        task['status'] = 'running'
        self.store.save(task)
        try:
            for source in dict.fromkeys(task['brief']['sources']):
                if source == 'arxiv':
                    try:
                        docs = await self.invoke(task, 'search', lambda: self.arxiv.search(task['brief']['query'], task['brief']['max_results']), platform='arxiv')
                        task['documents'].extend(docs)
                    except SourceError as exc:
                        task['gaps'].append('arxiv: ' + exc.message)
                        if exc.status == 'quota_exhausted':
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
            task['report'] = self.report(task)
        except asyncio.CancelledError:
            task['status'] = 'cancelled'
            task['gaps'].append('Cancelled; dispatched requests cannot be recalled.')
            task['report'] = self.report(task)
        except Exception:
            task['status'] = 'failed'
            task['gaps'].append('Unexpected adapter failure. No retry; diagnostic payload withheld.')
        finally:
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
        task['revisions'].append(dict(revision_id=task['revision_id'], brief=task['brief'].copy(), report=task['report']))
        task['revision_id'] += 1
        task['brief']['hard_conditions'] = list(dict.fromkeys(task['brief']['hard_conditions'] + revision.hard_conditions))
        task['brief']['exclusions'] = list(dict.fromkeys(task['brief']['exclusions'] + revision.exclusions))
        task['status'] = 'partial'
        task['gaps'].append('Revision reuses saved documents; condition assessment and supplemental search not yet implemented.')
        task['report'] = self.report(task)
        self.store.save(task)
        return task

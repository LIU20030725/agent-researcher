"""Bounded single-subtopic adapter over the pinned original DetailedReport."""
import hashlib
import importlib.util
import json
import logging
import os
import sys
from contextlib import contextmanager, redirect_stdout, redirect_stderr
from contextvars import ContextVar
from pathlib import Path

stage_context = ContextVar('research_stage', default={'stage_id': 'standard', 'node_id': 'root', 'parent_id': None})


class DetailedStop(BaseException):
    """Do not let upstream Exception retry/fallback loops swallow a hard stop."""


@contextmanager
def private_parser_diagnostics():
    """Discard parser diagnostics, including executor-thread logs, without buffering.

    Worker runs one bounded task. Logging's process-wide disable covers handlers
    bound to old stderr objects; stream redirects cover upstream print/tracebacks.
    Always restore both on success, parsing failure, cancellation or hard stop.
    """
    previous = logging.root.manager.disable
    with open(os.devnull, 'w', encoding='utf-8') as sink:
        logging.disable(sys.maxsize)
        try:
            with redirect_stdout(sink), redirect_stderr(sink):
                yield
        finally:
            logging.disable(previous)


def source_hash(payload):
    return hashlib.sha256(json.dumps({'brief': payload['brief'], 'documents': payload['documents'], 'evidence': payload.get('evidence', [])}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class DraftCheckpoint:
    def __init__(self, payload, dispatcher):
        self.payload, self.dispatcher = payload, dispatcher
        self.value = dict(schema_version=1, task_id=payload.get('source_task_id'), revision_id=payload.get('source_revision_id'),
            report_type='detailed_report', max_subtopics=1, source_hash=source_hash(payload), complete_report=False,
            resumable=False, completed_stages=[], drafts=[])

    def save(self, stage, text=None):
        self.value['stage'] = stage
        self.value['completed_stages'].append(dict(stage_context.get()))
        self.value['ledger_indices'] = [r['index'] for r in self.dispatcher.ledger]
        if text is not None:
            self.value['drafts'].append({'stage': stage, 'text': text})
        data = json.dumps(self.value, ensure_ascii=False).encode('utf-8')
        if len(data) > 2_000_000:
            raise DetailedStop('Draft checkpoint size limit')
        if self.payload.get('ledger_path'):
            path = Path(self.payload['ledger_path']).with_suffix('.draft.json')
            tmp = path.with_suffix('.tmp')
            with tmp.open('xb') as stream:
                stream.write(data); stream.flush(); os.fsync(stream.fileno())
            os.replace(tmp, path)


def install_single_dispatch(dispatcher):
    import gpt_researcher.utils.llm as llm
    # Keep every upstream prompt and parser, replace only the retrying transport.
    prior_completion = llm.create_chat_completion
    async def no_retry(messages, model=None, llm_provider=None, **kwargs):
        if llm_provider != 'openai' or model != dispatcher.config['model']:
            raise DetailedStop('Unapproved detailed model')
        try:
            return await dispatcher.completion(messages, model)
        except Exception as exc:
            raise DetailedStop('Detailed model failed or budget stopped; no retry') from exc
    for name, module in list(sys.modules.items()):
        if name.startswith('gpt_researcher') and module:
            for attr, value in list(vars(module).items()):
                if value is prior_completion:
                    setattr(module, attr, no_retry)


async def run_detailed(payload, dispatcher, original, retriever, role, tone, events, group_context):
    from gpt_researcher.context.lexical import rank_written_sections
    import gpt_researcher.utils.llm as llm
    install_single_dispatch(dispatcher)
    checkpoint = DraftCheckpoint(payload, dispatcher)
    instances = []

    class ControlledResearcher(original):
        def __init__(self, *args, **kwargs):
            kwargs.update(agent='Research Analyst', role=role, mcp_strategy='disabled', mcp_configs=[],
                source_urls=[], document_urls=[], query_domains=payload['brief'].get('query_domains', []), verbose=False)
            super().__init__(*args, **kwargs)
            self.node_id = 'root' if not instances else 'subtopic-1'
            if len(instances) >= 2:
                raise DetailedStop('Unexpected extra researcher')
            instances.append(self)
            self.add_costs = lambda *args, **kwargs: None
            self.cfg.max_subtopics = 1
            if self.retrievers != [retriever] or self.cfg.context_filter != 'keyword' or self.cfg.image_generation_enabled:
                raise DetailedStop('Unsafe detailed researcher configuration')

        async def stage(self, name, method, *args, draft=False, **kwargs):
            token = stage_context.set(dict(stage_id=name, node_id=self.node_id, parent_id=None if self.node_id=='root' else 'root'))
            try:
                if dispatcher.failed:
                    raise DetailedStop('Earlier model dispatch failed')
                result = await method(*args, **kwargs)
                if dispatcher.failed:
                    raise DetailedStop('Model dispatch failed')
                if name == 'subtopics' and (not hasattr(result, 'subtopics') or len(result.subtopics) != 1 or not result.subtopics[0].task.strip()):
                    raise DetailedStop('Detailed requires exactly one parsed subtopic')
                if name == 'planning':
                    if isinstance(self.context, str):
                        self.context = [self.context]
                    if not isinstance(self.context, list):
                        raise DetailedStop('Unexpected detailed context')
                    self.context.append(group_context)
                if draft and (not isinstance(result, str) or not result.strip()):
                    raise DetailedStop('Empty detailed stage output')
                checkpoint.save(name, result if draft else None)
                return result
            finally:
                stage_context.reset(token)

        async def conduct_research(self, *a, **kw):
            return await self.stage('planning', super().conduct_research, *a, **kw)
        async def get_subtopics(self):
            try:
                with private_parser_diagnostics():
                    return await self.stage('subtopics', super().get_subtopics)
            except (Exception, DetailedStop):
                # Never format the exception: parser errors can contain raw data.
                sys.stderr.write('detailed_subtopics_invalid_or_failed\n')
                raise DetailedStop('detailed_subtopics_invalid_or_failed') from None
        async def write_introduction(self):
            return await self.stage('introduction', super().write_introduction, draft=True)
        async def get_draft_section_titles(self, *a, **kw):
            return await self.stage('section_headers', super().get_draft_section_titles, *a, **kw)
        async def write_report(self, *a, **kw):
            return await self.stage('chapter', super().write_report, *a, draft=True, **kw)
        async def write_report_conclusion(self, *a, **kw):
            return await self.stage('conclusion', super().write_report_conclusion, *a, draft=True, **kw)
        async def get_similar_written_contents_by_draft_section_titles(self, topic, titles, contents, max_results=10):
            return rank_written_sections(' '.join([topic, *titles]), contents, max_results=max_results)

    path = Path(__file__).resolve().parents[1] / 'upstream/backend/report_type/detailed_report/detailed_report.py'
    spec = importlib.util.spec_from_file_location('codex_pinned_detailed_report', path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    module.GPTResearcher = ControlledResearcher
    report = module.DetailedReport(query=payload['brief']['query'] + '\nRequirements: ' + json.dumps(payload['brief'], ensure_ascii=False),
        report_type='detailed_report', report_source='web', tone=tone, websocket=events,
        query_domains=payload['brief'].get('query_domains', []), mcp_strategy='disabled', max_search_results=min(5,len(payload['documents'])))
    text = await report.run()
    if dispatcher.failed or len(instances)!=2 or not report.global_written_sections:
        raise DetailedStop('Incomplete detailed execution')
    return text, checkpoint.value

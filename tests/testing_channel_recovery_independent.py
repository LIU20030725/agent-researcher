"""Independent offline acceptance of channel failure isolation and bounded recovery."""
import asyncio
import copy
import json
import os
import sys
import tempfile
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from offline_transport_guard import deny_external_network
from research_service.native_codex import NativeCodex
from research_service.codex_bridge import CodexError
from research_service.native_research import NativeResearch, NativeConflict, plan_hash
from research_service.native_drafts import NativeDrafts, StartNativeDraft, UpdateNativeDraft
from research_service.native_projects import NativeProjects, NodeInput, ContinueInput
from research_service.storage import Store


def install_protocol(client, text, *, raw='absent', extra=None, status='completed', error=None):
    calls, rows = [], []
    if raw != 'absent':
        rows.append({'method': 'item/completed', 'params': {'threadId': 't', 'item': {
            'type': 'webSearch', 'results': raw, 'action': {'type': 'search', 'query': 'fixture'}}}})
    if extra:
        rows.append({'method': 'item/completed', 'params': {'threadId': 't', 'item': {'type': extra}}})
    rows.extend([
        {'method': 'item/completed', 'params': {'threadId': 't', 'item': {'type': 'agentMessage', 'text': json.dumps(text)}}},
        {'method': 'turn/completed', 'params': {'threadId': 't', 'turn': {'id': 'u', 'status': status, 'error': error}}},
    ])
    iterator = iter(rows)
    async def rpc(method, params):
        calls.append((method, params))
        return {'config': {'mcp_servers': {}}} if method == 'config/read' else {
            'thread/start': {'thread': {'id': 't'}}, 'mcpServerStatus/list': {'data': []},
            'turn/start': {'turn': {'id': 'u'}}, 'turn/interrupt': {},
        }[method]
    async def receive(): return next(iterator)
    client.rpc, client.receive = rpc, receive
    client.directory = SimpleNamespace(name='isolated-protocol-fixture')
    return calls


async def protocol():
    empty = NativeCodex()
    install_protocol(empty, {'sources': []}, raw=[])
    assert (await empty.complete('fixture', 'empty search', search=True))['sources'] == []
    assert empty.failed is False
    install_protocol(empty, {'text': 'writer remains available'})
    assert await empty.complete('fixture', 'write') == 'writer remains available'
    for raw, proposal in ((None, []), ([], [{'url': 'https://invented.example/fake', 'title': 'unverified', 'snippet': 'model only'}])):
        client = NativeCodex()
        install_protocol(client, {'sources': proposal}, raw=raw)
        try:
            await client.complete('fixture', 'unverifiable search', search=True)
        except CodexError as exc:
            assert str(exc) == 'native_search_results_unavailable'
        else:
            raise AssertionError('Unverified native result was accepted')
        assert client.failed is False, 'A source-local lack of evidence poisoned the model connection'
        install_protocol(client, {'text': 'still usable'})
        assert await client.complete('fixture', 'write') == 'still usable'
    for kind in ('quota', 'tool', 'unobserved'):
        client = NativeCodex()
        if kind == 'quota':
            calls = install_protocol(client, {'text': 'x'}, status='failed', error={'codexErrorInfo': 'usageLimitExceeded'})
            search = False
        elif kind == 'tool':
            calls = install_protocol(client, {'text': 'x'}, extra='commandExecution')
            search = False
        else:
            calls = install_protocol(client, {'sources': []})
            search = True
        try:
            await client.complete('fixture', kind, search=search)
        except CodexError:
            pass
        else:
            raise AssertionError('Fatal isolation or quota error accepted: ' + kind)
        assert client.failed
        before = len(calls)
        try:
            await client.complete('fixture', 'must not dispatch')
        except CodexError as exc:
            assert str(exc) == 'native_transport_stopped'
        else:
            raise AssertionError('Fatal connection dispatched another call')
        assert len(calls) == before
    cancelled = NativeCodex()
    entered = asyncio.Event()
    async def blocked(*_): entered.set(); await asyncio.Event().wait()
    cancelled._turn = blocked
    pending = asyncio.create_task(cancelled.complete('fixture', 'cancel'))
    await entered.wait()
    pending.cancel()
    await asyncio.gather(pending, return_exceptions=True)
    assert cancelled.failed
    return 'actual NativeCodex: empty/local failures recover; model-only URLs rejected; quota/tool/cancel remain fatal'


async def continuation():
    with tempfile.TemporaryDirectory(prefix='independent-recovery-') as temporary:
        store = Store(str(Path(temporary) / 'isolated.sqlite'))
        native = NativeResearch(store)
        dispatched = []
        async def held(task_id): dispatched.append(task_id); await asyncio.Event().wait()
        native.run = held
        drafts = NativeDrafts(native)
        projects = NativeProjects(drafts)
        try:
            created = projects.create(NodeInput(title='独立恢复测试', plan={
                'query': '机器人关节电机', 'outline_tree': [{'title': '概况', 'children': [{'title': '产品比较'}]}],
                'sources': ['web', 'arxiv'], 'report_type': 'deep', 'date_from': '2021-11-29', 'date_to': '2026-11-29'}))
            draft = drafts.update(created['draft']['draft_id'], UpdateNativeDraft(expected_version=1, actor='user',
                patch={'sources': ['web', 'arxiv'], 'report_type': 'deep', 'date_from': '2021-11-29', 'date_to': '2026-11-29'}))
            old = await drafts.start(draft['draft_id'], StartNativeDraft(expected_version=draft['version'],
                expected_hash=draft['plan_hash'], idempotency_key=uuid.uuid4().hex, model='fixture', confirmed=True))
            await asyncio.sleep(0)
            await native.cancel(old['task_id'])
            old = native.get(old['task_id'])
            good = {'url': 'https://example.org/motor', 'title': 'Joint motor', 'platform': 'web', 'read_depth': 'page_text',
                    'content': 'VALID_MOTOR_EVIDENCE: joint actuator specification.'}
            rejected = {'url': 'https://example.org/rejected', 'title': 'Request Rejected', 'platform': 'web', 'read_depth': 'page_text',
                        'content': 'REJECTED_PAGE_SENTINEL: The requested URL was rejected.'}
            irrelevant = {'url': 'https://example.org/doi-notice', 'title': 'DOI notice', 'platform': 'web', 'read_depth': 'pdf_text_layer',
                          'content': 'IRRELEVANT_SENTINEL: how to register journal identifiers.'}
            old.update(status='failed', sources=[good, rejected, irrelevant], model_calls=9, source_calls=65, error='RuntimeError')
            native.save(old)
            snapshot = copy.deepcopy(native.get(old['task_id']))
            assert projects.task_navigation(copy.deepcopy(snapshot))['continuation_sources'] == [good['url'], irrelevant['url']]
            options = {'mode': 'reuse_first', 'source_urls': [good['url']],
                       'supplemental_queries': [{'platform': 'web', 'query': '商用机器人关节电机官方价格额定扭矩'}]}
            key = uuid.uuid4().hex
            resumed = projects.continue_task(old['task_id'], ContinueInput(idempotency_key=key, retrieval=options))
            before = len(dispatched)
            same = projects.continue_task(old['task_id'], ContinueInput(idempotency_key=key, retrieval=options))
            assert same['draft']['draft_id'] == resumed['draft']['draft_id']
            assert len(dispatched) == before
            new = resumed['draft']
            assert new['launch'] is None and native.get(old['task_id']) == snapshot
            assert new['plan'] == draft['plan'] and new['manual_fields'] == draft['manual_fields']
            context = drafts.context_for(new['draft_id'], new['version'])
            assert context['inputs'][0]['sources'] == [good]
            assert 'REJECTED_PAGE_SENTINEL' not in json.dumps(context) and 'IRRELEVANT_SENTINEL' not in json.dumps(context)
            assert new['plan_hash'] == plan_hash({'plan': new['plan'], 'context_hash': plan_hash(context)})
            try:
                projects.bind_plan(new['draft_id'], new['version'], {'plan': {**new['plan'], 'sources': ['arxiv']}}, uuid.uuid4().hex)
            except NativeConflict as exc:
                assert str(exc) == 'continuation_retrieval_invalid'
            else:
                raise AssertionError('Changed continuation platform scope was accepted')
            for changed in (
                {**options, 'source_urls': ['https://example.org/not-in-old-task']},
                {**options, 'source_urls': [rejected['url']]},
                {**options, 'supplemental_queries': [{'platform': 'github', 'query': 'outside selected source'}]},
            ):
                try:
                    projects.continue_task(old['task_id'], ContinueInput(idempotency_key=uuid.uuid4().hex, retrieval=changed))
                except (ValueError, NativeConflict):
                    pass
                else:
                    raise AssertionError('Invalid restoration scope was accepted')
            try:
                await drafts.start(new['draft_id'], StartNativeDraft(expected_version=new['version'], expected_hash='0'*64,
                    idempotency_key=uuid.uuid4().hex, model='fixture', confirmed=True))
            except NativeConflict:
                pass
            else:
                raise AssertionError('Wrong-hash continuation started')
            current = await drafts.start(new['draft_id'], StartNativeDraft(expected_version=new['version'], expected_hash=new['plan_hash'],
                idempotency_key=uuid.uuid4().hex, model='fixture', confirmed=True))
            assert current['task_id'] != old['task_id'] and current['previous_task_id'] == old['task_id']
            assert current['research_context'] == context and current['model_calls'] == current['source_calls'] == 0
            assert native.get(old['task_id']) == snapshot
            assert len(projects.get(created['node']['node_id'])['versions']) == 2
            return context
        finally:
            for task_id in list(native.workers): await native.cancel(task_id)
            store.db.close()


async def lifecycle(context):
    from testing_phase1_worker import Client, Web, Arxiv, ctx
    from research_service.native_worker import execute
    ctx.clear()
    ctx.update(mode='web_dynamic', prompts=[], searches=[], read_urls=[], successful_urls=[], arxiv=[], unhandled=[], events=[])
    class RecoverClient(Client):
        async def complete(self, model, prompt, search=False):
            if search:
                ctx['searches'].append(prompt)
                assert '商用机器人关节电机官方价格额定扭矩' in prompt, 'Unrequested search repeated the original study'
                return {'sources': [{'url': 'https://example.org/motor', 'title': 'Saved motor', 'snippet': 'already read'},
                                    {'url': 'https://example.org/new-spec', 'title': 'Additional motor', 'snippet': 'new specification'}]}
            if 'Write a research report in ' in prompt:
                ctx['write_prompt'] = prompt
                return '# 概况\n## 产品比较\n[已有资料](https://example.org/motor) 与 [补充资料](https://example.org/new-spec)。'
            return await super().complete(model, prompt, search)
    class LimitedWeb(Web):
        async def fetch(self, url, query):
            assert url == 'https://example.org/new-spec', 'Saved or unrelated source fetched again'
            return await super().fetch(url, query)
    request = {'plan': {'query': '机器人关节电机', 'outline': ['概况'], 'outline_tree': [{'title': '概况', 'children': [{'title': '产品比较'}]}],
                       'sources': ['web', 'arxiv'], 'report_type': 'research_report'},
               'model': 'fixture', 'research_context': context, 'context_hash': plan_hash(context)}
    def event(name, **fields): ctx['events'].append({'event': name, **fields})
    result = await execute(request, event, client_factory=RecoverClient, web_factory=LimitedWeb,
                           arxiv_factory=lambda: (_ for _ in ()).throw(AssertionError('Unrequested arXiv adapter called')))
    assert len(ctx['searches']) == 1 and ctx['read_urls'] == ['https://example.org/new-spec']
    assert 'VALID_MOTOR_EVIDENCE' in ctx['write_prompt'] and 'REJECTED_PAGE_SENTINEL' not in ctx['write_prompt']
    assert len(result['sources']) == 2 and result['report']
    assert any(e['event'] == 'source_read_cache_hit' for e in ctx['events'])
    assert any(e['event'] == 'report' for e in ctx['events'])
    return 'actual GPTR writer: one explicit supplemental search, one new read, saved source reused, report generated'


async def local_channel_lifecycle():
    from testing_phase1_worker import Client, Web, Arxiv, ctx
    from research_service.native_worker import execute
    ctx.clear()
    ctx.update(mode='web_dynamic', prompts=[], searches=[], read_urls=[], successful_urls=[], arxiv=[], unhandled=[], events=[])
    attempts = []
    class IsolatedClient(Client):
        async def complete(self, model, prompt, search=False):
            if search and 'ir.cas.cn' in prompt:
                from research_service.native_errors import NativeSourceUnavailable
                attempts.append(prompt)
                raise NativeSourceUnavailable('native_search_results_unavailable')
            return await super().complete(model, prompt, search)
    def event(name, **fields): ctx['events'].append({'event': name, **fields})
    result = await execute({'model': 'fixture', 'plan': {'query': 'Joint actuator research', 'outline': ['Overview', 'Comparison'],
                            'sources': ['cas_ir', 'web']}}, event, client_factory=IsolatedClient, web_factory=Web, arxiv_factory=Arxiv)
    assert len(attempts) == 1, 'Unavailable channel was retried in the same task'
    failures = [e for e in ctx['events'] if e['event'] == 'source_failed' and e.get('platform') == 'cas_ir']
    assert len(failures) == 1 and failures[0]['fatal'] is False
    assert any(e['event'] == 'source_skipped' and e.get('platform') == 'cas_ir' for e in ctx['events'])
    assert result['report'] and result['sources']
    return 'actual GPTR conduct/write: unavailable channel attempted once, then skipped; another channel succeeds and report completes'


async def recovery_boundaries(context):
    from testing_phase1_worker import Client, Web, Arxiv, ctx
    from research_service.native_worker import execute
    def reset():
        ctx.clear()
        ctx.update(mode='web_dynamic', prompts=[], searches=[], read_urls=[], successful_urls=[], arxiv=[], unhandled=[], events=[])
    def event(name, **fields): ctx['events'].append({'event': name, **fields})
    async def no_fetch(*_): raise AssertionError('No supplemental source read authorized')
    class NoFetch:
        fetch = no_fetch
    class SavedWriter(Client):
        async def complete(self, model, prompt, search=False):
            assert search is False, 'Saved-only recovery performed a search'
            assert 'Write a research report in ' in prompt, 'Saved-only recovery added an unrequested planning model turn'
            ctx['write_prompt'] = prompt
            return '# 概况\n## 产品比较\n[已有资料](https://example.org/motor)。'
    saved = copy.deepcopy(context)
    saved['retrieval']['supplemental_queries'] = []
    reset()
    result = await execute({'model': 'fixture', 'plan': {'query': '机器人关节电机', 'outline': ['概况'], 'sources': ['web','arxiv'],
                            'report_type': 'deep'}, 'research_context': saved, 'context_hash': plan_hash(saved)},
                           event, client_factory=SavedWriter, web_factory=NoFetch, arxiv_factory=Arxiv)
    assert result['report'] and not ctx['read_urls'] and not ctx['searches']
    policy = next(e for e in ctx['events'] if e['event'] == 'continuation_retrieval_started')
    assert policy['configured_report_type'] == 'deep' and policy['full_deep_research_reexecuted'] is False
    assert 'VALID_MOTOR_EVIDENCE' in ctx['write_prompt']
    reset()
    empty = copy.deepcopy(context)
    empty['inputs'][0]['sources'] = []
    empty['retrieval']['source_urls'] = []
    class EmptyClient(Client):
        async def complete(self, model, prompt, search=False):
            assert search is True, 'Empty recovery tried to write from no evidence'
            ctx['searches'].append(prompt)
            return {'sources': []}
    try:
        await execute({'model': 'fixture', 'plan': {'query': '机器人关节电机', 'outline': ['概况'], 'sources': ['web','arxiv']},
                       'research_context': empty, 'context_hash': plan_hash(empty)}, event,
                      client_factory=EmptyClient, web_factory=NoFetch, arxiv_factory=Arxiv)
    except ValueError as exc:
        assert str(exc) == 'continuation_no_usable_sources'
    else:
        raise AssertionError('Empty recovery was marked completed')
    assert len(ctx['searches']) == 1 and not any(e['event'] == 'report' for e in ctx['events'])
    return 'deep setting retained with explicit non-reexecuted label; saved-only recovery has zero search/read/planning calls; no evidence stops before writing'


def safe_error_chain():
    from research_service.native_errors import public_failure, terminal_failure
    known = CodexError('codex_quota_exhausted')
    wrapped = RuntimeError('API_KEY=SECRET_SENTINEL')
    wrapped.__cause__ = known
    assert public_failure(wrapped) == 'codex_quota_exhausted'
    payload = terminal_failure(wrapped)
    assert payload == {'error': 'codex_quota_exhausted', 'error_code': 'codex_quota_exhausted', 'fatal': True}
    for value in (RuntimeError('native_turn_failed SECRET_SENTINEL'), CodexError('Bearer SECRET_SENTINEL'), ValueError('SECRET_SENTINEL')):
        assert public_failure(value) == 'native_worker_failed'
        assert 'SECRET_SENTINEL' not in json.dumps(terminal_failure(value))
    cyclic = RuntimeError('secret cycle')
    cyclic.__cause__ = cyclic
    assert public_failure(cyclic) == 'native_worker_failed'
    assert public_failure(asyncio.CancelledError()) == 'native_worker_cancelled'
    return 'terminal errors: allowlisted nested cause survives, raw provider strings/secrets/cycles never exposed'


async def main():
    checks = [await protocol()]
    print(json.dumps({'checkpoint': 'protocol_passed'}), flush=True)
    checks.append(safe_error_chain())
    context = await continuation()
    print(json.dumps({'checkpoint': 'isolated_continuation_passed'}), flush=True)
    checks.append('isolated SQLite: selected evidence only; immutable prior run; explicit hash-bound independent continuation; manual scope preserved')
    checks.append(await lifecycle(context))
    print(json.dumps({'checkpoint': 'bounded_recovery_writer_passed'}), flush=True)
    checks.append(await local_channel_lifecycle())
    checks.append(await recovery_boundaries(context))
    return checks


if __name__ == '__main__':
    attempts = []
    with deny_external_network(attempts), patch('asyncio.create_subprocess_exec', side_effect=AssertionError('process prohibited')):
        checks = asyncio.run(asyncio.wait_for(main(), 45))
    assert not attempts
    print(json.dumps({'scope': 'independent actual protocol, isolated SQLite and upstream GPTR lifecycle; external responses mocked, no live/UI acceptance',
                      'passed': checks, 'network_attempts': attempts}, ensure_ascii=False, indent=2))

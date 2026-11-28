"""Offline protocol tests of actual NativeCodex; no process/account/network access."""
import asyncio
import hashlib
import html
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from offline_transport_guard import deny_external_network
from research_service.native_codex import NativeCodex
from research_service.codex_bridge import CodexError

checks, network = [], []


def transport(items):
    client = NativeCodex()
    client.directory = SimpleNamespace(name='offline-fixture-only')
    calls = []
    events = iter(items)
    async def rpc(method, params):
        calls.append((method, params))
        return {'config': {'mcp_servers': {'fixture': {}}}} if method == 'config/read' else {
            'thread/start': {'thread': {'id': 't'}},
            'mcpServerStatus/list': {'data': []},
            'turn/start': {'turn': {'id': 'u'}},
            'turn/interrupt': {},
        }[method]
    async def receive():
        return next(events)
    client.rpc, client.receive = rpc, receive
    return client, calls


def done(text, search=False, extra=None, raw_results=None):
    rows = []
    if search:
        rows.append({'method': 'item/completed', 'params': {'threadId': 't', 'item': {'type': 'webSearch', 'action': {'type': 'search', 'query': 'fixture'}, 'results':raw_results}}})
    if extra:
        rows.append({'method': 'item/completed', 'params': {'threadId': 't', 'item': {'type': extra}}})
    rows.extend([
        {'method': 'item/completed', 'params': {'threadId': 't', 'item': {'type': 'agentMessage', 'text': json.dumps(text)}}},
        {'method': 'turn/completed', 'params': {'threadId': 't', 'turn': {'id': 'u', 'status': 'completed'}}},
    ])
    return rows


async def ordinary():
    c, calls = transport(done({'text': 'fixture completion'}))
    assert await c.complete('fixture-model', 'fixture') == 'fixture completion'
    p = next(p for m,p in calls if m == 'thread/start')
    assert p['config']['web_search'] == 'disabled'
    assert p['allowProviderModelFallback'] is False
    assert p['config']['mcp_servers']['fixture']['enabled'] is False
    assert not any(m == 'turn/interrupt' for m,_ in calls)


async def native_search():
    data = {'sources': [{'url': 'https://example.org/a', 'title': 'fixture', 'snippet': 'preview'}]}
    c, calls = transport(done(data, search=True,raw_results=[{'type':'text_result',**data['sources'][0]}]))
    result=await c.complete('fixture-model', 'fixture', search=True)
    assert result['sources'] == data['sources'] and result['provenance']=='codex_native_web_search_results'
    assert next(p for m,p in calls if m=='thread/start')['config']['web_search'] == 'live'


async def no_search_event():
    c, calls = transport(done({'sources': []}))
    try:
        await c.complete('fixture-model', 'fixture', search=True)
    except CodexError as e:
        assert str(e) == 'native_search_not_observed'
    else:
        raise AssertionError('unobserved search accepted')
    assert c.failed and any(m=='turn/interrupt' for m,_ in calls)
    before = len(calls)
    try:
        await c.complete('fixture-model', 'again')
    except CodexError as e:
        assert str(e) == 'native_transport_stopped'
    assert len(calls)==before


async def unexpected_tool():
    c, calls = transport(done({'text': 'x'}, extra='commandExecution'))
    try:
        await c.complete('fixture-model', 'fixture')
    except CodexError as e:
        assert str(e)=='native_unexpected_tool_activity'
    else:
        raise AssertionError('unexpected tool accepted')
    assert c.failed


async def fabricated_search_url():
    model={'sources':[{'url':'https://invented.example/fake','title':'invented','snippet':'invented'},{'url':'https://example.org/actual','title':'MODEL_CHANGED','snippet':'MODEL_CHANGED'}]}
    raw=[{'type':'text_result','url':'https://example.org/actual','title':'Actual tool title','snippet':'Actual tool snippet'}]
    c,calls=transport(done(model,search=True,raw_results=raw))
    result=await c.complete('fixture-model','fixture',search=True)
    assert result['sources']==[{k:raw[0][k] for k in ('url','title','snippet')}]


async def missing_native_results():
    c,calls=transport(done({'sources':[{'url':'https://example.org/a','title':'x','snippet':'x'}]},search=True)
                      + done({'text':'subsequent writing'}))
    try:await c.complete('fixture-model','fixture',search=True)
    except CodexError as e:assert str(e)=='native_search_results_unavailable'
    else:raise AssertionError('model-only source accepted')
    assert not c.failed
    assert await c.complete('fixture-model','write') == 'subsequent writing'
    assert not any(method == 'turn/interrupt' for method, _ in calls)


async def explicit_empty_native_search():
    c,calls=transport(done({'sources':[]},search=True,raw_results=[]) + done({'text':'write from other evidence'}))
    result=await c.complete('fixture-model','empty channel',search=True)
    assert result == {'sources':[], 'provenance':'codex_native_web_search_results'}
    assert not c.failed
    assert await c.complete('fixture-model','write') == 'write from other evidence'


async def concurrent_failure_latch():
    c = NativeCodex()
    entered, release = asyncio.Event(), asyncio.Event()
    dispatches = []
    async def turn(model, prompt, search):
        dispatches.append(prompt)
        if prompt == 'first':
            entered.set()
            await release.wait()
            raise CodexError('fixture_quota_failure')
        return 'must not dispatch'
    c._turn = turn
    first = asyncio.create_task(c.complete('fixture-model', 'first'))
    await entered.wait()
    second = asyncio.create_task(c.complete('fixture-model', 'second'))
    await asyncio.sleep(0)
    release.set()
    result = await asyncio.gather(first, second, return_exceptions=True)
    assert len(dispatches)==1, f'queued call dispatched after failure: {dispatches}'
    assert isinstance(result[1], CodexError)


async def main():
    for fn in (ordinary, native_search, no_search_event, unexpected_tool, concurrent_failure_latch, fabricated_search_url, missing_native_results, explicit_empty_native_search):
        try:
            await fn()
            checks.append({'name': fn.__name__, 'status':'pass'})
        except Exception as e:
            checks.append({'name': fn.__name__, 'status':'fail', 'error': str(e)})


with deny_external_network(network), patch('asyncio.create_subprocess_exec', side_effect=AssertionError('process prohibited')):
    asyncio.run(main())
result = {'scope':'offline actual NativeCodex protocol methods; fake RPC/events; no live search/model', 'checks':checks,
          'network_attempts':network, 'source_sha256': hashlib.sha256((ROOT/'research_service/native_codex.py').read_bytes()).hexdigest()}
out = ROOT/'reports/testing-phase1-transport'
out.with_suffix('.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
out.with_suffix('.html').write_text('<!doctype html><meta charset="utf-8"><title>Phase1 transport</title><h1>Offline transport verification</h1><p>Run .venv/Scripts/python tests/testing_phase1_transport.py. Actual transport methods, mocked RPC and events. No account, process, source or model calls; not end-to-end acceptance.</p><pre>'+html.escape(json.dumps(result,ensure_ascii=False,indent=2))+'</pre>',encoding='utf-8')
print(json.dumps(result,ensure_ascii=False))
sys.exit(int(bool(network) or any(c['status']=='fail' for c in checks)))

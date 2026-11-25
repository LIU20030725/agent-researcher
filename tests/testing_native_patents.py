"""Native patent routes: actual parsers/GPTR with synthetic HTTP/model boundaries."""
import asyncio
import json
import sys
from pathlib import Path
from unittest.mock import patch
import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from offline_transport_guard import deny_external_network
from research_service.native_patents import NativeOPS, OPSConfig, NativeGooglePatents
from research_service.patents_public import PublicPatentConfig
from research_service.bilibili import SourceError

PUBLICATION = 'EP1000000A1'
GOOGLE_URL = 'https://patents.google.com/patent/' + PUBLICATION + '/en'
OPS_URL = 'https://ops.epo.org/3.2/rest-services/published-data/publication/docdb/EP.1000000.A1/abstract'
XML = b'''<world-patent-data><biblio-search total-result-count="1"><exchange-documents><exchange-document country="EP" doc-number="1000000" kind="A1" family-id="42"><bibliographic-data><invention-title lang="en">Synthetic tactile sensor</invention-title><publication-reference><document-id><date>20240101</date></document-id></publication-reference></bibliographic-data><abstract lang="en"><p>OPS_ABSTRACT_SENTINEL tactile sensor evidence.</p></abstract></exchange-document></exchange-documents></biblio-search></world-patent-data>'''
SEARCH = {'results': {'cluster': [{'result': [{'id': 'patent/' + PUBLICATION + '/en', 'patent': {'publication_number': PUBLICATION, 'title': 'Synthetic tactile sensor', 'snippet': 'Discovery only'}}]}]}}
HTML = ('''<html><meta name="DC.title" content="Synthetic tactile sensor"><dd itemprop="publicationNumber">''' + PUBLICATION + '''</dd><section itemprop="abstract"><div class="abstract">GOOGLE_ABSTRACT_SENTINEL tactile sensor evidence.</div></section><section itemprop="claims"><span itemprop="count">1</span><div class="claim" id="CLM-00001" num="00001">CLAIM_SENTINEL tactile sensor material structure.</div></section></html>''').encode()
CONFIG = OPSConfig(True, True, True, 'synthetic-consumer-key', 'synthetic-consumer-secret')


async def verify():
    checks, calls, events = [], [], []

    def ops_response(request):
        calls.append(('ops', request.url.path))
        assert request.url.host == 'ops.epo.org'
        if request.url.path.endswith('/accesstoken'):
            assert request.headers['authorization'].startswith('Basic ')
            return httpx.Response(200, json={'access_token': 'synthetic-access-token', 'expires_in': '1199'})
        assert request.headers['authorization'] == 'Bearer synthetic-access-token'
        return httpx.Response(200, content=XML)

    def ops_factory():
        adapter = NativeOPS(CONFIG, httpx.MockTransport(ops_response))
        adapter.search_interval = 0
        return adapter

    adapter = ops_factory()
    adapter.request_event = lambda **fields: events.append(fields)
    rows = await adapter.search('tactile sensor', 1)
    doc = await adapter.fetch(rows[0]['original_id'], 'tactile sensor')
    assert doc['content'].startswith('OPS_ABSTRACT_SENTINEL') and doc['read_depth'] == 'abstract'
    assert doc['family_id'] == '42' and doc['published_at'] == '2024-01-01'
    assert len(calls) == 4 and [event['operation'] for event in events] == ['authorize', 'search', 'read', 'availability']
    for secret in ('synthetic-consumer-key', 'synthetic-consumer-secret', 'synthetic-access-token'):
        assert secret not in json.dumps([doc, events])
    try:
        await adapter.fetch(PUBLICATION, 'another query')
    except SourceError:
        pass
    else:
        raise AssertionError('unbound OPS fetch accepted')
    assert len(calls) == 4
    checks.append('OPS official auth/search/read paths, exact candidate binding, abstract scope and secret-free data/events')

    blocked = NativeOPS(transport=httpx.MockTransport(lambda request: (_ for _ in ()).throw(AssertionError('unconfigured network'))))
    with patch.dict('os.environ', {}, clear=True):
        try:
            await blocked.search('tactile', 1)
        except SourceError as error:
            assert error.status == 'unconfigured'
        else:
            raise AssertionError('missing free-account configuration accepted')
    for code, headers, expected in ((401, {}, 'unconfigured'), (429, {}, 'rate_limited'), (403, {'X-Rejection-Reason': 'RegisteredQuotaPerWeek'}, 'rate_limited')):
        failed_calls = []
        def denied(request):
            failed_calls.append(request.url.path)
            return httpx.Response(code, headers=headers)
        denied_adapter = NativeOPS(CONFIG, httpx.MockTransport(denied))
        denied_adapter.search_interval = 0
        for _ in range(2):
            try:
                await denied_adapter.search('tactile', 1)
            except SourceError as error:
                assert error.status == expected
            else:
                raise AssertionError('denied OPS request accepted')
        assert len(failed_calls) == 1, 'failed auth/quota must not retry or refresh'
    checks.append('missing configuration makes no request; 401/403 quota/429 stop without retry or refresh')

    def google_response(request):
        calls.append(('google', request.url.path))
        assert request.url.host == 'patents.google.com' and 'authorization' not in request.headers
        return httpx.Response(200, json=SEARCH) if request.url.path == '/xhr/query' else httpx.Response(200, content=HTML)
    def google_factory():
        return NativeGooglePatents(PublicPatentConfig(enabled=True), httpx.MockTransport(google_response))
    google = google_factory()
    google_rows = await google.search('tactile', 1)
    google_doc = await google.fetch(google_rows[0]['original_id'], 'tactile')
    assert google_doc['read_depth'] == 'claims' and 'CLAIM_SENTINEL' in google_doc['content']
    try:
        await google.fetch(PUBLICATION, 'unbound')
    except SourceError:
        pass
    else:
        raise AssertionError('unbound public patent fetch accepted')
    checks.append('existing public patent parser reused with exact search binding and actual numbered claim text')

    from testing_phase1_worker import Client, ctx
    from research_service.native_worker import execute
    class Model(Client):
        async def complete(self, model, prompt, search=False):
            assert not search, 'patent selection must not fall back to web'
            if 'Write a research report in ' in prompt:
                ctx['write_prompt'] = prompt
                return '# Tactile patent comparison\n[Patent](' + GOOGLE_URL + ')'
            return await super().complete(model, prompt, search)
    ctx.clear()
    ctx.update(mode='web_dynamic', prompts=[], searches=[], read_urls=[], successful_urls=[], arxiv=[], unhandled=[], events=[])
    calls.clear()
    result = await execute({'plan': {'query': 'Tactile sensor fixture investigation', 'outline': ['Comparison'], 'sources': ['google_patents', 'epo_ops']}, 'model': 'fixture-model'},
                           lambda name, **fields: ctx['events'].append({'event': name, **fields}), client_factory=Model,
                           google_patents_factory=google_factory, ops_factory=ops_factory)
    assert 'CLAIM_SENTINEL' in ctx['write_prompt'], 'actual GPTR writer did not consume patent claims'
    assert len(result['sources']) == 1, 'same publication should merge across official/public URLs'
    source = result['sources'][0]
    assert source['publication_number'] == PUBLICATION and source['read_depth'] == 'claims'
    assert {GOOGLE_URL, OPS_URL}.issubset(set(source['aliases']))
    assert source['family_id'] == '42' and {'platform': 'epo_ops', 'family_id': '42'} in source['family_references']
    started = [event for event in ctx['events'] if event['event'] == 'source_started']
    assert len(started) == len(calls), (started, calls)
    assert sum(event['operation'] == 'authorize' for event in started) == 1
    for secret in ('synthetic-consumer-key', 'synthetic-consumer-secret', 'synthetic-access-token'):
        assert secret not in json.dumps([result, ctx['events'], ctx['write_prompt']])
    checks.append('actual GPTR writer consumes claims; same publication merges aliases/family evidence and every HTTP including auth is counted')
    return checks


if __name__ == '__main__':
    attempts = []
    with deny_external_network(attempts), patch('asyncio.create_subprocess_exec', side_effect=AssertionError('subprocess forbidden')):
        checks = asyncio.run(verify())
    assert not attempts
    print(json.dumps({'scope': 'offline official/public patent adapters and real GPTR fake external boundaries; no live acceptance', 'passed': checks, 'network_attempts': attempts}, indent=2))

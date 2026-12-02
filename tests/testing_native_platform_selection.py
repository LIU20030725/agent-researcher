"""Offline regressions for confirmed native route selection and reuse."""
import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from offline_transport_guard import deny_external_network
from testing_phase1_worker import Client, Web, ctx
from research_service.native_drafts import CreateNativeDraft, NativeDrafts, UpdateNativeDraft
from research_service.native_platforms import platform_status
from research_service.native_research import NativePlan, NativeResearch, plan_hash
from research_service.native_worker import execute
from research_service.bilibili import SourceError
from research_service.storage import Store


WEB_URL = 'https://example.org/specification'
BILI_URL = 'https://www.bilibili.com/video/BV1Synthetic'
DOUYIN_URL = 'https://www.douyin.com/video/7123456789012345678'
POLICY_URL = 'https://www.gov.cn/policy/synthetic'
PLAN = {'query': 'Tactile sensor fixture investigation', 'outline': ['Overview']}


class FixtureModel(Client):
    async def complete(self, model, prompt, search=False):
        if search:
            ctx['searches'].append(prompt)
            urls = [BILI_URL, POLICY_URL, WEB_URL]
            return {'sources': [{'url': url, 'title': 'Tactile fixture', 'snippet': 'Candidate'} for url in urls]}
        if 'Write a research report in ' in prompt:
            ctx['write_prompt'] = prompt
            return '# Overview\n\n[Original evidence](' + WEB_URL + ')'
        return await super().complete(model, prompt, search)


def saved(url, platform, content, **fields):
    return {'url': url, 'platform': platform, 'title': 'Tactile sensor', 'content': content,
            'read_depth': 'page_text', **fields}


def context_request(inputs, *, source_urls=None, supplemental_queries=None):
    context = {'kind': 'continuation', 'inputs': [
        {'node_id': None, 'node_version': None, 'task_id': str(index) * 32, 'plan_id': None,
         'status': 'interrupted', 'sources': sources}
        for index, sources in enumerate(inputs, 1)
    ]}
    if source_urls is not None:
        context['retrieval'] = {'mode': 'reuse_first', 'source_urls': source_urls}
        if supplemental_queries is not None:
            context['retrieval']['supplemental_queries'] = supplemental_queries
    return {'research_context': context, 'context_hash': plan_hash(context)}


class PlatformSelection(unittest.TestCase):
    def test_explicit_empty_draft_is_distinct_from_omission(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = Store(str(Path(temporary) / 'test.sqlite'))
            try:
                drafts = NativeDrafts(NativeResearch(store))
                omitted = drafts.create(CreateNativeDraft(plan=PLAN))
                self.assertIn('sources', omitted['missing_fields'])
                explicit = drafts.update(omitted['draft_id'], UpdateNativeDraft(
                    actor='user', expected_version=1, patch={'sources': []}))
                self.assertEqual(explicit['plan']['sources'], [])
                self.assertTrue(explicit['ready'])
                self.assertIn('sources', explicit['manual_fields'])
                self.assertEqual(NativePlan.model_validate({**PLAN, 'sources': []}).sources, [])
            finally:
                store.db.close()

    def test_configuration_never_asserts_authentication(self):
        with patch('research_service.native_mediacrawler.configuration_status',
                   return_value={'status': 'unverified', 'capabilities': {}, 'request_accounting': 'fixture'}):
            inventory = platform_status(['web', 'bilibili', 'cnipa'])
        self.assertFalse(inventory['network_checked'])
        rows = {item['id']: item for item in inventory['platforms']}
        self.assertEqual(set(rows), {'web', 'bilibili', 'cnipa'})
        self.assertEqual(rows['web']['authorization_state'], 'not_required')
        self.assertEqual(rows['bilibili']['configuration_state'], 'ready')
        self.assertEqual(rows['bilibili']['authorization_state'], 'unverified')
        self.assertEqual(rows['cnipa']['configuration_state'], 'not_implemented')
        self.assertTrue(all(row['verified'] is False for row in rows.values()))

    def setUp(self):
        ctx.clear()
        ctx.update(mode='web_dynamic', prompts=[], searches=[], read_urls=[], successful_urls=[],
                   arxiv=[], unhandled=[], events=[])
        self.attempts = []

    def run_worker(self, sources, *, context=None, client=FixtureModel, web=Web, **factories):
        def record(name, **fields):
            ctx['events'].append({'event': name, **fields})

        with deny_external_network(self.attempts), patch(
                'asyncio.create_subprocess_exec', side_effect=AssertionError('external process prohibited')):
            try:
                return asyncio.run(execute({'plan': {**PLAN, 'sources': sources}, 'model': 'fixture', **(context or {})},
                                           record, client_factory=client, web_factory=web, **factories))
            finally:
                self.assertEqual(self.attempts, [])

    def test_explicit_empty_cannot_dispatch_or_reuse(self):
        def no_dispatch(*args, **kwargs):
            self.fail('An empty platform selection dispatched a model or source')

        with self.assertRaisesRegex(ValueError, 'selected_platforms_unavailable'):
            self.run_worker([], context=context_request([[saved(WEB_URL, 'web', 'Excluded evidence')]]),
                            client=no_dispatch, web=no_dispatch)
        self.assertFalse(any(event['event'] in ('source_started', 'model_started', 'source') for event in ctx['events']))

    def test_repeated_url_gets_one_accounted_retry_for_temporary_network_failure(self):
        read_attempts = []

        class IntermittentWeb(Web):
            async def fetch(self, url, query):
                read_attempts.append(url)
                if len(read_attempts) == 1:
                    raise SourceError('network_error', 'Temporary fixture network failure.')
                return await super().fetch(url, query)

        result = self.run_worker(['web'], web=IntermittentWeb)
        self.assertEqual(read_attempts, [WEB_URL, WEB_URL])
        self.assertEqual([source['url'] for source in result['sources']], [WEB_URL])
        self.assertEqual(sum(event['event'] == 'source_read_retry' for event in ctx['events']), 1)
        self.assertEqual(sum(event['event'] == 'source_started' and event.get('operation') == 'read'
                             for event in ctx['events']), 2)

    def test_general_web_ignores_named_unselected_domains_and_counts_hits(self):
        result = self.run_worker(['web'])
        self.assertEqual(set(ctx['read_urls']), {WEB_URL})
        self.assertEqual([item['url'] for item in result['sources']], [WEB_URL])
        outcomes = [item for item in ctx['events'] if item['event'] == 'search_completed']
        self.assertTrue(outcomes)
        self.assertTrue(all(item['candidate_count'] == 3 and item['count'] == 1 for item in outcomes))
        self.assertEqual(sum(item['adopted_count'] for item in outcomes), 1)
        excluded = {item['url'] for item in ctx['events'] if item['event'] == 'source_candidate_rejected'}
        self.assertEqual(excluded, {BILI_URL, POLICY_URL})

    def test_selected_douyin_automatically_searches_and_saves_search_card_excerpt(self):
        from research_service.native_douyin_browser import NativeDouyinBrowser

        async def runner(query, limit):
            self.assertTrue(query)
            return [
                {'url': DOUYIN_URL, 'desc': 'An author demonstrates a tactile sensor fixture.', 'author': 'Fixture author'},
                {'url': 'https://www.douyin.com.evil.example/video/7123456789012345678', 'desc': 'Invalid host'},
            ][:limit]

        class DouyinModel(FixtureModel):
            async def complete(self, model, prompt, search=False):
                if 'Write a research report in ' in prompt:
                    ctx['write_prompt'] = prompt
                    return '# Overview\n\n[Search card excerpt](' + DOUYIN_URL + ')'
                return await super().complete(model, prompt, search)

        def browser():
            return NativeDouyinBrowser(runner=runner)

        with patch('research_service.native_douyin_browser.opencli_command', return_value=('fixture',)), patch(
                'research_service.native_douyin_official.configuration_status', return_value={'status': 'unconfigured'}):
            self.run_worker(['web'], douyin_browser_factory=lambda: self.fail('Unselected Douyin opened the browser'))
            result = self.run_worker(['douyin'], client=DouyinModel, douyin_browser_factory=browser)

        self.assertEqual([source['url'] for source in result['sources']], [DOUYIN_URL])
        source = result['sources'][0]
        self.assertEqual(source['read_depth'], 'snippet')
        self.assertEqual(source['access_mode'], 'browser_search')
        self.assertFalse(source['video_content_read'])
        self.assertNotIn('Invalid host', ctx['write_prompt'])
        starts = [event for event in ctx['events'] if event['event'] == 'source_started' and event['platform'] == 'douyin']
        self.assertTrue(starts)
        self.assertTrue(all(event['operation'] == 'search' for event in starts))

    def test_out_of_scope_saved_body_cannot_shadow_in_scope_body(self):
        first = [
            saved(WEB_URL, 'github', 'UNSELECTED_BODY_SENTINEL'),
            saved(BILI_URL, 'web', 'MISLABELED_BODY_SENTINEL'),
        ]
        second = [saved(WEB_URL, 'web', 'Tactile SELECTED_BODY_SENTINEL',
                        observations=[{'platform': 'github', 'url': WEB_URL}])]
        result = self.run_worker(['web'], context=context_request([first, second]))
        self.assertEqual(ctx['read_urls'], [])
        self.assertIn('SELECTED_BODY_SENTINEL', ctx['write_prompt'])
        for marker in ('UNSELECTED_BODY_SENTINEL', 'MISLABELED_BODY_SENTINEL'):
            self.assertNotIn(marker, ctx['write_prompt'])
        self.assertEqual([item['url'] for item in result['sources']], [WEB_URL])
        self.assertEqual(result['sources'][0]['reused_from'][0]['task_id'], '2' * 32)
        self.assertNotIn('github', {item['platform'] for item in result['sources'][0]['observations']})

    def test_douyin_index_uses_exact_video_links_and_never_opens_a_browser(self):
        class IndexModel(FixtureModel):
            async def complete(self, model, prompt, search=False):
                if search:
                    ctx['searches'].append(prompt)
                    return {'sources': [
                        {'url': DOUYIN_URL + '?source=fixture', 'title': 'Video', 'snippet': ''},
                        {'url': DOUYIN_URL, 'title': 'Video', 'snippet': 'Indexed tactile sensor demonstration'},
                        {'url': 'https://www.douyin.com/video/invalid', 'title': 'Invalid', 'snippet': 'Off route'},
                        {'url': DOUYIN_URL.replace('douyin.com', 'douyin.com.example.com'), 'title': 'Imposter', 'snippet': 'Off site'},
                    ], 'provenance': 'codex_native_web_search_results'}
                if 'Write a research report in ' in prompt:
                    ctx['write_prompt'] = prompt
                    return '# Overview\n\n[Indexed video excerpt](' + DOUYIN_URL + ')'
                return await super().complete(model, prompt)

        def unavailable(*args, **kwargs):
            self.fail('Indexed video discovery must not open a browser, official client or watch page')

        result = self.run_worker(['douyin_index'], client=IndexModel, web=unavailable,
                                 douyin_browser_factory=unavailable, douyin_official_factory=unavailable)
        self.assertTrue(ctx['searches'])
        self.assertTrue(all('site:www.douyin.com/video' in prompt for prompt in ctx['searches']))
        self.assertEqual([source['url'] for source in result['sources']], [DOUYIN_URL])
        source = result['sources'][0]
        self.assertEqual(source['platform'], 'douyin_index')
        self.assertEqual(source['read_depth'], 'snippet')
        self.assertEqual(source['provenance'], 'douyin_public_web_index')
        self.assertEqual(source['extraction_backend'], 'codex_native_web_search_results')
        self.assertFalse(source['online_verified'])
        self.assertFalse(source['video_content_read'])
        self.assertNotIn('Off route', ctx['write_prompt'])

    def test_scoped_route_does_not_relabel_general_web_cache(self):
        result = self.run_worker(['web', 'gov_cn'])
        self.assertEqual(ctx['read_urls'].count(POLICY_URL), 2)
        policy = next(source for source in result['sources'] if source['url'] == POLICY_URL)
        self.assertEqual({entry['platform'] for entry in policy['observations']}, {'web', 'gov_cn'})
        scoped_outcomes = [item for item in ctx['events'] if item['event'] == 'search_completed'
                           and item['platform'] == 'gov_cn']
        self.assertTrue(scoped_outcomes)
        self.assertEqual(scoped_outcomes[0]['reused_count'], 0)
        self.assertEqual(scoped_outcomes[0]['adopted_count'], 0)

    def test_supplemental_web_search_cannot_include_other_selected_channel(self):
        source = saved(WEB_URL, 'web', 'Tactile original evidence')
        request = context_request([[source]], source_urls=[WEB_URL],
                                  supplemental_queries=[{'platform': 'web', 'query': 'Tactile sensor evidence'}])
        result = self.run_worker(['web', 'gov_cn'], context=request)
        self.assertEqual(ctx['read_urls'], [])
        self.assertEqual([item['url'] for item in result['sources']], [WEB_URL])
        scopes = [item for item in ctx['events'] if item['event'] == 'search_completed']
        self.assertEqual([item['platform'] for item in scopes], ['web'])
        self.assertEqual(scopes[0]['candidate_count'], 3)
        self.assertEqual(scopes[0]['reused_count'], 1)
        self.assertEqual(scopes[0]['scope_rejected_count'], 2)

    def test_unselected_platform_operator_does_not_trigger_web_discovery(self):
        source = saved(WEB_URL, 'web', 'Tactile original evidence')
        request = context_request([[source]], source_urls=[WEB_URL], supplemental_queries=[
            {'platform': 'web', 'query': 'site:bilibili.com tactile sensor'},
        ])
        self.run_worker(['web'], context=request)
        self.assertEqual(ctx['searches'], [])
        self.assertTrue(any(event['event'] == 'source_skipped'
                            and event['reason'] == 'outside_confirmed_platform_scope' for event in ctx['events']))

    def test_explicit_reuse_cannot_override_platform_scope(self):
        def no_dispatch(*args, **kwargs):
            self.fail('An incompatible saved selection dispatched a model or source')

        with self.assertRaisesRegex(ValueError, 'continuation_retrieval_invalid'):
            self.run_worker(['web'], context=context_request([[saved(BILI_URL, 'bilibili', 'Post')]], source_urls=[BILI_URL]),
                            client=no_dispatch, web=no_dispatch)


if __name__ == '__main__':
    unittest.main()

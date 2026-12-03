"""Offline integration of Codex leaf model routing through the native worker."""
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from offline_transport_guard import deny_external_network
from research_service.codex_bridge import CodexError
from research_service.native_codex import NativeCodex
from research_service.native_worker import execute
from testing_phase1_worker import Client, Web, ctx, long_fixture_report


WRITER, LOOKUP, COMPARE = 'writer', 'lookup', 'compare'
PLAN = {'query': 'Tactile sensor study', 'outline': ['Evidence', 'Methods'], 'sources': ['web'],
        'report_type': 'deep', 'language': 'chinese', 'include_visuals': False}


class RoutingFixture(Client):
    async def rpc(self, method, params):
        assert method == 'model/list'
        ctx['discovery_calls'] += 1
        return {'data': [{'id': WRITER}, {'id': LOOKUP, 'description': 'Fast lookup'},
                         {'id': COMPARE, 'description': 'Compare technical sources'}]}

    async def complete(self, model, prompt, search=False):
        ctx['route_turns'].append((model, prompt, search))
        if prompt.startswith('Plan deep evidence follow-ups') and ctx['followup_responses']:
            return ctx['followup_responses'].pop(0)
        if prompt.startswith('Assign an available model'):
            return json.dumps({'assignments': [
                {'leaf': 1, 'model': ctx.get('invalid_choice', LOOKUP), 'reason': 'Direct evidence lookup'},
                {'leaf': 2, 'model': COMPARE, 'reason': 'Compare source methods'},
            ]})
        if 'Write a research report in ' in prompt:
            return long_fixture_report(PLAN['outline'], ctx['successful_urls'][0])
        return await super().complete(model, prompt, search)


class RoutingChecks(unittest.IsolatedAsyncioTestCase):
    async def run_case(self, models=None, *, invalid_choice=None, followup_responses=()):
        ctx.clear()
        ctx.update(mode='deep', prompts=[], searches=[], read_urls=[], successful_urls=[], arxiv=[],
                   unhandled=[], events=[], route_turns=[], discovery_calls=0, followup_responses=list(followup_responses))
        if invalid_choice:
            ctx['invalid_choice'] = invalid_choice
        request = {'model': WRITER, 'plan': PLAN}
        if models:
            request['leaf_models'] = models
        attempted_network = []
        with deny_external_network(attempted_network), patch('asyncio.create_subprocess_exec', side_effect=AssertionError('process prohibited')):
            try:
                return await execute(request, lambda name, **fields: ctx['events'].append({'event': name, **fields}),
                                     client_factory=RoutingFixture, web_factory=Web)
            finally:
                self.assertEqual(attempted_network, [])

    async def test_routes_leaf_models_and_keeps_one_writer(self):
        await self.run_case([LOOKUP, COMPARE])
        self.assertEqual(ctx['discovery_calls'], 1)
        assignments = [item for item in ctx['events'] if item['event'] == 'leaf_model_assigned']
        self.assertEqual([(item['question'], item['model'], item['reason']) for item in assignments],
                         [('Evidence', LOOKUP, 'Direct evidence lookup'), ('Methods', COMPARE, 'Compare source methods')])
        self.assertEqual(len({item['branch_id'] for item in assignments}), 2)
        self.assertTrue(any(model == LOOKUP and not search for model, _, search in ctx['route_turns']))
        self.assertTrue(any(model == COMPARE and not search for model, _, search in ctx['route_turns']))
        self.assertEqual([model for model, prompt, _ in ctx['route_turns'] if 'Write a research report in ' in prompt], [WRITER])
        self.assertTrue(next(event for event in ctx['events'] if event['event'] == 'report')['quality']['prose_length']['met'])

    async def test_model_lock_skips_routing_turn_and_inventory(self):
        await self.run_case()
        self.assertEqual(ctx['discovery_calls'], 0)
        self.assertEqual({model for model, _, _ in ctx['route_turns']}, {WRITER})
        self.assertFalse(any(item['event'] == 'leaf_model_assigned' for item in ctx['events']))

    async def test_unavailable_model_stops_before_model_or_retrieval(self):
        with self.assertRaisesRegex(ValueError, 'native_model_unavailable'):
            await self.run_case([LOOKUP, 'unlisted'])
        self.assertEqual(ctx['route_turns'], [])
        self.assertEqual(ctx['searches'], [])
        blocked = next(item for item in ctx['events'] if item['event'] == 'leaf_model_routing_rejected')
        self.assertEqual(blocked['models'], ['unlisted'])

    async def test_planner_cannot_expand_pool(self):
        with self.assertRaisesRegex(ValueError, 'native_model_routing_invalid'):
            await self.run_case([LOOKUP, COMPARE], invalid_choice='unlisted')
        self.assertEqual(len(ctx['route_turns']), 1)
        self.assertEqual(ctx['searches'], [])

    async def test_transport_rejects_server_model_substitution(self):
        events, methods = [], []
        client = NativeCodex(event=lambda name, **fields: events.append({'event': name, **fields}))
        client.directory = SimpleNamespace(name='fixture-directory')
        client.enforce_model_selection = True

        async def rpc(method, params):
            methods.append((method, params))
            return {'config': {}} if method == 'config/read' else {'model': COMPARE}

        with patch.object(client, 'rpc', rpc), self.assertRaisesRegex(CodexError, 'native_model_unavailable'):
            await client._turn(LOOKUP, 'fixture', False)
        self.assertEqual([name for name, _ in methods], ['config/read', 'thread/start'])
        self.assertIs(methods[1][1]['allowProviderModelFallback'], False)
        self.assertEqual(events, [{'event': 'leaf_model_routing_rejected', 'model': LOOKUP, 'actual_model': COMPARE,
                                   'reason_code': 'native_model_unavailable'}])

    async def test_invalid_followup_plan_is_repaired_once_before_search(self):
        await self.run_case([LOOKUP, COMPARE], followup_responses=[
            '{"followups":[{"leaf":1,"query":"new source","evidence_url":"https://example.org/wrong"}]}'
        ])
        events = [event['event'] for event in ctx['events']]
        self.assertEqual(events.count('leaf_followup_plan_retry'), 1)
        self.assertNotIn('leaf_followup_plan_unusable', events)
        self.assertLess(events.index('leaf_followup_plan_retry'), events.index('leaf_followup_completed'))
        self.assertLess(events.index('leaf_followup_completed'), events.index('gptr_write_started'))

    async def test_two_unusable_plans_mark_report_for_review_without_unconfirmed_search(self):
        await self.run_case(followup_responses=['malformed JSON', '{"followups":[{"leaf":1,"query":"Tactile sensor fixture alpha","evidence_url":"https://example.org/source-1"}]}'])
        plans = [prompt for _, prompt, _ in ctx['route_turns'] if prompt.startswith('Plan deep evidence follow-ups')]
        self.assertEqual(len(plans), 2)
        writer = next(prompt for _, prompt, _ in ctx['route_turns'] if 'Write a research report in ' in prompt)
        self.assertIn('The supplementary evidence pass could not be planned', writer)
        self.assertFalse(any(event['event'] == 'leaf_followup_completed' for event in ctx['events']))
        quality = next(event for event in ctx['events'] if event['event'] == 'report')['quality']
        self.assertEqual(quality['status'], 'needs_revision')
        self.assertIn('report_deep_followup_incomplete', quality['issues'])

    async def test_explicitly_empty_followup_plan_needs_no_retry(self):
        await self.run_case(followup_responses=['{"followups":[]}'])
        events = {event['event']: event for event in ctx['events']}
        self.assertEqual(events['leaf_followup_planned']['query_count'], 0)
        self.assertNotIn('leaf_followup_plan_retry', events)
        self.assertNotIn('report_deep_followup_incomplete', events['report']['quality']['issues'])

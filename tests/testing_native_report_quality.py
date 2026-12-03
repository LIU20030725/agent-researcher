"""Report quality regressions with the real Native worker and offline fixtures."""
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from offline_transport_guard import deny_external_network
from research_service.native_report_citations import citation_reference, resolve_report_citations
from research_service.native_report_quality import assess_report_quality
from research_service.native_research import plan_hash
from testing_phase1_worker import Client, Web, ctx, execute, long_fixture_report


SOURCE = 'https://example.org/spec'
ALIAS = 'https://example.org/spec-revision'
APPENDIX_ONLY = 'https://example.org/appendix'
RETAINED = {SOURCE: {'aliases': [ALIAS]}, APPENDIX_ONLY: {}}
OUTLINE = {'language': 'chinese', 'outline': ['可比条件', '建议'], 'outline_tree': [
    {'title': '可比条件', 'children': [{'title': '测量条件'}]}, {'title': '建议'}]}
LEAD = f'''# 选型

- **判断** 当前配置优先考虑甲，乙可作为备选。[1]({ALIAS})
- **适用条件或缺口** 两者只有额定工况可比。
- **下一步** 用目标工况复测，以确认甲能否维持额定负载。
'''
BODY = '''
## 可比条件

### 测量条件

记录使用标称负载，未测峰值负载。

## 建议

采购前记录备选的交期。
'''


class ReportQualityChecks(unittest.TestCase):
    def test_saved_citation_preserves_original_url_punctuation(self):
        original = 'https://example.org/spec_(revision)?v=1&variant=A&copy;'
        reference = citation_reference(original)
        report, blocker = resolve_report_citations(LEAD.replace(ALIAS, reference) + BODY, {original: {}})
        self.assertIsNone(blocker)
        self.assertNotIn(reference, report)
        quality, blocker = assess_report_quality(report, OUTLINE, {original: {}})
        self.assertIsNone(blocker)
        self.assertEqual(quality['cited_source_urls'], [original])

    def test_saved_citation_inside_code_is_rejected(self):
        reference = citation_reference(SOURCE)
        report = f'# Evidence\n\n`[Source]({reference})`'
        unchanged, blocker = resolve_report_citations(report, {SOURCE: {}})
        self.assertEqual(unchanged, report)
        self.assertEqual(blocker, 'report_unknown_source_citations')

    def test_saved_citation_and_legacy_alias_share_the_same_source(self):
        report = f'[Saved record]({citation_reference(SOURCE)}) [Previous link]({ALIAS})'
        resolved, blocker = resolve_report_citations(report, RETAINED)
        self.assertIsNone(blocker)
        self.assertEqual(resolved, f'[Saved record]({SOURCE}) [Previous link]({ALIAS})')

    def test_confirmation_with_table_requirement_needs_review_when_table_is_missing(self):
        plan = {**OUTLINE, 'purpose': '使用有来源的表格呈现选型比较'}
        quality, blocker = assess_report_quality(LEAD + BODY, plan, RETAINED)
        self.assertIsNone(blocker)
        self.assertIn('report_requested_table_missing', quality['issues'])
        table = f'\n\n| 选项 | 证据 |\n| --- | --- |\n| 型号甲 | [原文]({SOURCE}) |\n'
        quality, _ = assess_report_quality(LEAD + BODY + '\n## 参考文献\n' + table, plan, RETAINED)
        self.assertIn('report_requested_table_missing', quality['issues'])
        quality, _ = assess_report_quality(LEAD + BODY + table, plan, RETAINED)
        self.assertNotIn('report_requested_table_missing', quality['issues'])

    def test_procurement_brief_exact_outline_and_alias(self):
        report = LEAD + BODY + f'\n## 参考文献\n\n[附录]({APPENDIX_ONLY})\n'
        quality, blocker = assess_report_quality(report, OUTLINE, RETAINED)
        self.assertIsNone(blocker)
        self.assertEqual(quality, {'status': 'checked', 'issues': [], 'warnings': [], 'cited_source_urls': [SOURCE]})
        misplaced = report.replace('### 测量条件', '## 补充材料\n\n### 测量条件')
        quality, blocker = assess_report_quality(misplaced, OUTLINE, RETAINED)
        self.assertIsNone(blocker)
        self.assertEqual(quality['status'], 'needs_revision')
        self.assertIn('report_confirmed_outline_mismatch', quality['issues'])

    def test_technical_topic_table_and_repetition_diagnostics(self):
        repeated = '在固定温度的同一次实验中，样本条件和处理步骤均在技术记录中说明，正式比较需采用原记录中的同一组基线。' * 4
        row_cite = f'[原表]({SOURCE})'
        table = f'''| 样本 | 工况 | 结果 | 结果 |
| --- | --- | --- | --- |
| 样本甲 | 20 °C | 5 mm {row_cite} | 实测 |
| 样本甲 | 20 °C | 7 mm {row_cite} | 实测 |
'''
        report = LEAD + f'\n## 可比条件\n\n### 测量条件\n\n{repeated}\n\n{table}\n## 建议\n\n{repeated}\n\n' + (row_cite + ' ') * 5
        quality, blocker = assess_report_quality(report, OUTLINE, RETAINED)
        self.assertIsNone(blocker)
        self.assertEqual(quality['warnings'], ['report_dense_citations', 'report_duplicate_table_columns',
                                               'report_possible_table_conflict', 'report_repeated_passage'])
        for explained in (report.replace('| 实测 |\n', '| 有分歧 |\n'), report.replace('20 °C | 7 mm', '30 °C | 7 mm')):
            result, _ = assess_report_quality(explained, OUTLINE, RETAINED)
            self.assertNotIn('report_possible_table_conflict', result['warnings'])

    def test_sparse_technical_evidence_is_eligible_for_partial_delivery(self):
        report = f'''# Open question

- **Partial answer** The abstract documents a qualitative change [1][ref].
- **Conditions or gaps** The effect size in a larger sample is unknown.
- **Next step** Obtain the methods and results to check sample size and uncertainty.

## Evidence

The result is limited to this experiment [1][ref].

[ref]: {ALIAS}
'''
        quality, blocker = assess_report_quality(report, {'outline': ['Evidence'], 'language': 'english'}, RETAINED)
        self.assertIsNone(blocker)
        self.assertEqual(quality['status'], 'partial')
        self.assertEqual(quality['cited_source_urls'], [SOURCE])

    def test_reference_only_image_only_and_code_only_are_not_inline_citations(self):
        for extra in (f'![图]({SOURCE})', f'```markdown\n[代码]({SOURCE})\n```', f'`[代码]({SOURCE})`', f'### [标题]({SOURCE})'):
            with self.subTest(extra=extra):
                report = LEAD.replace(f'[1]({ALIAS})', '') + BODY + f'\n{extra}\n\n## 参考文献\n\n[附录]({SOURCE})\n'
                quality, blocker = assess_report_quality(report, OUTLINE, RETAINED)
                self.assertEqual(blocker, 'report_missing_source_citations')
                self.assertEqual(quality['cited_source_urls'], [])

    def test_existing_markdown_shape_keeps_compatibility_with_diagnostics(self):
        old_shape = f'# 选型\n\n## 可比条件\n\n报告正文 [依据]({SOURCE})\n'
        quality, blocker = assess_report_quality(old_shape, OUTLINE, RETAINED)
        self.assertIsNone(blocker)
        self.assertEqual(quality['status'], 'needs_revision')
        self.assertIn('report_opening_answer_missing_or_incomplete', quality['issues'])

    def test_confirmed_comparison_flags_a_different_question_even_with_citations(self):
        plan = {**OUTLINE, 'query': '中小制造企业设备状态监测：边缘自建与云托管怎么选？',
                'hard_conditions': ['给出成本口径', '说明数据合规']}
        report = LEAD.replace('当前配置优先考虑甲，乙可作为备选。', '先做小范围试点，正式推广可等待复盘。') + BODY
        report += f'\n## 参考文献\n\n边缘自建与云托管的成本口径及数据合规 [附录]({APPENDIX_ONLY})\n'
        quality, blocker = assess_report_quality(report, plan, RETAINED)
        self.assertIsNone(blocker)
        self.assertEqual(quality['status'], 'needs_revision')
        self.assertEqual(quality['issues'], ['report_confirmed_requirements_need_review'])
        self.assertEqual([row['status'] for row in quality['requirement_coverage']], ['unsupported'] * 3)
        self.assertTrue(all(not row['locations'] for row in quality['requirement_coverage']))

        addressed = report.replace('记录使用标称负载，未测峰值负载。',
                                   f'边缘自建只需内部网络，云托管需要稳定的上行网络。[实测条件]({ALIAS})')
        quality, _ = assess_report_quality(addressed, plan, RETAINED)
        question = quality['requirement_coverage'][0]
        self.assertEqual(question['status'], 'addressed')
        self.assertEqual(question['locations'][0]['heading'], '测量条件')
        self.assertEqual(question['locations'][0]['heading_index'], 2)
        self.assertEqual(question['locations'][0]['source_urls'], [SOURCE])

    def test_procurement_distinguishes_cited_answer_uncited_answer_and_gap(self):
        plan = {**OUTLINE,
                'query': '为工厂预测性维护选型：对比两套监测方案的上线成本、告警覆盖率与长期运维投入，给出试点验证门槛和采购决策建议。',
                'hard_conditions': ['给出12个月运维总成本', '明确告警覆盖率统计口径', '给出试点通过、扩大或放弃的量化阈值']}
        comparison = f'''| 口径 | 结果 | 原文 |
| --- | --- | --- |
| 12 个月运维总成本 | 人工、订阅与备件合计 4200 元 | [成本表]({ALIAS}) |
'''
        article = LEAD + BODY + '\n' + comparison + '\n告警覆盖率统计口径按所有故障中正确告警的占比。\n\n试点通过、扩大或放弃的量化阈值资料不足。\n'
        quality, blocker = assess_report_quality(article, plan, RETAINED)
        self.assertIsNone(blocker)
        self.assertEqual(quality['status'], 'needs_revision')
        records = {row['text']: row for row in quality['requirement_coverage']}
        self.assertEqual(records['上线成本']['status'], 'unsupported')
        self.assertEqual(records['给出12个月运维总成本']['status'], 'addressed')
        self.assertEqual(records['给出12个月运维总成本']['locations'][0]['source_urls'], [SOURCE])
        self.assertEqual(records['明确告警覆盖率统计口径']['status'], 'partial')
        self.assertEqual(records['给出试点通过、扩大或放弃的量化阈值']['status'], 'unsupported')
        self.assertEqual(records['给出试点通过、扩大或放弃的量化阈值']['reason'], 'gap_or_mention_only')

        article = article.replace('试点通过、扩大或放弃的量化阈值资料不足。',
                                  f'告警正确率达到 90% 时试点通过，95% 时扩大，低于 80% 则放弃。[试点记录]({SOURCE})')
        quality, _ = assess_report_quality(article, plan, RETAINED)
        self.assertEqual(quality['requirement_coverage'][-1]['status'], 'addressed')


class NativeWorkerReportQualityChecks(unittest.IsolatedAsyncioTestCase):
    async def _run_worker(self, mode, model, **request_fields):
        ctx.clear()
        ctx.update(mode=mode, prompts=[], searches=[], read_urls=[], successful_urls=[], arxiv=[], unhandled=[], events=[])
        request = {'plan': {'query': '选择适合额定工况的型号', 'outline': ['比较结果'], 'sources': ['web'],
                            'language': 'chinese', 'report_type': 'detailed_report' if mode == 'detailed' else 'research_report'},
                   'model': 'fixture-model'}
        request.update(request_fields)
        attempts = []
        with deny_external_network(attempts), patch('asyncio.create_subprocess_exec', side_effect=AssertionError('process prohibited')):
            try:
                return await execute(request, lambda name, **fields: ctx['events'].append({'event': name, **fields}),
                                     client_factory=model, web_factory=Web)
            finally:
                self.assertEqual(attempts, [])

    async def test_standard_report_has_usable_opening_and_confirmed_chapter(self):
        class StandardWriter(Client):
            async def complete(self, model, prompt, search=False):
                if not search and 'Write a research report in ' in prompt:
                    reference = re.search(r'(research-source:[a-f0-9]{16})', prompt)
                    if reference is None:
                        raise AssertionError('writer did not receive a source citation reference')
                    return LEAD.replace(ALIAS, reference[1]) + '\n## 比较结果\n\n保留同工况结果。\n'
                return await super().complete(model, prompt, search)

        result = await self._run_worker('web_dynamic', StandardWriter)
        report_event = next(event for event in ctx['events'] if event['event'] == 'report')
        self.assertEqual(report_event['markdown'], result['report'])
        self.assertNotIn('research-source:', result['report'])
        self.assertEqual(report_event['quality']['status'], 'checked')
        self.assertEqual(report_event['quality']['cited_source_urls'], [ctx['successful_urls'][0]])

    async def test_standard_checks_block_missing_answer_and_unknown_source(self):
        for defect, expected in (('missing_answer', 'report_missing_core_answer'), ('unknown_url', 'report_unknown_source_citations')):
            with self.subTest(defect=defect):
                class DefectiveWriter(Client):
                    async def complete(self, model, prompt, search=False):
                        if not search and 'Write a research report in ' in prompt:
                            if '**暂定判断**' not in prompt or '比较结果' not in prompt:
                                raise AssertionError('writer did not receive the brief and confirmed outline')
                            article = LEAD + '\n## 比较结果\n\n同工况下有有效证据。\n'
                            if defect == 'missing_answer':
                                article = article.replace('当前配置优先考虑甲，乙可作为备选。', '待定')
                            known = ctx['successful_urls'][0]
                            if defect == 'unknown_url':
                                article += f'\n[有效来源]({known})\n'
                            return article.replace(ALIAS, known if defect != 'unknown_url' else ALIAS)
                        return await super().complete(model, prompt, search)

                with self.assertRaisesRegex(ValueError, expected):
                    await self._run_worker('web_dynamic', DefectiveWriter)
                self.assertFalse(any(event['event'] == 'report' for event in ctx['events']))
                self.assertTrue(any(event['event'] == 'report_quality_rejected' and event['reason_code'] == expected for event in ctx['events']))

    async def test_reuse_only_delivers_partial_report_in_one_model_turn(self):
        calls = []
        source = {'url': SOURCE, 'title': 'Original experiment abstract', 'platform': 'web', 'read_depth': 'abstract',
                  'content': 'ORIGINAL_ABSTRACT_SENTINEL: a qualitative result in a single experiment.'}
        context = {'kind': 'redo', 'retrieval': {'mode': 'reuse_first', 'source_urls': [SOURCE], 'supplemental_queries': []},
                   'inputs': [{'node_id': 'n', 'node_version': 1, 'task_id': 'previous', 'plan_id': 'p',
                               'report': '', 'sources': [source], 'status': 'completed'}]}

        class PartialWriter(Client):
            async def complete(self, model, prompt, search=False):
                calls.append(search)
                if search or 'ORIGINAL_ABSTRACT_SENTINEL' not in prompt or '**Partial answer**' not in prompt:
                    raise AssertionError('reuse-only writer did not receive original evidence and brief contract')
                reference = re.search(r'(research-source:[a-f0-9]{16})', prompt)
                if reference is None:
                    raise AssertionError('the selected source lacks a citation reference')
                return f'''# Open question

- **Partial answer** The abstract supports a qualitative change [1]({reference[1]}).
- **Conditions or gaps** The result is limited to one experiment.
- **Next step** Obtain the original methods to verify sample size and conditions.

## Evidence

The experiment gives a qualitative result [1]({SOURCE}).
'''

        plan = {'query': 'What is known about a sparsely studied process?', 'outline': ['Evidence'],
                'sources': ['web'], 'report_type': 'deep', 'language': 'english'}
        await self._run_worker('web_dynamic', PartialWriter, plan=plan, research_context=context, context_hash=plan_hash(context))
        self.assertEqual(calls, [False])
        self.assertFalse(any(event['event'] == 'source_started' for event in ctx['events']))
        report_event = next(event for event in ctx['events'] if event['event'] == 'report')
        self.assertEqual(report_event['quality']['status'], 'partial')
        self.assertEqual(report_event['quality']['cited_source_urls'], [SOURCE])

    async def test_reuse_only_rejects_reference_outside_selected_evidence(self):
        from hashlib import sha256

        unrelated = 'https://example.org/not-selected'
        source = {'url': SOURCE, 'title': 'Selected abstract', 'platform': 'web', 'read_depth': 'abstract',
                  'content': 'The original saved experiment documents a qualitative change.'}
        context = {'kind': 'redo', 'retrieval': {'mode': 'reuse_first', 'source_urls': [SOURCE], 'supplemental_queries': []},
                   'inputs': [{'node_id': 'n', 'node_version': 1, 'task_id': 'previous', 'plan_id': 'p',
                               'report': '', 'sources': [source, {**source, 'url': unrelated}], 'status': 'completed'}]}
        unknown = 'research-source:' + sha256(unrelated.encode()).hexdigest()[:16]

        class OutOfScopeWriter(Client):
            async def complete(self, model, prompt, search=False):
                if search or unknown in prompt:
                    raise AssertionError('the out-of-scope source was supplied to the writer')
                return f'# Evidence\n\n[Available record]({SOURCE}) [Excluded record]({unknown})'

        with self.assertRaisesRegex(ValueError, 'report_unknown_source_citations'):
            await self._run_worker('web_dynamic', OutOfScopeWriter, research_context=context, context_hash=plan_hash(context))
        self.assertFalse(any(event['event'] == 'report' for event in ctx['events']))

    async def test_detailed_writes_one_report_after_leaf_evidence_collection(self):
        writes = []

        class DetailedWriter(Client):
            async def complete(self, model, prompt, search=False):
                if not search and 'Write a research report in ' in prompt:
                    writes.append(prompt)
                    source = citation_reference(ctx['successful_urls'][0])
                    assert source in prompt and '**适用条件或缺口**' in prompt and 'Evidence for leaf 1' in prompt
                    body = long_fixture_report(['比较结果'], source).split('\n## 比较结果', 1)[1]
                    return LEAD.replace(ALIAS, source) + '\n## 比较结果' + body
                return await super().complete(model, prompt, search)

        result = await self._run_worker('detailed', DetailedWriter)
        self.assertEqual(len(writes), 1)
        self.assertNotIn('research-source:', result['report'])
        report_event = next(event for event in ctx['events'] if event['event'] == 'report')
        self.assertEqual(report_event['quality']['status'], 'checked')
        self.assertTrue(report_event['quality']['prose_length']['met'])
        self.assertTrue(any(event.get('origin') == 'native_outline_leaf' for event in ctx['events']))
        self.assertFalse(any(event['event'] == 'research_branch_fragment' for event in ctx['events']))

    async def test_short_detailed_report_keeps_a_cited_fragment_after_one_revision(self):
        attempts = []

        class ShortWriter(Client):
            async def complete(self, model, prompt, search=False):
                if not search and ('Write a research report in ' in prompt or 'Revise the draft' in prompt):
                    attempts.append(prompt)
                    return LEAD.replace(ALIAS, citation_reference(ctx['successful_urls'][0])) + '\n## 比较结果\n\n资料仅覆盖额定工况。'
                return await super().complete(model, prompt, search)

        with self.assertRaisesRegex(ValueError, 'report_prose_length_below_minimum'):
            await self._run_worker('detailed', ShortWriter)
        self.assertEqual(len(attempts), 2)
        self.assertFalse(any(event['event'] == 'report' for event in ctx['events']))
        fragment = next(event for event in ctx['events'] if event['event'] == 'research_branch_fragment')
        self.assertFalse(fragment['final_report'])
        self.assertIn(ctx['successful_urls'][0], fragment['markdown'])


if __name__ == '__main__':
    unittest.main(verbosity=2)

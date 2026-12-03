"""Execution identities for one report; never inferred from text equality."""
import asyncio
from contextlib import contextmanager
from contextvars import ContextVar
import json
from uuid import uuid4

from .native_report_length import ProseLength


def outline_leaves(plan):
    def visit(nodes, parent=()):
        for node in nodes:
            path = (*parent, node['title'])
            if node.get('children'):
                yield from visit(node['children'], path)
            elif not ProseLength.supplement(path):
                yield path

    return list(visit(plan.get('outline_tree') or [{'title': title} for title in plan['outline']]))


def followup_queries(text, leaf_evidence, used_terms):
    try:
        rows = json.loads(text).get('followups')
    except (AttributeError, ValueError, TypeError):
        return None
    if not isinstance(rows, list) or len(rows) > len(leaf_evidence):
        return None
    selected = {}
    for row in rows:
        if not isinstance(row, dict):
            return None
        position, query, original = row.get('leaf'), row.get('query'), row.get('evidence_url')
        if (type(position) is not int or position not in leaf_evidence or position in selected
                or not isinstance(query, str) or not query.strip() or len(query) > 240 or '\n' in query
                or ' '.join(query.casefold().split()) in used_terms
                or (original is None and leaf_evidence[position])
                or (original is not None and (not isinstance(original, str) or original not in leaf_evidence[position]))):
            return None
        selected[position] = query.strip()
    return selected


class ReportBranches:
    def __init__(self, emit):
        self.emit = emit
        self.current = ContextVar('native_report_branch', default=None)
        self.origins = {}
        self.in_deep_iteration = ContextVar('native_deep_iteration', default=False)

    def add(self, question, origin):
        branch = 'b_' + uuid4().hex
        self.origins[branch] = origin
        self.emit('research_branch_added', branch_id=branch,
                  parent_branch_id=self.current.get(), question=question, origin=origin)
        return branch

    @contextmanager
    def scope(self, branch):
        token = self.current.set(branch)
        try:
            yield
        finally:
            self.current.reset(token)

    def event(self, name, **fields):
        branch = self.current.get()
        if (branch and self.origins.get(branch) == 'root' and name == 'source_started'
                and fields.get('operation') == 'search'):
            self.emit('research_branch_progress', branch_id=branch, phase='searching')
        if branch and self.origins.get(branch) != 'root' and 'branch_id' not in fields:
            fields['branch_id'] = branch
        self.emit(name, **fields)

    def progress(self, phase):
        if self.current.get():
            self.event('research_branch_progress', branch_id=self.current.get(), phase=phase)

    async def run_leaves(self, leaves, parallelism, collect, *, phase='searching'):
        slots = asyncio.Queue()
        for slot in range(parallelism):
            slots.put_nowait(slot)

        async def run(slot_branch, leaf):
            with self.scope(slot_branch):
                try:
                    slot = await slots.get()
                    try:
                        self.progress(phase)
                        result = await collect(leaf, slot)
                    finally:
                        slots.put_nowait(slot)
                    self.progress('completed' if result else 'no_evidence')
                    return result
                except asyncio.CancelledError:
                    self.progress('cancelled')
                    raise
                except Exception:
                    self.progress('failed')
                    raise

        tasks = [asyncio.create_task(run(branch_id, leaf)) for branch_id, leaf in leaves]
        try:
            return await asyncio.gather(*tasks)
        except BaseException:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise

    def detailed_type(self, base, on_fragment=None):
        branches = self
        class TracedDetailed(base):
            async def _get_all_subtopics(self):
                topics = await super()._get_all_subtopics()
                for topic in topics:
                    topic['_native_branch_id'] = branches.add(topic['task'], 'gptr_detailed_subtopic')
                return topics

            async def _research_subtopic(self, subtopic):
                with branches.scope(subtopic['_native_branch_id']):
                    branches.progress('searching')
                    result = await super()._research_subtopic(subtopic)
                    branches.progress('organizing')
                    return result

            async def _write_subtopic_report(self, subtopic, *args, **kwargs):
                with branches.scope(subtopic['_native_branch_id']):
                    branches.progress('writing')
                    result = await super()._write_subtopic_report(subtopic, *args, **kwargs)
                    if on_fragment is not None and isinstance(result, dict):
                        on_fragment(subtopic, result.get('report'))
                    branches.progress('completed')
                    return result
        return TracedDetailed

    def deep_method(self, original):
        branches = self
        async def traced(skill, query, *args, **kwargs):
            # GPTR iteration query is often a composite prompt, not a new question.
            # Mark only the execution context; concrete researchers get identities.
            token = branches.in_deep_iteration.set(True)
            try:
                return await original(skill, query, *args, **kwargs)
            finally:
                branches.in_deep_iteration.reset(token)
        return traced

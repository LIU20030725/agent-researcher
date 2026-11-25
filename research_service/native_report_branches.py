"""Execution identities for one report; never inferred from headings or text equality."""
from contextlib import contextmanager
from contextvars import ContextVar
from uuid import uuid4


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

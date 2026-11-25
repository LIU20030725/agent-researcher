import asyncio
import unittest
from research_service.native_report_branches import ReportBranches


class BranchChecks(unittest.IsolatedAsyncioTestCase):
    async def test_concurrent_real_identity_and_thread_context(self):
        events=[]
        branches=ReportBranches(lambda name, **fields:events.append(dict(event=name,**fields)))
        class Detailed:
            async def _get_all_subtopics(self):return [{'task':'Same question'},{'task':'Same question'}]
            async def _research_subtopic(self, topic):
                await asyncio.sleep(0)
                await asyncio.to_thread(branches.event,'source_started',query=topic['task'])
                return topic
            async def _write_subtopic_report(self, topic):return {'report':'UNCHECKED_BODY'}
        root=branches.add('User question','root')
        with branches.scope(root):
            runner=branches.detailed_type(Detailed)()
            topics=await runner._get_all_subtopics()
            await asyncio.gather(*(runner._research_subtopic(t) for t in topics))
            for topic in topics:await runner._write_subtopic_report(topic)
            branches.event('model_started')
        self.assertIsNone(branches.current.get())
        ids={t['_native_branch_id'] for t in topics}
        self.assertEqual(2,len(ids))
        self.assertEqual(ids,{e['branch_id'] for e in events if e['event']=='source_started'})
        self.assertNotIn('branch_id',events[-1])
        self.assertNotIn('UNCHECKED_BODY',str(events))
        self.assertTrue(all(e['parent_branch_id']==root for e in events if e['event']=='research_branch_added' and e['origin']!='root'))

    async def test_deep_composite_not_exposed_and_context_resets(self):
        events=[]
        branches=ReportBranches(lambda name,**fields:events.append((name,fields)))
        async def original(skill,query):
            self.assertTrue(branches.in_deep_iteration.get())
            branches.add('Actual dispatched query','gptr_deep_query_execution')
            raise ValueError('fixture')
        with self.assertRaises(ValueError):await branches.deep_method(original)(None,'INTERNAL COMPOSITE PROMPT')
        self.assertFalse(branches.in_deep_iteration.get())
        self.assertNotIn('INTERNAL COMPOSITE PROMPT',str(events))
        self.assertEqual(1,len(events))

if __name__=='__main__':unittest.main()

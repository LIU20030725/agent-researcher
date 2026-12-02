import unittest
from unittest.mock import AsyncMock, patch
from research_service.native_platform_checks import PlatformProbe, ProbeDefinition
from research_service.bilibili import SourceError

class SearchSeparation(unittest.IsolatedAsyncioTestCase):
    async def test_session_pass_search_denied_is_not_search_success(self):
        adapter=AsyncMock()
        adapter.verify_session.return_value=True
        adapter.search.side_effect=SourceError('unconfigured','rejected')
        operations=[]
        with patch('research_service.native_platform_checks.NativeMediaCrawler',return_value=adapter):
            probe=PlatformProbe('zhihu',operations.append)
            await probe.run()
        self.assertEqual(operations,['authorize','search'])
        self.assertEqual(probe.authorization,'authorized')
        self.assertEqual(probe.results['session']['state'],'available')
        self.assertEqual(probe.results['search']['state'],'limited')

    async def test_empty_results_not_available(self):
        adapter=AsyncMock();adapter.verify_session.return_value=True;adapter.search.return_value=[]
        with patch('research_service.native_platform_checks.NativeMediaCrawler',return_value=adapter):
            probe=PlatformProbe('xiaohongshu',lambda _:None);await probe.run()
        self.assertEqual(probe.results['search']['reason'],'sample_content_missing')

    async def test_login_save_only_verifies_session(self):
        adapter=AsyncMock();adapter.verify_session.return_value=True
        definition=ProbeDefinition('账号会话','session',1,('session',),'tool_operations')
        with patch('research_service.native_platform_checks.NativeMediaCrawler',return_value=adapter):
            probe=PlatformProbe('bilibili',lambda _:None,definition=definition);await probe.run()
        adapter.search.assert_not_awaited()

"""Public access failures must not be confused with bad credentials or empty search."""
import asyncio
import unittest
from unittest.mock import AsyncMock,patch
import httpx
from research_service.web import Web
from research_service.arxiv import Arxiv
from research_service.bilibili import SourceError

class PublicFailures(unittest.IsolatedAsyncioTestCase):
    async def test_search_challenge_is_access_denial_not_empty_or_network_failure(self):
        adapter=Web()
        adapter._single=AsyncMock(return_value=(202,{'content-type':'text/html'},b'challenge'))
        with self.assertRaises(SourceError) as error:
            await adapter.search('robotics',limit=1)
        self.assertEqual(error.exception.status,'access_denied')
        self.assertEqual(adapter.request_records[0]['http_status'],202)
        adapter._single.assert_awaited_once()

    async def test_web_rate_limit_remains_distinct(self):
        adapter=Web()
        adapter._single=AsyncMock(return_value=(429,{'content-type':'text/html'},b'limited'))
        with self.assertRaises(SourceError) as error:
            await adapter.search('robotics',limit=1)
        self.assertEqual(error.exception.status,'rate_limited')

    async def test_arxiv_denied_without_retries_or_auth_claim(self):
        for status in (401,403):
            with self.subTest(status=status):
                client=AsyncMock()
                client.__aenter__.return_value=client
                client.get.return_value=httpx.Response(status,content=b'denied')
                with patch('research_service.arxiv.httpx.AsyncClient',return_value=client):
                    with self.assertRaises(SourceError) as error:
                        await Arxiv().request({'search_query':'robotics'},_slot_held=True)
                self.assertEqual(error.exception.status,'access_denied')
                self.assertEqual(error.exception.http_status,status)
                client.get.assert_awaited_once()

if __name__=='__main__':unittest.main()

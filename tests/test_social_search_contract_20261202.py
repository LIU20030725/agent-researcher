"""Offline search contracts: JSON headers, local limits, denial classification."""
import asyncio
import importlib
import os
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import httpx
from research_service.native_mediacrawler import _client_operation
from research_service.bilibili import SourceError


class SearchContract(unittest.IsolatedAsyncioTestCase):
    async def run_fixture(self, platform, handler, operation='search'):
        original_import=importlib.import_module
        original_client=httpx.AsyncClient
        root=Path(__file__).resolve().parents[1]
        class Client:
            def __init__(self,**kwargs): self.headers=kwargs['headers']
            async def get_note_by_keyword(self,query,page,page_size):
                assert page==1
                if platform=='xiaohongshu':
                    assert page_size==20
                    response=await self.request('POST','https://edith.xiaohongshu.com/api/sns/web/v1/search/notes',headers=self.headers,data='{"keyword":"fixture"}')
                    return response
                return await self.request('GET','https://www.zhihu.com/api/v4/search_v3',headers=self.headers)
            async def get(self,*args,**kwargs):
                return await self.request('GET','https://www.zhihu.com/api/v4/me',headers=self.headers)
        def load(name):
            if name.startswith('media_platform.'):
                return types.SimpleNamespace(XiaoHongShuClient=Client,ZhiHuClient=Client)
            return original_import(name)
        payload={'platform':platform,'operation':operation,'query':'fixture','limit':1,
                 'configuration':{'checkout':str(root),'session_state':{'cookies':{'web_session':'synthetic','a1':'synthetic','z_c0':'synthetic','d_c0':'synthetic'}}}}
        cwd=os.getcwd()
        try:
            with patch('importlib.import_module',side_effect=load),patch('httpx.AsyncClient',side_effect=lambda **kwargs:original_client(transport=httpx.MockTransport(handler),**kwargs)):
                return await _client_operation(payload)
        finally: os.chdir(cwd)

    async def test_xhs_json_and_single_cookie_and_local_limit(self):
        calls=[]
        def handler(request):
            calls.append(request)
            self.assertTrue(request.headers['content-type'].startswith('application/json'))
            self.assertEqual(len(request.headers.get_list('cookie')),1)
            return httpx.Response(200,json={'code':0,'success':True,'data':{'items':[
                {'model_type':'recommend_query','id':'not-a-note'},
                {'id':'a'*24,'note_card':{'title':'One','desc':'Text'}},
                {'id':'b'*24,'note_card':{'title':'Two'}}]}})
        rows=await self.run_fixture('xiaohongshu',handler)
        self.assertEqual(len(calls),1);self.assertEqual(len(rows),1);self.assertEqual(rows[0]['id'],'a'*24)

    async def test_xhs_missing_envelope_not_silent_empty(self):
        with self.assertRaises(SourceError) as caught:
            await self.run_fixture('xiaohongshu',lambda _:httpx.Response(200,json={'success':True,'code':0,'data':{}}))
        self.assertEqual(caught.exception.status,'failed')

    async def test_xhs_explicit_empty_remains_empty(self):
        rows=await self.run_fixture('xiaohongshu',lambda _:httpx.Response(200,json={'success':True,'code':0,'data':{'items':[]}}))
        self.assertEqual(rows,[])

    async def test_zhihu_search_denied_not_logout(self):
        def handler(request):
            self.assertEqual(request.headers['x-api-version'],'3.0.91')
            self.assertEqual(request.headers['x-app-za'],'OS=Web')
            self.assertEqual(request.headers['x-zse-93'],'101_3_3.0')
            return httpx.Response(403,json={'error':{'code':40362}})
        with self.assertRaises(SourceError) as caught: await self.run_fixture('zhihu',handler)
        self.assertEqual(caught.exception.status,'blocked')

    async def test_zhihu_auth_denied_still_login_failure(self):
        with self.assertRaises(SourceError) as caught:
            await self.run_fixture('zhihu',lambda _:httpx.Response(403,json={}),operation='authorize')
        self.assertEqual(caught.exception.status,'unconfigured')

if __name__=='__main__':unittest.main()

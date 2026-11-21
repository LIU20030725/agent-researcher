import asyncio, io, json, logging, sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from research_service.x import X, SourceError, normalize
import httpx

PYTHON='C:/Users/liuchengji/AppData/Local/pipx/pipx/venvs/twitter-cli/Scripts/python.exe'
TOKEN='SYNTHETIC_SECRET_TOKEN'
CT0='SYNTHETIC_CSRF'
def tweet(id='123'):
    return {'rest_id':id,'legacy':{'full_text':'real fixture text','created_at':'Sat Nov 21 12:00:00 +0000 2026'},'core':{'user_results':{'result':{'rest_id':'99','legacy':{'name':'Test','screen_name':'test'}}}}}
def payload(items):
    return {'data':{'instructions':[{'entries':[{'content':{'itemContent':{'tweet_results':{'result':item}}}} for item in items]+[{'content':{'cursorType':'Bottom','value':'NEXT'}}]}]}}
class Prepared(X):
    async def _pure(self,action,**kwargs):
        if action=='sign':
            return {'path':'/i/api/graphql/fixed/'+kwargs['operation'],'transaction':'mock','features':{},'bearer':'public-fixture'}
        return await super()._pure(action,**kwargs)

class Checks(unittest.IsolatedAsyncioTestCase):
    def make(self,handler,prepared=True):
        self.calls=[]
        def tracked(request):
            self.calls.append(request)
            return handler(request)
        x=(Prepared if prepared else X)(TOKEN,CT0,helper_python=PYTHON,transport=httpx.MockTransport(tracked))
        x._home='fixture'; x._script='fixture'
        return x
    async def test_real_parser_search_single_page(self):
        x=self.make(lambda r:httpx.Response(200,json=payload([tweet()])))
        p=await x.search_page('fixture',1)
        self.assertEqual(len(self.calls),1); self.assertEqual(p['next_cursor'],'NEXT')
        self.assertEqual(p['documents'][0]['description'],'real fixture text')
        self.assertEqual(p['documents'][0]['read_depth'],'post_text')
        self.assertEqual(p['documents'][0]['published_at'],'2026-11-21T12:00:00Z')
    async def test_fetch_does_not_substitute_reply(self):
        x=self.make(lambda r:httpx.Response(200,json=payload([tweet('456')])))
        with self.assertRaises(SourceError) as e: await x.fetch('123')
        self.assertEqual(e.exception.status,'not_found'); self.assertEqual(len(self.calls),1)
    async def test_http_failures_no_retry(self):
        for code,status in [(401,'auth_required'),(403,'forbidden'),(429,'rate_limited'),(404,'endpoint_changed'),(422,'endpoint_changed'),(302,'unavailable')]:
            x=self.make(lambda r:httpx.Response(code,text=TOKEN))
            with self.assertRaises(SourceError) as e: await x.search('fixture')
            self.assertEqual(e.exception.status,status); self.assertNotIn(TOKEN,str(e.exception)); self.assertEqual(len(self.calls),1)
    async def test_graphql_errors(self):
        for code,status in [(88,'rate_limited'),(89,'auth_required'),(999,'unavailable')]:
            x=self.make(lambda r:httpx.Response(200,json={'errors':[{'code':code,'message':TOKEN}]}))
            with self.assertRaises(SourceError) as e: await x.search('fixture')
            self.assertEqual(e.exception.status,status); self.assertNotIn(TOKEN,str(e.exception))
    async def test_missing_configuration(self):
        x=X(transport=httpx.MockTransport(lambda r:self.fail('network')))
        with self.assertRaises(SourceError): await x.prepare_home()
    async def test_no_implicit_prepare(self):
        x=X(TOKEN,CT0,helper_python=PYTHON,transport=httpx.MockTransport(lambda r:self.fail('network')))
        with self.assertRaises(SourceError): await x.search('fixture')
    async def test_real_home_helper(self):
        home='<html><script>abc,12:"ondemand.s",12:"abcd"</script></html>'
        x=self.make(lambda r:httpx.Response(200,text=home),False)
        await x.prepare_home()
        self.assertEqual(x._script_url,'https://abs.twimg.com/responsive-web/client-web/ondemand.s.abcda.js')
        self.assertNotIn('cookie',self.calls[0].headers)
    async def test_bad_script_helper_stops(self):
        x=self.make(lambda r:httpx.Response(200,text='invalid'),False)
        x._script_url='https://abs.twimg.com/responsive-web/client-web/ondemand.s.abcda.js'
        with self.assertRaises(SourceError): await x.prepare_script()
        self.assertIsNone(x._script); self.assertEqual(len(self.calls),1)
        self.assertNotIn('cookie',self.calls[0].headers)
    async def test_real_transaction_generation_offline(self):
        import base64
        home='<meta name="twitter-site-verification" content="'+base64.b64encode(bytes(64)).decode()+'">'
        row=' '.join(['1']*11)
        home+=''.join('<svg id="loading-x-anim-'+str(i)+'"><g><path/><path d="M00000000'+row+'"/></g></svg>' for i in range(4))
        x=self.make(lambda r:self.fail('network'),False)
        result=await x._pure('sign',home=home,script='(a[0], 16) (a[1], 16)',operation='SearchTimeline')
        self.assertTrue(result['transaction']); self.assertTrue(result['path'].endswith('/SearchTimeline'))
    async def test_response_limit(self):
        x=self.make(lambda r:httpx.Response(200,content=b'a'*2_000_001))
        with self.assertRaises(SourceError): await x.search('fixture')
        self.assertEqual(len(self.calls),1)
    async def test_logging_secrets(self):
        stream=io.StringIO(); handler=logging.StreamHandler(stream)
        log=logging.getLogger(); old=log.level; log.setLevel(logging.DEBUG); log.addHandler(handler)
        try:
            x=self.make(lambda r:httpx.Response(401,text=TOKEN))
            with self.assertRaises(SourceError): await x.search('fixture')
            self.assertNotIn(TOKEN,stream.getvalue()); self.assertNotIn(CT0,stream.getvalue())
            self.assertNotIn(TOKEN,repr(x))
        finally: log.removeHandler(handler); log.setLevel(old)
    async def test_repost_identity_and_missing_date(self):
        original=tweet('321'); wrapper=tweet('123'); wrapper['legacy']['retweeted_status_result']={'result':original}
        wrapper['legacy'].pop('created_at')
        x=self.make(lambda r:httpx.Response(200,json=payload([wrapper])))
        doc=(await x.search('fixture'))[0]
        self.assertTrue(doc['is_repost']); self.assertEqual(doc['original_id'],'123'); self.assertEqual(doc['content_id'],'321')
        self.assertIsNone(doc['published_at']); self.assertIsNone(doc['metrics']['likes'])
    async def test_cancellation(self):
        started=asyncio.Event()
        async def waiting(r): started.set(); await asyncio.sleep(60)
        x=Prepared(TOKEN,CT0,helper_python=PYTHON,transport=httpx.MockTransport(waiting)); x._home=x._script='fixture'
        task=asyncio.create_task(x.search('fixture')); await started.wait(); task.cancel()
        with self.assertRaises(asyncio.CancelledError): await task

if __name__=='__main__': unittest.main()

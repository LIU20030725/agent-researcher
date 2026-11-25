import asyncio,copy,json,os,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import httpx
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from research_service.native_douyin_official import NativeDouyinOfficial,configuration,configuration_status,SCOPE
from research_service.native_mediacrawler import _client_operation
from research_service.bilibili import SourceError
class Official(unittest.IsolatedAsyncioTestCase):
 async def asyncSetUp(self):
  self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);(self.root/'token.txt').write_text('synthetic-client-token')
  self.config={'enabled':True,'app_id':'fixture-app','approved_scopes':[SCOPE],'client_token_file':str(self.root/'token.txt'),'device_id':'123456789','expires_at':'2099-01-01T00:00:00Z','free_quota_confirmed':True,'no_automatic_billing':True};self.path=self.root/'config.json';self.path.write_text(json.dumps(self.config));self.env=patch.dict(os.environ,RESEARCH_DOUYIN_OFFICIAL_CONFIG=str(self.path));self.env.start()
 async def asyncTearDown(self):self.env.stop();self.temp.cleanup()
 async def test_official_read_and_local_detail(self):
  calls=[];events=[]
  async def handler(request):
   calls.append(request);self.assertEqual(str(request.url).split('?')[0],'https://open.douyin.com/dy_open_api/v1/search/video/');self.assertEqual(request.method,'GET');self.assertEqual(request.headers['access-token'],'synthetic-client-token');self.assertNotIn('cookie',request.headers);self.assertNotIn('a_bogus',request.url.params)
   return httpx.Response(200,json={'err_no':0,'data':{'data':{'video_list':[{'item_id':'123456789','title':'标题','high_quality_text':'平台说明','link':'https://www.douyin.com/video/123456789','create_time':1700000000}]}}})
  adapter=NativeDouyinOfficial(httpx.MockTransport(handler),lambda **event:events.append(event));rows=await adapter.search('研究',3);self.assertEqual(rows[0]['read_depth'],'metadata');doc=await adapter.fetch('123456789','研究');self.assertEqual(doc['content'],'');self.assertEqual(doc['read_depth'],'metadata');self.assertFalse(doc['usable_body']);self.assertNotIn('平台说明',json.dumps(doc,ensure_ascii=False));self.assertFalse(doc['transcript_read']);self.assertEqual(len(calls),1);self.assertEqual(len(events),1)
  with self.assertRaises(SourceError):await adapter.fetch('123456789','other')
 async def test_quota_stops_without_retry(self):
  calls=[]
  async def handler(request):calls.append(request);return httpx.Response(200,json={'err_no':28003017})
  adapter=NativeDouyinOfficial(httpx.MockTransport(handler))
  for _ in range(2):
   with self.assertRaises(SourceError) as error:await adapter.search('research');self.assertEqual(error.exception.status,'rate_limited')
  self.assertEqual(len(calls),1)
 async def test_scope_free_and_expiry_required(self):
  for key,value in [('approved_scopes',['user_info']),('free_quota_confirmed',False),('no_automatic_billing',False),('expires_at','2000-01-01T00:00:00Z'),('device_id','invented-browser-device')]:
   data={**self.config,key:value};self.path.write_text(json.dumps(data));self.assertEqual(configuration_status()['status'],'unconfigured')
 async def test_web_entry_is_blocked_before_credentials(self):
  with self.assertRaises(SourceError):await _client_operation({'platform':'douyin','configuration':{'checkout':'does-not-exist'}})
 async def test_redirect_not_followed_and_token_echo_withheld(self):
  for response in (httpx.Response(302,headers={'Location':'https://other.invalid'}),httpx.Response(200,text='synthetic-client-token')):
   calls=[]
   async def handler(request):calls.append(request);return response
   with self.assertRaises(SourceError) as error:await NativeDouyinOfficial(httpx.MockTransport(handler)).search('research')
   self.assertNotIn('synthetic-client-token',str(error.exception));self.assertEqual(len(calls),1)
if __name__=='__main__':unittest.main()

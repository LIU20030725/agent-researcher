"""MediaCrawler protocol fixtures only; no installed-client or live-session claim."""
import asyncio,json,os,sys,tempfile
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from research_service.native_mediacrawler import NativeMediaCrawler,configuration_status,_client_operation,note_asset_variants
from research_service.native_images import NativeImages
from research_service.bilibili import SourceError
from offline_transport_guard import deny_external_network
async def verify():
 with patch.dict(os.environ,{},clear=True):
  for platform in ('bilibili','douyin','xiaohongshu','zhihu'): assert configuration_status(platform)['status']=='unconfigured'
 with tempfile.TemporaryDirectory() as directory:
  path=Path(directory)/'config.json';path.write_text('[]')
  with patch.dict(os.environ,{'RESEARCH_MEDIACRAWLER_CONFIG':str(path)}): assert configuration_status('bilibili')['status']=='unconfigured'
 identities={'bilibili':'BV1234567890','douyin':'123456789','xiaohongshu':'a'*24,'zhihu':'article:123'}
 for platform,identity in identities.items():
  calls=[]
  async def runner(payload):
   calls.append(payload['operation']);row={'id':identity,'title':'Fixture','content':'Saved description or authored post.','thumbnail_url':'https://example.org/cover.png'}
   if platform == 'xiaohongshu':
    row['note_images'] = note_asset_variants({'image_list': [{'url_default': 'https://evil.example/wrong.jpg',
      'info_list': [{'url': '//sns-webpic-qc.xhscdn.com/post.jpg'}]}, {'url': 'https://sns-webpic-qc.xhscdn.com/jiucuo.png'}]})
   return [row] if payload['operation']=='search' else row
  adapter=NativeMediaCrawler(platform,runner)
  with patch('research_service.native_mediacrawler.configuration',return_value={'commit':'a'*40}):
   rows=await adapter.search('fixture');doc=await adapter.fetch(rows[0]['original_id'],'fixture')
   assert doc['thumbnail_url']=='https://example.org/cover.png'
   assert doc['video_content_read'] is False and doc['comments_read'] is False
   assert doc['read_depth']==('description' if platform in ('bilibili','douyin') else 'post_text')
   if platform == 'xiaohongshu':
    assert rows[0]['image_candidates'] == []
    assert [(asset['url'], asset['kind'], asset['visual_analysis']) for asset in NativeImages.candidates({'sources': [doc]})] == [
      ('https://sns-webpic-qc.xhscdn.com/post.jpg', 'post_image', False)]
   try: await adapter.fetch(identity,'different')
   except SourceError as exc: assert exc.status=='blocked'
   else: raise AssertionError('query binding missing')
  assert calls==['search','read']
 # Exercise runner request replacement through a fake upstream client method.
 import httpx,importlib,types
 original_import=importlib.import_module; original_client=httpx.AsyncClient; original_cwd=os.getcwd()
 class Client:
  def __init__(self,**kwargs): assert kwargs['proxy'] is None and kwargs['proxy_ip_pool'] is None
  async def search_video_by_keyword(self,query,page,page_size):
   assert page==1 and page_size==2
   return await self.request('GET','https://api.bilibili.com/x/web-interface/wbi/search/type',headers={'Cookie':'private'})
 calls=[]
 def handler(request):
  calls.append(request)
  return httpx.Response(429 if len(calls)>1 else 200,json={'code':0,'data':{'result':[{'ad_card':'not a video'}, {'bvid':'BV1234567890','title':'Fixture','description':'Description'}]}})
 with tempfile.TemporaryDirectory() as directory:
  session=Path(directory)/'session.json';session.write_text(json.dumps({'cookies':{'SESSDATA':'private'}}))
  payload={'platform':'bilibili','operation':'search','query':'fixture','limit':2,'configuration':{'checkout':directory,'session':str(session)}}
  try:
   with patch('importlib.import_module',side_effect=lambda name: types.SimpleNamespace(BilibiliClient=Client) if name=='media_platform.bilibili.client' else original_import(name)), patch('httpx.AsyncClient',side_effect=lambda **kwargs:original_client(transport=httpx.MockTransport(handler),**kwargs)):
    rows=await _client_operation(payload);assert rows[0]['id']=='BV1234567890' and len(calls)==1
    try: await _client_operation(payload)
    except SourceError as exc: assert exc.status=='rate_limited'
    else: raise AssertionError('429 swallowed')
  finally: os.chdir(original_cwd)
 assert len(calls)==2
 # Actual owned process with an absent interpreter returns explicit unconfigured; no network.
 from research_service.native_mediacrawler import run_mediacrawler
 try: await run_mediacrawler({'configuration':{'python':'Z:/not-a-real-interpreter/python.exe'}})
 except SourceError as exc: assert exc.status=='unconfigured'
 else: raise AssertionError('missing runtime accepted')
if __name__=='__main__':
 attempts=[]
 with deny_external_network(attempts): asyncio.run(verify())
 assert not attempts
 print('PASS 4-platform protocol/binding/scope and missing runtime; actual MediaCrawler import/session unverified; no network')

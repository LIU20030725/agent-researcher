import asyncio,sys,os
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from testing_phase1_worker import Client,ctx
from research_service.native_worker import execute
from research_service.native_wechat import matches_article_url,parse_article
from research_service.native_site_routes import matches_site_url
from research_service.web import Web
from research_service.bilibili import SourceError
from research_service.native_mediacrawler import configuration_status
from offline_transport_guard import deny_external_network
URL='https://mp.weixin.qq.com/s/fixturearticle123'
HTML='<h1 id="activity-name">Fixture</h1><span id="js_name">Author</span><div id="js_content">Saved original WeChat body.<script>ignore()</script></div>'
class Pages(Web):
 async def _single(self,url):
  assert url==URL
  return 200,{'content-type':'text/html'},HTML.encode()
class Model(Client):
 async def complete(self,model,prompt,search=False):
  if search:
   assert 'site:mp.weixin.qq.com/s' in prompt
   return {'sources':[{'url':'https://mp.weixin.qq.com/cgi-bin/loginpage','title':'Login','snippet':'Reject'},{'url':URL,'title':'Fixture','snippet':'Search excerpt only'}]}
  if 'Write a research report in ' in prompt:
   ctx['write_prompt']=prompt;return '# Report\n[Article]('+URL+')'
  return await super().complete(model,prompt,search)
async def verify():
 assert matches_article_url(URL) and matches_site_url('wechat',URL)
 for url in ('https://evil.mp.weixin.qq.com/s/fixturearticle123','https://mp.weixin.qq.com/cgi-bin/home','https://mp.weixin.qq.com/s','https://mp.weixin.qq.com/s/%2e%2e/login'):
  assert not matches_article_url(url) and not matches_site_url('wechat',url)
 for html,status in (('请完成验证，环境异常','rate_limited'),('该内容已被发布者删除','no_content'),('请登录后查看','unconfigured'),('<body>Search excerpt</body>','no_content')):
  try: parse_article(URL,html)
  except SourceError as exc: assert exc.status==status
  else: raise AssertionError('Nonarticle accepted')
 with patch('research_service.native_mediacrawler.configuration',return_value={'configured':True}):
  assert configuration_status('douyin')['reason']=='browser_signing_unavailable'
 ctx.clear();ctx.update(mode='web_dynamic',prompts=[],searches=[],read_urls=[],successful_urls=[],arxiv=[],unhandled=[],events=[])
 result=await execute({'plan':{'query':'Tactile sensor fixture investigation','outline':['Overview'],'sources':['wechat']},'model':'fixture-model'},lambda name,**fields:ctx['events'].append({'event':name,**fields}),client_factory=Model,web_factory=Pages)
 doc=result['sources'][0]
 assert doc['platform']=='wechat' and doc['content_kind']=='wechat_article' and doc['author']=='Author'
 assert 'Saved original WeChat body.' in ctx['write_prompt'] and 'ignore()' not in doc['content']
 assert any(e['event']=='source_candidate_rejected' for e in ctx['events'])
if __name__=='__main__':
 attempts=[]
 with deny_external_network(attempts): asyncio.run(verify())
 assert not attempts
 print('PASS WeChat URL/body/failure scopes + actual Web/GPTR fixture + Douyin unavailable preflight; no network')

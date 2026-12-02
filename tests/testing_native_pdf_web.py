"""Actual Web transport boundary + PDF parser; synthetic bytes, no network."""
import asyncio,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from testing_native_pdf import pdf_bytes
from research_service.web import Web
from research_service.bilibili import SourceError
class Fixture(Web):
 async def _single(self,url): return 200,{'content-type':'application/pdf'},pdf_bytes(['Saved PDF evidence'])
class Paper(Web):
 async def _single(self,url): return 200,{'content-type':'text/html'},b'<meta name="citation_title" content="Fixture"><meta name="citation_abstract" content="Explicit saved abstract.">'

class Policy(Web):
 def __init__(self, article):
  super().__init__()
  self.article = article

 async def _single(self, url):
  return 200, {'content-type': 'text/html'}, (
   b'<title>Policy heading</title><body><nav>Navigation only</nav>'
   + self.article + b'<footer>Public portal footer</footer></body>')

async def verify():
 row=await Fixture().fetch('https://example.org/report.pdf','fixture')
 paper=await Paper().fetch('https://ieeexplore.ieee.org/document/123','fixture',paper_platform='ieee')
 assert paper['read_depth']=='abstract' and paper['content']=='Explicit saved abstract.'
 assert row['read_depth']=='pdf_text_layer' and row['pages'][0]['page_number']==1 and row['ocr_performed'] is False
 assert 'Saved PDF evidence' in row['content'] and row['raw']['http_requests']==1
 policy_url = 'https://www.gov.cn/zhengce/2021-10/24/content_5644613.htm'
 article = await Policy(b'<div id="UCAP-CONTENT"><p>Policy article text.</p></div>').fetch(policy_url, 'fixture')
 assert article['content'] == 'Policy article text.'
 try:
  await Policy(b'').fetch(policy_url, 'fixture')
 except SourceError as error:
  assert error.status == 'no_content'
 else:
  raise AssertionError('Portal navigation was returned as policy text')
if __name__=='__main__':
 asyncio.run(verify());print('Web PDF text layer and page provenance passed; no network')

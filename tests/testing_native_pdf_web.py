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
async def verify():
 row=await Fixture().fetch('https://example.org/report.pdf','fixture')
 paper=await Paper().fetch('https://ieeexplore.ieee.org/document/123','fixture',paper_platform='ieee')
 assert paper['read_depth']=='abstract' and paper['content']=='Explicit saved abstract.'
 assert row['read_depth']=='pdf_text_layer' and row['pages'][0]['page_number']==1 and row['ocr_performed'] is False
 assert 'Saved PDF evidence' in row['content'] and row['raw']['http_requests']==1
if __name__=='__main__':
 asyncio.run(verify());print('Web PDF text layer and page provenance passed; no network')

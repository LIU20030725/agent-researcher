"""Author offline checks only. Real saved public fixtures; no live requests."""
import asyncio,copy,importlib.util,json,sys,unittest
from pathlib import Path
from unittest.mock import patch
import httpx
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from research_service import patents_public as p
from research_service.bilibili import SourceError
SEARCH=(ROOT/'reports/patent-public-audit-003-search-body.txt').read_bytes()
DETAIL=(ROOT/'reports/patent-public-audit-004-detail.html.txt').read_bytes()
ID='US12438891B1'
MINI=b'''<html><meta name="DC.title" content="Synthetic"><dd itemprop="publicationNumber">US12345B1</dd><section itemprop="abstract"><div class="abstract">Abstract text.</div></section><section itemprop="claims"><span itemprop="count">1</span><div class="claim"><div class="claim" id="CLM-00001" num="00001"><div class="claim-text">1. Outer <div class="claim-text">inner.</div></div></div></div></section></html>'''
class Checks(unittest.IsolatedAsyncioTestCase):
 def adapter(self,body,status=200,headers=None):
  calls=[]
  def handler(request):calls.append(request);return httpx.Response(status,content=body,headers=headers)
  return p.PublicPatents(p.PublicPatentConfig(enabled=True),transport=httpx.MockTransport(handler)),calls
 async def test_real_search_local_limit_and_single_get(self):
  a,c=self.adapter(SEARCH);docs=await a.search('machine learning',2)
  self.assertEqual(len(c),1);self.assertEqual(len(docs),2);self.assertEqual(docs[0]['original_id'],ID)
  self.assertEqual(docs[0]['read_depth'],'snippet');self.assertIsNone(docs[0]['abstract']);self.assertFalse(docs[0]['available']['claims'])
 async def test_real_detail_eighteen_numbered_not_21_or_58(self):
  a,c=self.adapter(DETAIL);doc=await a.fetch('https://patents.google.com/patent/'+ID+'/en')
  self.assertEqual(len(c),1);self.assertEqual(len(doc['claims']),18);self.assertEqual(doc['raw']['extraction']['all_div_claim_nodes'],21)
  self.assertEqual(doc['raw']['extraction']['claim_text_nodes'],58);self.assertEqual(doc['read_depth'],'claims');self.assertTrue(doc['abstract'])
  self.assertTrue(doc['claims'][0].startswith('1.'));self.assertFalse('2. The method of' in doc['claims'][0]);self.assertEqual(doc['claim_locations'][-1]['source_id'],'CLM-00018')
 async def test_redirect_no_second_get(self):
  a,c=self.adapter(b'',302,{'location':'http://127.0.0.1/private'})
  with self.assertRaises(SourceError) as ctx:await a.fetch(ID)
  self.assertEqual(ctx.exception.status,'blocked');self.assertEqual(len(c),1)
 async def test_bad_urls_zero_get(self):
  a,c=self.adapter(b'')
  for v in ['https://evil.test/patent/'+ID+'/en','https://patents.google.com.evil/patent/'+ID+'/en','http://patents.google.com/patent/'+ID+'/en','https://patents.google.com:443/patent/'+ID+'/en','https://patents.google.com/patent/'+ID+'/en?x=1','https://patents.google.com/patent/'+ID+'/en#x','patent/../../etc','https://x@patents.google.com/patent/'+ID+'/en']:
   with self.assertRaises(ValueError):await a.fetch(v)
  self.assertEqual(c,[])
 async def test_identity_mismatch(self):
  a,c=self.adapter(MINI)
  with self.assertRaises(SourceError):await a.fetch(ID)
  self.assertEqual(len(c),1)
 async def test_disabled_zero_get(self):
  a,c=self.adapter(SEARCH);a.config=p.PublicPatentConfig()
  with self.assertRaises(SourceError) as ctx:await a.search('x')
  self.assertEqual(ctx.exception.status,'unconfigured');self.assertEqual(c,[])
 async def test_public_search_empty_vs_invalid(self):
  self.assertEqual(p.parse_search(b'{"results":{"cluster":[]}}','q',2),[])
  for body in [b'{}',b'<html>captcha</html>',b'{"results":{"cluster":[{}]}}']:
   with self.assertRaises(SourceError):p.parse_search(body,'q',2)
 async def test_duplicate_search_and_missing_identity(self):
  row={'id':'patent/US12345B1/en','patent':{'publication_number':'US12345B1','title':'Title','publication_date':'2025-13-10'}}
  payload={'results':{'cluster':[{'result':[row,copy.deepcopy(row)]}]}}
  docs=p.parse_search(json.dumps(payload).encode(),'q',10);self.assertEqual(len(docs),1);self.assertIsNone(docs[0]['published_at'])
  row['patent']['publication_number']='US99999B1'
  with self.assertRaises(SourceError):p.parse_search(json.dumps(payload).encode(),'q',10)
 async def test_nested_text_not_duplicate(self):
  d=p.parse_detail(MINI,'US12345B1','q');self.assertEqual(d['claims'],['1. Outer inner.']);self.assertEqual(len(d['claims']),1)
 async def test_duplicate_claim_identity_downgrades(self):
  body=MINI.replace(b'</section></html>',b'<div class="claim" id="CLM-00001" num="00001">duplicate</div></section></html>')
  d=p.parse_detail(body,'US12345B1','q');self.assertEqual(d['claims'],[]);self.assertEqual(d['read_depth'],'abstract');self.assertEqual(d['claims_status'],'ambiguous_not_accepted')
 async def test_nested_numbered_claim_does_not_contaminate(self):
  body=MINI.replace(b'inner.',b'inner.<div class="claim" id="CLM-00002" num="00002">Other claim</div>')
  d=p.parse_detail(body,'US12345B1','q');self.assertEqual(d['claims'],[])
 async def test_missing_claims_stays_abstract(self):
  body=b'<dd itemprop="publicationNumber">US12345B1</dd><section itemprop="abstract"><div class="abstract">Text</div></section>'
  d=p.parse_detail(body,'US12345B1','q');self.assertEqual(d['read_depth'],'abstract');self.assertEqual(d['claims_status'],'not_returned')
 async def test_too_large_cap_and_headers(self):
  for headers in [None,{'content-length':'65'}]:
   a,c=self.adapter(b'x'*65,headers=headers)
   with patch.object(p,'DETAIL_BYTES',64):
    with self.assertRaises(SourceError) as ctx:await a.fetch(ID)
   self.assertEqual(ctx.exception.status,'too_large');self.assertEqual(len(c),1)
 async def test_challenge_rate_limit_no_retry(self):
  for status,body in [(403,b'captcha'),(429,b''),(200,b'<html>captcha</html>')]:
   a,c=self.adapter(body,status)
   with self.assertRaises(SourceError):await a.fetch(ID)
   self.assertEqual(len(c),1)
 async def test_deadline_and_cancel_unknown_single_get(self):
  calls=[]
  async def wait(request):calls.append(request);await asyncio.sleep(5);return httpx.Response(200,content=MINI)
  a=p.PublicPatents(p.PublicPatentConfig(enabled=True),transport=httpx.MockTransport(wait))
  with patch.object(p,'DEADLINE_SECONDS',.03):
   with self.assertRaises(SourceError) as ctx:await a.fetch(ID)
  self.assertEqual(ctx.exception.status,'network_error');self.assertEqual(len(calls),1);self.assertEqual(a.last_request['status'],'unknown')
  task=asyncio.create_task(a.fetch(ID));await asyncio.sleep(.01);task.cancel()
  with self.assertRaises(asyncio.CancelledError):await task
  self.assertEqual(len(calls),2);self.assertEqual(a.last_request['status'],'unknown')
 async def test_exact_cap_does_not_request_another_chunk(self):
  consumed=[]
  class Stream(httpx.AsyncByteStream):
   async def __aiter__(self):
    consumed.append(1);yield b'x'*p.CHUNK_BYTES
    consumed.append(2);yield b'never read'
  calls=[]
  def handler(request):calls.append(request);return httpx.Response(200,stream=Stream())
  a=p.PublicPatents(p.PublicPatentConfig(enabled=True),transport=httpx.MockTransport(handler))
  with patch.object(p,'DETAIL_BYTES',p.CHUNK_BYTES):
   with self.assertRaises(SourceError) as ctx:await a.fetch(ID)
  self.assertEqual(ctx.exception.status,'too_large');self.assertEqual(consumed,[1]);self.assertEqual(len(calls),1)
 async def test_compression_refused_before_body(self):
  consumed=[]
  class Stream(httpx.AsyncByteStream):
   async def __aiter__(self):consumed.append(1);yield b'compressed bytes'
  a=p.PublicPatents(p.PublicPatentConfig(enabled=True),transport=httpx.MockTransport(lambda r:httpx.Response(200,headers={'content-encoding':'gzip'},stream=Stream())))
  with self.assertRaises(SourceError) as ctx:await a.fetch(ID)
  self.assertEqual(ctx.exception.status,'blocked');self.assertEqual(consumed,[])
 async def test_proxy_explicit_no_auth(self):
  for value in ['http://user:pass@localhost:1234','http://localhost:1234/?token=secret','file:///tmp/a']:
   with self.assertRaises(ValueError):p.PublicPatentConfig(proxy=value)
  config=p.PublicPatentConfig(proxy='http://127.0.0.1:1234');self.assertNotIn('1234',repr(config))
 async def test_budget_reserve_before_each_operation(self):
  a,c=self.adapter(SEARCH);budget=1
  async def invoke():
   nonlocal budget
   if budget<=0:raise RuntimeError('Budget exhausted before adapter')
   budget-=1;return await a.search('query')
  await invoke()
  with self.assertRaises(RuntimeError):await invoke()
  self.assertEqual(len(c),1)
if __name__=='__main__':unittest.main(verbosity=2)

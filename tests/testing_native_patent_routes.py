import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from research_service.native_patent_routes import *
E='https://worldwide.espacenet.com/patent/search/family/12345/publication/EP1234567A1'
W='https://patentscope.wipo.int/search/en/detail.jsf?docId=WO2020123456'
def record(extra=''):
 return '<title>Patent</title><meta name="citation_patent_number" content="EP1234567A1"><h1 itemprop="inventionTitle">Test invention</h1>'+extra
class Routes(unittest.TestCase):
 def test_scope_and_status(self):
  self.assertEqual(build_patent_queries('wipo','solar cell'),['site:patentscope.wipo.int solar cell'])
  for source in PATENT_ROUTE_IDS:
   status=patent_route_status(source);self.assertFalse(status['automatic_fetch']);self.assertFalse(status['native_search']);self.assertEqual(status['state'],'unconfigured')
  with self.assertRaises(PatentPageError):build_patent_queries('wipo','site:evil.invalid solar')
 def test_record_url_only(self):
  self.assertEqual(patent_record_url('espacenet',E)['publication_number'],'EP1234567A1')
  self.assertEqual(patent_record_url('wipo',W)['document_id'],'WO2020123456')
  for source,url in [('espacenet','https://www.epo.org/news/EP1234567A1'),('wipo','https://patentscope.wipo.int/search/en/login.jsf?docId=WO2020123456'),('wipo',W+'&docId=WO2020999999'),('wipo',W.replace('patentscope.wipo.int','patentscope.wipo.int.evil.invalid')),('espacenet',E.replace('/patent/','/%70atent/'))]:
   with self.assertRaises(PatentPageError):patent_record_url(source,url)
 def test_actual_content_depth(self):
  row=parse_patent_page('espacenet',E,record());self.assertEqual(row['read_depth'],'metadata');self.assertIsNone(row['abstract'])
  row=parse_patent_page('espacenet',E,record('<section id="abstract">Saved abstract</section>'));self.assertEqual(row['read_depth'],'abstract');self.assertFalse(row['full_text'])
  row=parse_patent_page('espacenet',E,record('<section id="abstract">Saved abstract</section><section id="claims">1. Actual claim</section>'));self.assertEqual(row['read_depth'],'claims_and_abstract');self.assertIn('Actual claim',row['claims'])
 def test_mismatch_and_gates(self):
  for data in [record().replace('EP1234567A1','EP9999999A1'),record('<input type="password">'),'<title>Login</title>'+record(),'<h1>Patent news EP1234567A1</h1>']:
   with self.assertRaises(PatentPageError):parse_patent_page('espacenet',E,data)
  with self.assertRaises(PatentPageError):parse_patent_page('espacenet',E,record(),expected_publication='EP9999999A1')
 def test_wipo_docid_must_bind(self):
  with self.assertRaises(PatentPageError):parse_patent_page('wipo',W,record())
  row=parse_patent_page('wipo',W,record('<meta name="docId" content="WO2020123456">').replace('EP1234567A1','WO2020999999A1'));self.assertEqual(row['publication_number'],'WO2020999999A1')
  with self.assertRaises(PatentPageError):parse_patent_page('wipo',W,record('<meta name="docId" content="WO2020999999">'))
if __name__=='__main__':unittest.main()

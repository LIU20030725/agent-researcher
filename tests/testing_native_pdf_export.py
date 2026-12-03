import sys,unittest,socket
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from research_service.native_pdf_export import render_native_pdf,PDFExportError,report_hash
import pymupdf
class Export(unittest.TestCase):
 def test_chinese_table_links_without_network(self):
  report='# 中文结论\n\n正文中文。 [引用](https://example.org/source)\n\n|项目|数据|\n|---|---|\n|结果|42|\n\n<script>BAD_SCRIPT</script><img src="https://evil.invalid/track"><img src="file:///secret">'
  with patch.object(socket.socket,'connect',side_effect=AssertionError('network prohibited')):
   data=render_native_pdf(report,'研究报告',[{'url':'https://example.org/source','title':'已存来源'}])
  self.assertTrue(data.startswith(b'%PDF-'));doc=pymupdf.open(stream=data,filetype='pdf');text=''.join(page.get_text() for page in doc)
  for expected in ('研究报告','中文结论','项目','42','已存来源'):self.assertIn(expected,text)
  self.assertNotIn('BAD_SCRIPT',text);self.assertFalse(any(page.get_images() for page in doc))
  self.assertTrue(any(link.get('uri')=='https://example.org/source' for page in doc for link in page.get_links()))
 def test_bound_cached_png(self):
  import io
  from PIL import Image
  output=io.BytesIO();Image.new('RGB',(4,4),'red').save(output,format='PNG')
  data=render_native_pdf('text','title',[{'url':'https://example.org'}],[{'data':output.getvalue(),'source_url':'https://example.org','caption':'已存配图'}])
  doc=pymupdf.open(stream=data,filetype='pdf');self.assertTrue(any(page.get_images() for page in doc))
  self.assertIn('截图所示版本以原文为准', ''.join(page.get_text() for page in doc))
 def test_matching_opening_title_keeps_its_anchored_image(self):
  import io
  from PIL import Image
  png=io.BytesIO();Image.new('RGB',(64,48),'navy').save(png,format='PNG')
  source='https://example.org/docs'
  visual={'kind':'image','heading':'导航选型','title':'界面示例','position':'after_intro',
          'source_urls':[source],'visual_id':'a'*32,'data':png.getvalue()}
  data=render_native_pdf('# **导航选型**\n\n正文内容。\n\n## 技术条件','导航选型',[{'url':source}],visuals=[visual])
  with pymupdf.open(stream=data,filetype='pdf') as doc:
   text=''.join(page.get_text() for page in doc)
   self.assertEqual(text.count('导航选型'),1)
   self.assertIn('截图所示版本以原文为准',text)
   self.assertLess(text.index('正文内容'),text.index('界面示例'))
   self.assertTrue(any(link.get('uri')==source for page in doc for link in page.get_links()))
 def test_limits_and_unknown_image(self):
  with self.assertRaises(PDFExportError):render_native_pdf('x'*500001,'title',[])
  with self.assertRaises(PDFExportError):render_native_pdf('text','title',[],[{'data':b'bad','source_url':'https://unknown.invalid'}])
  for report_type in ('brief','research_report'):
   with self.assertRaisesRegex(PDFExportError,'too_many_images'):
    render_native_pdf('text','title',[],visuals=[{}]*17,report_type=report_type)
 def test_diagram_json_is_not_body(self):
  data=render_native_pdf('Text\n```research-diagram\n{"secret_schema":"junk"}\n```','title',[])
  text=''.join(page.get_text() for page in pymupdf.open(stream=data,filetype='pdf'))
  self.assertIn('Text',text);self.assertNotIn('secret_schema',text);self.assertNotIn('图解暂未展示',text)
if __name__=='__main__':unittest.main()

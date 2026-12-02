import sys,json,unittest,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from research_service.native_pdf_diagram import parse_diagram,diagram_png
from research_service.native_pdf_export import render_native_pdf
import pymupdf
S=[{'url':'https://example.org/source','title':'已存出处','aliases':['https://example.org/alias']}]
D={'title':'中文结构图','kind':'flow','nodes':[{'id':'a','label':'输入资料'},{'id':'b','label':'输出报告'}],'edges':[{'from':'a','to':'b','label':'整理'}],'source_urls':['https://example.org/alias#part']}
class Diagram(unittest.TestCase):
 def test_all_types_and_export(self):
  for kind in ('flow','mindmap','architecture'):
   d={**D,'kind':kind};parsed=parse_diagram(json.dumps(d),S);self.assertIsNotNone(parsed);self.assertTrue(diagram_png(parsed).startswith(b'\x89PNG'))
   result=render_native_pdf('Text\n```research-diagram\n'+json.dumps(d)+'\n```','title',S);doc=pymupdf.open(stream=result,filetype='pdf');text=''.join(p.get_text() for p in doc)
   self.assertIn('中文结构图',text);self.assertIn('输入资料',text);self.assertIn('根据资料整理',text);self.assertTrue(any(p.get_images() for p in doc))
   self.assertNotIn('NATIVE_PDF_DIAGRAM_',text)
 def test_strict_schema_binding(self):
  for mutate in (lambda d:d.update(svg='<svg/>'),lambda d:d.update(source_urls=['https://evil.invalid']),lambda d:d['nodes'][0].update(id=True),lambda d:d['edges'][0].update(to='absent'),lambda d:d.update(kind='script'),lambda d:d['nodes'].append(d['nodes'][0])):
   d=copy.deepcopy(D);mutate(d);self.assertIsNone(parse_diagram(json.dumps(d),S))
 def test_labels_are_text(self):
  d=copy.deepcopy(D);d['nodes'][0]['label']='<script>alert(1)</script>';self.assertTrue(diagram_png(parse_diagram(json.dumps(d),S)).startswith(b'\x89PNG'))
if __name__=='__main__':unittest.main()

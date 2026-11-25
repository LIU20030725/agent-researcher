"""Bounded saved-report PDF rendering using already-installed PyMuPDF.

No URLs or local files are fetched. Only supplied, validated PNG bytes may be
embedded. Call in a bounded worker: native parsing is not a resource sandbox.
"""
import hashlib,html,io,re
from urllib.parse import urlsplit

MAX_REPORT=500_000
MAX_PAGES=120
MAX_PDF=32*1024*1024

class PDFExportError(ValueError):pass

def report_hash(report):return hashlib.sha256(report.encode('utf-8')).hexdigest()

def _url(value):
 try:
  parsed=urlsplit(value)
  return value if parsed.scheme in ('https','http') and parsed.hostname and not parsed.username and not parsed.password else None
 except (ValueError,TypeError):return None

def render_native_pdf(report, title, sources, images=()):
 if not isinstance(report,str) or not report.strip() or len(report.encode('utf-8'))>MAX_REPORT:raise PDFExportError('invalid_report_size')
 if not isinstance(title,str) or len(title)>2000 or not isinstance(sources,list) or len(sources)>500:raise PDFExportError('invalid_report_metadata')
 import markdown
 from bs4 import BeautifulSoup
 import pymupdf
 # Diagram JSON is an internal representation, never dump it into the report.
 report=re.sub(r'```research-diagram[^\n]*\n[\s\S]*?```','\n（结构图请在 HTML 报告中查看。）\n',report)
 soup=BeautifulSoup(markdown.markdown(report,extensions=['tables','fenced_code']),'html.parser')
 allowed={'p','h1','h2','h3','h4','h5','h6','ul','ol','li','table','thead','tbody','tr','th','td','blockquote','pre','code','strong','em','b','i','br','hr','a','del','s'}
 for tag in list(soup.find_all(True)):
  if tag.parent is None:continue
  if tag.name in ('script','style','iframe','object','embed','svg','math','img','link','meta','base'):tag.decompose();continue
  if tag.name not in allowed:tag.unwrap();continue
  href=_url(tag.get('href')) if tag.name=='a' else None
  tag.attrs={}
  if href:tag['href']=href
 source_rows=[];known=set()
 for source in sources:
  if not isinstance(source,dict):continue
  url=_url(source.get('url'))
  if not url:continue
  known.add(url)
  for alias in [*(source.get('aliases') or []),source.get('representative_url')]:
   checked=_url(alias)
   if checked:known.add(checked)
  source_rows.append('<li><a href="'+html.escape(url,quote=True)+'">'+html.escape(str(source.get('title') or url))+'</a><p>'+html.escape(url)+'</p></li>')
 archive=pymupdf.Archive();figures=[];total=0
 if len(images)>12:raise PDFExportError('too_many_images')
 for index,item in enumerate(images):
  data=item.get('data');source_url=item.get('source_url')
  if source_url not in known or not isinstance(data,bytes) or not data.startswith(b'\x89PNG\r\n\x1a\n') or len(data)>2*1024*1024:raise PDFExportError('invalid_cached_image')
  from PIL import Image
  with Image.open(io.BytesIO(data)) as image:
   if image.format!='PNG' or image.width*image.height>16_000_000:raise PDFExportError('invalid_cached_image')
   image.verify()
  total+=len(data)
  if total>16*1024*1024:raise PDFExportError('images_too_large')
  name='saved-image-'+str(index)+'.png';archive.add((data,name))
  figures.append('<p><img src="'+name+'"/></p><p>'+html.escape(str(item.get('caption') or '来源配图，未进行视觉核实'))+' · <a href="'+html.escape(source_url,quote=True)+'">图片出处</a></p>')
 body='<h1>'+html.escape(title)+'</h1>'+str(soup)+''.join(figures)+'<h2>资料来源</h2><ol>'+''.join(source_rows)+'</ol>'
 css='body {font-family:sans-serif;font-size:11pt;line-height:1.6;color:#2c251f;background:#fffdf7} h1{font-size:22pt} h2{font-size:17pt} a{color:#8b3e2e} table{border-collapse:collapse;width:100%} th,td{border:1px solid #cfc5b4;padding:5px} pre{white-space:pre-wrap;font-size:9pt} img{max-width:100%} blockquote{border-left:2px solid #b59b7e;padding-left:10px}'
 story=pymupdf.Story(html=body,user_css=css,archive=archive)
 def rect(number,filled):
  if number>=MAX_PAGES:raise PDFExportError('pdf_page_limit')
  return pymupdf.Rect(0,0,595,842),pymupdf.Rect(48,48,547,794),None
 document=story.write_with_links(rect)
 try:
  data=document.tobytes(garbage=3,deflate=True)
  if len(data)>MAX_PDF:raise PDFExportError('pdf_size_limit')
  return data
 finally:document.close()

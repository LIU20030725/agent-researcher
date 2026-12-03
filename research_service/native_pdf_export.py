"""Bounded saved-report PDF rendering using already-installed PyMuPDF.

No URLs or local files are fetched. Only supplied, validated PNG bytes may be
embedded. Call in a bounded worker: native parsing is not a resource sandbox.
"""
import hashlib,html,io,re
from urllib.parse import urlsplit
from .native_visual_limits import EXTENDED_MAX_PDF, LEGACY_ITEM_LIMIT, MAX_PDF, extended_visuals, visual_bundle_bytes

MAX_REPORT=500_000
MAX_PAGES=120

class PDFExportError(ValueError):pass

def report_hash(report):return hashlib.sha256(report.encode('utf-8')).hexdigest()

def _url(value):
 try:
  parsed=urlsplit(value)
  return value if parsed.scheme in ('https','http') and parsed.hostname and not parsed.username and not parsed.password else None
 except (ValueError,TypeError):return None

def render_native_pdf(report, title, sources, images=(), visuals=(), language='chinese', report_type='research_report'):
 if not isinstance(report,str) or not report.strip() or len(report.encode('utf-8'))>MAX_REPORT:raise PDFExportError('invalid_report_size')
 if not isinstance(title,str) or len(title)>2000 or not isinstance(sources,list) or len(sources)>500:raise PDFExportError('invalid_report_metadata')
 import markdown
 from bs4 import BeautifulSoup
 import pymupdf
 from .native_pdf_diagram import parse_diagram,diagram_png
 from .native_report_numbering import number_soup_headings,NUMBERED_REPORT_CSS
 from .native_report_notes import mark_report_notes,REPORT_NOTE_CSS
 from .native_visual_render import insert_visuals,source_image_provenance
 extended=extended_visuals(report_type)
 diagrams=[]
 def replace_diagram(match):
  if not extended and len(diagrams)>=12:return '\n\n'
  diagram=parse_diagram(match.group(1),sources)
  if diagram is None:return '\n\n'
  diagrams.append(diagram)
  return '\nNATIVE_PDF_DIAGRAM_'+str(len(diagrams)-1)+'\n'
 report=re.sub(r'^```research-diagram[ \t]*\r?\n([\s\S]*?)^```[ \t]*$',replace_diagram,report,flags=re.M)
 soup=BeautifulSoup(markdown.markdown(report,extensions=['tables','fenced_code']),'html.parser')
 allowed={'p','h1','h2','h3','h4','h5','h6','ul','ol','li','table','thead','tbody','tr','th','td','blockquote','pre','code','strong','em','b','i','br','hr','a','del','s'}
 for tag in list(soup.find_all(True)):
  if tag.parent is None:continue
  if tag.name in ('script','style','iframe','object','embed','svg','math','img','link','meta','base'):tag.decompose();continue
  if tag.name not in allowed:tag.unwrap();continue
  href=_url(tag.get('href')) if tag.name=='a' else None
  tag.attrs={}
  if href:tag['href']=href
 mark_report_notes(soup)
 diagram_placeholders={f'NATIVE_PDF_DIAGRAM_{index}' for index in range(len(diagrams))}
 for paragraph in soup.find_all('p', recursive=False):
  if paragraph.get_text() in diagram_placeholders:
   paragraph['data-report-diagram-slot']=''
  elif 'native-report-note' not in paragraph.get('class', []):
   paragraph['class']=['native-report-paragraph']
 headings=number_soup_headings(soup,title)
 report_title='' if headings and headings[0]['is_title'] else '<h1>'+html.escape(title)+'</h1>'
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
 if len(images)>12 or (not extended and len(visuals)>LEGACY_ITEM_LIMIT):raise PDFExportError('too_many_images')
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
  figures.append('<p><img src="'+name+'"/></p><p>'+html.escape(str(item.get('caption') or '来源图片'))+' · '+source_image_provenance(language)+' · <a href="'+html.escape(source_url,quote=True)+'">图片出处</a></p>')
 for index,item in enumerate(visuals):
  data=item.get('data')
  if not isinstance(data,bytes) or not data.startswith(b'\x89PNG\r\n\x1a\n') or len(data)>2*1024*1024 or any(url not in known for url in item.get('source_urls',[])):raise PDFExportError('invalid_cached_image')
  from PIL import Image
  with Image.open(io.BytesIO(data)) as image:
   if image.format!='PNG' or image.width*image.height>4_000_000:raise PDFExportError('invalid_cached_image')
   image.verify()
  total+=len(data)
  if total>(visual_bundle_bytes(report_type) if extended else 16*1024*1024):raise PDFExportError('images_too_large')
  archive.add((data,'visual-'+item['visual_id']+'.png'))
 if visuals:
  insert_visuals(soup,visuals,lambda item:'visual-'+item['visual_id']+'.png',language=language)
 for anchor in soup.find_all('a'):
  if anchor.get('href') in known:anchor['class']=['native-citation']
 diagram_html=str(soup)
 for index,diagram in enumerate(diagrams):
  name='diagram-'+str(index)+'.png'
  data=diagram_png(diagram)
  if extended:
   total+=len(data)
   if total>visual_bundle_bytes(report_type):raise PDFExportError('images_too_large')
  archive.add((data,name))
  references='；'.join('<a href="'+html.escape(diagram['source_refs'][i],quote=True)+'">'+html.escape(str(sources[i].get('title') or sources[i]['url']))+'</a>' for i in diagram['source_indices'])
  labels='<ul>'+''.join('<li>'+html.escape(node['label'])+'</li>' for node in diagram['nodes'])+'</ul>'
  figure='<h3>'+html.escape(diagram['title'])+'</h3><p><img src="'+name+'"/></p><p>根据资料整理 · '+references+'</p>'+labels
  diagram_html=diagram_html.replace('<p data-report-diagram-slot="">NATIVE_PDF_DIAGRAM_'+str(index)+'</p>',figure)
 body=report_title+diagram_html+(''.join(figures) if not visuals else '')+'<h2>资料来源</h2><ol class="source-list">'+''.join(source_rows)+'</ol>'
 css='body {font-family:sans-serif;font-size:11pt;line-height:1.6;color:#2c251f;background:#fffdf7} h1{font-size:22pt} h2{font-size:17pt} a{color:#8b3e2e} table{border-collapse:collapse;width:100%} th,td{border:1px solid #cfc5b4;padding:5px} pre{white-space:pre-wrap;font-size:9pt} img{max-width:100%} blockquote{border-left:2px solid #b59b7e;padding-left:10px} .native-citation,figcaption,.source-list{font-size:9.5pt;color:#6f665d} figcaption a,.source-list a{font-size:9.5pt;color:#6f665d} figure{margin:14pt 0}'
 paragraphs='.native-report-paragraph{margin:9pt 0 11pt}' + ('.native-report-paragraph{text-indent:2em}' if language == 'chinese' else '')
 story=pymupdf.Story(html=body,user_css=css+paragraphs+NUMBERED_REPORT_CSS+REPORT_NOTE_CSS,archive=archive)
 def rect(number,filled):
  if number>=MAX_PAGES+(2*(len(visuals)+len(diagrams)) if extended else 0):raise PDFExportError('pdf_page_limit')
  return pymupdf.Rect(0,0,595,842),pymupdf.Rect(48,48,547,794),None
 document=story.write_with_links(rect)
 try:
  data=document.tobytes(garbage=3,deflate=True)
  if len(data)>(EXTENDED_MAX_PDF if extended else MAX_PDF):raise PDFExportError('pdf_size_limit')
  return data
 finally:document.close()

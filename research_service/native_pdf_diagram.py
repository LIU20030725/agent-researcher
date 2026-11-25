"""Finite research-diagram schema -> local raster. No model SVG or resources."""
import json,math,re
from urllib.parse import urlsplit,urlunsplit

def _key(value):
 try:
  u=urlsplit(value)
  if u.scheme not in ('https','http') or not u.hostname or u.username or u.password:return None
  return urlunsplit((u.scheme,u.netloc.lower(),u.path or '/',u.query,''))
 except (TypeError,ValueError):return None

def parse_diagram(raw,sources):
 if not isinstance(raw,str) or len(raw)>16000:return None
 def obj(value,keys):return isinstance(value,dict) and not (value.keys()-set(keys))
 def text(value,limit):return isinstance(value,str) and bool(value.strip()) and len(value)<=limit
 try:
  d=json.loads(raw)
  if not obj(d,['title','kind','nodes','edges','source_urls']) or not text(d.get('title'),180) or d.get('kind') not in ('flow','mindmap','architecture'):return None
  if not isinstance(d.get('nodes'),list) or not 1<=len(d['nodes'])<=24 or not isinstance(d.get('edges'),list) or len(d['edges'])>40:return None
  if not isinstance(d.get('source_urls'),list) or not 1<=len(d['source_urls'])<=12:return None
  ids=set()
  for node in d['nodes']:
   if not obj(node,['id','label']) or not isinstance(node.get('id'),str) or not re.fullmatch('[A-Za-z][A-Za-z0-9_-]{0,31}',node['id']) or node['id'] in ids or not text(node.get('label'),180):return None
   ids.add(node['id'])
  for edge in d['edges']:
   if not obj(edge,['from','to','label']) or not isinstance(edge.get('from'),str) or not isinstance(edge.get('to'),str) or edge['from'] not in ids or edge['to'] not in ids or ('label' in edge and not text(edge['label'],80)):return None
  lookup={}
  for index,source in enumerate(sources):
   urls=[source.get('url'),source.get('representative_url'),*(source.get('aliases') if isinstance(source.get('aliases'),list) else []),*[o.get('url') for o in source.get('observations',[]) if isinstance(o,dict)]]
   for url in urls:
    key=_key(url)
    if key:lookup.setdefault(key,index)
  if any(not isinstance(url,str) or not _key(url) or _key(url) not in lookup for url in d['source_urls']):return None
  return {**d,'source_indices':list(dict.fromkeys(lookup[_key(url)] for url in d['source_urls'])), 'source_refs':dict((lookup[_key(url)],url) for url in d['source_urls'])}
 except (ValueError,TypeError,KeyError):return None

def diagram_png(diagram):
 import pymupdf
 nodes=diagram['nodes'];positions={};w,h=180,80
 if diagram['kind']=='mindmap' and len(nodes)>1:
  radius=max(190,(len(nodes)-1)*20);width=2*radius+w+60;height=2*radius+h+60
  positions[nodes[0]['id']]=(width/2,height/2)
  for i,node in enumerate(nodes[1:]):
   angle=i*2*math.pi/(len(nodes)-1)-math.pi/2;positions[node['id']]=(width/2+math.cos(angle)*radius,height/2+math.sin(angle)*radius)
 else:
  columns=min(3,len(nodes));width=columns*240;height=math.ceil(len(nodes)/columns)*140
  for i,node in enumerate(nodes):positions[node['id']]=(i%columns*240+120,i//columns*140+70)
 doc=pymupdf.open();page=doc.new_page(width=width,height=height)
 try:
  for edge in diagram['edges']:
   x1,y1=positions[edge['from']];x2,y2=positions[edge['to']];angle=math.atan2(y2-y1,x2-x1);dx,dy=math.cos(angle),math.sin(angle);dist=min(w/2/max(abs(dx),.001),h/2/max(abs(dy),.001));x1+=dx*dist;y1+=dy*dist;x2-=dx*dist;y2-=dy*dist
   page.draw_line((x1,y1),(x2,y2),color=(.62,.55,.47),width=1.5)
   page.draw_polyline([(x2-8*dx+4*dy,y2-8*dy-4*dx),(x2,y2),(x2-8*dx-4*dy,y2-8*dy+4*dx)],color=(.62,.55,.47),width=1.5)
   if edge.get('label'):page.insert_text(((x1+x2)/2,(y1+y2)/2-5),edge['label'][:24],fontname='china-s',fontsize=9)
  for node in nodes:
   x,y=positions[node['id']];page.draw_rect(pymupdf.Rect(x-w/2,y-h/2,x+w/2,y+h/2),color=(.70,.64,.55),fill=(1,.99,.97))
   label=node['label'];lines=[label[i:i+13] for i in range(0,min(len(label),39),13)]
   if len(label)>39:lines[-1]+='…'
   page.insert_textbox(pymupdf.Rect(x-w/2+8,y-h/2+10,x+w/2-8,y+h/2-5),'\n'.join(lines),fontname='china-s',fontsize=11,align=1)
  return page.get_pixmap(matrix=pymupdf.Matrix(1.3,1.3),alpha=False).tobytes('png')
 finally:doc.close()

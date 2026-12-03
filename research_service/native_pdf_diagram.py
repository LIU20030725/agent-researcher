"""Finite research-diagram schema -> local raster. No model SVG or resources."""
from collections import defaultdict, deque
import json,math,re
import textwrap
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

NODE_WIDTH, NODE_HEIGHT = 156, 66
LANE_SPACING, ROW_SPACING, SIDE_MARGIN = 180, 130, 40


def _layered_layout(nodes, edges):
    ids = [node['id'] for node in nodes]
    outgoing, incoming = defaultdict(list), defaultdict(list)
    for index, edge in enumerate(edges):
        outgoing[edge['from']].append(index)
        incoming[edge['to']].append(index)
    remaining = {node: len(incoming[node]) for node in ids}
    ready = deque(node for node in ids if remaining[node] == 0)
    generations = dict.fromkeys(ids, 0)
    processed = set()
    while len(processed) < len(ids):
        # A cycle has no next root. Break its ordering at the first remaining
        # node, retaining every edge for routing, including self-loops.
        node = ready.popleft() if ready else next(node for node in ids if node not in processed)
        processed.add(node)
        for index in outgoing[node]:
            target = edges[index]['to']
            if target in processed:
                continue
            generations[target] = max(generations[target], generations[node] + 1)
            remaining[target] -= 1
            if remaining[target] == 0:
                ready.append(target)

    groups = defaultdict(list)
    for node in ids:
        groups[generations[node]].append(node)
    rows = [group[index:index+3] for _, group in sorted(groups.items()) for index in range(0, len(group), 3)]
    width = max(map(len, rows)) * LANE_SPACING + 2 * SIDE_MARGIN
    height = len(rows) * ROW_SPACING + 24
    positions = {}
    row_by_node = {}
    for row, members in enumerate(rows):
        for column, node in enumerate(members):
            positions[node] = (width/2 + (column - (len(members)-1)/2) * LANE_SPACING, 64 + row * ROW_SPACING)
            row_by_node[node] = row

    def port(edges_at_node, index):
        return 0 if len(edges_at_node) == 1 else 84 * (edges_at_node.index(index) / (len(edges_at_node)-1) - .5)

    routes = []
    for index, edge in enumerate(edges):
        start, end = edge['from'], edge['to']
        x1, y1 = positions[start]
        x2, y2 = positions[end]
        x1 += port(outgoing[start], index)
        x2 += port(incoming[end], index)
        y1 += NODE_HEIGHT/2
        y2 -= NODE_HEIGHT/2
        lane = (index % 8) * 5
        if row_by_node[end] == row_by_node[start] + 1:
            middle = y1 + 12 + lane
            points = [(x1, y1), (x1, middle), (x2, middle), (x2, y2)]
        else:
            rail = 9 + 5 * (index % 5)
            if x1 + x2 >= width:
                rail = width - rail
            points = [(x1, y1), (x1, y1+12+lane), (rail, y1+12+lane),
                      (rail, y2-12-lane/2), (x2, y2-12-lane/2), (x2, y2)]
        routes.append(points)
    return width, height, positions, routes


def diagram_layout(diagram):
    nodes, edges = diagram['nodes'], diagram['edges']
    if diagram['kind'] != 'mindmap' or len(nodes) == 1:
        return _layered_layout(nodes, edges)
    radius = max(190, (len(nodes)-1)*20)
    width, height = 2*radius+NODE_WIDTH+60, 2*radius+NODE_HEIGHT+60
    positions = {nodes[0]['id']: (width/2, height/2)}
    for i, node in enumerate(nodes[1:]):
        angle = i*2*math.pi/(len(nodes)-1)-math.pi/2
        positions[node['id']] = (width/2+math.cos(angle)*radius, height/2+math.sin(angle)*radius)
    routes = []
    for edge in edges:
        x1, y1 = positions[edge['from']]
        x2, y2 = positions[edge['to']]
        if edge['from'] == edge['to']:
            right, top = x1+NODE_WIDTH/2, y1-NODE_HEIGHT/2
            routes.append([(right, y1), (right+12, y1), (right+12, top-12), (x1, top-12), (x1, top)])
            continue
        angle = math.atan2(y2-y1, x2-x1)
        dx, dy = math.cos(angle), math.sin(angle)
        distance = min(NODE_WIDTH/2/max(abs(dx), .001), NODE_HEIGHT/2/max(abs(dy), .001))
        routes.append([(x1+dx*distance, y1+dy*distance), (x2-dx*distance, y2-dy*distance)])
    return width, height, positions, routes


def diagram_png(diagram):
 import pymupdf
 width,height,positions,routes=diagram_layout(diagram);w,h=NODE_WIDTH,NODE_HEIGHT
 doc=pymupdf.open();page=doc.new_page(width=width,height=height)
 try:
  for edge,points in zip(diagram['edges'],routes):
   (x1,y1),(x2,y2)=points[-2:];angle=math.atan2(y2-y1,x2-x1);dx,dy=math.cos(angle),math.sin(angle)
   page.draw_polyline(points,color=(.62,.55,.47),width=1.5)
   page.draw_polyline([(x2-8*dx+4*dy,y2-8*dy-4*dx),(x2,y2),(x2-8*dx-4*dy,y2-8*dy+4*dx)],color=(.62,.55,.47),width=1.5)
   if edge.get('label'):
    (ax,ay),(bx,by)=max(zip(points,points[1:]),key=lambda pair:(abs(pair[1][0]-pair[0][0]),abs(pair[1][1]-pair[0][1])))
    x,y=(ax+bx)/2,(ay+by)/2
    label=edge['label'][:14];x=max(65,min(width-65,x))
    page.insert_text((x-pymupdf.get_text_length(label,fontname='china-s',fontsize=9)/2,max(10,y-4)),label,fontname='china-s',fontsize=9)
  for node in diagram['nodes']:
   x,y=positions[node['id']];page.draw_rect(pymupdf.Rect(x-w/2,y-h/2,x+w/2,y+h/2),color=(.70,.64,.55),fill=(1,.99,.97))
   lines=textwrap.wrap(node['label'],width=13,max_lines=3,placeholder='…')
   for index,line in enumerate(lines):
    length=pymupdf.get_text_length(line,fontname='china-s',fontsize=10.5)
    page.insert_text((x-length/2,y-(len(lines)-1)*7+index*14+3),line,fontname='china-s',fontsize=10.5)
  return page.get_pixmap(matrix=pymupdf.Matrix(1.3,1.3),alpha=False).tobytes('png')
 finally:doc.close()

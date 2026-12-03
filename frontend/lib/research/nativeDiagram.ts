import {NativeSource, escapeHtml, publicSourceUrl, sourceLookup} from './nativeEvidence';
type Diagram = {title: string; kind: 'flow' | 'mindmap' | 'architecture'; nodes: {id: string; label: string}[]; edges: {from: string; to: string; label?: string}[]; source_urls: string[]};
const objectKeys = (value: unknown, keys: string[]) => !!value && typeof value === 'object' && !Array.isArray(value) && Object.keys(value).every(key => keys.includes(key));
const text = (value: unknown, max: number): value is string => typeof value === 'string' && !!value.trim() && value.length <= max;
function parse(raw: string, sources: NativeSource[]): Diagram | null {
  if (raw.length > 16000) return null;
  try {
    const data = JSON.parse(raw) as Diagram;
    if (!objectKeys(data, ['title', 'kind', 'nodes', 'edges', 'source_urls']) || !text(data.title, 180) || !['flow', 'mindmap', 'architecture'].includes(data.kind) || !Array.isArray(data.nodes) || !data.nodes.length || data.nodes.length > 24 || !Array.isArray(data.edges) || data.edges.length > 40 || !Array.isArray(data.source_urls) || !data.source_urls.length || data.source_urls.length > 12) return null;
    const ids = new Set<string>();
    for (const node of data.nodes) {if (!objectKeys(node, ['id', 'label']) || typeof node.id !== 'string' || !/^[a-zA-Z][a-zA-Z0-9_-]{0,31}$/.test(node.id) || ids.has(node.id) || !text(node.label, 180)) return null; ids.add(node.id);}
    for (const edge of data.edges) if (!objectKeys(edge, ['from', 'to', 'label']) || typeof edge.from !== 'string' || typeof edge.to !== 'string' || !ids.has(edge.from) || !ids.has(edge.to) || (edge.label !== undefined && !text(edge.label, 80))) return null;
    const find = sourceLookup(sources);
    if (data.source_urls.some(url => typeof url !== 'string' || !publicSourceUrl(url) || find(url) === undefined)) return null;
    return data;
  } catch {return null;}
}
function lines(label: string, max = 11) {
  let characters = Array.from(label.trim().replace(/\s+/g, ' '));
  const rows = [];
  while (characters.length && rows.length < 3) {
    const space = characters.slice(0, max + 1).lastIndexOf(' ');
    const limit = characters.length <= max || space < max / 2 ? max : space;
    rows.push(characters.slice(0, limit).join('').trim());
    characters = Array.from(characters.slice(limit).join('').trimStart());
  }
  if (characters.length) rows[rows.length - 1] = Array.from(rows[rows.length - 1]).slice(0, -1).join('') + '…';
  return rows;
}

type Point = {x: number; y: number};
const NODE_WIDTH = 156, NODE_HEIGHT = 66;
const LANE_SPACING = 180, ROW_SPACING = 130, SIDE_MARGIN = 40;

function layeredLayout(diagram: Diagram) {
  const ids = diagram.nodes.map(node => node.id);
  const outgoing = new Map(ids.map(id => [id, [] as number[]]));
  const incoming = new Map(ids.map(id => [id, [] as number[]]));
  diagram.edges.forEach((edge, index) => {
    outgoing.get(edge.from)!.push(index);
    incoming.get(edge.to)!.push(index);
  });
  const remaining = new Map(ids.map(id => [id, incoming.get(id)!.length]));
  const ready = ids.filter(id => remaining.get(id) === 0);
  const generations = new Map(ids.map(id => [id, 0]));
  const processed = new Set<string>();
  while (processed.size < ids.length) {
    // Start a deterministic row when remaining nodes form a cycle. Their
    // backward edges are routed around the boxes below.
    const id = ready.shift() ?? ids.find(node => !processed.has(node))!;
    processed.add(id);
    for (const index of outgoing.get(id)!) {
      const target = diagram.edges[index].to;
      if (processed.has(target)) continue;
      generations.set(target, Math.max(generations.get(target)!, generations.get(id)! + 1));
      const indegree = remaining.get(target)! - 1;
      remaining.set(target, indegree);
      if (indegree === 0) ready.push(target);
    }
  }

  const groups = new Map<number, string[]>();
  for (const id of ids) {
    const generation = generations.get(id)!;
    if (!groups.has(generation)) groups.set(generation, []);
    groups.get(generation)!.push(id);
  }
  const rows: string[][] = [];
  for (const [, group] of [...groups].sort(([left], [right]) => left - right)) {
    for (let index = 0; index < group.length; index += 3) rows.push(group.slice(index, index + 3));
  }
  const width = Math.max(...rows.map(row => row.length)) * LANE_SPACING + 2 * SIDE_MARGIN;
  const height = rows.length * ROW_SPACING + 24;
  const positions = new Map<string, Point>();
  const rowByNode = new Map<string, number>();
  rows.forEach((members, row) => members.forEach((id, column) => {
    positions.set(id, {x: width / 2 + (column - (members.length - 1) / 2) * LANE_SPACING, y: 64 + row * ROW_SPACING});
    rowByNode.set(id, row);
  }));
  const port = (edges: number[], index: number) => edges.length === 1 ? 0 : 84 * (edges.indexOf(index) / (edges.length - 1) - .5);
  const routes = diagram.edges.map((edge, index) => {
    const from = positions.get(edge.from)!, to = positions.get(edge.to)!;
    const x1 = from.x + port(outgoing.get(edge.from)!, index), x2 = to.x + port(incoming.get(edge.to)!, index);
    const y1 = from.y + NODE_HEIGHT / 2, y2 = to.y - NODE_HEIGHT / 2;
    const lane = (index % 8) * 5;
    if (rowByNode.get(edge.to) === rowByNode.get(edge.from)! + 1) {
      const middle = y1 + 12 + lane;
      return [{x: x1, y: y1}, {x: x1, y: middle}, {x: x2, y: middle}, {x: x2, y: y2}];
    }
    const inset = 9 + 5 * (index % 5), rail = x1 + x2 >= width ? width - inset : inset;
    const exit = y1 + 12 + lane, entry = y2 - 12 - lane / 2;
    return [{x: x1, y: y1}, {x: x1, y: exit}, {x: rail, y: exit}, {x: rail, y: entry}, {x: x2, y: entry}, {x: x2, y: y2}];
  });
  return {width, height, positions, routes};
}

export function diagramLayout(diagram: Diagram) {
  if (diagram.kind !== 'mindmap' || diagram.nodes.length === 1) return layeredLayout(diagram);
  const radius = Math.max(190, (diagram.nodes.length - 1) * 20);
  const width = 2 * radius + NODE_WIDTH + 60, height = 2 * radius + NODE_HEIGHT + 60;
  const positions = new Map<string, Point>([[diagram.nodes[0].id, {x: width / 2, y: height / 2}]]);
  diagram.nodes.slice(1).forEach((node, index) => {
    const angle = index * Math.PI * 2 / (diagram.nodes.length - 1) - Math.PI / 2;
    positions.set(node.id, {x: width / 2 + Math.cos(angle) * radius, y: height / 2 + Math.sin(angle) * radius});
  });
  const routes = diagram.edges.map(edge => {
    const from = positions.get(edge.from)!, to = positions.get(edge.to)!;
    if (edge.from === edge.to) {
      const right = from.x + NODE_WIDTH / 2, top = from.y - NODE_HEIGHT / 2;
      return [{x: right, y: from.y}, {x: right + 12, y: from.y}, {x: right + 12, y: top - 12}, {x: from.x, y: top - 12}, {x: from.x, y: top}];
    }
    const angle = Math.atan2(to.y - from.y, to.x - from.x), dx = Math.cos(angle), dy = Math.sin(angle);
    const distance = Math.min(NODE_WIDTH / 2 / Math.max(Math.abs(dx), .001), NODE_HEIGHT / 2 / Math.max(Math.abs(dy), .001));
    return [{x: from.x + distance * dx, y: from.y + distance * dy}, {x: to.x - distance * dx, y: to.y - distance * dy}];
  });
  return {width, height, positions, routes};
}

/** Generate fixed SVG primitives only; model-supplied SVG, callbacks, URLs and attributes are never interpreted. */
export function renderControlledDiagram(raw: string, sources: NativeSource[]): string | null {
  const diagram = parse(raw, sources);
  if (!diagram) return null;
  const {width, height, positions, routes} = diagramLayout(diagram);
  const edges = diagram.edges.map((edge, index) => {
    const points = routes[index];
    const before = points[points.length - 2], {x: x2, y: y2} = points[points.length - 1];
    const angle = Math.atan2(y2 - before.y, x2 - before.x), dx = Math.cos(angle), dy = Math.sin(angle);
    const arrow = `${x2},${y2} ${x2 - 9 * dx + 4 * dy},${y2 - 9 * dy - 4 * dx} ${x2 - 9 * dx - 4 * dy},${y2 - 9 * dy + 4 * dx}`;
    const segments = points.slice(1).map((end, segment) => [points[segment], end]);
    const labelRoom = ([left, right]: Point[]) => Math.abs(left.x - right.x) * 100 + Math.abs(left.y - right.y);
    const [start, end] = segments.reduce((best, pair) => labelRoom(pair) > labelRoom(best) ? pair : best);
    const label = edge.label ? `<text x="${Math.max(75, Math.min(width - 75, (start.x + end.x) / 2))}" y="${Math.max(12, (start.y + end.y) / 2 - 5)}" text-anchor="middle" font-size="10" fill="#655346">${escapeHtml(edge.label.slice(0, 14))}</text>` : '';
    return `<g><polyline points="${points.map(point => `${point.x},${point.y}`).join(' ')}" fill="none" stroke="#9e8b78" stroke-width="1.7" stroke-linejoin="round"/><polygon points="${arrow}" fill="#9e8b78"/>${label}</g>`;
  }).join('');
  const nodes = diagram.nodes.map(node => {
    const point = positions.get(node.id)!, rows = lines(node.label);
    return `<g><title>${escapeHtml(node.label)}</title><rect x="${point.x - NODE_WIDTH / 2}" y="${point.y - NODE_HEIGHT / 2}" width="${NODE_WIDTH}" height="${NODE_HEIGHT}" rx="4" fill="#fffdf7" stroke="#b4a28d"/><text text-anchor="middle" font-size="13" fill="#30271f">${rows.map((row, index) => `<tspan x="${point.x}" y="${point.y - (rows.length - 1) * 8 + index * 16 + 4}">${escapeHtml(row)}</tspan>`).join('')}</text></g>`;
  }).join('');
  const find = sourceLookup(sources), indices = [...new Set(diagram.source_urls.map(url => find(url)!))];
  const references = indices.map(index => {const source = sources[index], url = publicSourceUrl(source.representative_url || source.url) || diagram.source_urls.find(item => find(item) === index)!; return `<a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(source.title || '来源 ' + (index + 1))}</a>`;}).join('；');
  return `<figure class="native-diagram"><figcaption><strong>${escapeHtml(diagram.title)}</strong></figcaption><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="${escapeHtml(diagram.title)}" style="width:100%;height:auto;max-width:${width}px"><title>${escapeHtml(diagram.title)}</title>${edges}${nodes}</svg><figcaption style="font-size:12px;color:#6f665d">根据资料整理 · ${references}</figcaption></figure>`;
}
export function prepareControlledDiagrams(markdown: string, sources: NativeSource[], extended = false) {
  const figures: string[] = [];
  let diagramBytes = 0;
  const processed = markdown.replace(/^```research-diagram[ \t]*\r?\n([\s\S]*?)^```[ \t]*$/gm, (_whole, raw: string) => {
    if (!extended && figures.length >= 12) return '\n\n';
    const figure = renderControlledDiagram(raw, sources);
    if (!figure) return '\n\n';
    if (extended) {
      diagramBytes += new TextEncoder().encode(figure).byteLength;
      if (diagramBytes > 64_000_000) throw Error('报告结构图超过本地渲染容量。');
    }
    figures.push(figure);
    return '\nNATIVE_RESEARCH_DIAGRAM_SLOT_' + (figures.length - 1) + '\n';
  });
  return {markdown: processed, figures};
}

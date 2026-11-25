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
function lines(label: string, max = 14) {const characters = Array.from(label), rows = []; for (let i = 0; i < Math.min(characters.length, max * 3); i += max) rows.push(characters.slice(i, i + max).join('')); if (characters.length > max * 3) rows[rows.length - 1] += '…'; return rows;}

/** Generate fixed SVG primitives only; model-supplied SVG, callbacks, URLs and attributes are never interpreted. */
export function renderControlledDiagram(raw: string, sources: NativeSource[]): string | null {
  const diagram = parse(raw, sources);
  if (!diagram) return null;
  const positions = new Map<string, {x: number; y: number}>();
  const nodeWidth = 200, nodeHeight = 92;
  let width = 820, height: number;
  if (diagram.kind === 'mindmap' && diagram.nodes.length > 1) {
    const radius = Math.max(210, (diagram.nodes.length - 1) * 22); width = radius * 2 + nodeWidth + 80; height = radius * 2 + nodeHeight + 80;
    positions.set(diagram.nodes[0].id, {x: width / 2, y: height / 2});
    diagram.nodes.slice(1).forEach((node, index) => {const angle = index * Math.PI * 2 / (diagram.nodes.length - 1) - Math.PI / 2; positions.set(node.id, {x: width / 2 + Math.cos(angle) * radius, y: height / 2 + Math.sin(angle) * radius});});
  } else {
    const columns = Math.min(3, diagram.nodes.length), rows = Math.ceil(diagram.nodes.length / columns); width = columns * 270 + 20; height = rows * 170 + 20;
    diagram.nodes.forEach((node, index) => positions.set(node.id, {x: index % columns * 270 + 135, y: Math.floor(index / columns) * 170 + 85}));
  }
  const edges = diagram.edges.map(edge => {
    const from = positions.get(edge.from)!, to = positions.get(edge.to)!;
    const angle = Math.atan2(to.y - from.y, to.x - from.x), dx = Math.cos(angle), dy = Math.sin(angle);
    const startDistance = Math.min(nodeWidth / 2 / Math.max(Math.abs(dx), .001), nodeHeight / 2 / Math.max(Math.abs(dy), .001));
    const endDistance = startDistance;
    const x1 = from.x + dx * startDistance, y1 = from.y + dy * startDistance, x2 = to.x - dx * endDistance, y2 = to.y - dy * endDistance;
    const arrow = `${x2},${y2} ${x2 - 9 * dx + 4 * dy},${y2 - 9 * dy - 4 * dx} ${x2 - 9 * dx - 4 * dy},${y2 - 9 * dy + 4 * dx}`;
    return `<g><line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="#9e8b78" stroke-width="1.5"/><polygon points="${arrow}" fill="#9e8b78"/>${edge.label ? `<text x="${(x1 + x2) / 2}" y="${(y1 + y2) / 2 - 7}" text-anchor="middle" font-size="11" fill="#655346">${escapeHtml(edge.label.slice(0, 32))}</text>` : ''}</g>`;
  }).join('');
  const nodes = diagram.nodes.map(node => {
    const point = positions.get(node.id)!, rows = lines(node.label);
    return `<g><title>${escapeHtml(node.label)}</title><rect x="${point.x - nodeWidth / 2}" y="${point.y - nodeHeight / 2}" width="${nodeWidth}" height="${nodeHeight}" rx="4" fill="#fffdf7" stroke="#b4a28d"/><text text-anchor="middle" font-size="13" fill="#30271f">${rows.map((row, index) => `<tspan x="${point.x}" y="${point.y - (rows.length - 1) * 9 + index * 18 + 4}">${escapeHtml(row)}</tspan>`).join('')}</text></g>`;
  }).join('');
  const find = sourceLookup(sources), indices = [...new Set(diagram.source_urls.map(url => find(url)!))];
  const references = indices.map(index => {const source = sources[index], url = publicSourceUrl(source.representative_url || source.url) || diagram.source_urls.find(item => find(item) === index)!; return `<a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(source.title || '来源 ' + (index + 1))}</a>`;}).join('；');
  return `<figure class="native-diagram"><figcaption><strong>${escapeHtml(diagram.title)}</strong></figcaption><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="${escapeHtml(diagram.title)}" style="width:100%;height:auto;max-height:760px"><title>${escapeHtml(diagram.title)}</title>${edges}${nodes}</svg><figcaption style="font-size:12px;color:#6f665d">根据资料整理 · ${references}</figcaption></figure>`;
}
export function prepareControlledDiagrams(markdown: string, sources: NativeSource[]) {
  const figures: string[] = [];
  const processed = markdown.replace(/^```research-diagram[ \t]*\r?\n([\s\S]*?)^```[ \t]*$/gm, (whole, raw: string) => {
    const figure = renderControlledDiagram(raw, sources);
    figures.push(figure || '<details class="native-diagram-unavailable"><summary>图解暂未展示</summary><p>图解格式或已保存来源不完整，保留原文供核对。</p><pre>' + escapeHtml(whole) + '</pre></details>');
    return '\nNATIVE_RESEARCH_DIAGRAM_SLOT_' + (figures.length - 1) + '\n';
  });
  return {markdown: processed, figures};
}

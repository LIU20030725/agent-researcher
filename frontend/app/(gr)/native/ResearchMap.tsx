'use client';
import {useEffect, useMemo, useRef, useState} from 'react';
import {nodeReadingTarget, nodeProgressLabel} from '@/lib/research/nativeProjectNavigation';
import type {ResearchNode} from '@/lib/research/nativeProjects';

type Point = {x: number; y: number};
type Camera = Point & {scale: number};
type MapState = {camera: Camera; collapsed: string[]; offsets: Record<string, Point>};
const initial: MapState = {camera: {x: 40, y: 100, scale: 1}, collapsed: [], offsets: {}};
const width = 176, height = 82;
const boundScale = (n: number) => Math.max(.3, Math.min(1.8, n));

export default function ResearchMap({nodes, selectedId, onSelect, onOpen, storageKey}: {nodes: ResearchNode[]; selectedId: string; onSelect: (id: string) => void; onOpen: (id: string) => void; storageKey: string}) {
  const [state, setState] = useState<MapState>(initial), [restored, setRestored] = useState(false);
  const viewport = useRef<HTMLDivElement>(null), revealed = useRef('');
  const drag = useRef<{id?: string; start: Point; origin: Point; scale: number; pointer: number} | null>(null);
  useEffect(() => {
    try {
      const value = JSON.parse(sessionStorage.getItem(storageKey) || 'null');
      if (value && Number.isFinite(value.camera?.x) && Number.isFinite(value.camera?.y) && Number.isFinite(value.camera?.scale) && Array.isArray(value.collapsed)) {
        const offsets: Record<string, Point> = {};
        for (const [id, position] of Object.entries(value.offsets || {})) {const p = position as Point; if (/^[a-f0-9]{32}$/.test(id) && Number.isFinite(p?.x) && Number.isFinite(p?.y)) offsets[id] = p;}
        setState({camera: {...value.camera, scale: boundScale(value.camera.scale)}, collapsed: value.collapsed.filter((s: unknown) => typeof s === 'string'), offsets});
      } else setState(initial);
    } catch {setState(initial);}
    setRestored(true);
  }, [storageKey]);
  useEffect(() => {if (restored) {try {sessionStorage.setItem(storageKey, JSON.stringify(state));} catch { /* Canvas remains usable if browser storage is unavailable. */ }}}, [state, restored, storageKey]);
  useEffect(() => {
    if (!restored || !selectedId || revealed.current === selectedId || !nodes.some(node => node.node_id === selectedId)) return;
    revealed.current = selectedId;
    const byId = new Map(nodes.map(node => [node.node_id, node])), ancestors = new Set<string>();
    let parent = byId.get(selectedId)?.parent_id;
    while (parent && !ancestors.has(parent)) {ancestors.add(parent); parent = byId.get(parent)?.parent_id;}
    setState(previous => previous.collapsed.some(id => ancestors.has(id)) ? {...previous, collapsed: previous.collapsed.filter(id => !ancestors.has(id))} : previous);
  }, [selectedId, restored, nodes]);
  const layout = useMemo(() => {
    const byId = new Map(nodes.map(node => [node.node_id, node]));
    const children = new Map<string, ResearchNode[]>();
    nodes.forEach(node => {if (node.parent_id && byId.has(node.parent_id)) children.set(node.parent_id, [...(children.get(node.parent_id) || []), node]);});
    const collapsed = new Set(state.collapsed), seen = new Set<string>(), positions = new Map<string, Point>();
    const shown: ResearchNode[] = [];
    let nextY = 0;
    function place(node: ResearchNode, level: number): number {
      if (seen.has(node.node_id)) return nextY;
      seen.add(node.node_id); shown.push(node);
      const descendants = collapsed.has(node.node_id) ? [] : (children.get(node.node_id) || []).filter(child => !seen.has(child.node_id));
      let y: number;
      if (descendants.length) {const ys = descendants.map(child => place(child, level + 1)); y = (ys[0] + ys[ys.length - 1]) / 2;}
      else {y = nextY; nextY += height + 53;}
      const offset = state.offsets[node.node_id] || {x: 0, y: 0};
      positions.set(node.node_id, {x: level * (width + 89) + offset.x, y: y + offset.y});
      return y;
    }
    nodes.filter(node => !node.parent_id || !byId.has(node.parent_id)).forEach(node => place(node, 0));
    return {shown, positions, children};
  }, [nodes, state.collapsed, state.offsets]);
  function open(id: string) {
    try {sessionStorage.setItem(storageKey, JSON.stringify(state));} catch { /* Navigation remains available without storage. */ }
    onOpen(id);
  }
  function zoom(delta: number) {
    const box = viewport.current?.getBoundingClientRect();
    setState(previous => {const scale = boundScale(previous.camera.scale * delta), cx = (box?.width || 800) / 2, cy = (box?.height || 500) / 2; return {...previous, camera: {scale, x: cx - (cx - previous.camera.x) * scale / previous.camera.scale, y: cy - (cy - previous.camera.y) * scale / previous.camera.scale}};});
  }
  function fit() {
    const box = viewport.current?.getBoundingClientRect();
    const points = [...layout.positions.values()];
    if (!points.length || !box) return;
    const left = Math.min(...points.map(p => p.x)), top = Math.min(...points.map(p => p.y));
    const right = Math.max(...points.map(p => p.x)) + width, bottom = Math.max(...points.map(p => p.y)) + height;
    const scale = boundScale(Math.min((box.width - 50) / (right - left), (box.height - 50) / (bottom - top), 1));
    setState(s => ({...s, camera: {scale, x: (box.width - (right - left) * scale) / 2 - left * scale, y: (box.height - (bottom - top) * scale) / 2 - top * scale}}));
  }
  return <section aria-label="研究地图" className="border border-ink/20 bg-paper-hi">
    <div className="flex flex-wrap items-center justify-between gap-3 border-b border-ink/15 px-4 py-3">
      <p className="text-xs text-ink/55">研究路径</p>
      <div className="flex items-center gap-1 text-sm"><button type="button" aria-label="缩小地图" onClick={() => zoom(1 / 1.2)} className="h-8 w-8 hover:bg-paper">−</button><span className="w-12 text-center text-xs text-ink/65">{Math.round(state.camera.scale * 100)}%</span><button type="button" aria-label="放大地图" onClick={() => zoom(1.2)} className="h-8 w-8 hover:bg-paper">＋</button><button type="button" onClick={fit} className="ml-2 px-2 py-1 text-xs underline underline-offset-4">适合画布</button></div>
    </div>
    <div ref={viewport} tabIndex={0} role="region" aria-label="可平移缩放的研究节点图，方向键平移，加减键缩放" className="relative h-[380px] sm:h-[calc(100dvh-250px)] sm:min-h-[360px] overflow-hidden outline-none focus-visible:ring-1 focus-visible:ring-rubric" style={{touchAction: 'none', backgroundImage: 'radial-gradient(rgba(45,35,25,.13) 1px, transparent 1px)', backgroundSize: '20px 20px'}}
      onKeyDown={event => {if (event.target !== event.currentTarget) return; const delta: Record<string, Point> = {ArrowLeft: {x: 40, y: 0}, ArrowRight: {x: -40, y: 0}, ArrowUp: {x: 0, y: 40}, ArrowDown: {x: 0, y: -40}}; if (delta[event.key]) {event.preventDefault(); setState(s => ({...s, camera: {...s.camera, x: s.camera.x + delta[event.key].x, y: s.camera.y + delta[event.key].y}}));} else if (event.key === '+' || event.key === '=') {event.preventDefault(); zoom(1.2);} else if (event.key === '-') {event.preventDefault(); zoom(1 / 1.2);}}}
      onPointerDown={event => {if (event.button !== 0 || (event.target as HTMLElement).closest('[data-map-node]')) return; drag.current = {start: {x: event.clientX, y: event.clientY}, origin: state.camera, scale: 1, pointer: event.pointerId}; event.currentTarget.setPointerCapture(event.pointerId);}}
      onPointerMove={event => {const active = drag.current; if (!active || active.pointer !== event.pointerId) return; const point = {x: active.origin.x + (event.clientX - active.start.x) / active.scale, y: active.origin.y + (event.clientY - active.start.y) / active.scale}; setState(s => active.id ? {...s, offsets: {...s.offsets, [active.id]: point}} : {...s, camera: {...s.camera, ...point}});}}
      onPointerUp={event => {drag.current = null; if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId);}}
      onPointerCancel={() => {drag.current = null;}}>
      <div className="absolute left-0 top-0" style={{transform: `translate(${state.camera.x}px,${state.camera.y}px) scale(${state.camera.scale})`, transformOrigin: '0 0'}}>
        <svg aria-hidden="true" className="pointer-events-none absolute left-0 top-0 overflow-visible" width="1" height="1">{layout.shown.map(node => {const parent = node.parent_id && layout.positions.get(node.parent_id), point = layout.positions.get(node.node_id); if (!parent || !point) return null; const x1 = parent.x + width, y1 = parent.y + height / 2, x2 = point.x, y2 = point.y + height / 2, mid = (x1 + x2) / 2; return <path key={node.node_id} d={`M${x1},${y1} C${mid},${y1} ${mid},${y2} ${x2},${y2}`} stroke="rgba(48,38,29,.3)" strokeWidth="1.5" fill="none"/>;})}</svg>
        {layout.shown.map(node => {const point = layout.positions.get(node.node_id)!; const count = layout.children.get(node.node_id)?.length || 0; return <div key={node.node_id} data-map-node className={'absolute flex flex-col rounded border bg-paper-hi shadow-sm ' + (selectedId === node.node_id ? 'border-rubric ring-1 ring-rubric/30' : 'border-ink/25')} style={{left: point.x, top: point.y, width, height}}>
          <div className="absolute right-0 top-0 flex h-5 items-center text-xs text-ink/40"><button type="button" aria-label={'拖动“' + node.title + '”的位置'} title="拖动调整位置" className="cursor-grab px-2 py-1 text-ink/45 active:cursor-grabbing" onPointerDown={event => {event.stopPropagation(); drag.current = {id: node.node_id, start: {x: event.clientX, y: event.clientY}, origin: state.offsets[node.node_id] || {x: 0, y: 0}, scale: state.camera.scale, pointer: event.pointerId}; viewport.current?.setPointerCapture(event.pointerId);}}>⠿</button></div>
          <button type="button" onClick={() => onSelect(node.node_id)} onDoubleClick={() => open(node.node_id)} onKeyDown={event => {if (event.key === 'Enter') {event.preventDefault(); open(node.node_id);}}} aria-label={node.title + (nodeReadingTarget(node) ? '，双击或按 Enter 打开报告' : '，尚无报告，选择查看记录')} aria-pressed={selectedId === node.node_id} className="min-h-0 flex-1 px-4 py-3 text-left"><span className="line-clamp-2 font-display text-[16px] leading-snug">{node.title}</span><span className="mt-2 block text-[10px] text-ink/55">{nodeProgressLabel(node)}</span></button>
          {count > 0 && <button type="button" onClick={() => setState(s => ({...s, collapsed: s.collapsed.includes(node.node_id) ? s.collapsed.filter(id => id !== node.node_id) : [...s.collapsed, node.node_id]}))} aria-expanded={!state.collapsed.includes(node.node_id)} aria-label={(state.collapsed.includes(node.node_id) ? '展开' : '折叠') + node.title} className="absolute -right-2.5 top-[30px] h-5 w-5 rounded-full border border-ink/20 bg-paper text-xs">{state.collapsed.includes(node.node_id) ? '+' : '−'}</button>}
        </div>;})}
      </div>
      {!nodes.length && <p className="p-8 text-sm text-ink/55">没有可显示的研究节点。</p>}
    </div>
  </section>;
}

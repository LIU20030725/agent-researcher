'use client';
import {useEffect, useMemo, useRef, useState} from 'react';
import type {NativeHeading} from '@/lib/research/nativeReport';
import {visibleReportHeadings, visibleSectionAncestor} from '@/lib/research/nativeReportMap';
type Heading = NativeHeading & {kind?: string; phase?: string};
type Camera = {x: number; y: number; zoom: number};
const nodeWidth = 150, nodeHeight = 64, columnGap = 210, rowGap = 86;
const boundZoom = (value: number) => Math.max(.2, Math.min(1.5, value));
export function reportTreeLayout(items: Heading[]) {
  const byId = new Map(items.map(item => [item.id, item])), children = new Map<string, Heading[]>();
  items.forEach(item => {if (item.parent && byId.has(item.parent)) children.set(item.parent, [...(children.get(item.parent) || []), item]);});
  const positions = new Map<string, {x: number; y: number}>(), seen = new Set<string>();
  let leaf = 0;
  function place(item: Heading, depth: number): number {
    if (seen.has(item.id)) return Math.max(0, leaf - 1) * rowGap;
    seen.add(item.id);
    const descendants = (children.get(item.id) || []).filter(child => !seen.has(child.id));
    const ys = descendants.map(child => place(child, depth + 1));
    const y = ys.length ? (ys[0] + ys[ys.length - 1]) / 2 : leaf++ * rowGap;
    positions.set(item.id, {x: depth * columnGap, y});
    return y;
  }
  items.filter(item => !item.parent || !byId.has(item.parent)).forEach(item => {place(item, 0); leaf += .35;});
  items.filter(item => !seen.has(item.id)).forEach(item => place(item, 0));
  return positions;
}
export default function ReportStructureMap({headings, selected, onSelect, taskId}: {headings: Heading[]; selected: string; onSelect: (id: string, keyboard: boolean) => void; taskId: string}) {
  const [collapsed, setCollapsed] = useState<string[]>([]), [view, setView] = useState<Camera>({x: 20, y: 30, zoom: 1});
  const [initialized, setInitialized] = useState(false), [size, setSize] = useState({width: 0, height: 0});
  const host = useRef<HTMLDivElement>(null), fitted = useRef(false), initializedKey = useRef('');
  const drag = useRef<{x: number; y: number; originX: number; originY: number} | null>(null);
  const key = 'native-report-tree-v056:' + taskId;
  useEffect(() => {
    if (initializedKey.current === key || !headings.length) return;
    initializedKey.current = key;
    let saved: any = null;
    try {saved = JSON.parse(localStorage.getItem(key) || 'null');} catch {}
    if (saved && Number.isFinite(saved.x) && Number.isFinite(saved.y) && Number.isFinite(saved.zoom)) {
      setView({x: saved.x, y: saved.y, zoom: boundZoom(saved.zoom)}); fitted.current = true;
      setCollapsed(Array.isArray(saved.collapsed) ? saved.collapsed.filter((id: unknown) => typeof id === 'string') : []);
    } else {fitted.current = false; setCollapsed(headings.filter(item => (item.logicalDepth ?? item.level) >= 2 && headings.some(child => child.parent === item.id)).map(item => item.id));}
    setInitialized(true);
  }, [key, headings]);
  useEffect(() => {
    const element = host.current; if (!element) return;
    const measure = () => {const bounds = element.getBoundingClientRect(); setSize(current => current.width === bounds.width && current.height === bounds.height ? current : {width: bounds.width, height: bounds.height});};
    measure(); const observer = new ResizeObserver(measure); observer.observe(element); return () => observer.disconnect();
  }, []);
  const visible = useMemo(() => visibleReportHeadings(headings, collapsed), [headings, collapsed]);
  const positions = useMemo(() => reportTreeLayout(visible), [visible]);
  const active = visibleSectionAncestor(selected, headings, collapsed);
  function fit() {
    if (!size.width || !size.height || !positions.size) return;
    const width = Math.max(...[...positions.values()].map(point => point.x)) + nodeWidth;
    const height = Math.max(...[...positions.values()].map(point => point.y)) + nodeHeight;
    const zoom = boundZoom(Math.min(1, (size.width - 36) / width, (size.height - 76) / height));
    fitted.current = true;
    setView({x: (size.width - width * zoom) / 2, y: Math.max(18, (size.height - 52 - height * zoom) / 2), zoom});
  }
  useEffect(() => {if (initialized && !fitted.current && size.width > 0 && size.height > 0 && positions.size) fit();}, [initialized, size, positions]);
  useEffect(() => {if (initialized && fitted.current) try {localStorage.setItem(key, JSON.stringify({...view, collapsed}));} catch {}}, [key, initialized, view, collapsed]);
  function zoom(factor: number, x = size.width / 2, y = size.height / 2) {
    fitted.current = true;
    setView(current => {const next = boundZoom(current.zoom * factor); return {zoom: next, x: x - (x - current.x) * next / current.zoom, y: y - (y - current.y) * next / current.zoom};});
  }
  useEffect(() => {
    const element = host.current; if (!element) return;
    const wheel = (event: WheelEvent) => {event.preventDefault(); const bounds = element.getBoundingClientRect(); zoom(event.deltaY < 0 ? 1.08 : 1 / 1.08, event.clientX - bounds.left, event.clientY - bounds.top);};
    element.addEventListener('wheel', wheel, {passive: false}); return () => element.removeEventListener('wheel', wheel);
  }, [size]);
  const labels: Record<string,string> = {searching:'检索中',reading:'读取中',organizing:'整理中',researching:'调研中',researched:'已取得结果',writing:'写作中',completed:'已完成',failed:'未完成',cancelled:'已停止',paused:'已暂停',pausing:'正在暂停',interrupted:'执行中断',ended:'已结束',unknown:'状态待确认'};
  return <div ref={host} data-layout="horizontal" tabIndex={0} role="region" aria-label="报告章节树，可平移缩放" className="relative h-full min-h-[360px] touch-none overflow-hidden bg-paper outline-none focus-visible:ring-1 focus-visible:ring-rubric" style={{backgroundImage:'radial-gradient(#cdbfa4 .7px,transparent .7px)',backgroundSize:'22px 22px'}}
    onKeyDown={event => {if (event.target !== event.currentTarget) return; const movements: Record<string,[number,number]> = {ArrowLeft:[30,0],ArrowRight:[-30,0],ArrowUp:[0,30],ArrowDown:[0,-30]}; if (movements[event.key]) {event.preventDefault(); fitted.current = true; const [x,y] = movements[event.key]; setView(current => ({...current,x:current.x+x,y:current.y+y}));} else if (event.key === '+' || event.key === '=') {event.preventDefault(); zoom(1.15);} else if (event.key === '-') {event.preventDefault(); zoom(1/1.15);}}}
    onPointerDown={event => {if (event.button !== 0 || (event.target as HTMLElement).closest('button,a')) return; fitted.current = true; drag.current = {x:event.clientX,y:event.clientY,originX:view.x,originY:view.y}; event.currentTarget.setPointerCapture(event.pointerId);}}
    onPointerMove={event => {if (drag.current) setView(current => ({...current,x:drag.current!.originX+event.clientX-drag.current!.x,y:drag.current!.originY+event.clientY-drag.current!.y}));}}
    onPointerUp={() => {drag.current=null;}} onPointerCancel={() => {drag.current=null;}}>
    {!headings.length ? <p className="p-6 text-sm text-ink/55">等待研究提纲。</p> : <div data-tree-world className="absolute origin-top-left" style={{transform:`translate(${view.x}px,${view.y}px) scale(${view.zoom})`}}><svg className="pointer-events-none absolute overflow-visible" width="1" height="1" aria-hidden="true">{visible.map(item => {const from = item.parent ? positions.get(item.parent) : null, to = positions.get(item.id); return from && to ? <path key={item.id} d={`M ${from.x+nodeWidth} ${from.y+nodeHeight/2} C ${from.x+nodeWidth+30} ${from.y+nodeHeight/2},${to.x-30} ${to.y+nodeHeight/2},${to.x} ${to.y+nodeHeight/2}`} fill="none" stroke="#baa88a"/> : null;})}</svg>{visible.map(item => {const point = positions.get(item.id)!, children = headings.some(child => child.parent === item.id); return <div key={item.id} data-chapter-node={item.id} className="absolute" style={{left:point.x,top:point.y,width:nodeWidth,height:nodeHeight}}><button type="button" onClick={event => onSelect(item.id, event.detail === 0)} aria-current={active===item.id?'location':undefined} title={item.displayText || item.text} style={{fontSize: item.logicalDepth === 1 ? 15 : item.logicalDepth === 2 ? 14 : item.logicalDepth ? 13 : 14}} className={'h-full w-full rounded border px-3 py-2 text-left font-display text-sm leading-snug '+(!item.parent?'bg-paper-deep ':'bg-paper-hi ')+(active===item.id?'border-rubric text-rubric shadow-sm':'border-ink/25 text-ink/75')}><span className="line-clamp-2">{item.displayText || item.text}</span>{item.kind && item.kind !== 'group' && <span className="mt-1 block truncate font-body text-[9px] text-ink/50">{item.kind==='plan'?'已确认提纲':labels[item.phase||'']||'实际新增问题'}</span>}</button>{children && <button type="button" aria-label={(collapsed.includes(item.id)?'展开':'折叠')+(item.displayText || item.text)} aria-expanded={!collapsed.includes(item.id)} onClick={() => setCollapsed(ids => ids.includes(item.id)?ids.filter(id=>id!==item.id):[...ids,item.id])} className="absolute -right-2.5 top-[22px] h-5 w-5 rounded-full border border-ink/25 bg-paper-hi text-xs">{collapsed.includes(item.id)?'+':'−'}</button>}</div>;})}</div>}
    <div className="absolute bottom-4 right-4 flex items-center border border-ink/25 bg-paper-hi text-xs"><button type="button" aria-label="缩小章节图" onClick={() => zoom(1/1.15)} className="px-3 py-2">−</button><output className="min-w-10 text-center">{Math.round(view.zoom*100)}%</output><button type="button" aria-label="放大章节图" onClick={() => zoom(1.15)} className="px-3 py-2">+</button><button type="button" onClick={fit} className="border-l border-ink/20 px-3 py-2">适合画布</button></div>
  </div>;
}

'use client';
import {navigateResearch, replaceResearch} from '@/lib/research/hostApp';
import Link from 'next/link';
import {useCallback, useEffect, useRef, useState} from 'react';
import {api} from '@/lib/research/local';
import {NativeDraft, nativeIdPattern} from '@/lib/research/nativeDraft';
import {ResearchLibrary, ResearchNode, ResearchNodeDetail, ResearchCategory, ResearchTaskVersion, draftHref, nodeHref, projectRequest, researchStatuses, taskHref} from '@/lib/research/nativeProjects';
import ResearchMap from './ResearchMap';
import ResearchDialog from './ResearchDialog';
import ProjectStorage from './ProjectStorage';
import {nodeReadingHref, nodeProgressLabel} from '@/lib/research/nativeProjectNavigation';

const input = 'mt-2 w-full border border-ink/25 bg-paper-hi px-3 py-2 text-sm outline-none focus:border-rubric disabled:opacity-40';
export function projectExcerpt(report: string): string {
  const lines = report.split(/\r?\n/), prose: string[] = [];
  let fence = '', table = false;
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i], marker = line.match(/^\s{0,3}(`{3,}|~{3,})/);
    if (fence) {if (marker && marker[1][0] === fence[0] && marker[1].length >= fence.length) fence = ''; continue;}
    if (marker) {fence = marker[1]; continue;}
    if (table && line.includes('|')) continue;
    table = false;
    if (line.includes('|') && /^\s*\|?\s*:?-{3,}:?\s*\|/.test(lines[i + 1] || '')) {table = true; continue;}
    if (/^\s*\||^\s*#{1,6}\s|^(?: {4}|\t)/.test(line)) continue;
    prose.push(line);
  }
  const text = prose.join('\n').replace(/!\[[^\]]*\]\([^)]*\)/g, '').replace(/\[([^\]]+)\]\([^)]*\)/g, '$1').replace(/[*`]/g, '').replace(/\n{3,}/g, '\n\n').trim();
  return text.slice(0, 180) + (text.length > 180 ? '…' : '');
}
export default function ProjectScreen({rootId, initialNodeId}: {rootId: string; initialNodeId?: string}) {
  const [nodes, setNodes] = useState<ResearchNode[]>([]), [detail, setDetail] = useState<ResearchNodeDetail | null>(null);
  const [selectedId, setSelectedId] = useState(''), [categories, setCategories] = useState<ResearchCategory[]>([]);
  const [error, setError] = useState(''), [busy, setBusy] = useState(false), [loading, setLoading] = useState(true), [refresh, setRefresh] = useState(0);
  const [childTitle, setChildTitle] = useState(''), [childForm, setChildForm] = useState(false), [baseTaskId, setBaseTaskId] = useState('');
  const [rename, setRename] = useState(''), [importId, setImportId] = useState('');
  const [summaryInputs, setSummaryInputs] = useState<{node_id: string; task_id: string; version: number; title: string}[]>([]);
  const [excerpt, setExcerpt] = useState('');
  const [showPlan,setShowPlan]=useState(true),[selectedDraftId,setSelectedDraftId]=useState('');
  const lock = useRef(false), draftNavigationLocked = useRef(false);
  const lockDraftNavigation = useCallback((locked:boolean) => {draftNavigationLocked.current=locked;}, []);
  function refreshRecords() {
    if (draftNavigationLocked.current) {setError('方案有未保存的选择或正在保存，请保存后刷新。'); return;}
    setRefresh(value => value + 1);
  }
  const storageKey = 'native-project:' + rootId;
  useEffect(() => {
    let id = initialNodeId && nativeIdPattern.test(initialNodeId) ? initialNodeId : '';
    if (!id) {try {const stored = sessionStorage.getItem(storageKey + ':selected'); if (stored && nativeIdPattern.test(stored)) id = stored;} catch { /* Use the root when browser storage is unavailable. */ }}
    setSelectedId(id || rootId);
  }, [rootId, initialNodeId, storageKey]);
  const select = useCallback((id: string) => {
    if(draftNavigationLocked.current){setError('方案正在保存，请稍后切换节点。');return;}
    setSelectedId(id);
    try {sessionStorage.setItem(storageKey + ':selected', id);} catch { /* Selection still works without storage. */ }
    replaceResearch('/native/projects/' + rootId + '?node_id=' + id);
  }, [rootId, storageKey]);
  useEffect(() => {
    if (!nativeIdPattern.test(rootId)) {setError('研究编号无效。'); setLoading(false); return;}
    let disposed = false, reading = false;
    async function load() {
      if (reading) return;
      reading = true;
      try {const result = await projectRequest<{nodes: ResearchNode[]}>('/nodes/' + rootId + '/tree'); if (!disposed) {setNodes(result.nodes); setError('');}}
      catch (e) {if (!disposed) setError(e instanceof Error ? e.message : '研究地图读取失败。');}
      finally {reading = false; if (!disposed) setLoading(false);}
    }
    void load(); const timer = setInterval(() => {void load();}, 5000);
    return () => {disposed = true; clearInterval(timer);};
  }, [rootId, refresh]);
  useEffect(() => {
    let disposed = false;
    projectRequest<ResearchLibrary>('/library').then(result => {if (!disposed) setCategories(result.categories);}).catch(() => {});
    return () => {disposed = true;};
  }, [refresh]);
  useEffect(() => {
    if (!selectedId || !nativeIdPattern.test(selectedId)) return;
    let disposed = false; setDetail(null); setExcerpt(''); setChildForm(false); setChildTitle(''); setSummaryInputs([]); setShowPlan(true); setSelectedDraftId('');
    let first = true, reading = false;
    async function load() {
      if (reading) return;
      reading = true;
      try {
        const result = await projectRequest<ResearchNodeDetail>('/nodes/' + selectedId);
        if (!disposed) {
          if (result.node.root_id !== rootId) {select(rootId); return;}
          // Keep the mounted draft while its choices are being saved. A newer
          // sibling draft from polling must not replace local pending edits.
          if (draftNavigationLocked.current) return;
          setDetail(result);
          if (first) {setShowPlan(!result.node.latest_readable); setRename(result.node.title); setBaseTaskId(result.node.latest_readable?.task_id || [...result.versions].reverse().find(v => v.task_id)?.task_id || ''); first = false;}
        }
      } catch (e) {if (!disposed) setError(e instanceof Error ? e.message : '研究记录读取失败。');}
      finally {reading = false;}
    }
    void load();
    // Opening a node records navigation only. It never starts or resumes research.
    projectRequest('/nodes/' + selectedId + '/open', {}).catch(() => {});
    const timer = setInterval(() => {void load();}, 5000);
    return () => {disposed = true; clearInterval(timer);};
  }, [selectedId, rootId, refresh, select]);
  useEffect(() => {
    const taskId = detail?.node.latest_readable?.task_id;
    if (!taskId) {setExcerpt(''); return;}
    let disposed = false;
    api('/api/native/tasks/' + taskId).then(task => {
      if (!disposed && typeof task.report === 'string') {
        setExcerpt(projectExcerpt(task.report));
      }
    }).catch(() => {if (!disposed) setExcerpt('');});
    return () => {disposed = true;};
  }, [detail?.node.latest_readable?.task_id]);
  async function mutate(action: () => Promise<void>) {
    if (lock.current) return; lock.current = true; setBusy(true); setError('');
    try {await action(); setRefresh(v => v + 1);} catch (e) {setError(e instanceof Error ? e.message : '未能保存。');} finally {lock.current = false; setBusy(false);}
  }
  async function openDraft(action: 'child' | 'redo' | 'summary') {
    if (!detail) return;
    const node = detail.node;
    await mutate(async () => {
      const path = action === 'child' ? '/nodes' : '/nodes/' + node.node_id + (action === 'redo' ? '/drafts' : '/summaries');
      const body = action === 'child' ? {title: childTitle.trim(), parent_id: node.node_id, base_task_id: baseTaskId || null, plan: {query: childTitle.trim()}} : action === 'redo' ? {base_task_id: baseTaskId || null} : {children: summaryInputs.map(({node_id, task_id}) => ({node_id, task_id})), confirmed: true};
      const result = await projectRequest<{node: ResearchNode; draft: NativeDraft}>(path, body);
      navigateResearch(draftHref(result.draft.draft_id, result.node));
    });
  }
  function openNode(id: string) {
    const exact = nodes.find(item => item.node_id === id && item.root_id === rootId);
    if (!exact || draftNavigationLocked.current) return;
    select(id);
    const href = nodeReadingHref(exact);
    if (href) navigateResearch(href); else if (exact.pending_draft) navigateResearch(draftHref(exact.pending_draft.draft_id, exact));
  }
  const root = nodes.find(n => n.node_id === rootId);
  const node = detail?.node.node_id === selectedId ? detail.node : undefined;
  const summaryCandidates = node ? nodes.filter(n => n.node_id !== node.node_id && n.path.some(p => p.node_id === node.node_id) && n.latest_readable) : [];
  const draftRows = detail?.drafts || [];
  const pendingDraft = draftRows.find(d => d.draft_id===selectedDraftId && !d.launch?.task_id) || draftRows.filter(d => !d.launch?.task_id).sort((a,b) => b.updated_at.localeCompare(a.updated_at))[0];
  const taskVersions = detail?.versions.filter((v): v is ResearchTaskVersion => !!v.task_id) || [];
  return <main className="mx-auto max-w-[1800px] px-3 py-3 sm:px-5">
    <div className="mb-3 flex flex-wrap items-center justify-between gap-4"><Link href="/native/projects" onClick={event=>{if(draftNavigationLocked.current){event.preventDefault();setError('方案正在保存，请稍后离开。');}}} className="text-sm text-ink/60 hover:text-rubric">← 我的研究</Link><button type="button" onClick={refreshRecords} className="text-xs text-ink/55 underline underline-offset-4">刷新记录</button></div>
    <header className="mb-3 flex min-w-0 items-center gap-3"><h1 title={root?.title} className="min-w-0 truncate font-display text-xl">{root?.title || '研究项目'}</h1><span className="min-w-0 flex-1"/>{pendingDraft && node && <Link href={draftHref(pendingDraft.draft_id, node)} className="border border-ink/20 px-3 py-2 text-xs">研究方案</Link>}</header>
    {error && <p role="alert" className="mb-5 text-sm text-rubric">{error}</p>}
    {loading ? <p role="status" className="py-12 text-sm">正在读取研究关系…</p> : <div className="grid items-start gap-3 sm:grid-cols-[minmax(0,1fr)_260px] lg:grid-cols-[minmax(0,1fr)_280px]">
      <div className="min-w-0"><ResearchMap key={storageKey} nodes={nodes} selectedId={selectedId} onSelect={select} onOpen={openNode} storageKey={storageKey + ':map'}/>

      </div>
      <aside aria-label="所选研究" className="min-w-0 border border-ink/20 bg-paper-hi p-4 sm:max-h-[calc(100dvh-190px)] sm:overflow-y-auto">{!node || !detail ? <p role="status" className="text-sm text-ink/55">正在读取节点…</p> : <>
        <nav aria-label="研究路径" className="mb-4 flex flex-wrap gap-1 text-xs text-ink/50">{node.path.map((part, index) => <span key={part.node_id}>{index > 0 && <span className="mx-1">/</span>}<button type="button" onClick={() => select(part.node_id)} className="hover:text-rubric">{part.title}</button></span>)}</nav>
        <div className="flex items-start gap-3"><h2 className="flex-1 font-display text-xl leading-snug">{node.title}</h2><button type="button" disabled={busy} aria-label={node.favorite ? '取消收藏此研究' : '收藏此研究'} aria-pressed={node.favorite} onClick={() => void mutate(async () => {await projectRequest('/nodes/' + node.node_id + '/update', {favorite: !node.favorite});})} className={'text-xl ' + (node.favorite ? 'text-rubric' : 'text-ink/35')}>{node.favorite ? '★' : '☆'}</button></div>
        {node.inflight.length > 0 && <ul className="mt-4 space-y-2 text-xs text-rubric">{node.inflight.map(version => <li key={version.task_id}><Link className="underline underline-offset-4" href={taskHref(version.task_id, node)}>版本 {version.version} · {researchStatuses[version.status] || '状态待确认'} →</Link></li>)}</ul>}
        {node.latest_readable ? <div className="mt-5"><p className="text-xs text-ink/50">最新可读报告 · 版本 {node.latest_readable.version}</p>{excerpt && <p className="mt-3 line-clamp-4 whitespace-pre-line text-sm leading-relaxed text-ink/70">{excerpt}</p>}<Link className="gr-btn mt-5 w-full justify-center" href={taskHref(node.latest_readable.task_id, node)}>阅读报告</Link></div> : <div className="mt-5"><p className="text-sm text-ink/55">{nodeProgressLabel(node)}</p>{pendingDraft && <Link className="gr-btn mt-4 w-full justify-center" href={draftHref(pendingDraft.draft_id,node)}>继续确认方案</Link>}{nodeReadingHref(node) && <Link className="gr-btn mt-5 w-full justify-center" href={nodeReadingHref(node)!}>查看正在研究的报告</Link>}</div>}
        {draftRows.length > 1 && <details className="mt-5 border-t border-ink/15 pt-4 text-xs"><summary className="cursor-pointer">方案记录</summary><ul className="mt-3 space-y-3">{draftRows.map(draft => <li key={draft.draft_id}><Link className="text-rubric underline underline-offset-4" href={draft.launch?.task_id ? taskHref(draft.launch.task_id,node) : draftHref(draft.draft_id,node)}>{draft.plan.query || '待完善的问题'} · {draft.launch?.task_id ? '已确认' : '待确认'}</Link></li>)}</ul></details>}
        <div className="mt-6 border-t border-ink/15 pt-5"><div className="flex flex-wrap gap-4 text-sm"><button type="button" disabled={busy || !taskVersions.length} onClick={() => setChildForm(v => !v)} className="text-rubric underline underline-offset-4 disabled:opacity-40">沿新方向深入</button><button type="button" disabled={busy || !taskVersions.length} onClick={() => void openDraft('redo')} className="underline underline-offset-4 disabled:opacity-40">同题重新研究</button></div>{!taskVersions.length && <p className="mt-3 text-xs text-ink/50">确认当前方案后，可沿它的研究范围继续深入。</p>}
          {taskVersions.length > 1 && <label className="mt-4 block text-xs text-ink/55">沿用哪个版本的范围<select className={input} disabled={busy} value={baseTaskId} onChange={e => setBaseTaskId(e.target.value)}>{taskVersions.map(v => <option key={v.task_id} value={v.task_id}>版本 {v.version} · {researchStatuses[v.status] || v.status}</option>)}</select></label>}

        </div>
        {detail.versions.length > 0 && <details className="mt-6 border-t border-ink/15 pt-4 text-sm"><summary className="cursor-pointer">全部研究版本（{detail.versions.length}）</summary><ul className="mt-4 space-y-3">{[...detail.versions].sort((a, b) => b.version - a.version).map(v => <li key={v.version}>{v.task_id ? <Link className="underline underline-offset-4" href={taskHref(v.task_id, node)}>版本 {v.version} · {researchStatuses[v.status] || '状态待确认'}{v.has_report ? ' · 有报告' : ''}</Link> : v.draft_id ? <Link className="underline underline-offset-4" href={draftHref(v.draft_id, node)}>版本 {v.version} · 确认待恢复</Link> : <span>版本 {v.version} · 尚无任务记录</span>}<p className="mt-1 text-xs text-ink/45">{new Date(v.created_at).toLocaleString('zh-CN')}</p></li>)}</ul></details>}
        {summaryCandidates.length > 0 && <details className="mt-6 border-t border-ink/15 pt-4 text-sm"><summary className="cursor-pointer">汇总指定子报告</summary><p className="mt-3 text-xs text-ink/55">选择要采用的报告，保存为本研究的新方案版本。</p><fieldset disabled={busy} className="mt-4 space-y-3">{summaryCandidates.map(n => {const chosen = summaryInputs.find(item => item.node_id === n.node_id); const title = n.path.slice(node.path.length).map(p => p.title).join(' / '); return <label key={n.node_id} className="flex items-start gap-2 text-xs leading-relaxed"><input type="checkbox" className="mt-1" checked={!!chosen} onChange={e => setSummaryInputs(items => e.target.checked ? [...items.filter(item => item.node_id !== n.node_id), {node_id: n.node_id, task_id: n.latest_readable!.task_id, version: n.latest_readable!.version, title}] : items.filter(item => item.node_id !== n.node_id))}/><span>{chosen?.title || title} · 版本 {chosen?.version || n.latest_readable!.version}{chosen && chosen.task_id !== n.latest_readable!.task_id && <span className="block text-ink/50">已有版本 {n.latest_readable!.version}，当前仍采用已选版本。</span>}</span></label>;})}</fieldset><button type="button" onClick={() => void openDraft('summary')} disabled={busy || !summaryInputs.length} className="mt-4 border border-ink/25 px-3 py-2 text-xs disabled:opacity-40">确认采用并准备汇总</button></details>}
        <details className="mt-6 border-t border-ink/15 pt-4 text-sm"><summary className="cursor-pointer">整理研究</summary><form className="mt-4" onSubmit={e => {e.preventDefault(); if (rename.trim()) void mutate(async () => {await projectRequest('/nodes/' + node.node_id + '/update', {title: rename.trim()});});}}><label className="block text-xs text-ink/55">显示名称<input className={input} maxLength={200} required value={rename} onChange={e => setRename(e.target.value)}/></label><button type="submit" disabled={busy || !rename.trim() || rename.trim() === node.title} className="mt-2 text-xs underline underline-offset-4 disabled:opacity-40">保存名称</button></form>
          {!node.parent_id && <label className="mt-5 block text-xs text-ink/55">分类<select value={node.category_id || ''} disabled={busy} className={input} onChange={e => {const categoryId = e.target.value; void mutate(async () => {await projectRequest('/nodes/' + node.node_id + '/update', {category_id: categoryId || null});});}}><option value="">未分类</option>{categories.map(c => <option key={c.category_id} value={c.category_id}>{c.title}</option>)}</select></label>}
          <ProjectStorage node={node} onSaved={() => {const id=node.node_id; void projectRequest<ResearchNodeDetail>('/nodes/'+id).then(result => setDetail(current => current?.node.node_id===id ? result : current)).catch(() => setError('已执行保存，但状态刷新失败，请稍后刷新核对。'));}}/><form className="mt-6" onSubmit={e => {e.preventDefault(); if (nativeIdPattern.test(importId.trim())) void mutate(async () => {await projectRequest('/nodes/' + node.node_id + '/import', {task_id: importId.trim()}); setImportId('');});}}><label className="block text-xs text-ink/55">归入已有研究任务<input className={input} value={importId} onChange={e => setImportId(e.target.value)} placeholder="未归属的任务编号" pattern="[a-f0-9]{32}" required/></label><button type="submit" disabled={busy || !nativeIdPattern.test(importId.trim())} className="mt-2 text-xs underline underline-offset-4 disabled:opacity-40">确认归入此节点</button></form>
        </details>
      </>}</aside>
    </div>}
    <ResearchDialog open={childForm} title="沿此方向深入" onClose={() => {if(!busy)setChildForm(false);}}><form onSubmit={e => {e.preventDefault(); if (childTitle.trim()) void openDraft('child');}}><label className="block text-sm">新的研究问题<input className={input} value={childTitle} maxLength={200} required disabled={busy} onChange={e => setChildTitle(e.target.value)}/></label><p className="mt-3 text-xs text-ink/55">基于：{node?.title}</p>{error && <p className="mt-3 text-xs text-rubric">{error}</p>}<div className="mt-6 flex justify-end border-t border-ink/20 pt-5"><button className="gr-btn disabled:opacity-40" disabled={busy || !childTitle.trim()} type="submit">开始对话</button></div></form></ResearchDialog>
  </main>;
}

'use client';
import Link from 'next/link';
import {FormEvent, useEffect, useRef, useState} from 'react';
import {NativeDraft, draftRequest} from '@/lib/research/nativeDraft';
import {ResearchLibrary, ResearchNode, draftHref, nodeHref, projectRequest} from '@/lib/research/nativeProjects';
import {nodeProgressLabel} from '@/lib/research/nativeProjectNavigation';
import ResearchDialog from './ResearchDialog';
const input = 'w-full border border-ink/25 bg-paper-hi px-3 py-2 text-sm outline-none focus:border-rubric';
export default function ProjectLibrary({initialCreating = false}: {initialCreating?: boolean}) {
  const [data, setData] = useState<ResearchLibrary>({categories: [], nodes: []});
  const [mode, setMode] = useState<'all' | 'favorites' | 'recent'>('all'), [category, setCategory] = useState(''), [query, setQuery] = useState('');
  const [loading, setLoading] = useState(true), [busy, setBusy] = useState(false), [error, setError] = useState(''), [refresh, setRefresh] = useState(0);
  const [creating, setCreating] = useState(initialCreating), [title, setTitle] = useState(''), [newCategory, setNewCategory] = useState('');
  const [categoriesOpen, setCategoriesOpen] = useState(false), [categoryQuery, setCategoryQuery] = useState('');
  const [categoryTitle, setCategoryTitle] = useState(''), [editingCategory, setEditingCategory] = useState(false), [editingCategoryId, setEditingCategoryId] = useState('');
  const [drafts, setDrafts] = useState<NativeDraft[]>([]);
  const lock = useRef(false);
  useEffect(() => {if (initialCreating) setCreating(true);}, [initialCreating]);
  useEffect(() => {const open=()=>setCreating(true);window.addEventListener('native-create-research',open);return()=>window.removeEventListener('native-create-research',open)}, []);
  useEffect(() => {
    let disposed = false; setLoading(true);
    const timer = setTimeout(() => {
      const params = new URLSearchParams();
      if (query.trim()) params.set('q', query.trim());
      else {if (category) params.set('category_id', category); if (mode !== 'all') params.set(mode, 'true');}
      projectRequest<ResearchLibrary>('/library?' + params).then(result => {if (!disposed) {setData(result); setError('');}})
        .catch(e => {if (!disposed) {setError(e.message); setData(current => ({...current, nodes: []}));}}).finally(() => {if (!disposed) setLoading(false);});
    }, query ? 250 : 0);
    return () => {disposed = true; clearTimeout(timer);};
  }, [mode, category, query, refresh]);
  useEffect(() => {let disposed = false; draftRequest<{drafts: NativeDraft[]}>('').then(result => {if (!disposed) setDrafts(result.drafts.filter(d => !d.launch?.task_id).sort((a,b) => b.updated_at.localeCompare(a.updated_at)));}).catch(() => {}); return () => {disposed = true;};}, [refresh]);
  async function mutate(action: () => Promise<void>) {
    if (lock.current) return; lock.current = true; setBusy(true); setError('');
    try {await action(); setRefresh(v => v + 1);} catch (e) {setError(e instanceof Error ? e.message : '未能保存。');} finally {lock.current = false; setBusy(false);}
  }
  function create(event: FormEvent) {
    event.preventDefault(); if (!title.trim()) return;
    void mutate(async () => {
      const result = await projectRequest<{node: ResearchNode; draft: NativeDraft}>('/nodes', {title: title.trim(), category_id: newCategory || null, plan: {query: title.trim()}});
      location.assign(draftHref(result.draft.draft_id, result.node));
    });
  }
  const selectedCategory = data.categories.find(c => c.category_id === category), latestDraft = drafts[0];
  const chips = data.categories.slice(0, 4);
  if (selectedCategory && !chips.some(c => c.category_id === category)) chips[3] = selectedCategory;
  function categorySelect(id: string) {setCategory(id); setCategoriesOpen(false); setQuery('');}
  return <main className="mx-auto max-w-[1236px] px-5 py-9 sm:px-8">
    <header className="mb-7 flex flex-wrap items-end justify-between gap-5"><div><p className="mb-3 text-[10px] tracking-[.15em] text-ink/45">研究项目</p><h1 className="font-display text-3xl">我的研究</h1></div><button type="button" onClick={() => {setCreating(true); setNewCategory(category);}} className="gr-btn">＋ 新建研究</button></header>
    <div className="mb-5 flex flex-wrap gap-3"><label className="min-w-0 flex-1 basis-60"><span className="sr-only">搜索项目或子报告</span><input type="search" className={input} placeholder="搜索项目或子报告" value={query} onChange={e => setQuery(e.target.value)}/></label><button type="button" onClick={() => {setCategoryQuery(''); setCategoriesOpen(true);}} className="border border-ink/25 px-3 py-2 text-xs">{selectedCategory?.title || '全部分类'}</button><button type="button" onClick={() => {setEditingCategory(true); setEditingCategoryId(''); setCategoryTitle('');}} className="border border-ink/25 px-3 py-2 text-xs">＋ 分类</button></div>
    <nav aria-label="项目筛选" className="mb-5 flex gap-7 border-b border-ink/20 text-sm">{([['all','全部项目'],['favorites','收藏'],['recent','最近打开']] as const).map(([value,label]) => <button key={value} type="button" onClick={() => {setMode(value); setQuery('');}} aria-current={mode === value && !query ? 'page' : undefined} className={'border-b-2 py-3 ' + (mode === value && !query ? 'border-rubric text-rubric' : 'border-transparent text-ink/55')}>{label}</button>)}</nav>
    <nav aria-label="项目分类" className="mb-5 flex flex-wrap items-center gap-2"><button type="button" onClick={() => categorySelect('')} aria-pressed={!category} className={'border px-3 py-1.5 text-xs ' + (!category ? 'border-ink/25 bg-paper-deep' : 'border-ink/20')}>全部分类</button>{chips.map(c => <button key={c.category_id} type="button" onClick={() => categorySelect(c.category_id)} aria-pressed={category === c.category_id} className={'border px-3 py-1.5 text-xs ' + (category === c.category_id ? 'border-ink/25 bg-paper-deep' : 'border-ink/20')}>{c.title}<span className="ml-2 text-ink/45">{c.root_count}</span></button>)}{selectedCategory && <button type="button" className="ml-2 text-xs text-ink/50 underline underline-offset-4" onClick={() => {setEditingCategory(true); setEditingCategoryId(selectedCategory.category_id); setCategoryTitle(selectedCategory.title);}}>重命名分类</button>}</nav>
    {latestDraft && !query && <div className="mb-5 flex items-center gap-4 border border-ink/20 bg-paper-hi p-4 text-xs"><span className="shrink-0 text-ink/50">待确认方案</span><span className="min-w-0 flex-1 truncate">{latestDraft.plan.query || '研究问题待补充'}</span><Link href={'/native/drafts/' + latestDraft.draft_id} className="shrink-0 text-rubric underline underline-offset-4">继续方案</Link>{drafts.length > 1 && <Link href="/native" className="shrink-0 text-ink/50">全部草稿</Link>}</div>}
    {error && <p role="alert" className="mb-5 text-sm text-rubric">{error}</p>}
    {loading && <p role="status" className="py-10 text-center text-sm text-ink/55">正在读取项目…</p>}
    {!loading && !data.nodes.length && !error && <p className="py-16 text-center text-sm text-ink/55">{query ? '没有找到相关研究。' : mode === 'favorites' ? '还没有收藏项目。' : mode === 'recent' ? '还没有打开过项目。' : '从一个研究问题开始。'}</p>}
    {query ? <ul className="divide-y divide-ink/15">{!loading && data.nodes.map(node => <li key={node.node_id}><Link href={nodeHref(node)} className="block py-5 hover:text-rubric"><h2 className="font-display text-xl">{node.title}</h2><p className="mt-2 text-xs text-ink/50">{node.path.map(p => p.title).join(' / ')}</p></Link></li>)}</ul> : <ul aria-label="项目卡片" className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">{!loading && data.nodes.filter(node => !node.parent_id).map(node => <li key={node.node_id} className="relative flex min-h-[225px] flex-col rounded border border-ink/20 bg-paper-hi hover:border-rubric/50"><Link href={nodeHref(node)} aria-label={'打开项目：' + node.title} className="flex flex-1 flex-col p-6"><p className="mb-5 pr-8 text-[10px] text-ink/50">{data.categories.find(c => c.category_id === node.category_id)?.title || '未分类'}</p><h2 className="break-words font-display text-2xl leading-relaxed">{node.title}</h2><p className="mt-4 text-xs text-ink/55">{nodeProgressLabel(node)}</p><div className="mt-auto flex items-center justify-between gap-3 pt-5 text-[11px] text-ink/50"><span>{node.updated_at?.slice(0,10)}</span><span>进入项目 →</span></div></Link><button type="button" disabled={busy} aria-label={(node.favorite ? '取消收藏：' : '收藏：') + node.title} aria-pressed={node.favorite} onClick={() => void mutate(async () => {await projectRequest('/nodes/' + node.node_id + '/update', {favorite: !node.favorite});})} className={'absolute right-3 top-3 p-2 text-xl disabled:opacity-40 ' + (node.favorite ? 'text-rubric' : 'text-ink/40')}>{node.favorite ? '★' : '☆'}</button></li>)}</ul>}
    <ResearchDialog open={creating} title="新建研究" onClose={() => {if (!busy) setCreating(false);}}><form onSubmit={create}><label className="block text-sm">研究问题<input className={input + ' mt-2'} maxLength={200} required value={title} onChange={e => setTitle(e.target.value)} placeholder="这次想研究什么？" disabled={busy}/></label><label className="mt-5 block text-sm">分类<select value={newCategory} onChange={e => setNewCategory(e.target.value)} className={input + ' mt-2'} disabled={busy}><option value="">未分类</option>{data.categories.map(c => <option key={c.category_id} value={c.category_id}>{c.title}</option>)}</select></label>{error && <p role="alert" className="mt-4 text-xs text-rubric">{error}</p>}<div className="mt-6 flex justify-end gap-4 border-t border-ink/20 pt-5"><button type="button" disabled={busy} onClick={() => setCreating(false)} className="text-xs">取消</button><button className="gr-btn disabled:opacity-40" disabled={busy || !title.trim()} type="submit">{busy ? '正在保存…' : '开始对话'}</button></div></form></ResearchDialog>
    <ResearchDialog open={categoriesOpen} title="项目分类" onClose={() => setCategoriesOpen(false)}><input type="search" className={input} aria-label="搜索分类" placeholder="搜索分类" value={categoryQuery} onChange={e => setCategoryQuery(e.target.value)}/><div className="mt-5 space-y-2"><button className="block w-full border border-ink/20 p-3 text-left text-sm" onClick={() => categorySelect('')}>全部分类</button>{data.categories.filter(c => c.title.toLowerCase().includes(categoryQuery.trim().toLowerCase())).map(c => <button key={c.category_id} className="flex w-full items-center justify-between border border-ink/20 p-3 text-sm" onClick={() => categorySelect(c.category_id)}><span>{c.title}</span><span className="text-ink/45">{c.root_count}</span></button>)}</div></ResearchDialog>
    <ResearchDialog open={editingCategory} title={editingCategoryId ? '重命名分类' : '新建分类'} onClose={() => {if (!busy) setEditingCategory(false);}}><form onSubmit={e => {e.preventDefault(); if (categoryTitle.trim()) void mutate(async () => {await projectRequest(editingCategoryId ? '/categories/' + editingCategoryId + '/update' : '/categories', {title: categoryTitle.trim()}); setEditingCategory(false); setCategoryTitle('');});}}><label className="block text-sm">分类名称<input className={input + ' mt-2'} value={categoryTitle} maxLength={100} required onChange={e => setCategoryTitle(e.target.value)}/></label>{error && <p role="alert" className="mt-4 text-xs text-rubric">{error}</p>}<div className="mt-6 flex justify-end border-t border-ink/20 pt-5"><button type="submit" disabled={busy || !categoryTitle.trim()} className="gr-btn disabled:opacity-40">保存</button></div></form></ResearchDialog>
  </main>;
}

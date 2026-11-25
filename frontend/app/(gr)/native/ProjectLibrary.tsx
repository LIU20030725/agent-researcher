'use client';
import Link from 'next/link';
import {FormEvent, useEffect, useRef, useState} from 'react';
import {NativeDraft} from '@/lib/research/nativeDraft';
import {ResearchLibrary, ResearchNode, nodeHref, projectRequest} from '@/lib/research/nativeProjects';

const input = 'w-full border border-ink/25 bg-paper-hi px-3 py-2 text-sm outline-none focus:border-rubric';
export default function ProjectLibrary() {
  const [data, setData] = useState<ResearchLibrary>({categories: [], nodes: []});
  const [mode, setMode] = useState<'all' | 'favorites' | 'recent'>('all'), [category, setCategory] = useState(''), [query, setQuery] = useState('');
  const [loading, setLoading] = useState(true), [busy, setBusy] = useState(false), [error, setError] = useState(''), [refresh, setRefresh] = useState(0);
  const [creating, setCreating] = useState(false), [title, setTitle] = useState(''), [newCategory, setNewCategory] = useState('');
  const [categoryTitle, setCategoryTitle] = useState(''), [editingCategory, setEditingCategory] = useState(false), [editingCategoryId, setEditingCategoryId] = useState('');
  const lock = useRef(false);
  useEffect(() => {
    let disposed = false; setLoading(true);
    const timer = setTimeout(() => {
      const params = new URLSearchParams();
      if (query.trim()) params.set('q', query.trim());
      if (category) params.set('category_id', category);
      if (mode !== 'all') params.set(mode, 'true');
      projectRequest<ResearchLibrary>('/library?' + params).then(result => {if (!disposed) {setData(result); setError('');}})
        .catch(e => {if (!disposed) setError(e.message);}).finally(() => {if (!disposed) setLoading(false);});
    }, query ? 300 : 0);
    return () => {disposed = true; clearTimeout(timer);};
  }, [mode, category, query, refresh]);
  async function mutate(action: () => Promise<void>) {
    if (lock.current) return; lock.current = true; setBusy(true); setError('');
    try {await action(); setRefresh(v => v + 1);} catch (e) {setError(e instanceof Error ? e.message : '未能保存。');} finally {lock.current = false; setBusy(false);}
  }
  function create(event: FormEvent) {
    event.preventDefault(); if (!title.trim()) return;
    void mutate(async () => {
      const result = await projectRequest<{node: ResearchNode; draft: NativeDraft}>('/nodes', {title: title.trim(), category_id: newCategory || null, plan: {query: title.trim()}});
      location.assign(nodeHref(result.node));
    });
  }
  const selectedCategory = data.categories.find(c => c.category_id === category);
  return <main className="mx-auto max-w-[1200px] px-5 py-10 sm:px-8">
    <header className="mb-8 flex flex-wrap items-end justify-between gap-5 border-b border-ink/20 pb-6"><div><p className="mb-3 text-xs text-rubric">研究工作台</p><h1 className="font-display text-3xl">我的研究</h1></div><div className="flex items-center gap-5"><Link href="/native" className="text-sm text-ink/65 underline underline-offset-4">方案草稿</Link><button type="button" onClick={() => {setCreating(v => !v); setNewCategory(category);}} className="gr-btn">新建研究</button></div></header>
    {error && <p role="alert" className="mb-6 text-sm text-rubric">{error}</p>}
    {creating && <form onSubmit={create} className="mb-8 grid gap-4 border border-ink/20 bg-paper-hi p-5 sm:grid-cols-[1fr_180px_auto]"><label className="text-sm">研究问题<input className={input + ' mt-2'} maxLength={200} required value={title} onChange={e => setTitle(e.target.value)} placeholder="这次想研究什么？" disabled={busy}/></label><label className="text-sm">分类<select value={newCategory} onChange={e => setNewCategory(e.target.value)} className={input + ' mt-2'} disabled={busy}><option value="">未分类</option>{data.categories.map(c => <option key={c.category_id} value={c.category_id}>{c.title}</option>)}</select></label><button className="gr-btn self-end disabled:opacity-40" disabled={busy || !title.trim()} type="submit">{busy ? '正在保存…' : '保存研究'}</button><p className="text-xs text-ink/55 sm:col-span-3">保存后，在 Agent 对话中完善研究提纲；确认方案才会开始调研。</p></form>}
    <div className="grid gap-8 md:grid-cols-[190px_minmax(0,1fr)]">
      <aside><nav aria-label="研究分类" className="space-y-1 text-sm">{([['all', '全部研究'], ['favorites', '收藏'], ['recent', '最近打开']] as const).map(([value, label]) => <button key={value} type="button" onClick={() => {setMode(value); setCategory('');}} aria-current={mode === value && !category ? 'page' : undefined} className={'block w-full px-3 py-2.5 text-left ' + (mode === value && !category ? 'bg-paper-deep text-rubric' : 'text-ink/65 hover:bg-paper-deep/50')}>{label}</button>)}
        <div className="mb-2 mt-7 flex items-center justify-between px-3"><span className="text-xs text-ink/45">分类</span><button type="button" aria-label="新建分类" onClick={() => {setEditingCategory(true); setEditingCategoryId(''); setCategoryTitle('');}} className="text-lg">＋</button></div>
        {data.categories.map(c => <button key={c.category_id} type="button" onClick={() => {setCategory(c.category_id); setMode('all');}} aria-current={category === c.category_id ? 'page' : undefined} className={'flex w-full items-center justify-between gap-2 px-3 py-2.5 text-left ' + (category === c.category_id ? 'bg-paper-deep text-rubric' : 'text-ink/65 hover:bg-paper-deep/50')}><span className="truncate">{c.title}</span><span className="text-xs text-ink/45">{c.root_count}</span></button>)}
      </nav>{selectedCategory && <button type="button" className="ml-3 mt-4 text-xs text-ink/55 underline underline-offset-4" onClick={() => {setEditingCategory(true); setEditingCategoryId(selectedCategory.category_id); setCategoryTitle(selectedCategory.title);}}>重命名分类</button>}
        {editingCategory && <form className="mt-4 space-y-2" onSubmit={e => {e.preventDefault(); if (categoryTitle.trim()) void mutate(async () => {await projectRequest(editingCategoryId ? '/categories/' + editingCategoryId + '/update' : '/categories', {title: categoryTitle.trim()}); setEditingCategory(false); setCategoryTitle('');});}}><label className="sr-only" htmlFor="category-title">分类名称</label><input id="category-title" className={input} value={categoryTitle} maxLength={100} required onChange={e => setCategoryTitle(e.target.value)}/><div className="flex gap-3 text-xs"><button type="submit" disabled={busy || !categoryTitle.trim()} className="underline underline-offset-4">保存</button><button type="button" onClick={() => setEditingCategory(false)}>取消</button></div></form>}
      </aside>
      <section><div className="flex items-center gap-3"><label className="flex-1"><span className="sr-only">搜索研究及子报告</span><input type="search" className={input} placeholder="搜索研究及子报告的问题" value={query} onChange={e => setQuery(e.target.value)}/></label><button type="button" onClick={() => setRefresh(v => v + 1)} disabled={loading} className="text-sm text-ink/55 underline underline-offset-4 disabled:opacity-40">刷新</button></div>
        <div className="mt-5 flex items-center justify-between text-xs text-ink/50"><span>{query ? '搜索结果' : selectedCategory?.title || (mode === 'favorites' ? '收藏的研究' : mode === 'recent' ? '最近打开的研究' : '全部根研究')}</span><span role="status">{loading ? '正在读取…' : data.nodes.length + ' 项'}</span></div>
        {!loading && !data.nodes.length && !error && <p className="py-16 text-center text-sm text-ink/55">{query ? '没有找到匹配的研究。' : mode === 'favorites' ? '还没有收藏的研究。' : mode === 'recent' ? '还没有打开过研究。' : '从一个研究问题开始。'}</p>}
        <ul className={'mt-3 divide-y divide-ink/15 ' + (loading ? 'opacity-60' : '')}>{data.nodes.map(node => <li key={node.node_id} className="flex items-start gap-4 py-5"><Link href={nodeHref(node)} className="min-w-0 flex-1 hover:text-rubric"><p className="mb-2 text-xs text-ink/45">{node.path.map(p => p.title).join(' / ')}</p><h2 className="font-display text-xl">{node.title}</h2><p className="mt-3 text-xs text-ink/55">{node.latest_readable ? '可读报告 · 版本 ' + node.latest_readable.version : '尚无报告'}{node.inflight.length > 0 ? ' · 有研究正在进行' : ''}</p></Link><button type="button" disabled={busy} aria-label={(node.favorite ? '取消收藏' : '收藏') + node.title} aria-pressed={node.favorite} onClick={() => void mutate(async () => {await projectRequest('/nodes/' + node.node_id + '/update', {favorite: !node.favorite});})} className={'p-2 text-xl disabled:opacity-40 ' + (node.favorite ? 'text-rubric' : 'text-ink/35')}>{node.favorite ? '★' : '☆'}</button></li>)}</ul>
      </section>
    </div>
  </main>;
}

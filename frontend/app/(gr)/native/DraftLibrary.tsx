'use client';
import {navigateResearch} from '@/lib/research/hostApp';
import Link from 'next/link';
import {useEffect, useState} from 'react';
import {draftRequest, NativeDraft, nativeIdPattern, nativeModes} from '@/lib/research/nativeDraft';

export default function DraftLibrary() {
  const [drafts, setDrafts] = useState<NativeDraft[]>([]);
  const [loading, setLoading] = useState(true), [error, setError] = useState(''), [openId, setOpenId] = useState('');
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    let live = true;
    setLoading(true);
    draftRequest<{drafts: NativeDraft[]}>('').then(result => {if (live) {setDrafts(result.drafts); setError('');}})
      .catch(e => {if (live) setError(e instanceof Error ? e.message : '草稿读取失败。');})
      .finally(() => {if (live) setLoading(false);});
    return () => {live = false;};
  }, [refresh]);
  return <main className="mx-auto max-w-4xl px-5 py-10 sm:px-8">
    <Link href="/native/projects" className="text-sm text-ink/60 hover:text-rubric">← 我的研究</Link>
    <header className="mt-10 border-b border-ink/20 pb-6">
      <h1 className="font-display text-3xl">研究方案</h1>
      <p className="mt-4 text-sm text-ink/65">在 Agent 对话中整理问题和提纲，在这里查看草稿、选择范围并确认开始。</p>
    </header>
    <div className="mt-7 flex items-center justify-between"><h2 className="font-display text-xl">最近草稿</h2><button type="button" className="text-sm text-ink/60 underline underline-offset-4 disabled:opacity-40" disabled={loading} onClick={() => setRefresh(v => v + 1)}>刷新</button></div>
    {error && <p role="alert" className="mt-4 text-sm text-rubric">{error}</p>}
    {loading ? <p role="status" className="py-8 text-sm text-ink/60">正在读取草稿…</p> : !drafts.length && !error ? <p className="py-10 text-sm text-ink/60">还没有保存的草稿。请让 Agent 保存研究方案，并打开它提供的预览链接。</p> : <ul className="mt-4 divide-y divide-ink/15">{drafts.map(draft => <li key={draft.draft_id}>
      <Link href={'/native/drafts/' + draft.draft_id} className="block py-5 hover:text-rubric">
        <h3 className="font-display text-lg">{draft.plan.query || '尚未确定研究问题'}</h3>
        {draft.plan.purpose && <p className="mt-2 line-clamp-2 text-sm text-ink/65">{draft.plan.purpose}</p>}
        <p className="mt-3 text-xs text-ink/50">{nativeModes[draft.plan.report_type] || '待定'} · 版本 {draft.version} · {draft.launch?.task_id ? '已确认研究' : draft.launch ? '确认待恢复' : draft.ready ? '可确认' : '待补充'} · {new Date(draft.updated_at).toLocaleString('zh-CN')}</p>
      </Link>
    </li>)}</ul>}
    <details className="mt-10 border-t border-ink/20 pt-5 text-sm text-ink/65"><summary className="cursor-pointer">打开已有固定方案</summary>
      <form className="mt-4 flex gap-3" onSubmit={e => {e.preventDefault(); if (nativeIdPattern.test(openId.trim())) navigateResearch('/native/plans/' + openId.trim()); else setError('请输入有效的方案编号。');}}>
        <label className="flex-1"><span className="sr-only">固定方案编号</span><input className="w-full border border-ink/25 bg-paper-hi px-3 py-2" placeholder="固定方案编号" value={openId} onChange={e => setOpenId(e.target.value)}/></label><button className="gr-btn" type="submit">打开方案</button>
      </form>
    </details>
  </main>;
}

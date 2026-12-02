'use client';

import {useState} from 'react';
import type {ContinuationRetrieval} from '@/lib/research/nativeDraft';
import {nativePlatformName, nativeSourceDepth} from '@/lib/research/nativePresentation';

export default function NativeContinuation({sources, platforms, busy, cleanupPending, onPrepare}: {
  sources: {url: string; title?: string; platform?: string; read_depth?: string}[];
  platforms: string[];
  busy: boolean;
  cleanupPending?: boolean;
  onPrepare: (retrieval: ContinuationRetrieval) => Promise<void>;
}) {
  const [platform, setPlatform] = useState(platforms[0] || '');
  const [query, setQuery] = useState('');
  const [excluded, setExcluded] = useState<Set<string>>(() => new Set());
  const disabled = busy || cleanupPending;
  const sourceUrls = sources.filter(source => !excluded.has(source.url)).map(source => source.url);

  function prepare(supplementalQueries: ContinuationRetrieval['supplemental_queries']) {
    return onPrepare({mode: 'reuse_first', source_urls: sourceUrls, supplemental_queries: supplementalQueries});
  }

  return <section aria-label="继续未完成的调研" className="mb-4 border border-ink/20 bg-paper-hi p-4 text-sm">
    <h2 className="font-medium">继续未完成的调研</h2>
    <p className="mt-2 text-xs text-ink/65">{sources.length ? `已选 ${sourceUrls.length} / ${sources.length} 条可复用资料。` : '暂时没有可复用的已读资料。'} 核对新方案后再确认执行。</p>
    {cleanupPending && <p role="status" className="mt-2 text-xs text-ink/65">旧任务正在退出，刷新后查看是否可以继续。</p>}
    {sources.length > 0 && <>
      <details className="mt-3">
        <summary className="cursor-pointer text-rubric">核对要复用的资料</summary>
        <ul className="mt-2 max-h-56 space-y-2 overflow-y-auto py-1">
          {sources.map(source => <li key={source.url}>
            <label className="flex items-start gap-2 text-xs">
              <input type="checkbox" className="mt-0.5" disabled={disabled} checked={!excluded.has(source.url)} onChange={event => {
                const included = event.target.checked;
                setExcluded(previous => {
                  const next = new Set(previous);
                  if (included) next.delete(source.url);
                  else next.add(source.url);
                  return next;
                });
              }}/>
              <span className="min-w-0 break-words">{source.title || source.url}<br/>
                <span className="text-ink/60">{nativePlatformName(source.platform)} · {nativeSourceDepth(source)}</span>
              </span>
            </label>
          </li>)}
        </ul>
      </details>
      <button type="button" className="gr-btn mt-3 disabled:opacity-40" disabled={disabled || !sourceUrls.length}
        onClick={() => void prepare([])}>用已读资料生成报告</button>
    </>}
    {platforms.length > 0 && <details className="mt-3">
      <summary className="cursor-pointer text-rubric">补搜原方案中的平台</summary>
      <form className="mt-3 flex flex-wrap items-end gap-3" onSubmit={event => {
        event.preventDefault();
        if (disabled || !platforms.includes(platform) || !query.trim()) return;
        void prepare([{platform, query: query.trim()}]);
      }}>
        <label className="grid gap-1 text-xs">补搜平台
          <select className="border border-ink/25 bg-paper-hi px-2 py-2" value={platform} disabled={disabled}
            onChange={event => setPlatform(event.target.value)}>
            {platforms.map(id => <option key={id} value={id}>{nativePlatformName(id)}</option>)}
          </select>
        </label>
        <label className="grid min-w-0 flex-1 gap-1 text-xs">要补查的关键词
          <input className="min-w-0 border border-ink/25 bg-paper-hi px-2 py-2" value={query} maxLength={200} required
            disabled={disabled} onChange={event => setQuery(event.target.value)}/>
        </label>
        <button type="submit" className="gr-btn disabled:opacity-40" disabled={disabled || !query.trim()}>准备补搜</button>
      </form>
    </details>}
  </section>;
}

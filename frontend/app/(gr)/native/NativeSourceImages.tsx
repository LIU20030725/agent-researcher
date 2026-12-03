'use client';
import {useEffect, useMemo, useRef, useState} from 'react';
import {researchFetch, researchHostApp} from '@/lib/research/hostApp';
import {NativeSource, sourceLookup} from '@/lib/research/nativeEvidence';
import {CachedNativeImage, NativeImageCandidate, NativeImageInventory, NativeImageRequest, boundImageCandidates, cachedNativeImages, nativeImageRequest} from '@/lib/research/nativeImages';
import type {NativeHeading} from '@/lib/research/nativeReport';
const statuses: Record<string, string> = {queued: '等待读取', running: '正在读取', cached: '已缓存', failed: '读取失败', cancelled: '已取消', interrupted: '服务中断'};
const errors: Record<string, string> = {redirect_required: '页面要求跳转，未自动跟随', invalid_image: '图片未通过安全解码', unsupported_image: '图片格式或大小不支持', blocked_url: '图片地址不可读取', rate_limited: '来源限流', timeout: '读取超时', image_read_failed: '图片请求未完成', http_error: '来源没有返回可用图片'};
function CachedImage({src, ...props}: React.ImgHTMLAttributes<HTMLImageElement>) {
  const [display, setDisplay] = useState<string | undefined>(researchHostApp() ? undefined : src);
  const [readFailed, setReadFailed] = useState(false);
  useEffect(() => {
    if (!researchHostApp() || !src) {setDisplay(src); return;}
    setReadFailed(false);
    let disposed = false, objectUrl = '';
    researchFetch(src).then(async response => {
      if (!response.ok || response.headers.get('content-type')?.split(';')[0] !== 'image/png') throw new Error('图片缓存暂不可读取。');
      objectUrl = URL.createObjectURL(await response.blob());
      if (disposed) URL.revokeObjectURL(objectUrl);
      else setDisplay(objectUrl);
    }).catch(() => {if (!disposed) {setDisplay(undefined); setReadFailed(true);}});
    return () => {disposed = true; if (objectUrl) URL.revokeObjectURL(objectUrl);};
  }, [src]);
  return display ? <img {...props} src={display}/> : <span role={readFailed ? 'alert' : 'status'} className="block p-4 text-xs text-ink/55">{readFailed ? '图片缓存暂不可读取，请刷新记录。' : '正在读取图片缓存…'}</span>;
}
export type ImagePanelTarget = {sourceIndex?: number};

export default function NativeSourceImages({taskId, planHash, sources, onImages, onCandidateSources, inlineImageIds = [], hideGallery = false, target, chapters = [], sourceChapters, onAttach, onChapter}: {
  taskId: string; planHash: string; sources: NativeSource[]; onImages: (images: CachedNativeImage[]) => void;
  onCandidateSources: (sourceIndices: Set<number>) => void;
  inlineImageIds?: string[]; hideGallery?: boolean; target?: ImagePanelTarget;
  chapters?: NativeHeading[]; sourceChapters?: Map<number, Set<string>>;
  onAttach?: (image: CachedNativeImage, chapterId: string) => Promise<NativeHeading>;
  onChapter?: (chapterId: string) => void;
}) {
  const [inventory, setInventory] = useState<NativeImageInventory>({candidates: [], requests: []}), [error, setError] = useState(''), [busy, setBusy] = useState(false), [refresh, setRefresh] = useState(0);
  const [inventoryError, setInventoryError] = useState('');
  const [lightbox, setLightbox] = useState<CachedNativeImage | null>(null);
  const [filteredSource, setFilteredSource] = useState<number | undefined>();
  const [attachedChapter, setAttachedChapter] = useState<NativeHeading | null>(null);
  const details = useRef<HTMLDetailsElement>(null), summary = useRef<HTMLElement>(null);
  const lock = useRef(false), opener = useRef<HTMLButtonElement | null>(null), callback = useRef(onImages); callback.current = onImages;
  function closeImage() {setLightbox(null); opener.current?.focus();}
  const candidates = useMemo(() => boundImageCandidates(sources, inventory), [sources, inventory]);
  const cached = useMemo(() => cachedNativeImages(taskId, sources, inventory), [taskId, sources, inventory]);
  const displayCached = hideGallery ? [] : cached.filter(image => image.origin !== 'report_automatic' && !inlineImageIds.includes(image.image_request_id));
  const findSource = useMemo(() => sourceLookup(sources), [sources]);
  const shownCandidates = filteredSource === undefined ? candidates : candidates.filter(candidate => findSource(candidate.source_url) === filteredSource);
  useEffect(() => {
    if (!target || !details.current) return;
    setFilteredSource(target.sourceIndex);
    details.current.open = true;
    summary.current?.focus();
  }, [target]);
  useEffect(() => {callback.current(cached);}, [cached]);
  useEffect(() => {
    const indices = candidates.flatMap(candidate => {
      const index = findSource(candidate.source_url);
      return index === undefined ? [] : [index];
    });
    onCandidateSources(new Set(indices));
  }, [candidates, findSource, onCandidateSources]);
  useEffect(() => {
    let disposed = false, reading = false;
    async function load() {if (reading) return; reading = true; try {const result = await nativeImageRequest<NativeImageInventory>('/tasks/' + taskId + '/images'); if (!disposed) {setInventory(result); setInventoryError('');}} catch (e) {if (!disposed) setInventoryError(e instanceof Error ? e.message : '图片记录暂不可读取。');} finally {reading = false;}}
    void load(); const timer = setInterval(() => {void load();}, 4000);
    return () => {disposed = true; clearInterval(timer);};
  }, [taskId, refresh]);
  async function read(candidate: NativeImageCandidate, retry: boolean) {
    if (lock.current) return; lock.current = true; setBusy(true); setError('');
    try {
      const storageKey = 'native-image:' + taskId + ':' + candidate.asset_id;
      let key = retry ? null : localStorage.getItem(storageKey);
      if (!key) {key = crypto.randomUUID().replace(/-/g, ''); localStorage.setItem(storageKey, key);}
      const record = await nativeImageRequest<NativeImageRequest>('/tasks/' + taskId + '/images/' + candidate.asset_id + '/fetch', {expected_plan_hash: planHash, idempotency_key: key, confirmed: true});
      setInventory(current => ({...current, requests: [...current.requests.filter(item => item.image_request_id !== record.image_request_id), record]})); setRefresh(v => v + 1);
    } catch (e) {setError(e instanceof Error ? e.message : '读取结果未确认，再次点击将沿用原请求。');}
    finally {lock.current = false; setBusy(false);}
  }
  async function cancel(record: NativeImageRequest) {
    if (lock.current) return; lock.current = true; setBusy(true);
    try {await nativeImageRequest('/images/' + record.image_request_id + '/cancel', {}); setRefresh(v => v + 1);} catch (e) {setError(e instanceof Error ? e.message : '取消未完成。');} finally {lock.current = false; setBusy(false);}
  }
  async function attach(image: CachedNativeImage, chapterId: string) {
    if (lock.current || !onAttach || !chapterId) return;
    lock.current = true; setBusy(true); setError(''); setAttachedChapter(null);
    try {
      setAttachedChapter(await onAttach(image, chapterId));
      summary.current?.focus({preventScroll: true});
    } catch (e) {setError(e instanceof Error ? e.message : '报告配图暂未保存。');}
    finally {lock.current = false; setBusy(false);}
  }
  if (!candidates.length && !inventoryError) return null;
  return <section aria-label="来源图片" className="mt-8 border-t border-ink/20 pt-5">
    {!!displayCached.length && <><h3 className="font-display text-xl">来源图片</h3><div className="mt-5 grid gap-6 sm:grid-cols-2">{displayCached.map((image, index) => <figure key={image.image_request_id}><button type="button" className="block w-full border border-ink/15 bg-paper-hi p-2" onClick={event => {opener.current = event.currentTarget; setLightbox(image);}} aria-label={'放大来源图片 ' + (index + 1)}><CachedImage src={image.localUrl} alt={image.caption || '已缓存的来源图片'} loading="lazy" onError={() => setError('图片缓存暂不可读取，请刷新记录。')} className="max-h-72 w-full object-contain"/></button><figcaption className="mt-3 text-xs leading-relaxed text-ink/60">图 {index + 1} · {image.caption}<br/><a href={image.source_url} target="_blank" rel="noopener noreferrer" className="underline underline-offset-4">{image.sourceTitle}</a></figcaption></figure>)}</div></>}
    <details ref={details} className="mt-4 text-sm">
      <summary ref={summary} className="cursor-pointer">来源配图{candidates.length ? ` · ${cached.length} 张已缓存 / ${candidates.length} 条候选` : ''}</summary>
      {!!candidates.length && <p className="mt-3 text-xs text-ink/65">候选来自已读取网页。点击读取并缓存会向该图片地址发起一次请求。</p>}
      {filteredSource !== undefined && <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
        <span className="min-w-0 break-words">{sources[filteredSource]?.title || sources[filteredSource]?.url}</span>
        <button type="button" className="min-h-9 text-rubric underline underline-offset-4" onClick={() => setFilteredSource(undefined)}>显示全部来源</button>
      </div>}
      {(error || inventoryError) && <p role="alert" className="mt-3 text-xs text-rubric">{error || inventoryError}</p>}
      {attachedChapter && <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
        <p role="status">已插入报告章节「{attachedChapter.displayText || attachedChapter.text}」。</p>
        <button type="button" className="min-h-9 text-rubric underline underline-offset-4" onClick={() => onChapter?.(attachedChapter.id)}>查看章节</button>
      </div>}
      <ul className="mt-4 space-y-4">{shownCandidates.map(candidate => {
        const latest = inventory.requests.findLast(record => record.asset_id === candidate.asset_id);
        const image = cached.find(item => item.asset_id === candidate.asset_id);
        const active = latest && ['queued', 'running'].includes(latest.status);
        const retry = !!latest && ['failed', 'cancelled', 'interrupted'].includes(latest.status);
        const sourceIndex = findSource(candidate.source_url);
        const citedChapters = sourceIndex === undefined ? undefined : sourceChapters?.get(sourceIndex);
        const inserted = image && inlineImageIds.includes(image.image_request_id);
        return <li key={candidate.asset_id} className="border-b border-ink/10 pb-4">
          <p className="break-words text-sm">{candidate.caption || '来源图片候选'}</p>
          <a href={candidate.source_url} target="_blank" rel="noopener noreferrer" className="mt-1 inline-block break-all text-xs text-ink/65 underline underline-offset-4">{sourceIndex === undefined ? '原始出处' : sources[sourceIndex].title || '原始出处'}</a>
          <p className="mt-2 text-xs text-ink/65">{inserted ? '已插入报告' : image ? '已缓存' : latest ? statuses[latest.status] || '状态待确认' : '尚未读取'}{latest?.error && ' · ' + (errors[latest.error] || '未取得可用图片')}{latest?.outcome_unknown && ' · 旧请求可能已发送，不自动重试'}</p>
          {!image && <button type="button" disabled={busy || !!active} onClick={() => void read(candidate, retry)} className="mt-3 min-h-9 border border-ink/25 px-3 py-2 text-xs disabled:opacity-40">{retry ? '重新读取（新增 1 次请求）' : '读取并缓存（1 次请求）'}</button>}
          {active && <button type="button" disabled={busy} onClick={() => void cancel(latest)} className="ml-3 min-h-9 text-xs text-rubric underline underline-offset-4">取消读取</button>}
          {image && <button type="button" onClick={event => {opener.current = event.currentTarget; setLightbox(image);}} className="mt-2 min-h-9 text-xs text-rubric underline underline-offset-4">预览已缓存图片</button>}
          {image && !inserted && onAttach && !!chapters.length && <form className="mt-2 flex flex-wrap items-end gap-2" onSubmit={event => {
            event.preventDefault();
            void attach(image, String(new FormData(event.currentTarget).get('chapter') || ''));
          }}>
            <label className="min-w-0 max-w-full text-xs">插入章节
              <select name="chapter" required defaultValue="" disabled={busy} className="mt-1 block min-h-9 max-w-full border border-ink/25 bg-paper-hi px-2">
                <option value="" disabled>选择与图片相关的章节</option>
                {chapters.map(chapter => <option value={chapter.id} key={chapter.id}>{chapter.displayText || chapter.text}{citedChapters?.has(chapter.id) ? '（引用此来源）' : ''}</option>)}
              </select>
            </label>
            <button type="submit" disabled={busy} className="min-h-9 border border-ink/25 px-3 text-xs disabled:opacity-40">插入报告</button>
          </form>}
        </li>;
      })}</ul>
    </details>
    {lightbox && <div role="dialog" aria-modal="true" aria-label="来源图片预览" className="fixed inset-0 z-50 flex flex-col items-center justify-center bg-ink/85 p-5" onClick={closeImage} onKeyDown={event => {if (event.key === 'Escape') closeImage(); if (event.key === 'Tab') {event.preventDefault(); event.currentTarget.querySelector('button')?.focus();}}}><button type="button" autoFocus onClick={closeImage} className="mb-4 self-end text-sm text-white">关闭图片</button><CachedImage src={lightbox.localUrl} alt={lightbox.caption || '来源图片'} className="max-h-[75vh] max-w-full object-contain" onClick={event => event.stopPropagation()}/><p className="mt-4 max-w-3xl text-sm text-white/80">{lightbox.caption || lightbox.sourceTitle}</p></div>}
  </section>;
}

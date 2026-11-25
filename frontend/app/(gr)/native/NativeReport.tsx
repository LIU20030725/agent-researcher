'use client';
import {useEffect, useMemo, useRef, useState} from 'react';
import {download} from '@/lib/research/local';
import {NativeHeading, NativeSource, sourceLookup, publicSourceUrl, renderNativeReport, standaloneNativeReport, printNativeHtml} from '@/lib/research/nativeReport';
import {nativePlatformName, nativeSourceDepth, nativeSourceScope, nativeMetadataNote} from '@/lib/research/nativePresentation';
import {CachedNativeImage, embedCachedImages} from '@/lib/research/nativeImages';
import {escapeHtml} from '@/lib/research/nativeEvidence';
import {nativeInlineCitations} from '@/lib/research/nativeCitations';
import NativeSourceImages from './NativeSourceImages';

export default function NativeReport({task}: {task: {task_id: string; plan_hash: string; plan: {query: string}; report: string; model: string; status: string; sources: NativeSource[]}}) {
  const [html, setHtml] = useState(''), [headings, setHeadings] = useState<NativeHeading[]>([]), [selected, setSelected] = useState(''), [collapsed, setCollapsed] = useState<string[]>([]);
  const [renderedSources, setRenderedSources] = useState<NativeSource[]>([]);
  const [sourceCard, setSourceCard] = useState<{source: NativeSource; top: number} | null>(null), [error, setError] = useState('');
  const [images, setImages] = useState<CachedNativeImage[]>([]), [exporting, setExporting] = useState(false);
  const article = useRef<HTMLElement>(null), sourceClose = useRef<HTMLButtonElement>(null), sourceAnchor = useRef<HTMLElement | null>(null);
  useEffect(() => {
    let disposed = false;
    renderNativeReport(task.report, task.sources).then(rendered => {if (!disposed) {setHtml(rendered.html); setHeadings(rendered.headings); setRenderedSources(task.sources); setError('');}}).catch(() => {if (!disposed) setError('报告排版未完成，请刷新后重试。');});
    return () => {disposed = true;};
  }, [task.report, task.sources]);
  useEffect(() => {
    if (!html || !article.current) return;
    const observer = new IntersectionObserver(entries => {const visible = entries.filter(entry => entry.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top); if (visible[0]) setSelected(visible[0].target.id);}, {rootMargin: '-80px 0px -65% 0px'});
    article.current.querySelectorAll('h1,h2,h3,h4,h5,h6').forEach(heading => observer.observe(heading));
    return () => observer.disconnect();
  }, [html]);
  useEffect(() => {if (sourceCard) sourceClose.current?.focus();}, [sourceCard]);
  const visibleHeadings = useMemo(() => {
    const byId = new Map(headings.map(heading => [heading.id, heading]));
    return headings.filter(heading => {let parent = heading.parent; while (parent) {if (collapsed.includes(parent)) return false; parent = byId.get(parent)?.parent || null;} return true;});
  }, [headings, collapsed]);
  const close = () => {setSourceCard(null); sourceAnchor.current?.focus();};
  async function exportReport(print: boolean) {
    if (exporting || !html) return;
    setExporting(true); setError('');
    try {
      const embedded = await embedCachedImages(images);
      const figures = embedded.length ? '<section><h2>来源图片</h2>' + embedded.map(({image, dataUrl}, index) => '<figure><img src="' + dataUrl + '" alt="' + escapeHtml(image.caption || '来源图片') + '"><figcaption>图 ' + (index + 1) + ' · ' + escapeHtml(image.caption || '来源未提供说明') + '<br><a href="' + escapeHtml(image.source_url) + '" target="_blank" rel="noopener noreferrer">' + escapeHtml(image.sourceTitle) + '</a> · 来源配图，未进行视觉核实</figcaption></figure>').join('') + '</section>' : '';
      const document = standaloneNativeReport(task.plan.query, html + figures, headings, renderedSources, {model: task.model, status: task.status === 'completed' ? '已完成报告' : '已保存的报告成果'});
      if (print) printNativeHtml(document, () => setError('未能打开打印窗口，请下载 HTML 后用浏览器打印。'));
      else download((task.plan.query.replace(/[<>:"/\\|?*]/g, '_').slice(0, 80) || '研究报告') + '.html', document, 'text/html;charset=utf-8');
    } catch (e) {setError(e instanceof Error ? e.message : '报告导出未完成。');}
    finally {setExporting(false);}
  }
  async function exportPdf() {
    if(exporting)return;setExporting(true);setError('');
    try {
      const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(task.report)))).map(value=>value.toString(16).padStart(2,'0')).join('');
      const response=await fetch('/api/local/api/native/tasks/'+task.task_id+'/pdf',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({expected_report_hash:hash})});
      if(!response.ok)throw Error(response.status===409?'报告已更新，请刷新后重新导出。':response.status===503?'PDF 导出组件暂不可用，可使用打印 / 另存为 PDF。':'PDF 生成未完成，可重试或使用打印 / 另存为 PDF。');
      const blob=await response.blob();if(blob.type!=='application/pdf'||blob.size>32*1024*1024)throw Error('服务未返回有效 PDF。');
      const url=URL.createObjectURL(blob),link=document.createElement('a');link.href=url;link.download=(task.plan.query.replace(/[<>:"/\\|?*]/g,'_').slice(0,80)||'研究报告')+'.pdf';link.click();setTimeout(()=>URL.revokeObjectURL(url),10000);
    }catch(e){setError(e instanceof Error?e.message:'PDF 导出未完成。');}finally{setExporting(false);}
  }
  const navigation = <nav aria-label="报告目录" className="space-y-1 text-sm">{visibleHeadings.map(heading => {
    const hasChildren = headings.some(item => item.parent === heading.id);
    return <div key={heading.id} className="flex items-start" style={{marginLeft: Math.max(0, heading.level - 1) * 10}}>{hasChildren ? <button type="button" aria-label={(collapsed.includes(heading.id) ? '展开' : '折叠') + heading.text} aria-expanded={!collapsed.includes(heading.id)} onClick={() => setCollapsed(items => items.includes(heading.id) ? items.filter(id => id !== heading.id) : [...items, heading.id])} className="w-5 shrink-0 py-1 text-xs text-ink/45">{collapsed.includes(heading.id) ? '▸' : '▾'}</button> : <span className="w-5 shrink-0"/>}<a href={'#' + heading.id} onClick={() => setSelected(heading.id)} aria-current={selected === heading.id ? 'location' : undefined} className={'block border-l py-1 pl-2 ' + (selected === heading.id ? 'border-rubric text-rubric' : 'border-ink/15 text-ink/65')}>{heading.text}</a></div>;
  })}</nav>;
  const inlineCited=useMemo(()=>nativeInlineCitations(task.report,task.sources),[task.report,task.sources]);
  const source = sourceCard?.source;
  const citedInBody=source?inlineCited.has(sourceLookup(task.sources)(source.url) ?? -1):false;
  return <section aria-label="研究报告">
    <div className="mb-5 flex flex-wrap items-center justify-between gap-3"><h2 className="font-display text-xl">研究报告</h2><div className="flex flex-wrap gap-4 text-xs text-ink/65"><button type="button" disabled={!html || exporting} onClick={() => void exportReport(false)} className="underline underline-offset-4 disabled:opacity-40">{exporting ? '正在准备导出…' : '下载 HTML'}</button><button type="button" disabled={!html || exporting} onClick={() => void exportPdf()} className="underline underline-offset-4 disabled:opacity-40">下载 PDF</button><button type="button" disabled={!html || exporting} onClick={() => void exportReport(true)} className="underline underline-offset-4 disabled:opacity-40">打印 / 另存为 PDF</button></div></div>
    <p className="mb-4 text-[11px] text-ink/45">直接下载 PDF 保留正文、表格、引用、已缓存配图及来源完整的结构图。</p>
    {error && <p role="alert" className="mb-4 text-sm text-rubric">{error}</p>}
    {!html ? <p role="status" className="py-8 text-sm text-ink/55">正在排版报告…</p> : <div className="grid items-start gap-8 lg:grid-cols-[220px_minmax(0,1fr)]"><aside className="sticky top-20 hidden max-h-[80vh] overflow-y-auto lg:block">{navigation}</aside><div className="relative min-w-0"><details className="mb-6 border-b border-ink/20 pb-4 lg:hidden"><summary className="cursor-pointer text-sm">报告目录</summary><div className="mt-4">{navigation}</div></details><article ref={article} className="gr-prose min-w-0 break-words bg-paper-hi px-5 py-8 shadow-[0_0_0_1px_rgba(29,25,21,.12)] sm:px-10 [&_h1]:scroll-mt-24 [&_h2]:scroll-mt-24 [&_h3]:scroll-mt-24 [&_h4]:scroll-mt-24 [&_h5]:scroll-mt-24 [&_h6]:scroll-mt-24 [&_table]:block [&_table]:overflow-x-auto [&_a[data-native-source]]:decoration-dotted" dangerouslySetInnerHTML={{__html: html}} onClick={event => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      const anchor = (event.target as HTMLElement).closest<HTMLAnchorElement>('a[data-native-source]');
      if (!anchor || !article.current) return;
      const index = Number(anchor.dataset.nativeSource);
      if (!Number.isInteger(index) || !renderedSources[index]) return;
      event.preventDefault(); sourceAnchor.current = anchor;
      const parentTop = article.current.parentElement?.getBoundingClientRect().top || 0;
      setSourceCard({source: renderedSources[index], top: Math.max(0, anchor.getBoundingClientRect().bottom - parentTop + 8)});
    }}/>
      {source && sourceCard && <aside role="dialog" aria-modal="false" aria-label="已保存的引用来源" onKeyDown={event => {if (event.key === 'Escape') {event.preventDefault(); close();}}} className="absolute left-3 right-3 z-20 max-w-lg border border-ink/30 bg-paper-hi p-5 shadow-xl sm:left-8" style={{top: sourceCard.top}}><div className="flex items-start justify-between gap-4"><h3 className="font-display text-lg">{source.title || '资料来源'}</h3><button ref={sourceClose} type="button" onClick={close} aria-label="关闭来源说明" className="text-sm text-ink/55">关闭</button></div><p className="mt-2 text-xs text-ink/55">{nativePlatformName(source.platform)} · {nativeSourceDepth(source)} · {citedInBody?'正文已引用':'正文未引用'}</p>{nativeSourceScope(source)&&<p className="mt-2 text-xs text-ink/55">{nativeSourceScope(source)}</p>}{nativeMetadataNote(source)&&<p className="mt-2 text-xs text-ink/55">{nativeMetadataNote(source)}</p>}{source.content_kind==='sec_xbrl_facts'&&<p className="mt-2 text-xs text-ink/55">申报日期：{typeof source.filing_date==='string'?source.filing_date:'未记录'} · 报告期间：{typeof source.report_period==='string'?source.report_period:'未记录'}；非完整财报。</p>}{typeof source.content === 'string' && source.content ? <><p className="mt-4 text-xs text-ink/45">已保存内容摘录</p><p className="mt-2 max-h-60 overflow-y-auto whitespace-pre-wrap text-sm leading-relaxed text-ink/75">{source.content.slice(0, 1400)}{source.content.length > 1400 ? '…' : ''}</p></> : <p className="mt-4 text-sm text-ink/60">此记录没有可展示的内容摘录。</p>}{publicSourceUrl(source.representative_url || source.url) && <a className="mt-4 inline-block text-sm text-rubric underline underline-offset-4" href={publicSourceUrl(source.representative_url || source.url)!} target="_blank" rel="noopener noreferrer">打开原始来源 ↗</a>}</aside>}
    </div></div>}
    <NativeSourceImages taskId={task.task_id} planHash={task.plan_hash} sources={task.sources} onImages={setImages}/>
  </section>;
}

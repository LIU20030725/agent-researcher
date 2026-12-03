'use client';
import {researchFetch} from '@/lib/research/hostApp';
import {useEffect, useMemo, useRef, useState, type ReactNode} from 'react';
import {download} from '@/lib/research/local';
import {NativeHeading, NativeSource, NativeReportQuality, renderNativeReport, standaloneNativeReport, printNativeHtml, nativeReportFilename, requirementHeading, REQUIREMENT_COVERAGE_NOTE, REQUIREMENT_STATUS, REQUIREMENT_REASONS} from '@/lib/research/nativeReport';
import {nativePlatformName, nativeSourceDepth, nativeSourceScope, nativeMetadataNote, nativeReportPending} from '@/lib/research/nativePresentation';
import {CachedNativeImage, embedCachedImages} from '@/lib/research/nativeImages';
import {escapeHtml, publicSourceUrl, sourceLookup} from '@/lib/research/nativeEvidence';
import {nativeInlineCitations} from '@/lib/research/nativeCitations';
import {pendingReportHeadings} from '@/lib/research/nativePendingReportMap';
import NativeActivity from './NativeActivity';
import ReportStructureMap from './ReportStructureMap';
import ReportBranches from './ReportBranches';
import NativeSourceImages, {type ImagePanelTarget} from './NativeSourceImages';
import {NativeVisualSnapshot, attachReportImage, embedReportVisuals, insertReportVisuals, loadReportVisuals, nativePdfByteLimit, reportHash, reportSourceChapters, visualChapters} from '@/lib/research/nativeVisuals';

export default function NativeReport({task, onCoverage, coverage, coverageOpen}: {
  task: {task_id: string; plan_hash: string; plan: {query: string;outline?:string[];outline_tree?:any;language?:string;report_type?:string}; events?:any[]; report: string; model: string; status: string; visual_completion_pending?: boolean; sources: NativeSource[]; node?: {title: string}; created_at?: string};
  onCoverage?: () => void; coverage?: ReactNode; coverageOpen?: boolean;
}) {
  const [tab,setTab]=useState<'sections'|'plan'|'activity'>('sections'),[split,setSplit]=useState(40),[pendingSelected,setPendingSelected]=useState(''),[mobilePane,setMobilePane]=useState<'map'|'body'>('map'),[navigateTo,setNavigateTo]=useState<{id:string; keyboard:boolean; revealReader:boolean}|null>(null);
  const [activityOpen,setActivityOpen]=useState(false);
  const reader=useRef<HTMLDivElement>(null),workspace=useRef<HTMLDivElement>(null),splitDrag=useRef(false),readingRestored=useRef(false);
  const navigationTarget=useRef<string|null>(null);
  const [html, setHtml] = useState(''), [headings, setHeadings] = useState<NativeHeading[]>([]), [selected, setSelected] = useState('');
  const [renderedSources, setRenderedSources] = useState<NativeSource[]>([]), [renderedReport, setRenderedReport] = useState('');
  const [sourceCard, setSourceCard] = useState<{source: NativeSource; top: number} | null>(null), [error, setError] = useState('');
  const [images, setImages] = useState<CachedNativeImage[]>([]), [exporting, setExporting] = useState(false);
  const [visuals, setVisuals] = useState<{report: string; snapshot: NativeVisualSnapshot} | null>(null), [visualError, setVisualError] = useState(''), [visualZoom, setVisualZoom] = useState<string | null>(null);
  const [imageTarget, setImageTarget] = useState<ImagePanelTarget>();
  const [imageSourceIndices, setImageSourceIndices] = useState<Set<number>>(new Set());
  const visualOpener = useRef<HTMLElement | null>(null);
  const currentVisuals = visuals?.report === task.report && visuals.snapshot.manifest.task_id === task.task_id && visuals.snapshot.manifest.plan_hash === task.plan_hash ? visuals.snapshot : null;
  const renderedHtml = useMemo(() => currentVisuals ? insertReportVisuals(html, currentVisuals.manifest, currentVisuals.dataUrls, task.sources, true, task.plan.language) : html, [html, currentVisuals, task.sources, task.plan.language]);
  const articleMarkup = useMemo(() => ({__html: renderedHtml}), [renderedHtml]);
  const inlineImageIds = useMemo(() => currentVisuals?.manifest.items.flatMap(item => item.kind === 'image' && item.image_request_id ? [item.image_request_id] : []) || [], [currentVisuals]);
  const zoomedVisual = currentVisuals?.manifest.items.find(item => item.visual_id === visualZoom);
  const imageChapters = useMemo(() => visualChapters(headings), [headings]);
  const sourceChapters = useMemo(() => html ? reportSourceChapters(html) : undefined, [html]);
  const article = useRef<HTMLElement>(null), sourceClose = useRef<HTMLButtonElement>(null), sourceAnchor = useRef<HTMLElement | null>(null);
  const pendingHeadings=useMemo(()=>pendingReportHeadings(task.task_id,task.plan,task.events||[],task.status),[task.task_id,task.plan,task.events,task.status]);
  const pendingBranch=pendingHeadings.find(item=>item.id===pendingSelected&&item.kind==='branch');
  const showingBranch=!!pendingBranch, showingReport=!!html&&!showingBranch;
  const quality: NativeReportQuality | undefined = task.report ? task.events?.findLast(event => event.event === 'report' &&
    (event.markdown === undefined || event.markdown === task.report))?.quality : undefined;
  const filename = (extension: 'html' | 'pdf') => nativeReportFilename(task.report, task.plan.query, task.node?.title, task.created_at, extension);
  useEffect(() => {
    let disposed = false;
    if(!task.report.trim()){setHtml('');setHeadings([]);setRenderedReport('');return;}
    renderNativeReport(task.report, task.sources, task.task_id, task.plan.query, task.plan.report_type).then(rendered => {if (!disposed) {setHtml(rendered.html); setHeadings(rendered.headings); setRenderedSources(task.sources); setRenderedReport(task.report); setError('');}}).catch(() => {if (!disposed) setError('报告排版未完成，请刷新后重试。');});
    return () => {disposed = true;};
  }, [task.report, task.sources, task.task_id, task.plan.query, task.plan.report_type]);
  useEffect(() => {
    setVisuals(null); setVisualError(''); setVisualZoom(null);
    if (!task.report.trim() || renderedReport !== task.report || !headings.length || !headings[0].id.startsWith('native-' + task.task_id + '-')) return;
    let disposed = false, loading = false, revision = -1, timer: ReturnType<typeof setInterval> | undefined;
    async function start() {
      const hash = await reportHash(task.report);
      async function load() {
        if (disposed || loading) return; loading = true;
        try {
          const manifest = await loadReportVisuals(task.task_id, task.plan_hash, hash, task.sources, headings);
          if (manifest.revision === revision) return;
          const dataUrls = await embedReportVisuals(manifest);
          if (!disposed) {
            revision = manifest.revision;
            setVisuals(current => current?.report === task.report && current.snapshot.manifest.revision > manifest.revision ? current : {report: task.report, snapshot: {manifest, dataUrls}});
            setVisualError('');
          }
        } catch (e) {if (!disposed) setVisualError(e instanceof Error ? e.message : '报告配图暂未载入。');}
        finally {loading = false;}
      }
      await load();
      if (!disposed) timer = setInterval(() => {void load();}, 4000);
    }
    void start().catch(() => {if (!disposed) setVisualError('报告配图校验暂未完成，请刷新后重试。');});
    return () => {disposed = true; if (timer) clearInterval(timer);};
  }, [task.task_id, task.plan_hash, task.report, task.sources, headings, renderedReport]);
  useEffect(() => {
    const root=reader.current;if(!root||!html||showingBranch)return;
    const update=()=>{
      if(!root.getClientRects().length)return;
      if(!readingRestored.current){try{root.scrollTop=Number(localStorage.getItem('native-report-scroll:'+task.task_id))||0;}catch{}readingRestored.current=true;}
      try{localStorage.setItem('native-report-scroll:'+task.task_id,String(root.scrollTop));}catch{}
      const titles=[...(article.current?.querySelectorAll('h1,h2,h3,h4,h5,h6')||[])];const top=root.getBoundingClientRect().top+60;let current=titles[0];
      // A short tail cannot always reach the requested top offset. Keep the
      // explicitly chosen chapter until the reader takes over scrolling.
      if(navigationTarget.current&&titles.some(item=>item.id===navigationTarget.current)){setSelected(navigationTarget.current);return;}
      navigationTarget.current=null;
      for(const item of titles){if(item.getBoundingClientRect().top<=top)current=item;else break;}
      if(root.scrollHeight>root.clientHeight+2&&root.scrollHeight-root.scrollTop-root.clientHeight<=2)current=titles[titles.length-1];
      if(current)setSelected(current.id);
    };
    const release=()=>{navigationTarget.current=null;};
    const releasePointer=(event:PointerEvent)=>{if(event.target===root)release();};
    const releaseKey=(event:KeyboardEvent)=>{if(['ArrowUp','ArrowDown','PageUp','PageDown','Home','End',' '].includes(event.key))release();};
    root.addEventListener('scroll',update,{passive:true});window.addEventListener('resize',update);
    root.addEventListener('wheel',release,{passive:true});root.addEventListener('touchmove',release,{passive:true});root.addEventListener('pointerdown',releasePointer);root.addEventListener('keydown',releaseKey);update();
    return()=>{root.removeEventListener('scroll',update);window.removeEventListener('resize',update);root.removeEventListener('wheel',release);root.removeEventListener('touchmove',release);root.removeEventListener('pointerdown',releasePointer);root.removeEventListener('keydown',releaseKey);};
  },[html,currentVisuals,mobilePane,showingBranch]);
  useEffect(()=>{try{const saved=Number(localStorage.getItem('native-report-split:'+task.task_id));if(saved>=25&&saved<=60)setSplit(saved);}catch{}},[task.task_id]);
  function resize(value:number){const next=Math.max(25,Math.min(60,value));setSplit(next);try{localStorage.setItem('native-report-split:'+task.task_id,String(next));}catch{}}
  function navigate(id: string, keyboard = false, revealReader = false) {
    navigationTarget.current = id;
    setPendingSelected('');
    setMobilePane('body');
    setNavigateTo({id, keyboard, revealReader});
  }
  useEffect(() => {
    if (!navigateTo) return;
    const frame = requestAnimationFrame(() => {
      const container = reader.current;
      const target = article.current?.querySelector<HTMLElement>('[id="' + navigateTo.id + '"]');
      if (!target || !container?.getClientRects().length) return;
      if (navigateTo.keyboard) {
        target.tabIndex = -1;
        target.focus({preventScroll: true});
      }
      if (navigateTo.revealReader) container.scrollIntoView({block: 'start', behavior: 'instant'});
      const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      container.scrollTo({top: target.getBoundingClientRect().top - container.getBoundingClientRect().top + container.scrollTop - 20, behavior: reducedMotion ? 'instant' : 'smooth'});
      setSelected(navigateTo.id);
      setNavigateTo(null);
    });
    return () => cancelAnimationFrame(frame);
  }, [navigateTo, mobilePane, html]);
  useEffect(() => {if (sourceCard) sourceClose.current?.focus();}, [sourceCard]);
  const close = () => {setSourceCard(null); sourceAnchor.current?.focus();};
  const closeVisual = () => {setVisualZoom(null); visualOpener.current?.focus();};
  async function attachImage(image: CachedNativeImage, chapterId: string) {
    const manifest = await attachReportImage(task.task_id, task.plan_hash, task.report, renderedSources, headings, image, chapterId);
    const item = manifest.items.find(item => item.image_request_id === image.image_request_id);
    const chapter = imageChapters.find(chapter => chapter.text === item?.heading);
    if (!chapter) throw Error('无法定位已保存的配图章节。');
    try {
      const dataUrls = await embedReportVisuals(manifest);
      setVisuals(current => current?.report === task.report && current.snapshot.manifest.revision > manifest.revision ? current : {report: task.report, snapshot: {manifest, dataUrls}});
      setVisualError('');
    } catch {
      setVisualError('配图已保存，正在重试读取报告图片。');
    }
    return chapter;
  }
  async function exportReport(print: boolean) {
    if (exporting || !html || task.visual_completion_pending) return;
    setExporting(true); setError('');
    try {
      const manifest = await loadReportVisuals(task.task_id, task.plan_hash, await reportHash(task.report), renderedSources, headings);
      const visualImages = await embedReportVisuals(manifest);
      const illustrated = insertReportVisuals(html, manifest, visualImages, renderedSources, false, task.plan.language);
      const embedded = manifest.items.length ? [] : await embedCachedImages(images.filter(image => image.origin !== 'report_automatic'));
      const figures = embedded.length ? '<section><h2>来源图片</h2>' + embedded.map(({image, dataUrl}, index) => '<figure><img src="' + dataUrl + '" alt="' + escapeHtml(image.caption || '来源图片') + '"><figcaption>图 ' + (index + 1) + ' · ' + escapeHtml(image.caption || '') + '<br><a href="' + escapeHtml(image.source_url) + '" target="_blank" rel="noopener noreferrer">' + escapeHtml(image.sourceTitle) + '</a></figcaption></figure>').join('') + '</section>' : '';
      const document = standaloneNativeReport(task.plan.query, illustrated + figures, headings, renderedSources, {language: task.plan.language});
      if (print) printNativeHtml(document, () => setError('未能打开打印窗口，请下载 HTML 后用浏览器打印。'));
      else download(filename('html'), document, 'text/html;charset=utf-8');
    } catch (e) {setError(e instanceof Error ? e.message : '报告导出未完成。');}
    finally {setExporting(false);}
  }
  async function exportPdf() {
    if(exporting || task.visual_completion_pending)return;setExporting(true);setError('');
    try {
      const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(task.report)))).map(value=>value.toString(16).padStart(2,'0')).join('');
      const response=await researchFetch('/api/local/api/native/tasks/'+task.task_id+'/pdf',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({expected_report_hash:hash})});
      if(!response.ok)throw Error(response.status===409?'报告已更新，请刷新后重新导出。':response.status===503?'PDF 导出组件暂不可用，可使用打印 / 另存为 PDF。':'PDF 生成未完成，可重试或使用打印 / 另存为 PDF。');
      const blob=await response.blob();if(blob.type!=='application/pdf'||blob.size>nativePdfByteLimit(task.plan.report_type))throw Error('服务未返回有效 PDF。');
      const url=URL.createObjectURL(blob),link=document.createElement('a');link.href=url;link.download=filename('pdf');link.click();setTimeout(()=>URL.revokeObjectURL(url),10000);
    }catch(e){setError(e instanceof Error?e.message:'PDF 导出未完成。');}finally{setExporting(false);}
  }
  const inlineCited=useMemo(()=>nativeInlineCitations(task.report,task.sources),[task.report,task.sources]);
  const findSource = useMemo(() => sourceLookup(task.sources), [task.sources]);
  const source = sourceCard?.source;
  const sourceIndex = source ? findSource(source.url) : undefined;
  const citedInBody=sourceIndex !== undefined && inlineCited.has(sourceIndex);
  const sourceSupportsImages = sourceIndex !== undefined && imageSourceIndices.has(sourceIndex);
  return <section aria-label="研究报告">
    <div className="mb-3 flex flex-wrap items-center justify-end gap-3 text-xs"><button type="button" onClick={()=>setActivityOpen(v=>!v)} aria-expanded={activityOpen} className="border border-ink/25 px-3 py-1.5">研究过程</button>{onCoverage && <button type="button" onClick={onCoverage} aria-controls="native-report-coverage" aria-expanded={coverageOpen} className="min-h-9 border border-ink/25 px-3 py-1.5">来源覆盖</button>}{html && imageSourceIndices.size > 0 && <button type="button" onClick={() => setImageTarget({})} className="min-h-9 border border-ink/25 px-3 py-1.5">来源配图</button>}<details className="relative"><summary className="cursor-pointer border border-ink/25 px-3 py-1.5">导出报告</summary><div aria-label="导出报告" className="absolute right-0 z-30 mt-2 w-44 space-y-3 border border-ink/20 bg-paper-hi p-4 shadow-md"><button type="button" disabled={!html || exporting || task.visual_completion_pending} onClick={() => void exportReport(false)} className="block disabled:opacity-40">下载 HTML</button><button type="button" disabled={!html || exporting || task.visual_completion_pending} onClick={() => void exportPdf()} className="block disabled:opacity-40">下载 PDF</button><button type="button" disabled={!html || exporting || task.visual_completion_pending} onClick={() => void exportReport(true)} className="block disabled:opacity-40">打印 / 另存为 PDF</button></div></details></div>
    {coverage}
    {quality?.status === 'needs_revision' && <p role="status" className="mb-3 border-l-2 border-rubric/60 py-1.5 pl-3 text-sm text-rubric">报告需要复核。{quality.requirement_coverage?.some(row => row.status === 'partial' || row.status === 'unsupported') ? '已确认的研究要求有缺口。' : '请核对正文、提纲和引用。'}</p>}
    {quality?.status === 'partial' && <p role="status" className="mb-3 border-l-2 border-ink/30 py-1.5 pl-3 text-sm">报告当前给出暂定判断。</p>}
    {quality?.issues?.includes('report_deep_followup_incomplete') && <p role="status" className="mb-3 text-sm text-rubric">补充取证计划两次校验未通过。正文基于首轮资料，仍需复核未解决的冲突和依赖。</p>}
    {quality?.issues?.includes('report_requested_table_missing') && <p role="status" className="mb-3 text-sm text-rubric">已确认的表格要求在正文中尚未找到。</p>}
    {!!quality?.requirement_coverage?.length && <details className="mb-4 border-b border-ink/15 px-3 pb-3 text-sm">
      <summary className="cursor-pointer py-1 font-medium">研究要求覆盖 · {quality.requirement_coverage.length} 项</summary>
      <p className="mt-2 text-xs leading-relaxed text-ink/70">{REQUIREMENT_COVERAGE_NOTE}</p>
      <ol className="mt-3 divide-y divide-ink/10">
        {quality.requirement_coverage.map((row, index) => <li key={index} className="space-y-1 py-2 break-words">
          <p><strong className="font-medium">{row.kind === 'question' && '主要问题 · '}{row.text}</strong></p>
          <p className={row.status === 'partial' || row.status === 'unsupported' ? 'text-xs text-rubric' : 'text-xs text-ink/70'}>{REQUIREMENT_STATUS[row.status]}{REQUIREMENT_REASONS[row.reason] && ' · ' + REQUIREMENT_REASONS[row.reason]}</p>
          {row.locations.map((location, locationIndex) => {
            const heading = requirementHeading(location, headings);
            return <div key={locationIndex} className="border-l border-ink/15 pl-3 text-xs leading-relaxed text-ink/75">
              {heading ? <button type="button" className="text-rubric underline underline-offset-2" onClick={() => navigate(heading.id, true, true)}>{heading.displayText || heading.text}</button> : location.heading && <p>{location.heading}</p>}
              <p>{location.excerpt}</p>
              {location.source_urls.map(value => {
                const index = findSource(value);
                if (index === undefined) return null;
                const source = task.sources[index], url = publicSourceUrl(source.representative_url || source.url);
                return url && <a key={value} href={url} target="_blank" rel="noopener noreferrer" className="block text-rubric underline underline-offset-2">{source.title || url}</a>;
              })}
            </div>;
          })}
        </li>)}
      </ol>
    </details>}
    <aside hidden={!activityOpen} aria-label="研究过程" className="fixed right-4 top-32 z-30 max-h-[70dvh] w-[360px] max-w-[calc(100vw-32px)] overflow-y-auto border border-ink/20 bg-paper-hi p-5 shadow-lg"><header className="flex items-center justify-between"><h2 className="font-display text-xl">研究过程</h2><button type="button" aria-label="关闭研究过程" onClick={()=>setActivityOpen(false)} className="px-2 text-xl">×</button></header><ReportBranches task={task}/></aside>
    {error && <p role="alert" className="mb-4 text-sm text-rubric">{error}</p>}
    {visualError && <p role="alert" className="mb-4 text-sm text-rubric">{visualError}</p>}
    <div className="mb-3 flex gap-5 border-b border-ink/15 pb-2 text-sm sm:hidden"><button type="button" aria-pressed={mobilePane==='map'} onClick={()=>setMobilePane('map')} className={mobilePane==='map'?'text-rubric underline underline-offset-4':''}>章节图</button><button type="button" aria-pressed={mobilePane==='body'} onClick={()=>setMobilePane('body')} className={mobilePane==='body'?'text-rubric underline underline-offset-4':''}>报告正文</button></div>
    <div ref={workspace} className="flex h-[calc(100dvh-245px)] min-h-[360px] sm:h-[calc(100dvh-210px)] flex-col border border-ink/20 sm:flex-row">
      <aside className={(mobilePane==='map'?'flex':'hidden')+' min-h-0 w-full flex-1 shrink-0 flex-col border-ink/20 sm:flex sm:w-[var(--report-left)] sm:flex-none'} style={{'--report-left':split+'%'} as React.CSSProperties}><div className="border-b border-ink/15 bg-paper-hi px-4 py-3 text-xs text-ink/55">{html?'章节结构':'研究提纲与进展'}</div><div className="min-h-0 flex-1"><ReportStructureMap headings={showingReport?headings:pendingHeadings} selected={showingReport?selected:pendingSelected} onSelect={(id, keyboard)=>{if(showingReport)navigate(id, keyboard);else {setPendingSelected(id);if(pendingHeadings.find(item=>item.id===id)?.kind==='branch')setMobilePane('body');}}} taskId={task.task_id}/></div></aside>
      <div role="separator" aria-label="调整章节图与正文宽度" aria-orientation="vertical" aria-valuemin={25} aria-valuemax={60} aria-valuenow={split} tabIndex={0} onKeyDown={event=>{if(['ArrowLeft','ArrowRight','Home','End'].includes(event.key)){event.preventDefault();resize(event.key==='Home'?25:event.key==='End'?60:split+(event.key==='ArrowRight'?2:-2));}}} onPointerDown={event=>{splitDrag.current=true;event.currentTarget.setPointerCapture(event.pointerId);}} onPointerMove={event=>{if(splitDrag.current&&workspace.current){const bounds=workspace.current.getBoundingClientRect();resize((event.clientX-bounds.left)/bounds.width*100);}}} onPointerUp={()=>{splitDrag.current=false;}} onPointerCancel={()=>{splitDrag.current=false;}} className="hidden w-2 shrink-0 cursor-col-resize touch-none border-x border-ink/15 bg-paper-hi hover:bg-ink/10 sm:block"/>
      <div ref={reader} role="region" aria-label="报告正文" tabIndex={0} className={(mobilePane==='body'?'block':'hidden')+' relative min-h-0 min-w-0 flex-1 scroll-mt-16 overflow-y-auto overscroll-contain sm:block'}>{(!html||showingBranch)&&<div className="p-8">{html?<button type="button" className="text-sm text-rubric underline underline-offset-4" onClick={()=>{setPendingSelected('');setMobilePane('body');}}>阅读报告</button>:<p role="status" className="text-sm text-ink/55">{task.report?'正在排版已保存报告…':nativeReportPending(task.status)}</p>}{pendingBranch&&<div className="mt-5"><h3 className="font-display text-xl">{pendingBranch.text}</h3><NativeActivity key={pendingBranch.branchId} task={{...task,events:(task.events||[]).filter((event:any)=>event.branch_id===pendingBranch.branchId),report:''}}/></div>}</div>}<article ref={article} hidden={showingBranch} lang={task.plan.language === 'english' ? 'en' : 'zh-CN'} className="gr-prose native-report-body min-w-0 break-words bg-paper-hi px-4 py-5 shadow-[0_0_0_1px_rgba(29,25,21,.12)] lg:px-7 [&_h1]:scroll-mt-24 [&_h2]:scroll-mt-24 [&_h3]:scroll-mt-24 [&_h4]:scroll-mt-24 [&_h5]:scroll-mt-24 [&_h6]:scroll-mt-24 [&_a[data-native-source]]:decoration-dotted" dangerouslySetInnerHTML={articleMarkup} onClick={event => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      const imageButton = (event.target as HTMLElement).closest<HTMLButtonElement>('button[data-native-visual]');
      if (imageButton && currentVisuals?.manifest.items.some(item => item.visual_id === imageButton.dataset.nativeVisual)) {visualOpener.current = imageButton; setVisualZoom(imageButton.dataset.nativeVisual!); return;}
      const anchor = (event.target as HTMLElement).closest<HTMLAnchorElement>('a[data-native-source]');
      if (!anchor || !article.current) return;
      const index = Number(anchor.dataset.nativeSource);
      if (!Number.isInteger(index) || !renderedSources[index]) return;
      event.preventDefault(); sourceAnchor.current = anchor;
      const parentTop = article.current.parentElement?.getBoundingClientRect().top || 0;
      setSourceCard({source: renderedSources[index], top: Math.max(0, anchor.getBoundingClientRect().bottom - parentTop + (reader.current?.scrollTop||0) + 8)});
    }}/>
      {source && sourceCard && <aside role="dialog" aria-modal="false" aria-label="已保存的引用来源" onKeyDown={event => {if (event.key === 'Escape') {event.preventDefault(); close();}}} className="absolute left-3 right-3 z-20 max-w-lg border border-ink/30 bg-paper-hi p-5 shadow-xl sm:left-8" style={{top: sourceCard.top}}><div className="flex items-start justify-between gap-4"><h3 className="font-display text-lg">{source.title || '资料来源'}</h3><button ref={sourceClose} type="button" onClick={close} aria-label="关闭来源说明" className="text-sm text-ink/55">关闭</button></div><p className="mt-2 text-xs text-ink/55">{nativePlatformName(source.platform)} · {nativeSourceDepth(source)} · {citedInBody?'正文已引用':'正文未引用'}</p>{nativeSourceScope(source)&&<p className="mt-2 text-xs text-ink/55">{nativeSourceScope(source)}</p>}{source.platform==='wipo'&&<p className="mt-2 text-xs text-ink/55">WIPO PATENTSCOPE Database · 用户提供的已保存页面，内容完整性与准确性未独立核验；不代表在线认证。<a className="ml-1 underline" href="https://www.wipo.int/en/web/patentscope/data/terms_patentscope" target="_blank" rel="noopener noreferrer">来源使用条款</a></p>}{nativeMetadataNote(source)&&<p className="mt-2 text-xs text-ink/55">{nativeMetadataNote(source)}</p>}{source.content_kind==='sec_xbrl_facts'&&<p className="mt-2 text-xs text-ink/55">申报日期：{typeof source.filing_date==='string'?source.filing_date:'未记录'} · 报告期间：{typeof source.report_period==='string'?source.report_period:'未记录'}；非完整财报。</p>}{typeof source.content === 'string' && source.content ? <><p className="mt-4 text-xs text-ink/45">已保存内容摘录</p><p className="mt-2 max-h-60 overflow-y-auto whitespace-pre-wrap text-sm leading-relaxed text-ink/75">{source.content.slice(0, 1400)}{source.content.length > 1400 ? '…' : ''}</p></> : <p className="mt-4 text-sm text-ink/60">此记录没有可展示的内容摘录。</p>}{publicSourceUrl(source.representative_url || source.url) && <a className="mt-4 inline-block text-sm text-rubric underline underline-offset-4" href={publicSourceUrl(source.representative_url || source.url)!} target="_blank" rel="noopener noreferrer">打开原始来源 ↗</a>}{sourceSupportsImages && <button type="button" onClick={() => {setSourceCard(null); setImageTarget({sourceIndex});}} className="mt-2 block min-h-9 text-sm text-rubric underline underline-offset-4">查看此来源的配图</button>}</aside>}
    </div></div>
    <NativeSourceImages taskId={task.task_id} planHash={task.plan_hash} sources={task.sources} onImages={setImages} onCandidateSources={setImageSourceIndices}
      inlineImageIds={inlineImageIds} hideGallery={!!currentVisuals?.manifest.items.length} target={imageTarget}
      chapters={imageChapters} sourceChapters={sourceChapters}
      onAttach={task.status === 'completed' && renderedReport === task.report && currentVisuals ? attachImage : undefined}
      onChapter={id => navigate(id, true, true)}/>
    {zoomedVisual && currentVisuals && <div role="dialog" aria-modal="true" aria-label="报告图片预览" className="fixed inset-0 z-50 flex flex-col items-center justify-center bg-ink/90 p-5" onClick={closeVisual} onKeyDown={event => {if(event.key==='Escape')closeVisual();if(event.key==='Tab'){event.preventDefault();event.currentTarget.querySelector('button')?.focus();}}}><button type="button" autoFocus onClick={closeVisual} className="mb-4 self-end text-sm text-white">关闭图片</button><img src={currentVisuals.dataUrls[zoomedVisual.visual_id]} alt={zoomedVisual.title} className="max-h-[78vh] max-w-full object-contain" onClick={event=>event.stopPropagation()}/><p className="mt-3 max-w-4xl text-sm text-white/80">{zoomedVisual.title}</p></div>}
  </section>;
}

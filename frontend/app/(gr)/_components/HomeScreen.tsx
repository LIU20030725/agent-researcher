'use client';
import {toIssue} from '@/lib/research/systemPresentation';
import {ErrorNotice} from './SystemNotice';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useEffect, useRef, useState } from 'react';
import {api,card,validateCapabilities} from '@/lib/research/local';
import {HomeActions} from './Enhanced';
import SourcePlan from './SourcePlan';
import {CodexResearchStart} from './CodexResearch';
import { checkMcp } from '@/lib/research/mcp';
import { useBackend } from './backend';
import Brief, { type BriefField } from './Brief';
import { FaviconStack } from './Favicon';
import { useLinks, useMock } from './mode';
import { openSettings, useBrief, type SettingsTab } from './preferences';
import { Arrow, Connection } from './ui';
import { useReports } from './useReports';

const suggestions = [
  "英伟达股价上涨的原因是什么？",
  "固态电池距离大规模量产还有多远？",
  "欧盟《人工智能法案》对小型初创企业有哪些要求？",
];

const size = (bytes: number) => (bytes < 1e6 ? `${Math.max(1, Math.round(bytes / 1e3))} KB` : `${(bytes / 1e6).toFixed(1)} MB`);

export default function HomeScreen({
  openField,
  settingsTab,
  initialQuestion = '',
}: {
  openField?: BriefField;
  settingsTab?: SettingsTab;
  initialQuestion?: string;
}) {
  const router = useRouter();
  const startLock=useRef(false);
  useEffect(()=>{const q=new URLSearchParams(location.search);for(const [key,route] of [['draft_id','clarification'],['task_id','research']]){const id=q.get(key);if(id&&/^[a-f0-9]{32}$/.test(id)){router.replace('/'+route+'/'+id);break}}},[router]);
  const mock = useMock();
  const links = useLinks();
  const backend = useBackend();
  const { rows: recent } = useReports();
  const picker = useRef<HTMLInputElement>(null);
  const [question, setQuestion] = useState(initialQuestion);
  const [brief, setBrief] = useBrief();
  const [files, setFiles] = useState<File[]>([]);
  const [dragging, setDragging] = useState(false);
  const [note, setNote] = useState('');
  const [starting, setStarting] = useState(false);
  const [codexResearch,setCodexResearch]=useState(false);
  const [problem, setProblem] = useState<any>('');

  const offline = backend.status === 'offline';
  const mcpBroken = false;
  const canStart = Boolean(question.trim()) && !offline && !starting && !mcpBroken;

  useEffect(() => {
    if (settingsTab) openSettings(settingsTab);
  }, [settingsTab]);

  const addFiles = (_list: FileList | null) => { setProblem("已禁用上传，请在设置中填写明确的本地路径。"); };
  const unusedAddFiles = (list: FileList | null) => {
    const incoming = Array.from(list ?? []);
    if (!incoming.length) return;
    setFiles((current) => [...current, ...incoming.filter((f) => !current.some((c) => c.name === f.name))]);
    if (brief.report_source === 'web') {
      setBrief({ ...brief, report_source: 'hybrid' });
      setNote("来源已设为网页和本地文档。");
    }
  };

  const start = async () => {
    if (!canStart || startLock.current) return;
    if (mock) return router.push('/mocks/run');
    startLock.current=true;
    setStarting(true);
    setProblem('');
    try {
      if(files.length)throw new Error("请在设置中选择已授权的本地路径；不支持上传。");
    } catch (e) {
      setStarting(false);startLock.current=false;
      return setProblem(e instanceof Error ? e.message : String(e));
    }
    try {const existing=await api('/api/research');const tasks=Array.isArray(existing)?existing:existing.tasks||[];if(tasks.some((t:any)=>['queued','running'].includes(t.status)))throw Error("已有本地任务正在运行。请先从最近研究中打开该任务。");const b=card(question.trim(),brief);await validateCapabilities(b);const task=await api('/api/research',b);router.push('/research/'+task.task_id);}catch(e){setProblem(toIssue(e));setStarting(false);startLock.current=false;}
  };

  async function startCodex(payload:any){
    if(startLock.current||mock)return;
    startLock.current=true;setStarting(true);setProblem('');
    try{const task=await api('/api/codex/research',payload);router.push('/research/'+task.task_id)}
    catch(e){throw e}finally{setStarting(false);startLock.current=false}
  }

  return (
    <>
      <main className="mx-auto w-full max-w-[860px] px-5 pb-6 pt-[9vh] sm:px-8 sm:pt-[12vh]">
        <h1 className="font-display text-[clamp(2.4rem,4.6vw,4.2rem)] font-semibold leading-[1.04] tracking-[-0.03em]">
          你想研究什么？
        </h1>
        <Link href="/native" className="mt-4 inline-block text-sm text-rubric underline underline-offset-4">打开 Codex 原生研究方案</Link>

        <form
          className="mt-9"
          onSubmit={(e) => {
            e.preventDefault();
            void start();
          }}
        >
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragging(false);
              addFiles(e.dataTransfer.files);
            }}
            className={`bg-paper-hi px-5 pb-4 pt-5 transition-shadow focus-within:shadow-[inset_0_0_0_1px_#1A1612] sm:px-6 ${
              dragging ? 'shadow-[inset_0_0_0_1px_#B8381C]' : 'shadow-[inset_0_0_0_1px_rgba(29,25,21,0.26)]'
            }`}
          >
            <label htmlFor="question" className="sr-only">
              研究问题
            </label>
            <textarea
              id="question"
              rows={3}
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) {
                  e.preventDefault();
                  void start();
                }
              }}
              placeholder={dragging ? "不支持上传，请在设置中填写明确的本地路径" : "输入问题、研究主题或链接"}
              className="gr-input w-full resize-none bg-transparent font-display text-[21px] leading-snug outline-none sm:text-[23px]"
            />
            {files.length > 0 && (
              <ul className="mb-1 mt-2 flex flex-wrap gap-1.5" aria-label="研究文件">
                {files.map((f) => (
                  <li key={f.name} className="inline-flex h-8 max-w-full items-center gap-2 bg-paper pl-3 pr-1 shadow-[inset_0_0_0_1px_rgba(29,25,21,0.14)]">
                    <span className="truncate text-[13px] font-medium">{f.name}</span>
                    <span className="font-code text-[10.5px] text-ink-3">{size(f.size)}</span>
                    <button
                      type="button"
                      onClick={() => setFiles(files.filter((x) => x !== f))}
                      aria-label={`移除 ${f.name}`}
                      className="grid h-6 w-6 place-items-center text-ink-3 hover:text-rubric"
                    >
                      ×
                    </button>
                  </li>
                ))}
              </ul>
            )}
            <div className="mt-3 flex items-center justify-between gap-4">
              <button type="button" className="gr-btn-line" onClick={() => openSettings('documents')}>
                选择本地文件路径
              </button>
              <input
                ref={picker}
                type="file"
                multiple
                accept=".pdf,.docx,.doc,.txt,.md,.csv,.xlsx,.pptx,.html"
                className="sr-only"
                tabIndex={-1}
                aria-hidden="true"
                onChange={(e) => {
                  addFiles(e.target.files);
                  e.target.value = '';
                }}
              />
              <div className="flex flex-wrap items-center justify-end gap-3">
                <kbd className="hidden font-code text-[11px] text-ink-3 sm:inline">
                  <span className="font-body">⌘</span> Enter
                </kbd>
                <button type="button" className="gr-btn-line" disabled={!canStart||mock} onClick={()=>setCodexResearch(true)}>使用 Codex 调研</button>
                <button type="submit" className="gr-btn" disabled={!canStart}>
                  {starting ? (files.length ? "上传中" : "启动中") : "开始研究"} <Arrow />
                </button>
              </div>
            </div>
          </div>
          <ErrorNotice issue={problem}/>
          {offline && (
            <p role="alert" className="mt-3 text-[14px] leading-snug text-rubric">
              所选本地后端不可用，请在设置中检查连接配置。
            </p>
          )}
          <div className="mt-5">
            <Brief value={brief} onChange={setBrief} openField={openField} documents={backend.status === 'online' ? backend.documents.length : undefined} />
            <p className="sr-only" role="status">
              {note}
            </p>
          </div>
        </form>

        <SourcePlan brief={brief} onChange={setBrief} disabled={starting} mock={mock}/>
        {codexResearch&&<CodexResearchStart query={question} brief={brief} disabled={starting||offline} onStart={startCodex} onClose={()=>setCodexResearch(false)} onUseFreeRoutes={()=>setBrief({...brief,enhanced:{...brief.enhanced,generate_report:false,web_backend:'public',bilibili_backend:'raw',youtube_backend:'public',patents_backend:'public'}})}/>}
        <HomeActions query={question} brief={brief}/>
        <section className="mt-16" aria-labelledby="try-h">
          <h2 id="try-h" className="gr-meta border-b border-rule pb-3">
            试试这些问题
          </h2>
          <ul>
            {suggestions.map((s) => (
              <li key={s} className="border-b border-rule-soft">
                <button
                  type="button"
                  onClick={() => {
                    setQuestion(s);
                    document.getElementById('question')?.focus();
                  }}
                  className="group flex w-full items-center justify-between gap-4 py-3.5 text-left font-display text-[18px] leading-snug transition-colors hover:text-rubric"
                >
                  {s}
                  <Arrow className="flex-none -translate-x-1 opacity-0 transition-all group-hover:translate-x-0 group-hover:opacity-100" />
                </button>
              </li>
            ))}
          </ul>
        </section>

        {recent.length > 0 && (
        <section className="mt-16" aria-labelledby="recent-h">
          <div className="flex items-baseline justify-between border-b border-ink pb-3">
            <h2 id="recent-h" className="gr-meta">
              最近研究
            </h2>
            <Link href={links.archive} className="inline-flex items-center gap-2 text-[13.5px] font-medium hover:text-rubric">
              归档 <Arrow />
            </Link>
          </div>
          <ul>
            {recent.slice(0, 3).map((r) => (
              <li key={r.id} className="border-b border-rule-soft">
                <Link href={links.report(r.id)} className="grid grid-cols-[64px_minmax(0,1fr)] items-baseline gap-3 py-3.5 sm:grid-cols-[72px_minmax(0,1fr)_auto] sm:gap-5">
                  <span className="font-code text-[11px] uppercase tracking-[0.1em] text-ink-3">{r.date}</span>
                  <span className="font-display text-[17.5px] font-semibold leading-snug">{r.title}</span>
                  <span className="col-start-2 inline-flex items-center gap-2.5 font-code text-[11px] tabular-nums text-ink-3 sm:col-start-auto sm:self-center">
                    <FaviconStack domains={r.domains} max={3} />
                    {r.type}{mock && <> · {r.words.toLocaleString('zh-CN')} 字词</>}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
        )}

        <footer className="mt-16 flex flex-wrap items-center justify-between gap-x-6 gap-y-2 border-t border-rule-soft pt-4">
          <p className="text-[12.5px] text-ink-3">Agent Researcher 可能出错。使用报告前请核查来源。</p>
          <Connection />
        </footer>
      </main>
    </>
  );
}

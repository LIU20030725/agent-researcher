'use client';

import {useEffect, useRef, useState, useSyncExternalStore} from 'react';
import {codexErrorText, codexReady, codexReportRequest, codexRunText, codexStatusText, readCodexStatus, type CodexStatus} from '@/lib/research/codex';
import {type Task} from '@/lib/research/local';
import {toIssue, type UiIssue} from '@/lib/research/systemPresentation';
import {ErrorNotice} from './SystemNotice';
import {openSettings} from './preferences';

const KEY = 'codex-research-model-v1';
const CHANGE = 'codex-research-model-change';
const subscribe = (notify: () => void) => {
  window.addEventListener(CHANGE, notify);
  window.addEventListener('storage', notify);
  return () => {window.removeEventListener(CHANGE, notify); window.removeEventListener('storage', notify)};
};
function mockPage() {return window.location.pathname.startsWith('/mocks')}
function readModel() {try {return mockPage() ? '' : localStorage.getItem(KEY) || ''} catch {return ''}}
function saveModel(model: string) {
  if (mockPage()) return;
  try {localStorage.setItem(KEY, model)} catch { /* A selection can still be used locally. */ }
  window.dispatchEvent(new Event(CHANGE));
}
export function useConnection() {
  const [status, setStatus] = useState<CodexStatus>();
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState<UiIssue>();
  const generation = useRef(0);
  const check = async () => {
    const g = ++generation.current;
    setChecking(true); setError(undefined); setStatus(undefined);
    if (mockPage()) {setChecking(false); setError({message:'演示页面不连接本机 Codex。请到真实任务页面检查连接。'}); return}
    try {const next = await readCodexStatus(); if (g === generation.current) setStatus(next)}
    catch (e) {if (g === generation.current) setError(toIssue(e))}
    finally {if (g === generation.current) setChecking(false)}
  };
  // Opening the control checks metadata only. It never starts a model turn.
  useEffect(() => {void check(); return () => {generation.current++}}, []);
  return {status, checking, error, check};
}

export function ModelChoice({status, disabled, value, onChange}: {status?: CodexStatus; disabled: boolean; value: string; onChange: (value: string) => void}) {
  return <label className="block text-[13px] text-ink-2">
    <span>Codex 模型</span>
    <select aria-label="Codex 模型" disabled={disabled || !codexReady(status)} value={value} onChange={e => onChange(e.target.value)} className="mt-1 w-full border border-rule bg-paper-hi px-3 py-2 text-[14px] outline-none focus:border-rubric">
      <option value="">请选择可用模型</option>
      {(status?.models || []).map(model => <option key={model.id} value={model.id}>{model.display_name || model.id}</option>)}
    </select>
  </label>;
}

export function ConnectionInfo({status, checking, error, check}: ReturnType<typeof useConnection>) {
  return <>
    <div className="flex flex-wrap items-center justify-between gap-3">
      <p role="status" className="text-[14px] text-ink-2">{checking ? '正在检查本机 Codex…' : codexStatusText(status)}</p>
      <button type="button" className="gr-btn-line" disabled={checking} onClick={() => void check()}>检查 Codex 连接</button>
    </div>
    <ErrorNotice issue={error || null}/>
    {status?.error != null && <ErrorNotice issue={{message:codexErrorText(status.error) || 'Codex 连接检查未完成，请查看诊断。', detail:status.error}}/>}
    {status && (!status.authenticated || status.auth_mode !== 'chatgpt') && <p className="mt-3 text-[13px] text-ink-3">请在这台电脑的终端运行 <code>codex login</code>，选择 ChatGPT 登录后再检查连接。此页面不收集密码或密钥。</p>}
  </>;
}

export function CodexConnection() {
  const connection = useConnection();
  const stored = useSyncExternalStore(subscribe, readModel, () => '');
  const [draft, setDraft] = useState<string | null>(null);
  const selected = draft ?? stored;
  const value = connection.status?.models.some(m => m.id === selected) ? selected : '';
  return <section>
    <h3 className="font-display text-xl">本机 Codex</h3>
    <p className="my-4 text-[13.5px] leading-relaxed text-ink-3">使用本机 Codex 的 ChatGPT 登录。首页可启动规划、采集、审阅和报告闭环；报告页也可单独综合已有证据。本设置不会改变 API 模型配置。</p>
    <ConnectionInfo {...connection}/>
    <div className="mt-5"><ModelChoice status={connection.status} disabled={connection.checking} value={value} onChange={model => {setDraft(model); saveModel(model)}}/></div>
    <p className="mt-4 text-[13px] leading-relaxed text-ink-3">会占用账号的 Codex 用量额度；连接成功不代表额度充足。额度不足或调用失败即停止，不自动转用付费 API。已有证据生成最多 1 轮；首页调研选择最多 3 或 4 轮。轮数不代表固定 token 数或金额。</p>
    <p className="mt-3 text-[13px] text-ink-3">新调研由 Codex 规划，资料由本项目免费来源接口采集，不是 Codex 原生联网搜索。持续对话与需求追问尚未接入。</p>
  </section>;
}

export function CodexReport({task, blocked, historical, busy, onStart, onCancel, expanded=false}: {
  task: Task; blocked: boolean; historical: boolean; busy: boolean; expanded?:boolean;
  onStart: (payload: Task) => Promise<void>; onCancel: () => void;
}) {
  const [opened, setOpened] = useState(expanded);
  const run = task.codex_run;
  const running = ['reserved', 'queued', 'running'].includes(run?.status);
  return <section aria-label="Codex 报告" className="mt-4 border-b border-rule pb-4">
    {run && <div className="mb-3 text-sm">
      <p role="status">{codexRunText(run.status)}{run.model ? ` · ${run.model}` : ''}</p>
      <p className="mt-1 text-xs text-ink-3">{task.codex_research&&run.turns_reserved==null?'此报告由完整调研流程生成，轮数见上方调研记录。':`本次已预留回合：${run.turns_reserved ?? '未记录'} / 1。`}</p>
      {run.error != null && <ErrorNotice issue={{message:codexErrorText(run.error) || 'Codex 未能完成报告。没有自动切换付费 API；请检查登录、额度或原始诊断。', detail:run.error}}/>}
      {running && !historical && <button type="button" className="gr-btn-line mt-3" disabled={busy} onClick={onCancel}>取消 Codex 生成</button>}
    </div>}
    <button type="button" aria-expanded={opened} className="text-left font-display text-lg" onClick={() => setOpened(!opened)}>{opened ? '▾' : '▸'} {task.codex_research?'仅用已保存资料重写报告（额外最多 1 轮）':'使用本机 Codex'}</button>
    {opened && (historical ? <p className="mt-3 text-sm text-ink-3">历史版本只读。切换到当前版本后，可使用已保存证据生成新的报告。</p> : <CodexReportControls task={task} blocked={blocked} onStart={onStart}/>)}
  </section>;
}

function CodexReportControls({task, blocked, onStart}: {task: Task; blocked: boolean; onStart: (payload: Task) => Promise<void>}) {
  const connection = useConnection();
  const stored = useSyncExternalStore(subscribe, readModel, () => '');
  const [draft, setDraft] = useState<string | null>(null);
  const [error, setError] = useState<UiIssue>();
  const selected = draft ?? stored;
  const value = connection.status?.models.some(m => m.id === selected) ? selected : '';
  const hasEvidence = Array.isArray(task.evidence) && task.evidence.length > 0;
  async function start() {
    setError(undefined);
    try {await onStart(codexReportRequest(value, task.revision_id))} catch (e) {setError(toIssue(e))}
  }
  return <div className="mt-4 space-y-4">
    <ConnectionInfo {...connection}/>
    <ModelChoice status={connection.status} disabled={blocked || connection.checking} value={value} onChange={model => {setDraft(model); saveModel(model)}}/>
    <p className="text-[13px] leading-relaxed text-ink-3">本次最多启动 1 个 Codex 回合，使用当前版本已保存的证据，不执行额外搜索。成功后保存新的报告版本；占用现有 Codex 额度，失败或额度不足即停止，不自动切换付费 API。</p>
    {connection.status && connection.status.report_enabled !== true && <p className="text-sm text-rubric">当前后端尚未开放 Codex 报告生成；不会发起模型调用。请完成连接与工具隔离验证后重试。</p>}
    {!hasEvidence && <p className="text-sm text-rubric">还没有可供综合的证据，请先采集来源。</p>}
    <ErrorNotice issue={error || null}/>
    <div className="flex flex-wrap gap-3">
      <button type="button" className="gr-btn" disabled={blocked || connection.checking || !codexReady(connection.status) || connection.status?.report_enabled !== true || !value || !hasEvidence} onClick={() => void start()}>确认使用 Codex 生成报告（最多 1 回合）</button>
      <button type="button" className="gr-btn-line" onClick={() => openSettings('codex')}>Codex 设置</button>
    </div>
  </div>;
}

export function useCodexModel(status?:CodexStatus){
 const stored=useSyncExternalStore(subscribe,readModel,()=> '');
 const [draft,setDraft]=useState<string|null>(null);const selected=draft??stored;
 return {value:status?.models.some(m=>m.id===selected)?selected:'',setValue:(model:string)=>{setDraft(model);saveModel(model)}};
}

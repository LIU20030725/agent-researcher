'use client';
import Link from 'next/link';
import {ReactNode, useCallback, useEffect, useRef, useState} from 'react';
import {api} from '@/lib/research/local';
import {DraftOptions, DraftRequestError, NativeDraft, draftRequest, nativeIdPattern, nativeModes} from '@/lib/research/nativeDraft';
import {nodeHref, taskHref} from '@/lib/research/nativeProjects';
import ResearchOutline from './ResearchOutline';
import DraftConversation from './DraftConversation';
import PatentMaterials from './PatentMaterials';
import PlatformPicker from './PlatformPicker';

const input = 'mt-2 w-full border border-ink/25 bg-paper-hi px-3 py-2 text-sm outline-none focus:border-rubric disabled:opacity-50';
const optionFields = ['sources', 'source_domains', 'report_type', 'region', 'date_from', 'date_to'];
const fieldNames: Record<string, string> = {query: '研究问题', outline: '研究提纲', sources: '资料来源'};
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
const errorText = (e: unknown) => e instanceof Error ? e.message : '请求未完成，请重试。';

function Fold({compact,title,children}: {compact:boolean;title:string;children:ReactNode}) {
  return compact ? <details className="border-b border-ink/15 pb-3"><summary className="cursor-pointer text-sm">{title}</summary><div className="mt-3">{children}</div></details> : <div>{children}</div>;
}

export default function DraftScreen({draftId,embedded=false,onNavigationLock}: {draftId: string;embedded?:boolean;onNavigationLock?:(locked:boolean)=>void}) {
  const [draft, setDraft] = useState<NativeDraft | null>(null);
  const [pending, setPending] = useState<Partial<DraftOptions>>({});
  const [loading, setLoading] = useState(true), [saving, setSaving] = useState(false), [launching, setLaunching] = useState(false);
  const [error, setError] = useState(''), [saveError, setSaveError] = useState(''), [syncError, setSyncError] = useState('');
  const [conflict, setConflict] = useState(false), [edit, setEdit] = useState(0);
  const [provider, setProvider] = useState<'codex' | 'api'>('codex'), [model, setModel] = useState('');
  const [models, setModels] = useState<{id: string; display_name: string}[]>([]);
  const [authenticated, setAuthenticated] = useState(false), [connectionLoaded, setConnectionLoaded] = useState(false);
  const [apiStatus, setApiStatus] = useState<{model?: string; credential_present?: boolean} | null>(null);
  const [attempt, setAttempt] = useState<NonNullable<NativeDraft['launch']>['request'] | null>(null);
  const [materialsBusy,setMaterialsBusy]=useState(false);
  const [conversationActive, setConversationActive] = useState(false);
  const current = useRef<NativeDraft | null>(null), edits = useRef<Partial<DraftOptions>>({});
  const busy = useRef(false), paused = useRef(false), launchLock = useRef(false), alive = useRef(true);
  const adopt = useCallback((row: NativeDraft) => {current.current = row; setDraft(row);}, []);

  useEffect(() => {
    alive.current = true;
    if (!nativeIdPattern.test(draftId)) {setError('草稿编号无效。'); setLoading(false); return;}
    let disposed = false;
    draftRequest<NativeDraft>('/' + draftId).then(row => {if (!disposed) adopt(row);})
      .catch(e => {if (!disposed) setError(errorText(e));}).finally(() => {if (!disposed) setLoading(false);});
    return () => {disposed = true; alive.current = false;};
  }, [draftId, adopt]);

  useEffect(() => {
    let disposed = false;
    api('/api/codex/status').then(s => {if (!disposed) {setAuthenticated(s.authenticated === true && s.auth_mode === 'chatgpt'); setModels(Array.isArray(s.models) ? s.models : []); setModel(current => current || s.models?.[0]?.id || '');}})
      .catch(() => {if (!disposed) setAuthenticated(false);}).finally(() => {if (!disposed) setConnectionLoaded(true);});
    api('/api/native/api-status').then(s => {if (!disposed) setApiStatus(typeof s.model === 'string' ? s : {credential_present: false});})
      .catch(() => {if (!disposed) setApiStatus({credential_present: false});});
    return () => {disposed = true;};
  }, []);

  useEffect(() => {
    if (draft?.launch?.request) {setProvider(draft.launch.request.provider); setModel(draft.launch.request.model);}
  }, [draft?.launch?.request.provider, draft?.launch?.request.model]);
  useEffect(() => {
    try {const stored = localStorage.getItem('native-draft-provider:' + draftId); if (stored === 'api') setProvider('api');} catch {}
  }, [draftId]);
  useEffect(() => {
    if (!draft?.continuation || draft.launch) return;
    try {if (!localStorage.getItem('native-draft-provider:' + draftId)) setProvider(draft.continuation.provider);} catch {setProvider(draft.continuation.provider);}
    setModel(draft.continuation.model);
  }, [draftId, draft?.continuation?.provider, draft?.continuation?.model]);
  useEffect(() => {
    if (!draft) return;
    try {
      const value = localStorage.getItem('native-draft-launch:' + draftId + ':' + draft.version + ':' + draft.plan_hash);
      const original = value ? JSON.parse(value) : null;
      setAttempt(original && original.expected_version === draft.version && original.expected_hash === draft.plan_hash && nativeIdPattern.test(original.idempotency_key) && ['codex', 'api'].includes(original.provider) && typeof original.model === 'string' && original.confirmed === true ? original : null);
    } catch {setAttempt(null);}
  }, [draftId, draft?.version, draft?.plan_hash]);

  // A poll may only replace a clean, unchanged local version. In-flight edits always win locally.
  useEffect(() => {
    if (!nativeIdPattern.test(draftId)) return;
    let disposed = false;
    const timer = setInterval(async () => {
      const before = current.current;
      if (!before || busy.current || launchLock.current || paused.current || Object.keys(edits.current).length) return;
      try {
        const row = await draftRequest<NativeDraft>('/' + draftId);
        if (!disposed && !busy.current && !launchLock.current && !paused.current && !Object.keys(edits.current).length && current.current === before) {adopt(row); setSyncError('');}
      } catch {if (!disposed) setSyncError('暂时无法同步最新方案，已显示的内容仍保留。');}
    }, 2500);
    return () => {disposed = true; clearInterval(timer);};
  }, [draftId, adopt]);

  const save = useCallback(async () => {
    if (busy.current || launchLock.current || paused.current || !current.current || !Object.keys(edits.current).length) return;
    busy.current = true; setSaving(true); setSaveError('');
    const patch = {...edits.current};
    try {
      const row = await draftRequest<NativeDraft>('/' + draftId + '/update', {expected_version: current.current.version, patch, actor: 'user'});
      if (!alive.current) return;
      const remaining = {...edits.current};
      for (const key of Object.keys(patch) as (keyof DraftOptions)[]) if (same(remaining[key], patch[key])) delete remaining[key];
      edits.current = remaining; setPending(remaining); adopt(row); setSyncError('');
    } catch (e) {
      if (alive.current) {paused.current = true; setSaveError(errorText(e)); setConflict(e instanceof DraftRequestError && e.status === 409);}
    } finally {
      busy.current = false;
      if (alive.current) {setSaving(false); setEdit(v => v + 1);}
    }
  }, [draftId, adopt]);

  useEffect(() => {
    if (!Object.keys(edits.current).length || paused.current) return;
    const timer = setTimeout(() => {void save();}, 650);
    return () => clearTimeout(timer);
  }, [edit, save]);
  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => {if (Object.keys(edits.current).length || busy.current) {event.preventDefault(); event.returnValue = '';}};
    const guardNavigation = (event: MouseEvent) => {
      if (!Object.keys(edits.current).length && !busy.current && !launchLock.current) return;
      if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      const anchor = (event.target as Element | null)?.closest<HTMLAnchorElement>('a[href]');
      if (!anchor || anchor.hasAttribute('download') || (anchor.target && anchor.target !== '_self')) return;
      const destination = new URL(anchor.href, window.location.href);
      if (destination.origin !== window.location.origin || (destination.pathname === window.location.pathname && destination.search === window.location.search)) return;
      event.preventDefault(); event.stopPropagation();
      setError('方案有未保存的选择或正在提交，请保存后离开。');
    };
    window.addEventListener('beforeunload', warn);
    document.addEventListener('click', guardNavigation, true);
    return () => {window.removeEventListener('beforeunload', warn); document.removeEventListener('click', guardNavigation, true);};
  }, []);

  function change<K extends keyof DraftOptions>(key: K, value: DraftOptions[K]) {
    if (key === 'sources') {
      const scopes = edits.current.source_domains ?? current.current?.plan.source_domains;
      if (scopes) edits.current = {...edits.current, source_domains: Object.fromEntries(Object.entries(scopes).filter(([id]) => (value as string[]).includes(id)))};
    }
    edits.current = {...edits.current, [key]: value}; setPending(edits.current); setEdit(v => v + 1);
  }
  async function reload() {
    if (busy.current || launchLock.current) return;
    busy.current = true; setSaving(true);
    try {
      const row = await draftRequest<NativeDraft>('/' + draftId);
      edits.current = {}; setPending({}); paused.current = false; setConflict(false); setSaveError(''); setError(''); setSyncError(''); adopt(row);
    } catch (e) {setSaveError(errorText(e));} finally {busy.current = false; setSaving(false);}
  }
  async function releaseOptions() {
    if (!current.current || busy.current || launchLock.current || Object.keys(edits.current).length || paused.current) return;
    busy.current = true; setSaving(true); setSaveError('');
    try {adopt(await draftRequest<NativeDraft>('/' + draftId + '/update', {expected_version: current.current.version, patch: {}, actor: 'user', release_fields: current.current.manual_fields.filter(f => optionFields.includes(f))}));}
    catch (e) {setError(errorText(e)); if (e instanceof DraftRequestError && e.status === 409) {paused.current = true; setConflict(true);}}
    finally {busy.current = false; setSaving(false);}
  }
  const syncConversation = useCallback(() => {
    const before = current.current;
    if (!before || busy.current || launchLock.current || paused.current || Object.keys(edits.current).length) return;
    draftRequest<NativeDraft>('/' + draftId).then(row => {
      if (alive.current && current.current === before && !busy.current && !launchLock.current && !paused.current && !Object.keys(edits.current).length) {adopt(row); setSyncError('');}
    }).catch(() => {if (alive.current) setSyncError('暂时无法同步最新方案，已显示的内容仍保留。');});
  }, [draftId, adopt]);
  const selectedModel = provider === 'api' ? apiStatus?.model || '' : model;
  const connected = provider === 'api' ? apiStatus?.credential_present === true && !!selectedModel : authenticated && !!selectedModel;
  async function start() {
    const row = current.current;
    if (!row || !row.ready || row.launch?.task_id || conversationActive || materialsBusy || (!row.launch?.request && !attempt && !connected) || busy.current || launchLock.current || paused.current || Object.keys(edits.current).length) return;
    launchLock.current = true; setLaunching(true); setError('');
    try {
      const storageKey = 'native-draft-launch:' + draftId + ':' + row.version + ':' + row.plan_hash;
      let request = row.launch?.request;
      if (!request) {
        const saved = localStorage.getItem(storageKey);
        if (saved) {
          const original = JSON.parse(saved);
          if (original.expected_version !== row.version || original.expected_hash !== row.plan_hash || !nativeIdPattern.test(original.idempotency_key) || !['codex', 'api'].includes(original.provider) || typeof original.model !== 'string' || original.confirmed !== true) throw Error('本机确认记录无效，请重新载入最新方案。');
          request = original;
        } else {
          request = {expected_version: row.version, expected_hash: row.plan_hash, idempotency_key: crypto.randomUUID().replace(/-/g, ''), provider, model: selectedModel, confirmed: true};
          localStorage.setItem(storageKey, JSON.stringify(request));
        }
      }
      setAttempt(request!);
      const task = await draftRequest<{task_id: string}>('/' + draftId + '/start', request);
      if (!nativeIdPattern.test(task.task_id)) throw Error('服务返回的任务编号无效。');
      location.assign(row.node ? taskHref(task.task_id, row.node) : '/native?task_id=' + task.task_id);
    } catch (e) {
      setError(errorText(e));
      if (e instanceof DraftRequestError && e.status === 409) {paused.current = true; setConflict(true);}
      launchLock.current = false; setLaunching(false);
    }
  }

  const plan = draft ? {...draft.plan, ...pending} : null;
  const dirty = Object.keys(pending).length > 0;
  useEffect(() => {onNavigationLock?.(dirty || saving || launching); return () => onNavigationLock?.(false);}, [dirty,saving,launching,onNavigationLock]);
  const locked = draft?.manual_fields.filter(f => optionFields.includes(f)) || [];
  const confirmation = draft?.launch?.request || attempt;
  const showConversation = (confirmation?.provider || provider) === 'api';
  const cannotStart = !draft?.ready || !!draft?.launch?.task_id || dirty || saving || launching || conversationActive || materialsBusy || !!saveError || conflict || (!confirmation && !connected);
  const Container = embedded ? 'div' : 'main';
  return <Container className={embedded ? 'min-w-0' : 'mx-auto px-5 py-10 sm:px-8 ' + (showConversation ? 'max-w-[1450px]' : 'max-w-[1100px]')}>
    <div className={embedded ? "mb-4 text-xs" : "mb-8 flex flex-wrap items-center justify-between gap-3 border-b border-ink/20 pb-4"}>
      {!embedded && <Link href={draft?.node ? nodeHref(draft.node) : '/native'} onClick={e => {if (dirty || saving || launching) e.preventDefault();}} aria-disabled={dirty || saving || launching} className="text-sm text-ink/60 hover:text-rubric">← {draft?.node ? '返回研究地图' : '研究方案'}</Link>}
      <p role="status" aria-live="polite" className={'text-xs ' + (saveError || dirty ? 'text-rubric' : 'text-ink/55')}>{saving ? '正在保存…' : saveError ? '尚未保存' : dirty ? '有未保存的选择' : draft ? '已保存 · 版本 ' + draft.version : '研究草稿'}</p>
    </div>
    {error && <p role="alert" className="mb-5 text-sm text-rubric">{error}</p>}
    {syncError && <p role="status" className="mb-5 text-sm text-ink/60">{syncError}</p>}
    {(saveError || conflict) && <div role="alert" className="mb-6 border border-rubric/30 p-4 text-sm"><p>{saveError || '请载入最新方案后核对。'}{dirty && ' 你的选择仍保留在当前页面。'}</p><div className="mt-3 flex flex-wrap gap-4">
      {!conflict && <button type="button" disabled={saving} className="underline underline-offset-4" onClick={() => {paused.current = false; setSaveError(''); setEdit(v => v + 1);}}>重试保存</button>}
      <button type="button" disabled={saving || launching} className="underline underline-offset-4" onClick={reload}>{dirty ? '载入最新方案并放弃未保存选择' : '载入最新方案'}</button>
    </div></div>}
    {loading ? <p role="status" className="py-12">正在读取研究草稿…</p> : plan && draft ? <>
      {!embedded && <header className="mb-8"><p className="mb-3 text-xs text-rubric">{draft.launch?.task_id ? '已确认的研究方案' : draft.launch ? '确认待恢复' : '待确认的研究方案'}</p><h1 className="font-display text-[clamp(1.8rem,4vw,3rem)] leading-tight">{plan.query || '研究问题待补充'}</h1>{plan.purpose && <p className="mt-4 max-w-3xl text-ink/70">{plan.purpose}</p>}{draft.launch?.task_id && <Link className="mt-5 inline-block text-sm text-rubric underline underline-offset-4" href={draft.node ? taskHref(draft.launch.task_id, draft.node) : '/native?task_id=' + draft.launch.task_id}>查看这次研究的进度与报告 →</Link>}</header>}
      <div className={!embedded && showConversation ? 'grid items-start gap-7 xl:grid-cols-[minmax(300px,.8fr)_minmax(0,1.5fr)]' : ''}>
      {showConversation && <DraftConversation draft={draft} disabled={dirty || saving || launching || conflict || !!saveError || materialsBusy} apiReady={apiStatus?.credential_present === true} onApplied={syncConversation} onActive={setConversationActive}/>}
      <section className={embedded ? "min-w-0 space-y-4" : "grid min-w-0 gap-8 border-y border-ink/20 py-8 md:grid-cols-[minmax(0,1fr)_260px]"}>
        <Fold compact={embedded} title={"研究提纲 · " + plan.outline.length + " 项"}><div className="min-w-0">{!embedded && <h2 className="font-display text-xl">研究提纲</h2>}{embedded && <p className="mb-3 text-sm leading-relaxed">{plan.query}</p>}{embedded && plan.purpose && <p className="text-sm text-ink/65">{plan.purpose}</p>}<div className="mt-5"><ResearchOutline outline={plan.outline} tree={plan.outline_tree} compact={embedded}/></div>
          {!!plan.hard_conditions.length && <div className="mt-8"><h3 className="text-sm text-ink/65">研究要求</h3><ul className="mt-3 list-disc space-y-2 pl-5 text-sm">{plan.hard_conditions.map((s, i) => <li key={i}>{s}</li>)}</ul></div>}
          {!!plan.exclusions.length && <div className="mt-6"><h3 className="text-sm text-ink/65">不包含</h3><ul className="mt-3 list-disc space-y-2 pl-5 text-sm">{plan.exclusions.map((s, i) => <li key={i}>{s}</li>)}</ul></div>}
          {!!draft.context?.inputs.length && <details className="mt-7 border-t border-ink/15 pt-4 text-sm" open={draft.context.kind === 'summary'}><summary className="cursor-pointer">{draft.context.kind === 'summary' ? '此次汇总采用的子报告' : '沿用的研究资料'}</summary><ul className="mt-3 space-y-2 text-xs text-ink/65">{draft.context.inputs.map(item => <li key={item.task_id}><Link className="underline underline-offset-4" href={draft.node && item.node_id ? taskHref(item.task_id, {root_id: draft.node.root_id, node_id: item.node_id}) : '/native?task_id=' + item.task_id}>{item.node_version ? '报告版本 ' + item.node_version : '先前研究任务'}</Link> · {item.source_count} 条已保存来源</li>)}</ul></details>}
          {draft.continuation && <p className="mt-5 text-xs leading-relaxed text-ink/55">将沿用先前保存的 {draft.continuation.reused_source_count} 条来源，确认为独立新版本；不重放结果未知的旧请求。原模型：{draft.continuation.provider === 'api' ? 'API' : 'Codex'} / {draft.continuation.model}。</p>}
          <PatentMaterials draft={draft} disabled={dirty||saving||launching||conflict||!!saveError||conversationActive} onApplied={syncConversation} onBusy={setMaterialsBusy}/>
          {!embedded && !showConversation && <p className="mt-8 text-sm text-ink/55">继续在 Agent 对话中调整问题和提纲，保存后会同步到这里。</p>}
        </div></Fold>
        <div className={embedded ? "space-y-4" : "space-y-6"}>
          <Fold compact={embedded} title={"资料来源 · " + plan.sources.length + " 项"}><PlatformPicker domains={plan.source_domains} onDomainsChange={value => change('source_domains', value)} value={plan.sources} disabled={launching} onChange={value => change('sources', value)}/></Fold>
          <label className="block text-sm">研究深度<select className={input} value={plan.report_type} disabled={launching} onChange={e => change('report_type', e.target.value)}>{Object.entries(nativeModes).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
          <Fold compact={embedded} title={"时间与地域 · " + (plan.region || "不限")}><fieldset disabled={launching}><legend className="text-sm">时间范围</legend><label className="mt-2 block text-xs text-ink/60">开始日期<input type="date" className={input} value={plan.date_from || ''} max={plan.date_to || undefined} onChange={e => change('date_from', e.target.value || null)}/></label><label className="mt-3 block text-xs text-ink/60">结束日期<input type="date" className={input} value={plan.date_to || ''} min={plan.date_from || undefined} onChange={e => change('date_to', e.target.value || null)}/></label></fieldset>
          <label className="block text-sm">地域<input className={input} maxLength={500} placeholder="不限" value={plan.region} disabled={launching} onChange={e => change('region', e.target.value)}/></label></Fold>
          {locked.length > 0 && <div className="text-xs text-ink/55"><p>手动选择优先保留。</p><button type="button" disabled={saving || dirty || launching || conflict || !!saveError} onClick={releaseOptions} className="mt-2 underline underline-offset-4 disabled:opacity-40">允许对话调整这些选项</button></div>}
          <Fold compact={embedded} title={"模型 · " + ((confirmation?.provider || provider) === "api" ? "API" : "Codex")}>{confirmation ? <div className="border-t border-ink/15 pt-5 text-sm"><p>已确认模型：{confirmation.provider === 'api' ? 'API' : 'Codex'} / {confirmation.model}</p>{!draft.launch?.task_id && <p className="mt-2 text-xs text-ink/55">尚未取得任务记录。重试会沿用原确认请求；修改选项保存为新版本后，可重新选择模型。</p>}</div> : <div className="border-t border-ink/15 pt-5"><label className="block text-sm">模型来源<select className={input} value={provider} disabled={launching || conversationActive} onChange={e => {const value = e.target.value as 'codex' | 'api'; setProvider(value); try {localStorage.setItem('native-draft-provider:' + draftId, value);} catch {}}}><option value="codex">Codex</option><option value="api">已配置的模型 API</option></select></label>
            {provider === 'codex' ? <><label className="mt-4 block text-sm">Codex 模型<select className={input} value={model} disabled={launching || !authenticated} onChange={e => setModel(e.target.value)}><option value="">{connectionLoaded ? '请选择模型' : '正在检查连接…'}</option>{models.map(m => <option key={m.id} value={m.id}>{m.display_name}</option>)}</select></label>{connectionLoaded && !authenticated && <p className="mt-3 text-xs text-rubric">请先在本机登录 Codex 的 ChatGPT 授权。</p>}</> : <div className="mt-4 text-sm"><p>{apiStatus?.model || 'API 模型未配置'}</p><p className="mt-2 text-xs text-ink/55">{apiStatus === null ? '正在读取配置…' : apiStatus.credential_present ? '已找到本机配置，尚未验证连通。' : '本机 API 配置或凭据不可用。'}</p></div>}
          </div>}</Fold>
          {!draft.ready && <p className="text-xs text-rubric">待补充：{draft.missing_fields.map(f => fieldNames[f] || f).join('、')}</p>}
          {conversationActive && <p role="status" className="text-xs text-ink/55">方案对话处理中，完成后再确认研究。</p>}
          {draft.launch?.task_id && !dirty ? <Link className="gr-btn w-full justify-center" href={draft.node ? taskHref(draft.launch.task_id, draft.node) : '/native?task_id=' + draft.launch.task_id}>查看研究</Link> : <button type="button" className="gr-btn w-full justify-center disabled:opacity-40" disabled={cannotStart} onClick={start}>{launching ? '正在确认并开始…' : confirmation ? '重试原确认请求' : '确认开始'}</button>}
          <p className="text-xs text-ink/55">{(confirmation?.provider || provider) === 'codex' ? '使用现有 Codex 授权及其额度。' : '使用本机已配置 API，产生模型 token 费用。'}</p>
        </div>
      </section>
      </div>
    </> : null}
  </Container>;
}

'use client';
import {researchHostApp, navigateResearch} from '@/lib/research/hostApp';
import {useResearchHostApp} from '@/lib/research/useResearchHostApp';
import Link from 'next/link';
import {useCallback, useEffect, useRef, useState} from 'react';
import {api} from '@/lib/research/local';
import {DraftOptions, DraftRequestError, NativeDraft, draftRequest, nativeIdPattern, nativeModes} from '@/lib/research/nativeDraft';
import {nodeHref, taskHref} from '@/lib/research/nativeProjects';
import ResearchOutline from './ResearchOutline';
import ParallelAgents from './ParallelAgents';
import DraftConversation from './DraftConversation';
import PatentMaterials from './PatentMaterials';
import PlatformPicker from './PlatformPicker';
import ResearchDialog from './ResearchDialog';
import ScopeOptions from './ScopeOptions';
import RoleOptions, {RolePreparation} from './RoleOptions';
import LeafModelPool from './LeafModelPool';
import {nativePlatformName} from '@/lib/research/nativePresentation';
import {platformLaunchReadiness, platformPlanReadiness, useNativePlatformInventory} from '@/lib/research/nativePlatforms';
import {useResearchRelay} from '../_components/ResearchRelay';
import {relayAttempt, relayResultLabel, retryRelayDraft, sendRelayDraft} from '@/lib/research/relay';
import {openPlatformSettings, useSettingsTab} from '../_components/preferences';

const input = 'mt-2 w-full border border-ink/25 bg-paper-hi px-3 py-2 text-sm outline-none focus:border-rubric disabled:opacity-50';
const optionFields = ['sources', 'source_domains', 'report_type', 'region', 'date_from', 'date_to', 'include_visuals', 'max_parallel_agents'];
const fieldNames: Record<string, string> = {query: '研究问题', outline: '研究提纲', sources: '资料来源'};
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
const errorText = (e: unknown) => e instanceof Error ? e.message : '请求未完成，请重试。';

export default function DraftScreen({draftId,embedded=false,onNavigationLock}: {draftId: string;embedded?:boolean;onNavigationLock?:(locked:boolean)=>void}) {
  const [draft, setDraft] = useState<NativeDraft | null>(null);
  const [pending, setPending] = useState<Partial<DraftOptions>>({});
  const [loading, setLoading] = useState(true), [saving, setSaving] = useState(false), [launching, setLaunching] = useState(false);
  const [error, setError] = useState(''), [saveError, setSaveError] = useState(''), [syncError, setSyncError] = useState('');
  const [conflict, setConflict] = useState(false), [edit, setEdit] = useState(0);
  const [provider, setProvider] = useState<'codex' | 'api'>('codex'), [model, setModel] = useState('');
  const [models, setModels] = useState<{id: string; display_name: string}[]>([]);
  const [leafModels, setLeafModels] = useState<string[]>([]);
  const [authenticated, setAuthenticated] = useState(false), [connectionLoaded, setConnectionLoaded] = useState(false);
  const [apiStatus, setApiStatus] = useState<{model?: string; credential_present?: boolean} | null>(null);
  const [attempt, setAttempt] = useState<NonNullable<NativeDraft['launch']>['request'] | null>(null);
  const [materialsBusy,setMaterialsBusy]=useState(false);
  const [platformsOpen,setPlatformsOpen]=useState(false), [copied,setCopied]=useState(false), [copyFailed,setCopyFailed]=useState(false);
  const [platformSettings, setPlatformSettings] = useState<string | null>(null);
  const platformSettingsSeen = useRef(false);
  const platformPickerFocus = useRef<HTMLElement | null>(null);
  const settingsTab = useSettingsTab();
  const platformState = useNativePlatformInventory();
  const refreshPlatforms = platformState.refresh;
  const importTarget = useRef<HTMLDivElement>(null), jumpToImport = useRef(false);
  useEffect(() => {
    if (!platformSettings) return;
    if (settingsTab) {
      platformSettingsSeen.current = true;
      return;
    }
    if (platformSettingsSeen.current) {
      platformSettingsSeen.current = false;
      setPlatformSettings(null);
      setPlatformsOpen(true);
      void refreshPlatforms();
      return;
    }
    const frame = requestAnimationFrame(() => openPlatformSettings(platformSettings));
    return () => cancelAnimationFrame(frame);
  }, [platformSettings, settingsTab, refreshPlatforms]);
  useEffect(() => {
    if (!platformsOpen || !platformPickerFocus.current) return;
    const frame = requestAnimationFrame(() => {
      platformPickerFocus.current?.focus({preventScroll: true});
      platformPickerFocus.current = null;
    });
    return () => cancelAnimationFrame(frame);
  }, [platformsOpen]);
  useEffect(() => {
    if (platformsOpen || !jumpToImport.current) return;
    jumpToImport.current = false;
    const details = importTarget.current?.querySelector('details');
    if (details) {
      details.open = true;
      details.querySelector('summary')?.focus();
    }
  }, [platformsOpen]);
  const [conversationActive, setConversationActive] = useState(false);
  const relay = useResearchRelay();
  const hostApp = useResearchHostApp();
  const mcpApp = researchHostApp();
  const [handoffBusy, setHandoffBusy] = useState(false);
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
    try {const stored = localStorage.getItem('native-draft-provider:' + draftId) || localStorage.getItem('native-entry-provider'); if (stored === 'api') setProvider('api');} catch {}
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
      const row = await draftRequest<NativeDraft>('/' + draftId + '/update', {expected_version: current.current.version, expected_hash: current.current.plan_hash, patch, actor: 'user'});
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
  function changeOptions(patch: Partial<DraftOptions>) {edits.current = {...edits.current, ...patch}; setPending(edits.current); setEdit(v => v + 1);}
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
    if (!row || !row.ready || !row.plan.sources.length || row.launch?.task_id || conversationActive || materialsBusy || (!row.launch?.request && !attempt && !connected) || busy.current || launchLock.current || paused.current || Object.keys(edits.current).length) return;
    if (!confirmation && (platformPreflight.blocked || platformPreflight.pending)) return;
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
          request = {expected_version: row.version, expected_hash: row.plan_hash, idempotency_key: crypto.randomUUID().replace(/-/g, ''), provider, model: selectedModel, confirmed: true,
            ...(canChooseLeafModels && leafModels.length ? {leaf_models: leafModels} : {})};
          localStorage.setItem(storageKey, JSON.stringify(request));
        }
      }
      setAttempt(request!);
      const task = await draftRequest<{task_id: string}>('/' + draftId + '/start', request);
      if (!nativeIdPattern.test(task.task_id)) throw Error('服务返回的任务编号无效。');
      navigateResearch(row.node ? taskHref(task.task_id, row.node) : '/native?task_id=' + task.task_id);
    } catch (e) {
      setError(errorText(e));
      if (e instanceof DraftRequestError && e.status === 409) {paused.current = true; setConflict(true);}
      launchLock.current = false; setLaunching(false);
    }
  }

  const plan = draft ? {...draft.plan, ...pending} : null;
  const canChooseLeafModels = provider === 'codex' && !draft?.continuation?.retrieval
    && (plan?.report_type === 'detailed_report' || plan?.report_type === 'deep');
  const dirty = Object.keys(pending).length > 0;
  useEffect(() => {onNavigationLock?.(dirty || saving || launching); return () => onNavigationLock?.(false);}, [dirty,saving,launching,onNavigationLock]);
  const locked = draft?.manual_fields.filter(f => optionFields.includes(f)) || [];
  const confirmation = draft?.launch?.request || attempt;
  const showConversation = (confirmation?.provider || provider) === 'api';
  const reusable = draft?.context?.inputs.some(item => (item.eligible_source_count ?? item.source_count) > 0);
  const continuation = draft?.continuation?.retrieval;
  const continuationPlatforms = continuation?.supplemental_queries.map(item => item.platform);
  const availableContinuationSources = draft?.context?.inputs
    .filter(item => item.status !== 'user_provided')
    .reduce((count, item) => count + (item.eligible_source_count ?? item.source_count), 0) || 0;
  const invalidContinuation = !!continuation && (
    availableContinuationSources < continuation.source_urls.length ||
    continuation.supplemental_queries.some(item => !plan?.sources.includes(item.platform))
  );
  const manualPlatforms = draft?.provided_materials?.filter(item => item.usable_body).map(item => item.platform);
  const platformPreflight = platformLaunchReadiness(continuationPlatforms || plan?.sources || [], plan?.source_domains, platformState,
    continuation ? false : reusable, manualPlatforms);
  const cannotStart = !draft?.ready || !plan?.sources.length || !!draft?.launch?.task_id || dirty || saving || launching || conversationActive || materialsBusy || !!saveError || conflict || (!confirmation && (!connected || invalidContinuation || platformPreflight.blocked || platformPreflight.pending));
  useEffect(() => {try {localStorage.setItem('native-entry-provider', provider); window.dispatchEvent(new Event('native-entry-change'));} catch {}}, [provider]);
  useEffect(() => {
    const select = (event: Event) => {const value = (event as CustomEvent).detail; if (value !== 'codex' && value !== 'api') return; if (confirmation || launching || conversationActive) {event.preventDefault(); setError('当前方案正在处理或已确认，暂不能切换入口。'); return;} setProvider(value); try {localStorage.setItem('native-draft-provider:' + draftId, value);} catch {}};
    window.addEventListener('native-entry-select', select); return () => window.removeEventListener('native-entry-select', select);
  }, [confirmation, launching, conversationActive, draftId]);
  const [hostShell,setHostShell]=useState(false),[handoffNotice,setHandoffNotice]=useState('');
  useEffect(()=>{setHostShell(window.parent!==window&&new URLSearchParams(window.location.search).get('host_bridge')==='1');},[]);
  useEffect(()=>{if(!hostShell||!draft)return;const notify=()=>window.parent.postMessage({type:'agent-researcher:plan-state',active:true,draftId:draft.draft_id,version:draft.version,hash:draft.plan_hash,dirty,saving:saving||launching||conversationActive||materialsBusy,conflict:conflict||!!saveError},'*');notify();const timer=setInterval(notify,5000);return()=>clearInterval(timer);},[hostShell,draft?.draft_id,draft?.version,draft?.plan_hash,dirty,saving,launching,conversationActive,materialsBusy,conflict,saveError]);
  useEffect(()=>{if(!hostShell)return;const unavailable=()=>window.parent.postMessage({type:'agent-researcher:plan-state',draftId,active:false},'*');window.addEventListener('pagehide',unavailable);return()=>{window.removeEventListener('pagehide',unavailable);unavailable();};},[hostShell,draftId]);
  const Container = embedded ? 'div' : 'main';
  const hostRequest = draft ? `请用 Agent Researcher 继续完善研究方案。草稿 ID：${draft.draft_id}。问题：${draft.plan.query}。先读最新草稿，按题目和角色拟定或调整提纲。保留我已确认的条目、范围和手选平台，只有关键歧义才提问。提纲同步到方案页，由我确认开始调研。` : '';
  async function copyRequest() {try {await navigator.clipboard.writeText(hostRequest); setCopied(true); setCopyFailed(false);} catch {setCopyFailed(true);}}
  useEffect(() => {
    if (!mcpApp || !draft) return;
    mcpApp.setDraftState({draft_id:draft.draft_id, version:draft.version, expected_hash:draft.plan_hash, available:!dirty&&!saving&&!launching&&!conversationActive&&!materialsBusy&&!conflict&&!saveError});
    return () => mcpApp.setDraftState(null);
  }, [mcpApp,draft,dirty,saving,launching,conversationActive,materialsBusy,conflict,saveError]);
  const relayRef = draft ? {draft_id:draft.draft_id,version:draft.version,expected_hash:draft.plan_hash} : null;
  const relaySent = relayRef ? relayAttempt(relayRef) : null;
  const relayRetry = relaySent && ['failed','expired'].includes(relaySent.status);
  async function requestHandoff(){
    if(!draft||dirty||saving||launching||conversationActive||materialsBusy||conflict||saveError||Object.keys(edits.current).length||handoffBusy)return;
    if(mcpApp){
      if(!relayRef||!hostApp.connected)return;
      setHandoffBusy(true);setHandoffNotice('');
      try{await mcpApp.sendDraft(relayRef);setHandoffNotice('Codex 已接收此版本方案。');}catch(e){setHandoffNotice(errorText(e));}finally{if(alive.current)setHandoffBusy(false);}
      return;
    }
    if(!hostShell){
      if(!relayRef||relay.phase!=='connected')return;
      if(relaySent&&!relayRetry)return;
      if(relayRetry)retryRelayDraft(relayRef);
      setHandoffBusy(true);setHandoffNotice('');
      try{await sendRelayDraft(relayRef);}catch(e){setHandoffNotice(errorText(e));}finally{if(alive.current)setHandoffBusy(false);}
      return;
    }
    window.parent.postMessage({type:'agent-researcher:request-handoff',draftId:draft.draft_id,version:draft.version,hash:draft.plan_hash},'*');
    setHandoffNotice('请在上方查看宿主发送状态。');
  }
  function chooseProvider(value: 'codex' | 'api') {if (launching || conversationActive || confirmation) return; setProvider(value); try {localStorage.setItem('native-draft-provider:' + draftId, value); localStorage.setItem('native-entry-provider', value); window.dispatchEvent(new Event('native-entry-change'));} catch {}}
  return <Container className={embedded ? 'min-w-0' : 'mx-auto w-full max-w-[1320px] px-4 py-5 sm:px-7'}>
    <div className="mb-5 flex flex-wrap items-center gap-4 border-b border-ink/20 pb-4">
      {!embedded && <Link href={draft?.node ? nodeHref(draft.node) : '/native/projects'} onClick={e => {if (dirty || saving || launching) e.preventDefault();}} aria-disabled={dirty || saving || launching} className="text-xs text-ink/60 hover:text-rubric">← {draft?.node ? '项目画布' : '项目库'}</Link>}
      <h1 className="min-w-0 flex-1 truncate font-display text-xl" title={plan?.query}>研究方案</h1>

      <p role="status" aria-live="polite" className={'text-xs ' + (saveError || conflict ? 'text-rubric' : 'text-ink/55')}>{saveError || conflict ? '尚未保存' : dirty ? '正在保存选项…' : saving ? '正在保存…' : draft ? '已保存 · 版本 ' + draft.version : '正在读取…'}</p>
    </div>
    {error && <p role="alert" className="mb-5 text-sm text-rubric">{error}</p>}
    {syncError && <p role="status" className="mb-5 text-xs text-ink/60">{syncError}</p>}
    {(saveError || conflict) && <div role="alert" className="mb-6 border border-rubric/30 p-4 text-sm"><p>{saveError || '请载入最新方案后核对。'}{dirty && ' 你的选择仍保留。'}</p><div className="mt-3 flex flex-wrap gap-4">
      {!conflict && <button type="button" disabled={saving} className="underline underline-offset-4" onClick={() => {paused.current = false; setSaveError(''); setEdit(v => v + 1);}}>重试保存</button>}
      <button type="button" disabled={saving || launching} className="underline underline-offset-4" onClick={reload}>{dirty ? '载入最新方案并放弃未保存选择' : '载入最新方案'}</button>
    </div></div>}
    {loading ? <p role="status" className="py-12">正在读取研究草稿…</p> : plan && draft ? <>
      {!showConversation && !hostShell && <div className="mb-5 flex flex-wrap items-center gap-3 border-l-2 border-rubric/60 py-2 pl-4"><p role="status" className="flex-1 text-sm text-ink/65">{mcpApp?(hostApp.connected?'已连接当前 Codex 会话':hostApp.notice):relay.phase==='connected'?'已连接当前 Codex 会话':relay.notice||'尚未连接当前会话，请从 Codex 的连接卡打开主页。'}</p>{!mcpApp&&relay.phase!=='connected'&&<button type="button" onClick={copyRequest} className="text-xs text-rubric underline underline-offset-4">{copied ? '已复制，尚未发送' : '复制请求（备用）'}</button>}{copyFailed && <label className="block w-full text-xs text-ink/60">复制以下内容到当前 Codex 对话<textarea readOnly className="mt-2 min-h-20 w-full border border-ink/20 bg-paper-hi p-2 text-xs" value={hostRequest} onFocus={e => e.currentTarget.select()}/></label>}</div>}
      <div className={showConversation ? 'grid min-w-0 items-start gap-7 md:grid-cols-[minmax(250px,.8fr)_minmax(0,1.2fr)]' : 'mx-auto max-w-[900px]'}>
        {showConversation && <DraftConversation draft={draft} disabled={dirty || saving || launching || conflict || !!saveError || materialsBusy} apiReady={apiStatus?.credential_present === true} onApplied={syncConversation} onActive={setConversationActive}/>}
        <section aria-label="研究方案预览" className="min-w-0 border border-ink/20 bg-paper-hi p-5 sm:p-7">
          <p className="mb-3 text-[10px] tracking-[.15em] text-ink/45">研究方案</p><div className="flex flex-wrap items-start justify-between gap-3"><h2 className="min-w-0 flex-1 basis-60 break-words font-display text-2xl leading-relaxed">{plan.query || '研究问题待补充'}</h2>{!showConversation && <button type="button" onClick={requestHandoff} disabled={dirty||saving||launching||conversationActive||materialsBusy||conflict||!!saveError||handoffBusy||(mcpApp?!hostApp.connected:!hostShell&&(relay.phase!=='connected'||!!relaySent&&!relayRetry))} className="shrink-0 border border-rubric/40 px-3 py-2 text-xs text-rubric disabled:opacity-40">{!hostShell&&relaySent?.status==='received'?'已发送':handoffBusy?'正在发送…':relayRetry?'重试发送':'发送给 Codex'}</button>}</div>{(handoffNotice||(!hostShell&&relaySent)) && <p role="status" className="mt-2 text-xs text-ink/55">{handoffNotice||(!hostShell&&relaySent?relayResultLabel(relaySent):'')}</p>}{plan.purpose && <p className="mt-3 whitespace-pre-wrap text-sm leading-relaxed text-ink/65">{plan.purpose}</p>}
          <div className="my-6" aria-live="polite" key={draft.version}><h3 className="mb-4 font-display text-lg">研究提纲</h3>{plan.outline.length || plan.outline_tree?.length ? <ResearchOutline outline={plan.outline} tree={plan.outline_tree} compact/> : <p className="border border-dashed border-ink/20 px-5 py-10 text-center text-sm text-ink/55">对话确认后，研究提纲同步到这里。</p>}</div>
          {(!!plan.hard_conditions.length || !!plan.exclusions.length) && <details className="mb-6 text-xs text-ink/65"><summary className="cursor-pointer">研究要求与边界</summary>{!!plan.hard_conditions.length && <ul className="mt-3 list-disc space-y-2 pl-4">{plan.hard_conditions.map((s,i) => <li key={i}>{s}</li>)}</ul>}{!!plan.exclusions.length && <p className="mt-3 leading-relaxed">不包含：{plan.exclusions.join('；')}</p>}</details>}
          <div className="space-y-5 border-t border-ink/20 pt-5">
            <div>
              <RoleOptions role={plan.research_role || 'general'}
                disabled={saving || launching || !!confirmation || conflict || !!saveError || materialsBusy || conversationActive || handoffBusy}
                onChange={role => {setHandoffNotice(''); change('research_role', role);}}/>
              {draft.role_review_pending && !confirmation && <p role="status" className="mt-2 text-xs text-ink/65">
                {showConversation ? '可在对话中按所选角色复核当前提纲。' : '可发送给 Codex，按所选角色复核当前提纲。'}
              </p>}
            </div>
            <div className="flex flex-wrap items-center gap-3"><span className="w-10 text-xs text-ink/55">深度</span><div className="flex flex-wrap gap-2">{Object.entries(nativeModes).map(([value,label]) => <button key={value} type="button" disabled={launching} aria-pressed={plan.report_type === value} onClick={() => changeOptions({report_type: value, ...(value === 'detailed_report' && (plan.max_parallel_agents || 0) > 5 ? {max_parallel_agents: 5} : {})})} className={'rounded-sm border px-3 py-1.5 text-xs disabled:opacity-40 ' + (plan.report_type === value ? 'border-rubric/50 bg-paper-deep' : 'border-ink/20')}>{label}</button>)}</div></div>
            <ParallelAgents reportType={plan.report_type} value={plan.max_parallel_agents} disabled={launching} onChange={value => change('max_parallel_agents', value)}/>
            <label className="flex items-center gap-2 text-xs"><input type="checkbox" checked={plan.include_visuals !== false} disabled={launching} onChange={event => change('include_visuals', event.target.checked)}/>自动添加来源配图或对比图</label>
            <div className="flex flex-wrap items-start gap-3">
              <span className="w-10 pt-2 text-xs text-ink/65">平台</span>
              <div className="min-w-0 flex-1 pt-1 text-xs leading-relaxed text-ink/75">
                <p>{plan.sources.length ? '已选 ' + plan.sources.length + ' 个平台' : draft.role_source_preferences?.explicit_empty ? '已清空平台' :
                  draft.missing_fields.includes('sources') ? draft.role_planning?.recommendations.length === 0 ? '当前条件暂无推荐平台' : '尚未选择平台' : '未选择在线检索平台'}</p>
                {plan.sources.length > 0 && <ul className="mt-2 space-y-1" aria-label="已选平台及接入状态">{plan.sources.map(id => {
                  const platform = platformState.inventory?.platforms.find(item => item.id === id);
                  const recommendation = !draft.role_planning?.stale && draft.role_planning?.recommendations.find(item => item.id === id);
                  return <li key={id} className="break-words"><span className="font-medium">{platform?.label || nativePlatformName(id)}</span><span className="ml-2 text-ink/65">{platformState.loading && !platform ? '正在读取状态' : platformPlanReadiness(platform, plan.source_domains?.[id])}</span>
                    {recommendation && <span className="block text-ink/60">{recommendation.reason}</span>}
                  </li>;
                })}</ul>}
                {!draft.role_planning?.stale && <RolePreparation planning={draft.role_planning}/>}
                {platformState.error && <p className="mt-2 text-rubric">{platformState.inventory ? '状态刷新失败，显示上次结果。' : '接入状态未读取。'}</p>}
              </div>
              <button type="button" aria-haspopup="dialog" disabled={launching} onClick={() => setPlatformsOpen(true)} className="border border-ink/25 px-3 py-2 text-xs">选择平台</button>
            </div>
            <ScopeOptions value={plan} disabled={launching} onChange={changeOptions}/>
          </div>
          <details className="mt-6 border-t border-ink/15 pt-4 text-xs text-ink/60"><summary className="cursor-pointer">{(confirmation?.provider || provider) === 'api' ? 'API' : 'Codex'} · {confirmation?.model || selectedModel || '模型待配置'}</summary><div className="mt-4">{confirmation ? <><p>主笔模型：{confirmation.model}</p>{!!confirmation.leaf_models?.length && <p>子题模型池：{confirmation.leaf_models.join('、')}</p>}</> : provider === 'codex' ? <label className="block">主笔模型<select className={input} value={model} disabled={launching || !authenticated} onChange={e => setModel(e.target.value)}><option value="">{connectionLoaded ? '请选择模型' : '正在检查连接…'}</option>{models.map(m => <option key={m.id} value={m.id}>{m.display_name}</option>)}</select>{connectionLoaded && !authenticated && <span className="mt-2 block text-rubric">请先在本机登录 Codex 的 ChatGPT 授权。</span>}</label> : <p>{apiStatus?.credential_present ? '使用本机已配置 API，产生模型 token 费用。' : '本机 API 配置或凭据不可用。'}</p>}{!confirmation && canChooseLeafModels && authenticated && <LeafModelPool models={models} value={leafModels} disabled={launching} onChange={setLeafModels}/>} {locked.length > 0 && <button type="button" disabled={saving || dirty || launching || conflict || !!saveError} onClick={releaseOptions} className="mt-4 underline underline-offset-4 disabled:opacity-40">允许对话调整手动选项</button>}</div></details>
          {!!draft.context?.inputs.length && <details className="mt-4 text-xs text-ink/60"><summary className="cursor-pointer">{draft.context.kind === 'summary' ? '采用的子报告' : '沿用的资料'}</summary><ul className="mt-3 space-y-2">{draft.context.inputs.map(item => <li key={item.task_id}><Link className="underline underline-offset-4" href={draft.node && item.node_id ? taskHref(item.task_id, {root_id: draft.node.root_id, node_id: item.node_id}) : '/native?task_id=' + item.task_id}>{item.node_version ? '报告版本 ' + item.node_version : '先前研究'}</Link> · {item.source_count} 条来源</li>)}</ul></details>}
          <div ref={importTarget}><PatentMaterials draft={draft} disabled={dirty || saving || launching || conflict || !!saveError || conversationActive} onApplied={syncConversation} onBusy={setMaterialsBusy}/></div>
          {continuation && <section aria-label="本次续跑范围" className="mt-5 border-l-2 border-rubric/40 pl-3 text-xs text-ink/70">
            <h3 className="font-medium text-ink">本次续跑范围</h3>
            <p className="mt-2">{draft.continuation?.reused_source_count || 0} 条已读资料 · {continuation.supplemental_queries.length ? '仅执行下列补搜' : '直接进入写作，新增检索为 0'}</p>
            {continuation.supplemental_queries.length > 0 && <ul className="mt-2 space-y-1">{continuation.supplemental_queries.map(item =>
              <li key={JSON.stringify([item.platform, item.query])}>{nativePlatformName(item.platform)} · {item.query}</li>)}</ul>}
            {invalidContinuation && <p className="mt-2 text-rubric">当前方案与续跑范围冲突。请回到上一研究任务，重新选择续跑范围。</p>}
          </section>}
          <div className="mt-6 flex flex-wrap items-center gap-4 border-t border-ink/20 pt-5"><p className="min-w-0 flex-1 text-xs text-ink/55">{dirty && !saveError && !conflict ? '正在保存选项…' : conversationActive ? '正在整理方案…' : !plan.outline.length ? '待对话形成提纲' : !plan.sources.length ? '选择至少一个平台后可开始调研' : !connected && !confirmation ? '请配置模型连接' : nativeModes[plan.report_type] + ' · ' + plan.sources.length + ' 个平台'}</p>{draft.launch?.task_id && !dirty ? <Link className="gr-btn" href={draft.node ? taskHref(draft.launch.task_id, draft.node) : '/native?task_id=' + draft.launch.task_id}>查看研究</Link> : <button type="button" className="gr-btn disabled:opacity-40" disabled={cannotStart} onClick={start}>{launching ? '正在开始…' : confirmation ? '重试原确认请求' : platformPreflight.buttonLabel}</button>}{!confirmation && platformPreflight.message && <p role="status" className="basis-full text-xs leading-relaxed text-ink/70">{platformPreflight.message}</p>}</div>
        </section>
      </div>
      <ResearchDialog open={platformsOpen} title="选择平台" onClose={() => setPlatformsOpen(false)}
        footer={<div className="flex w-full items-center justify-between gap-3">
          <button type="button" className="text-xs text-ink/65 underline underline-offset-4" disabled={launching || (!plan.sources.length && draft.role_source_preferences?.explicit_empty)} onClick={() => change('sources', [])}>清空平台</button>
          <button type="button" className="gr-btn" onClick={() => setPlatformsOpen(false)}>完成选择</button>
        </div>}>
        <PlatformPicker state={platformState} domains={plan.source_domains} onDomainsChange={value => change('source_domains', value)} value={plan.sources} disabled={launching}
          onChange={value => change('sources', value)} onManualImport={() => {jumpToImport.current = true; setPlatformsOpen(false);}}
          onConfigure={platformId => {
            platformPickerFocus.current = document.activeElement?.closest('li')?.querySelector<HTMLInputElement>('input[type="checkbox"]') ?? null;
            setPlatformsOpen(false); setPlatformSettings(platformId);
          }} expanded/>
      </ResearchDialog>
    </> : null}
  </Container>;
}

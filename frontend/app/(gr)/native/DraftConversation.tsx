'use client';
import {useEffect, useRef, useState} from 'react';
import {NativeDraft, nativeIdPattern} from '@/lib/research/nativeDraft';
import {NativeTurn, NativeTurnRequest, conversationRequest, turnActive, turnStatuses} from '@/lib/research/nativeConversation';
import ResearchOutline from './ResearchOutline';

const failures: Record<string, string> = {cancelled: '已取消，尚未应用的建议不会改写方案。', interrupted: '处理已中断；已保存记录仍可查看，未自动重发。', conflict: '方案在对话期间有更新，建议尚未应用。请核对后再决定是否采用。'};
function failureMessage(code: string | null) {
  if (code === 'api_unknown_finish_reason') return '模型返回了未知结束状态，未应用修改。';
  if (code === 'api_content_filtered') return '模型输出被接口过滤，未应用修改。';
  if (code === 'api_unexpected_tool_call') return '模型返回了不支持的工具调用，未应用修改。';
  const labels: Record<string, string> = {invalid_model_response: '模型返回的方案格式不完整，未应用修改。', unconfigured: '本机模型 API 配置或凭据不可用。', api_output_limit: '模型输出达到配置上限，返回的方案未应用。', api_empty_response: '模型没有返回可用内容。', api_request_failed: '模型 API 请求失败，未自动重试。', api_credential_echo: '模型返回了敏感内容，已停止处理。', api_http_401: '模型 API 拒绝了当前授权。', api_http_403: '模型 API 不允许本次请求。', api_http_429: '模型 API 达到调用限制，未自动重试。'};
  return code && labels[code] ? labels[code] : code && /^api_http_\d{3}$/.test(code) ? '模型 API 返回 HTTP ' + code.slice(-3) + '，未自动重试。' : '本次整理未完成，未自动重试。';
}
function removals(turn: NativeTurn) {return [...(turn.removed_constraints?.hard_conditions || []).map(text => '研究要求：' + text), ...(turn.removed_constraints?.exclusions || []).map(text => '排除项：' + text)];}
export default function DraftConversation({draft, disabled, apiReady, onApplied, onActive}: {draft: NativeDraft; disabled: boolean; apiReady: boolean; onApplied: () => void; onActive: (active: boolean) => void}) {
  const [turns, setTurns] = useState<NativeTurn[]>([]), [message, setMessage] = useState(''), [error, setError] = useState('');
  const [syncError, setSyncError] = useState('');
  const [loading, setLoading] = useState(true), [busy, setBusy] = useState(false), [pending, setPending] = useState<NativeTurnRequest | null>(null);
  const [refresh, setRefresh] = useState(0);
  const lock = useRef(false), latestApplied = useRef(0), localPending = useRef<NativeTurnRequest | null>(null);
  const applyCallback = useRef(onApplied), activeCallback = useRef(onActive);
  applyCallback.current = onApplied; activeCallback.current = onActive;
  const storageKey = 'native-draft-turn-pending:' + draft.draft_id;
  useEffect(() => {
    try {const saved = JSON.parse(localStorage.getItem(storageKey) || 'null'); if (saved && nativeIdPattern.test(saved.idempotency_key) && typeof saved.message === 'string' && Number.isInteger(saved.expected_version) && /^[a-f0-9]{64}$/.test(saved.expected_hash)) {localPending.current = saved; setPending(saved);}}
    catch { /* No model dispatch occurs when a browser record cannot be read. */ }
  }, [storageKey]);
  useEffect(() => {
    let disposed = false, reading = false;
    async function load() {
      if (reading) return;
      reading = true;
      try {
        const result = await conversationRequest<{turns: NativeTurn[]}>('/drafts/' + draft.draft_id + '/turns');
        if (disposed) return;
        setTurns(result.turns); setSyncError('');
        if (localPending.current && result.turns.some(turn => turn.request.idempotency_key === localPending.current?.idempotency_key)) {
          localPending.current = null; setPending(null); try {localStorage.removeItem(storageKey);} catch {}
        }
        const applied = Math.max(0, ...result.turns.map(turn => turn.applied_version || 0));
        if (applied > latestApplied.current) {latestApplied.current = applied; applyCallback.current();}
      } catch (e) {if (!disposed) setSyncError(e instanceof Error ? e.message : '无法读取对话。');}
      finally {reading = false; if (!disposed) setLoading(false);}
    }
    void load(); const timer = setInterval(() => {void load();}, 2000);
    return () => {disposed = true; clearInterval(timer);};
  }, [draft.draft_id, refresh, storageKey]);
  useEffect(() => {activeCallback.current(loading || busy || !!pending || turns.some(turnActive));}, [loading, busy, pending, turns]);
  useEffect(() => () => {activeCallback.current(false);}, []);
  async function send(original?: NativeTurnRequest, suggested?: string) {
    const text = suggested ?? message.trim();
    if (lock.current || disabled || (!original && (!apiReady || !text)) || turns.some(turnActive)) return;
    lock.current = true; setBusy(true); setError('');
    const request = original || {expected_version: draft.version, expected_hash: draft.plan_hash, idempotency_key: crypto.randomUUID().replace(/-/g, ''), message: text};
    try {
      localStorage.setItem(storageKey, JSON.stringify(request)); localPending.current = request; setPending(request);
      const turn = await conversationRequest<NativeTurn>('/drafts/' + draft.draft_id + '/turns', request);
      setTurns(rows => [...rows.filter(row => row.turn_id !== turn.turn_id), turn]);
      localPending.current = null; setPending(null); localStorage.removeItem(storageKey); setMessage('');
      setRefresh(v => v + 1);
    } catch (e) {
      if ([403, 404, 409, 422].includes((e as {status?: number})?.status || 0)) {localPending.current = null; setPending(null); setMessage(request.message); try {localStorage.removeItem(storageKey);} catch {} applyCallback.current();}
      setError(e instanceof Error ? e.message : '发送结果未确认，请核对已有记录后重试原消息。');
    }
    finally {lock.current = false; setBusy(false);}
  }
  async function act(turn: NativeTurn, action: 'cancel' | 'apply', acceptRemovals = false) {
    if (lock.current || (action === 'apply' && disabled)) return;
    lock.current = true; setBusy(true); setError('');
    try {
      const updated = await conversationRequest<NativeTurn>('/turns/' + turn.turn_id + '/' + action, action === 'apply' ? {expected_version: draft.version, expected_hash: draft.plan_hash, ...(acceptRemovals ? {accept_constraint_removals: true} : {})} : {});
      setTurns(rows => rows.map(row => row.turn_id === turn.turn_id ? updated : row));
      if (updated.applied_version) applyCallback.current();
      setRefresh(v => v + 1);
    } catch (e) {setError(e instanceof Error ? e.message : '操作未完成。');}
    finally {lock.current = false; setBusy(false);}
  }
  const active = turns.some(turnActive);
  return <section aria-label="API 方案对话" className="flex min-w-0 flex-col border border-ink/20 bg-paper-hi md:sticky md:top-20 md:max-h-[calc(100dvh-180px)]">
    <header className="border-b border-ink/15 p-5"><h2 className="font-display text-xl">Agent 对话</h2><p className="mt-2 text-xs leading-relaxed text-ink/55">使用已配置 API · 确认后开始调研</p></header>
    <div className="max-h-[450px] min-h-40 flex-1 space-y-6 overflow-y-auto p-5" aria-live="polite">
      {loading ? <p role="status" className="text-sm text-ink/55">正在读取对话…</p> : !turns.length ? <p className="text-sm text-ink/55">说说研究对象、目的，或希望调整的提纲。</p> : turns.map(turn => <article key={turn.turn_id} className="space-y-4 border-b border-ink/10 pb-6 last:border-0">
        <div><p className="mb-2 text-[11px] text-ink/45">你</p><p className="whitespace-pre-wrap break-words text-sm leading-relaxed">{turn.request.message}</p></div>
        <div><p className="mb-2 text-[11px] text-ink/45">{turn.model || '模型'} · {turnStatuses[turn.status] || turn.status}</p>{turn.proposal?.reply && <p className="whitespace-pre-wrap break-words text-sm leading-relaxed text-ink/75">{turn.proposal.reply}</p>}{!!turn.proposal?.questions.length && <ul className="mt-3 list-disc space-y-2 pl-4 text-sm text-ink/75">{turn.proposal.questions.map((question, i) => <li key={i}>{question}</li>)}</ul>}
          {turn.status === 'failed' && <p className="text-sm text-rubric">{failureMessage(turn.error)}</p>}
          {turn.outcome_unknown && <p className="mt-2 text-xs text-ink/55">模型请求可能已发送，结果未确认。</p>}
          {failures[turn.status] && <p className="mt-3 text-xs leading-relaxed text-ink/60">{failures[turn.status]}</p>}
          {turn.applied_version && Object.keys(turn.proposal?.patch || {}).length > 0 && <p className="mt-3 text-xs text-ink/50">该回复的修改已保存到方案版本 {turn.applied_version}</p>}
          {turn.status === 'conflict' && turn.proposal && <details className="mt-4 text-xs"><summary className="cursor-pointer">核对建议修改</summary><div className="mt-3 space-y-3">{turn.proposal.patch.query !== undefined && <p>研究问题：{turn.proposal.patch.query}</p>}{turn.proposal.patch.purpose !== undefined && <p>目的：{turn.proposal.patch.purpose || '不另设目的'}</p>}{(turn.proposal.patch.outline || turn.proposal.patch.outline_tree) && <ResearchOutline outline={turn.proposal.patch.outline || []} tree={turn.proposal.patch.outline_tree} compact/>}{turn.proposal.patch.hard_conditions && <p>调整后的研究要求：{turn.proposal.patch.hard_conditions.join('；') || '无'}</p>}{turn.proposal.patch.exclusions && <p>调整后的排除项：{turn.proposal.patch.exclusions.join('；') || '无'}</p>}{removals(turn).length > 0 && <div className="border-l-2 border-rubric/30 pl-3"><p className="text-rubric">这项建议将删除：</p><ul className="mt-2 list-disc space-y-1 pl-4">{removals(turn).map((text, i) => <li key={i}>{text}</li>)}</ul></div>}<button type="button" disabled={busy || disabled} onClick={() => void act(turn, 'apply', removals(turn).length > 0)} className="border border-ink/25 px-3 py-2 disabled:opacity-40">{removals(turn).length > 0 ? '接受以上删除并应用建议' : '将建议应用到当前方案'}</button></div></details>}
          {turnActive(turn) && <button type="button" disabled={busy} onClick={() => void act(turn, 'cancel')} className="mt-3 text-xs text-rubric underline underline-offset-4 disabled:opacity-40">取消本次整理</button>}
        </div>
      </article>)}
    </div>
    <div className="border-t border-ink/15 p-5">{syncError && <p role="alert" className="mb-3 text-xs text-rubric">{syncError}</p>}{error && <p role="alert" className="mb-3 text-xs text-rubric">{error}</p>}{pending && <div className="mb-4 text-xs text-ink/65"><p>上次发送的结果尚未确认。重新发送会沿用同一请求。</p><details className="mt-2"><summary className="cursor-pointer">查看待确认原消息</summary><p className="mt-2 whitespace-pre-wrap break-words">{pending.message}</p></details><button type="button" disabled={busy || disabled || active} onClick={() => void send(pending)} className="mt-2 underline underline-offset-4 disabled:opacity-40">重试原消息</button></div>}
      {!!draft.plan.query.trim() && (!draft.plan.outline.length || draft.role_review_pending) && !draft.launch && !pending && !message.trim() &&
        <button type="button" className="mb-3 text-xs text-rubric underline underline-offset-4 disabled:opacity-40"
          disabled={busy || disabled || active || !apiReady}
          onClick={() => void send(undefined, draft.role_review_pending
            ? '请按当前角色复核提纲，保留我已确认的条目、范围和手选选项。'
            : '请按当前题目和角色拟一版提纲。只有会影响方向的歧义才先问我。')}>
          {draft.role_review_pending ? '按当前角色整理提纲' : '拟定提纲'}
        </button>}
      <form onSubmit={event => {event.preventDefault(); void send();}}><label className="sr-only" htmlFor="native-conversation-message">研究要求或调整</label><textarea id="native-conversation-message" className="min-h-28 w-full resize-y border border-ink/25 bg-paper px-3 py-2 text-sm outline-none focus:border-rubric disabled:opacity-50" maxLength={8000} value={message} onChange={event => setMessage(event.target.value)} disabled={busy || active || !!pending} placeholder="想重点了解什么？"/><div className="mt-3 flex items-center justify-between gap-3"><p className="text-[11px] text-ink/50">{disabled ? '请先保存并核对当前方案' : !apiReady ? '需要可用的本机 API 配置' : active ? '正在整理，稍后可继续' : '手动选项优先保留'}</p><button type="submit" className="gr-btn disabled:opacity-40" disabled={busy || disabled || active || !!pending || !apiReady || !message.trim()}>{busy ? '正在提交…' : '发送'}</button></div></form>
    </div>
  </section>;
}

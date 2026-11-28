/** Browser side of the host-scoped relay. Credentials stay in this tab only. */
export type RelayPhase = 'unpaired' | 'pairing' | 'connected' | 'disconnected';
export type RelayResult = {request_id: string; status: 'queued' | 'dispatching' | 'received' | 'failed' | 'unknown' | 'expired'; error?: string};
export type RelayReference = {draft_id: string; version: number; expected_hash: string};
export type RelaySnapshot = {phase: RelayPhase; notice: string; revision: number};
type Credentials = {sender_token: string; expires_at: number};
const credentialKey = 'agent-researcher:relay:sender';
const attemptsKey = 'agent-researcher:relay:attempts';
const hex32 = /^[a-f0-9]{32}$/, hex64 = /^[a-f0-9]{64}$/;
const statuses = ['queued', 'dispatching', 'received', 'failed', 'unknown', 'expired'];
const initial: RelaySnapshot = {phase: 'unpaired', notice: '', revision: 0};
let snapshot = initial, credentials: Credentials | null = null, bootstrap: Promise<void> | null = null;
let attempts: Record<string, RelayResult> = {}, statusPending = false;
const listeners = new Set<() => void>();
export const relayServerSnapshot = () => initial;
export const relaySnapshot = () => snapshot;
export function subscribeRelay(listener: () => void) {listeners.add(listener); return () => {listeners.delete(listener);};}
function publish(patch: Partial<RelaySnapshot> = {}) {snapshot = {...snapshot, ...patch, revision: snapshot.revision + 1}; listeners.forEach(fn => fn());}
const keyOf = (ref: RelayReference) => `${ref.draft_id}:${ref.version}:${ref.expected_hash}`;
export const relayAttempt = (ref: RelayReference) => attempts[keyOf(ref)];
export function retryRelayDraft(ref: RelayReference) {
  const prior = relayAttempt(ref);
  if (prior && !['failed', 'expired'].includes(prior.status)) return;
  delete attempts[keyOf(ref)];
  try {sessionStorage.setItem(attemptsKey, JSON.stringify(attempts));} catch {}
  publish();
}
function remember(ref: RelayReference, result: RelayResult, requireStorage = false) {
  attempts = {...attempts, [keyOf(ref)]: result};
  try {sessionStorage.setItem(attemptsKey, JSON.stringify(attempts));} catch {
    if (requireStorage) {
      delete attempts[keyOf(ref)];
      throw new RelayError('storage_unavailable');
    }
  }
  publish();
}
function clearCredentials() {credentials = null; try {sessionStorage.removeItem(credentialKey);} catch {}}
const issues: Record<string, string> = {
  relay_disconnected: '当前会话连接已断开，请从 Codex 的连接卡重新打开主页。',
  draft_changed: '方案已变更，请等待最新方案同步后再发送。',
  request_conflict: '发送记录不一致，请查看当前会话，勿重复发送。',
  queue_busy: '上一条方案仍在发送，请稍后再试。',
  invalid_sender: '当前会话连接已过期，请从 Codex 的连接卡重新打开主页。',
  invalid_pair_code: '连接链接已失效，请从 Codex 的连接卡重新打开主页。',
  storage_unavailable: '此标签页无法保存发送记录，方案尚未发送。请检查浏览器存储后重试。',
};
class RelayError extends Error {constructor(public code: string, public httpStatus?: number) {super(issues[code] || '连接请求未完成，请检查当前 Codex 会话。');}}
async function request(path: 'exchange' | 'status' | 'enqueue' | 'result', body: unknown): Promise<any> {
  const response = await fetch('/api/local/api/native/relay/' + path, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body), cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(8000)});
  const value = await response.json();
  if (!response.ok) throw new RelayError(typeof value?.detail === 'string' ? value.detail : 'request_failed', response.status);
  return value;
}
function resultOf(value: any, requestId: string): RelayResult {
  if (!value || value.request_id !== requestId || !statuses.includes(value.status)) throw new RelayError('invalid_result');
  return {request_id: requestId, status: value.status, ...(typeof value.error === 'string' ? {error: value.error} : {})};
}
export async function refreshRelay() {
  if (!credentials || statusPending) return;
  if (credentials.expires_at <= Date.now()) {clearCredentials(); publish({phase: 'disconnected', notice: issues.invalid_sender}); return;}
  const current = credentials;
  statusPending = true;
  try {
    const value = await request('status', {sender_token: current.sender_token});
    if (credentials !== current) return;
    if (typeof value.connected !== 'boolean' || typeof value.expires_in !== 'number') throw new RelayError('invalid_result');
    if (value.expires_in <= 0) {clearCredentials(); publish({phase: 'disconnected', notice: issues.invalid_sender}); return;}
    publish({phase: value.connected ? 'connected' : 'disconnected', notice: value.connected ? '' : issues.relay_disconnected});
  } catch (error) {
    if (credentials !== current) return;
    if (error instanceof RelayError && error.code === 'invalid_sender') clearCredentials();
    publish({phase: 'disconnected', notice: error instanceof RelayError ? error.message : issues.relay_disconnected});
  } finally {statusPending = false;}
}
export function initializeRelay(): Promise<void> {
  if (bootstrap) return bootstrap;
  // Remove the single-use code before making requests, rendering errors or navigation.
  const fragment = new URLSearchParams(window.location.hash.slice(1));
  const code = fragment.get('research_pair');
  if (code !== null) {
    fragment.delete('research_pair');
    const rest = fragment.toString();
    window.history.replaceState(window.history.state, '', window.location.pathname + window.location.search + (rest ? '#' + rest : ''));
  }
  bootstrap = (async () => {
    try {
      const raw = sessionStorage.getItem(attemptsKey);
      if (raw) {
        const saved = JSON.parse(raw);
        for (const [key, value] of Object.entries(saved || {})) {
          if (!/^[a-f0-9]{32}:\d+:[a-f0-9]{64}$/.test(key) || !value || typeof value !== 'object') continue;
          const row = value as RelayResult;
          if (hex32.test(row.request_id) && statuses.includes(row.status)) attempts[key] = {...row, status: ['queued', 'dispatching'].includes(row.status) ? 'unknown' : row.status};
        }
      }
      if (code !== null) {
        clearCredentials();
        publish({phase: 'pairing', notice: '正在连接当前 Codex 会话…'});
        if (!hex64.test(code)) throw new RelayError('invalid_pair_code');
        const paired = await request('exchange', {code});
        if (!hex64.test(paired?.sender_token || '') || !Number.isFinite(paired.expires_in) || paired.expires_in <= 0) throw new RelayError('invalid_pair_code');
        credentials = {sender_token: paired.sender_token, expires_at: Date.now() + paired.expires_in * 1000};
        sessionStorage.setItem(credentialKey, JSON.stringify(credentials));
      } else {
        const raw = sessionStorage.getItem(credentialKey), saved = raw ? JSON.parse(raw) : null;
        if (saved && hex64.test(saved.sender_token) && Number.isFinite(saved.expires_at) && saved.expires_at > Date.now()) credentials = saved;
      }
      if (credentials) await refreshRelay();
      else publish({phase: 'unpaired'});
    } catch (error) {
      clearCredentials();
      publish({phase: 'disconnected', notice: error instanceof RelayError ? error.message : '未能连接当前会话，请从 Codex 的连接卡重新打开主页。'});
    }
  })();
  return bootstrap;
}
export function relayResultLabel(result: RelayResult) {
  if (result.status === 'received') return '已发送到当前 Codex 会话';
  if (result.status === 'queued' || result.status === 'dispatching') return '正在发送…';
  if (result.status === 'unknown') return '发送结果未知，请检查当前会话；不会自动重发。';
  if (result.status === 'expired') return '连接中断，方案未发送。请重新连接后再试。';
  return issues[result.error || ''] || '方案未发送，请检查当前会话连接。';
}
export async function sendRelayDraft(ref: RelayReference): Promise<RelayResult> {
  const prior = relayAttempt(ref);
  if (prior) return prior;
  if (!hex32.test(ref.draft_id) || !Number.isSafeInteger(ref.version) || ref.version < 1 || !hex64.test(ref.expected_hash)) throw new RelayError('invalid_reference');
  if (!credentials || credentials.expires_at <= Date.now() || snapshot.phase !== 'connected') throw new RelayError('relay_disconnected');
  const sender = credentials.sender_token, requestId = crypto.randomUUID().replace(/-/g, '');
  let result: RelayResult = {request_id: requestId, status: 'queued'};
  // Persist before POST; an uncertain response must never create another request.
  remember(ref, result, true);
  try {result = resultOf(await request('enqueue', {sender_token: sender, request_id: requestId, ...ref}), requestId);}
  catch (error) {
    if (error instanceof RelayError && [403,409,422,429].includes(error.httpStatus || 0)) {result = {request_id: requestId, status: 'failed', error: error.code}; remember(ref, result); return result;}
    // A transport failure may follow successful enqueue. Only read the original id.
  }
  remember(ref, result);
  const deadline = Date.now() + 35000;
  while (['queued', 'dispatching'].includes(result.status) && Date.now() < deadline) {
    await new Promise(resolve => setTimeout(resolve, 1000));
    try {result = resultOf(await request('result', {sender_token: sender, request_id: requestId}), requestId); remember(ref, result);}
    catch { /* No retry of enqueue or delivery. Continue read-only receipt checks. */ }
  }
  if (['queued', 'dispatching'].includes(result.status)) {result = {request_id: requestId, status: 'unknown'}; remember(ref, result);}
  return result;
}

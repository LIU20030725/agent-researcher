import type {HostAppState, HostDraftState, ResearchHostApp, SavedDraftReference} from '../lib/research/hostApp';
import {setRoute} from './router';

type RpcResponse = {id?: string; jsonrpc?: string; result?: any; error?: unknown; method?: string; params?: any};
function toolValue(response: any) {
  if (response?.isError) throw new Error('本地服务请求未完成，请检查连接后重试。');
  if (response?.structuredContent) return response.structuredContent;
  for (const item of response?.content || []) {
    if (item.type === 'text') {try {return JSON.parse(item.text);} catch {}}
  }
  throw new Error('本地服务返回了无法读取的内容。');
}
const hex32 = /^[a-f0-9]{32}$/;
const hex64 = /^[a-f0-9]{64}$/;

/** One host connection owns the whole project navigation and its send receipts. */
export class ResearchAppBridge implements ResearchHostApp {
  private state: HostAppState = {connected: false, notice: '正在连接当前 Codex 会话…'};
  private listeners = new Set<() => void>();
  private pending = new Map<string, {resolve: (value: any) => void; reject: (error: Error) => void; timer: ReturnType<typeof setTimeout>}>();
  private hostOrigin: string | null = null;
  private draftState: HostDraftState | null = null;
  private attempts = new Map<string, 'sending' | 'received' | 'unknown' | 'failed'>();
  private initialized = false;
  snapshot = () => this.state;
  subscribe = (listener: () => void) => {this.listeners.add(listener); return () => {this.listeners.delete(listener);};};
  private publish(patch: Partial<HostAppState>) {
    this.state = {...this.state, ...patch};
    for (const listener of this.listeners) listener();
  }
  private notify(method: string, params: unknown) {
    window.parent.postMessage({jsonrpc: '2.0', method, params}, this.hostOrigin && this.hostOrigin !== 'null' ? this.hostOrigin : '*');
  }
  private rpc(method: string, params: unknown, timeout = 15000): Promise<any> {
    return new Promise((resolve, reject) => {
      const id = crypto.randomUUID();
      const timer = setTimeout(() => {this.pending.delete(id); reject(new Error('连接请求超时，请检查当前会话。'));}, timeout);
      this.pending.set(id, {resolve, reject, timer});
      window.parent.postMessage({jsonrpc: '2.0', id, method, params}, this.hostOrigin && this.hostOrigin !== 'null' ? this.hostOrigin : '*');
    });
  }
  private receive = (event: MessageEvent<RpcResponse>) => {
    if (event.source !== window.parent || !event.data || event.data.jsonrpc !== '2.0') return;
    if (this.hostOrigin !== null && event.origin !== this.hostOrigin) return;
    const data = event.data;
    if (data.id && this.pending.has(data.id)) {
      const pending = this.pending.get(data.id)!;
      this.pending.delete(data.id); clearTimeout(pending.timer);
      if (data.error) pending.reject(new Error('Codex 未接受本次请求。'));
      else pending.resolve({value: data.result, origin: event.origin});
      return;
    }
    if (this.initialized && data.method === 'ui/notifications/tool-result') {
      try {
        const result = toolValue(data.params);
        if (typeof result.route === 'string') this.navigate(result.route);
        else if (result.home) this.navigate('/native/projects');
        else if (hex32.test(result.draft_id || '')) this.navigate('/native/drafts/' + result.draft_id);
      } catch (error) {this.publish({notice: error instanceof Error ? error.message : '未能读取打开的项目。'});}
    }
    if (data.method === 'ui/resource-teardown') {
      this.publish({connected: false, notice: '当前会话连接已关闭，请重新打开插件。'});
      for (const pending of this.pending.values()) {
        clearTimeout(pending.timer);
        pending.reject(new Error('当前会话连接已关闭。'));
      }
      this.pending.clear();
      if (data.id) window.parent.postMessage({jsonrpc: '2.0', id: data.id, result: {}}, event.origin === 'null' ? '*' : event.origin);
    }
  };
  async connect() {
    window.addEventListener('message', this.receive);
    if (window.parent === window) {this.publish({notice: '请从 Codex 插件打开研究项目。'}); return;}
    try {
      const {value, origin} = await this.rpc('ui/initialize', {appInfo: {name: 'Agent Researcher', version: '0.3.0'}, appCapabilities: {availableDisplayModes: ['inline', 'fullscreen']}, protocolVersion: '2026-01-26'});
      if (!value?.hostCapabilities || !value.hostInfo || typeof value.protocolVersion !== 'string') throw new Error('当前宿主未建立插件连接。');
      this.hostOrigin = origin;
      if (!value.hostCapabilities.serverTools || !value.hostCapabilities.message?.text || typeof value.hostCapabilities.message.text !== 'object' || Array.isArray(value.hostCapabilities.message.text)) throw new Error('当前宿主未提供方案发送能力。');
      this.initialized = true;
      this.publish({connected: true, notice: ''});
      this.notify('ui/notifications/initialized', {});
    } catch (error) {this.publish({connected: false, notice: error instanceof Error ? error.message : '未能连接当前会话。'});}
  }
  navigate = (href: string) => {setRoute(href); this.draftState = null;};
  setDraftState = (state: HostDraftState | null) => {this.draftState = state;};
  async openExternal(href: string) {
    const url = new URL(href);
    if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password) throw new Error('来源链接无效。');
    const reply = await this.rpc('ui/open-link', {url: url.href});
    if (reply.value?.isError) throw new Error('Codex 未能打开来源链接。');
  }
  async request(input: string, init?: RequestInit): Promise<Response> {
    if (!this.state.connected) throw new Error(this.state.notice || '当前会话未连接。');
    const url = new URL(input, 'https://research.invalid');
    if (url.origin !== 'https://research.invalid' || !url.pathname.startsWith('/api/local/')) throw new Error('此资源地址无法通过研究插件读取。');
    const method = init?.method || 'GET';
    if (method !== 'GET' && method !== 'POST') throw new Error('不支持此请求方法。');
    if (init?.signal?.aborted) throw new DOMException('请求已取消。', 'AbortError');
    let body;
    if (init?.body !== undefined) {
      if (typeof init.body !== 'string') throw new Error('插件请求仅支持 JSON 内容。');
      body = JSON.parse(init.body);
    }
    const path = url.pathname.slice('/api/local'.length) + url.search;
    const argumentsForTool = method === 'GET' ? {path} : {method, path, ...(body === undefined ? {} : {body})};
    const reply = await this.rpc('tools/call', {name: method === 'GET' ? 'research_ui_read' : 'research_ui_request', arguments: argumentsForTool}, url.pathname.endsWith('/pdf') ? 100000 : 20000);
    const result = toolValue(reply.value);
    if (!Number.isInteger(result.status) || typeof result.content_type !== 'string') throw new Error('研究服务响应不完整。');
    let payload: BodyInit | null;
    if (result.encoding === 'base64') {
      const decoded = atob(result.body);
      const bytes = new Uint8Array(decoded.length);
      for (let index = 0; index < decoded.length; index++) bytes[index] = decoded.charCodeAt(index);
      payload = bytes;
    } else payload = result.content_type.includes('application/json') ? JSON.stringify(result.body) : String(result.body ?? '');
    return new Response(payload, {status: result.status, headers: {'Content-Type': result.content_type}});
  }
  private current(reference: SavedDraftReference) {
    const draft = this.draftState;
    return this.state.connected && draft?.available === true && draft.draft_id === reference.draft_id && draft.version === reference.version && draft.expected_hash === reference.expected_hash;
  }
  async sendDraft(reference: SavedDraftReference) {
    if (!hex32.test(reference.draft_id) || !hex64.test(reference.expected_hash) || !Number.isSafeInteger(reference.version) || reference.version < 1) throw new Error('研究方案版本无效。');
    if (!this.current(reference)) throw new Error('请等待当前方案保存后再发送。');
    const key = reference.draft_id + ':' + reference.version + ':' + reference.expected_hash;
    const prior = this.attempts.get(key);
    if (prior) throw new Error(prior === 'received' ? '此版本方案已发送到当前会话。' : prior === 'sending' ? '方案正在发送。' : '上次发送结果待核对，请先查看当前会话。');
    this.attempts.set(key, 'sending');
    let dispatched = false;
    try {
      const reply = await this.rpc('tools/call', {name: 'prepare_research_handoff', arguments: {draft_id: reference.draft_id, version: reference.version, expected_hash: reference.expected_hash}});
      const saved = toolValue(reply.value);
      if (!this.current(reference) || saved.draft_id !== reference.draft_id || saved.version !== reference.version || saved.hash !== reference.expected_hash || typeof saved.message !== 'string') throw new Error('方案已变更，请确认最新保存版本后再发送。');
      dispatched = true;
      const response = await this.rpc('ui/message', {role: 'user', content: [{type: 'text', text: saved.message}]});
      if (!response.value || typeof response.value !== 'object' || response.value.isError) throw new Error('Codex 未接受方案，请检查当前会话。');
      this.attempts.set(key, 'received');
    } catch (error) {
      if (dispatched) this.attempts.set(key, 'unknown');
      else this.attempts.delete(key);
      throw error;
    }
  }
}

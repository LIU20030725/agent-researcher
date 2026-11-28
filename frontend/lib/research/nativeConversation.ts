import {researchFetch} from '@/lib/research/hostApp';
import type {NativeDraftPlan} from './nativeDraft';
export type NativeTurnRequest = {expected_version: number; expected_hash: string; idempotency_key: string; message: string};
export type NativeTurn = {
  turn_id: string; draft_id: string; request: NativeTurnRequest;
  status: 'queued' | 'running' | 'completed' | 'conflict' | 'failed' | 'cancelled' | 'interrupted';
  created_at: string; updated_at: string; model: string | null; events: Record<string, unknown>[];
  proposal: null | {reply: string; questions: string[]; patch: Partial<NativeDraftPlan>};
  applied_version: number | null; error: string | null; outcome_unknown?: boolean;
  removed_constraints?: {hard_conditions: string[]; exclusions: string[]};
};
export const turnStatuses: Record<string, string> = {queued: '等待处理', running: '正在整理方案', completed: '已保存到方案', conflict: '建议待核对', failed: '未能完成', cancelled: '已取消', interrupted: '处理已中断'};
export const turnActive = (turn: NativeTurn) => turn.status === 'queued' || turn.status === 'running';
export async function conversationRequest<T>(path: string, body?: unknown): Promise<T> {
  const response = await researchFetch('/api/local/api/native' + path, {
    method: body === undefined ? 'GET' : 'POST', headers: {'Content-Type': 'application/json'},
    body: body === undefined ? undefined : JSON.stringify(body), cache: 'no-store',
  });
  if (!response.ok) throw Object.assign(new Error(response.status === 409 ? '方案已变更，或建议涉及手动保留的选项。请先核对当前方案。' : response.status === 422 ? '请检查消息和当前方案是否完整。' : response.status === 403 ? '当前预览不允许写入，请检查服务配置。' : '请求未完成，请检查研究服务和 API 配置。'), {status: response.status});
  return response.json();
}

import {researchFetch} from '@/lib/research/hostApp';
import type {NativeDraft} from './nativeDraft';
export type ResearchVersion = {
  version: number; plan_id: string; draft_id: string | null; draft_version: number | null;
  task_id: string | null; status: string; has_report: boolean; created_at: string;
};
export type ResearchTaskVersion = ResearchVersion & {task_id: string};
export type ResearchNode = {
  node_id: string; title: string; parent_id: string | null; root_id: string; category_id: string | null;
  storage_dir?: string | null;
  storage_export?: {status:string;saved_count:number;failed_count:number;updated_at?:string;error?:string|null} | null;
  favorite: boolean; created_at: string; updated_at: string; last_opened_at: string | null;
  path: {node_id: string; title: string}[]; latest_readable: ResearchTaskVersion | null;
  inflight: ResearchTaskVersion[]; view_path: string;
  latest_task?: ResearchTaskVersion | null;
  pending_draft?: {draft_id: string; version: number; created_at: string; updated_at: string} | null;
};
export type ResearchCategory = {category_id: string; title: string; root_count: number};
export type ResearchLibrary = {categories: ResearchCategory[]; nodes: ResearchNode[]};
export type ResearchNodeDetail = {node: ResearchNode; children: ResearchNode[]; versions: ResearchVersion[]; drafts: NativeDraft[]};
export const researchStatuses: Record<string, string> = {not_started: '确认待恢复', queued: '等待开始', running: '正在研究', pausing: '正在暂停', paused: '已暂停', completed: '已完成', failed: '未完成', cancelled: '已停止', interrupted: '执行中断'};
export const nodeHref = (node: Pick<ResearchNode, 'root_id' | 'node_id'>) => '/native/projects/' + node.root_id + '?node_id=' + node.node_id;
export const taskHref = (taskId: string, node: Pick<ResearchNode, 'root_id' | 'node_id'>) => '/native?task_id=' + taskId + '&root_id=' + node.root_id + '&node_id=' + node.node_id;
export const draftHref = (draftId: string, node: Pick<ResearchNode, 'root_id' | 'node_id'>) => '/native/drafts/' + draftId + '?root_id=' + node.root_id + '&node_id=' + node.node_id;

export async function projectRequest<T>(path: string, body?: unknown): Promise<T> {
  const response = await researchFetch('/api/local/api/native' + path, {
    method: body === undefined ? 'GET' : 'POST', headers: {'Content-Type': 'application/json'},
    body: body === undefined ? undefined : JSON.stringify(body), cache: 'no-store',
  });
  if (!response.ok) {
    const text = response.status === 409 ? '当前记录与操作冲突，请刷新后核对。' : response.status === 422 ? '未保存，请检查研究问题和所选记录。' : response.status === 403 ? '当前预览不允许写入，请检查所连接服务的配置。' : response.status === 404 ? '没有找到这条研究记录。' : '研究服务暂时不可用，请稍后重试。';
    throw Object.assign(new Error(text), {status: response.status});
  }
  return response.json();
}

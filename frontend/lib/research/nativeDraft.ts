import {researchFetch} from '@/lib/research/hostApp';
export type NativeOutlineItem = {title: string; children: NativeOutlineItem[]};
export type ResearchRole = 'general' | 'rd' | 'procurement' | 'product' | 'market' | 'patent';
export type ResearchRoleOption = {id: ResearchRole; label: string; focus: string[]};
export type RolePlatform = {id: string; label: string; reason: string; action?: string};
export type RolePlanning = {recommendations: RolePlatform[]; preparation: RolePlatform[]; gaps: string[]; stale?: boolean};
export type ContinuationRetrieval = {mode: 'reuse_first'; source_urls: string[]; supplemental_queries: {platform: string; query: string}[]};
export type RolePreviewRequest = {
  expected_version: number; expected_hash: string; research_role: ResearchRole;
  role_focus?: string[] | null; restore_recommendations?: boolean;
};
type RoleDifference<T> = {before: T[]; after: T[]; added: string[]; removed: string[]};
export type RolePreview = RolePreviewRequest & RolePlanning & {
  preview_hash: string; already_confirmed: boolean; explicit_empty: boolean; sources_locked?: boolean;
  outline: RoleDifference<NativeOutlineItem>; platforms: RoleDifference<string>;
};
export type NativeDraftPlan = {
  query: string; purpose: string; outline: string[]; sources: string[];
  research_role?: ResearchRole;
  role_focus?: string[];
  source_domains?: Record<string, string[]> | null;
  outline_tree?: NativeOutlineItem[] | null;
  report_type: string; language: string; max_results: number;
  region: string; date_from: string | null; date_to: string | null;
  hard_conditions: string[]; exclusions: string[];
};
export type NativeDraft = {
  draft_id: string; version: number; plan: NativeDraftPlan; plan_hash: string;
  manual_fields: string[]; ready: boolean; missing_fields: string[];
  role_planning?: RolePlanning;
  role_source_preferences?: {added: string[]; removed: string[]; explicit_empty: boolean};
  created_at: string; updated_at: string; view_path: string;
  provided_materials?: {import_id:string;platform:string;title:string;publication_number:string;source_url:string;read_depth:string;usable_body:boolean;html_sha256:string;extracted_sha256:string;created_at:string;online_verified:false}[];
  node?: {node_id: string; root_id: string; title: string; path: {node_id: string; title: string}[]; view_path: string} | null;
  context?: {kind: 'summary' | 'inherited' | 'continuation'; inputs: {node_id: string | null; node_version: number | null; task_id: string; plan_id: string; status: string; source_count: number; eligible_source_count?: number}[]} | null;
  context_hash?: string;
  continuation?: {previous_task_id: string; previous_status: string; reused_source_count: number; unknown_requests_replayed: false; provider: 'codex' | 'api'; model: string; retrieval?: ContinuationRetrieval} | null;
  launch: null | {plan_id: string; task_id: string | null; status: string; request: {
    expected_version: number; expected_hash: string; idempotency_key: string;
    provider: 'codex' | 'api'; model: string; confirmed: true;
  }};
};
export type DraftOptions = Pick<NativeDraftPlan, 'sources' | 'source_domains' | 'report_type' | 'region' | 'date_from' | 'date_to'>;
export const nativeModes: Record<string, string> = {research_report: '标准', detailed_report: '详细', deep: '深入'};
export const nativeIdPattern = /^[a-f0-9]{32}$/;
export class DraftRequestError extends Error {
  constructor(public status: number, message: string) {super(message);}
}
export async function draftRequest<T>(path: string, body?: unknown): Promise<T> {
  const response = await researchFetch('/api/local/api/native/drafts' + path, {
    method: body === undefined ? 'GET' : 'POST', headers: {'Content-Type': 'application/json'},
    body: body === undefined ? undefined : JSON.stringify(body), cache: 'no-store',
  });
  if (!response.ok) throw new DraftRequestError(response.status,
    response.status === 409 ? '方案已更新，或当前版本已确认。请载入最新方案后核对。' :
    response.status === 422 ? '选项未保存，请检查日期范围、资料来源和域名（仅填写域名，不含网址路径）。' :
    response.status === 403 ? '当前预览不允许保存，请检查所连接服务的写入配置。' :
    response.status === 404 ? '未找到草稿，请检查链接和所连接的服务。' : '暂时无法连接研究服务，请稍后重试。');
  return response.json();
}

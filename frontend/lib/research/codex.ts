import {api} from './local';

export type CodexModel = {id: string; display_name?: string};
export type CodexStatus = {
  available: boolean;
  authenticated: boolean;
  auth_mode: string | null;
  models: CodexModel[];
  status: string;
  error?: unknown;
  report_enabled?: boolean;
  report_disabled_reason?: string;
};

/** A ready connection is distinct from a successful model run or remaining quota. */
export function codexReady(status?: CodexStatus): boolean {
  return Boolean(status?.available && status.authenticated && status.auth_mode === 'chatgpt' && status.models.length);
}

export function codexStatusText(status?: CodexStatus): string {
  if (!status) return '尚未检查';
  if (!status.available) return '本机 Codex 不可用';
  if (!status.authenticated) return '需要在本机登录 Codex';
  if (status.auth_mode !== 'chatgpt') return '当前登录方式不可用，请使用 ChatGPT 登录';
  if (!status.models.length) return '已登录，暂未取得可用模型';
  return '已连接本机 Codex（ChatGPT 登录）';
}

export const codexRunText = (status?: string) => ({
  reserved: '已预留 Codex 回合，等待启动', queued: '等待 Codex', running: 'Codex 正在生成报告', success: 'Codex 报告已生成',
  completed: 'Codex 报告已生成', failed: 'Codex 报告生成失败', cancelled: 'Codex 已取消',
  canceled: 'Codex 已取消', interrupted: 'Codex 执行已中断', timeout: 'Codex 执行超时',
  quota_exhausted: 'Codex 额度不足，已停止', rate_limited: 'Codex 受到用量限制，已停止',
}[status || ''] || 'Codex 执行状态未知');

export async function readCodexStatus(): Promise<CodexStatus> {
  const value = await api('/api/codex/status');
  if (typeof value?.available !== 'boolean' || typeof value?.authenticated !== 'boolean' || !Array.isArray(value?.models)) {
    throw new Error('后端返回的 Codex 连接信息不完整，请更新后端后重试。');
  }
  return {...value, models: value.models.filter((m: CodexModel) => typeof m?.id === 'string' && m.id.length > 0)};
}

export function codexReportRequest(model: string, revision: number) {
  if (!model || !Number.isInteger(revision) || revision < 1) throw new Error('请先选择可用模型并刷新任务版本。');
  return {model, expected_revision: revision, max_turns: 1};
}

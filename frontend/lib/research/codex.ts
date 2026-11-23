import {api} from './local';

export type CodexModel = {id: string; display_name?: string};
export type CodexStatus = {
  available: boolean;
  authenticated: boolean;
  auth_mode: string | null;
  models: CodexModel[];
  status: string;
  error?: unknown;
  research_enabled?: boolean;
  research_max_turns?: number[];
  research_disabled_reason?: string;
  report_enabled?: boolean;
  report_disabled_reason?: string;
};

/** A ready connection is distinct from a successful model run or remaining quota. */
export function codexReady(status?: CodexStatus): boolean {
  return Boolean(status?.available && status.authenticated && status.auth_mode === 'chatgpt' && status.models.length);
}

export function codexStatusText(status?: CodexStatus): string {
  if (!status) return '尚未检查';
  const problem = codexErrorText(status.error ?? status.report_disabled_reason);
  if (problem) return problem;
  if (!status.available) return '本机 Codex 不可用';
  if (!status.authenticated) return '需要在本机登录 Codex';
  if (status.auth_mode !== 'chatgpt') return '当前登录方式不可用，请使用 ChatGPT 登录';
  if (!status.models.length) return '已登录，暂未取得可用模型';
  return '已连接本机 Codex（ChatGPT 登录）';
}

/** Translate only exact protocol codes; retain arbitrary diagnostics separately. */
export function codexErrorText(error: unknown): string | undefined {
  if (typeof error !== 'string') return undefined;
  return ({
    idempotency_conflict: '此任务标识对应不同的请求，请重新打开调研入口后确认。',
    invalid_codex_plan: 'Codex 返回的检索计划不符合平台要求，本次已停止；请查看规划记录后重试。',
    invalid_codex_review: 'Codex 返回的资料审阅结果无效，本次已停止，已有资料仍保留。',
    source_budget_required: '来源请求预算为 0，仅保存任务，没有启动模型或来源调研。',
    saved_evidence_required: '未取得可综合的正文证据，本次未生成报告。请检查各平台结果及预算。',
    missing_inline_citations: '报告引用校验未通过：正文缺少对应引用，原报告已保留。请修正生成结果后明确重试；不会自动重试。',
    unknown_inline_citation: '报告引用校验未通过：正文包含未知引用，原报告已保留。请核对证据后明确重试；不会自动重试。',
    invalid_citations: '报告引用校验未通过：引用信息无效，原报告已保留。请核对证据后明确重试；不会自动重试。',
    invalid_report: '报告引用校验未通过：生成的报告格式或内容无效，原报告已保留。请修正生成结果后明确重试；不会自动重试。',
    codex_quota_exhausted: 'Codex 额度不足，本次已停止。请检查账号用量，额度恢复后再明确重试；不会自动切换付费 API。',
    codex_timeout: 'Codex 执行超时，本次已停止。请检查本机连接后再明确重试；不会自动重试或切换付费 API。',
    codex_version_unverified: '本机 Codex 版本尚未验证，报告生成已禁用。请完成版本兼容性验证后再检查连接。',
    tool_isolation_not_verified: 'Codex 工具隔离尚未验证，报告生成已禁用。请完成隔离验证后再检查连接。',
    codex_tools_not_isolated: 'Codex 工具隔离未通过，本次已停止。请修复隔离配置后再检查连接。',
    codex_config_unverified: 'Codex 配置尚未验证，报告生成已禁用。请完成配置验证后再检查连接。',
    chatgpt_login_required: '请在本机 Codex 使用 ChatGPT 登录后再检查连接；不会改用 API 密钥计费。',
    codex_not_installed: '未找到本机 Codex。请安装 Codex 并完成 ChatGPT 登录后再检查连接。',
    codex_model_unavailable: '所选 Codex 模型当前不可用。请重新检查连接并选择账号可用的模型。',
    codex_connection_failed: '无法连接本机 Codex。请检查本机 Codex 是否可运行，再检查连接。',
    codex_disconnected: '本机 Codex 连接中断，本次未完成。请检查连接后再明确重试。',
  } as Record<string, string>)[error];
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

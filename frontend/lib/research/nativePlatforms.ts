import {researchFetch} from '@/lib/research/hostApp';
import {useEffect, useState} from 'react';
import {registerNativePlatformLabels} from './nativePresentation';
export type NativePlatform = {
  id: string; label: string; category: string; route: string; state: string;
  access_mode?: string;
  explicit_domains_required?: boolean; domain_example?: string;
  configuration_state?: string; authorization_state?: string; manual_import_implemented?: boolean;
  capability_states?: Record<string, {state: string; reason?: string}>; checked_at?: string | null;
  check_state?: string; network_state?: string; configuration_reason?: string | null;
  implemented: boolean; verified: boolean; content_scope: string; capabilities: Record<string, unknown>; note: string;
};
export type NativePlatformInventory = {platforms: NativePlatform[]; checked_at: string; network_checked: boolean};
export const nativePlatformsChangedEvent = 'native-platforms-changed';
export const platformStateLabel = (state: string) => ({ready_unverified: '已接入，连通待验证', not_implemented: '尚未接入', unconfigured: '未配置', rate_limited: '当前限流', login_required: '需要登录或授权', unavailable: '暂不可用', blocked: '访问受限', quota_exhausted: '免费额度用尽'}[state] || '状态待确认');
export function platformPlanReadiness(platform: NativePlatform | undefined, domains: string[] = []) {
  if (!platform) return '接入状态未记录';
  if (platform.explicit_domains_required && platform.state === 'unconfigured') {
    return domains.length ? '已指定域名，连通待验证' : '待填写官网域名';
  }
  if (platform.manual_import_implemented && platform.state === 'unconfigured') return '可手动导入公开页面';
  if (platform.authorization_state === 'expired') return '授权已过期';
  if (platform.authorization_state === 'waiting_user') return '等待用户完成授权';
  if (platform.configuration_state === 'disabled') return '已断开';
  if (platform.check_state === 'checking') return '正在检测，执行状态待确认';
  const search = platform.capability_states?.search;
  if (platform.id === 'douyin' && platform.access_mode === 'browser_search') {
    if (platform.state === 'unconfigured') return '网页自动搜索需要本机 OpenCLI';
    if (platform.state === 'login_required') return '请在已连接的浏览器登录抖音';
    if (platform.capability_states?.search?.reason === 'browser_bridge_unavailable') return '请连接 OpenCLI 浏览器扩展';
    if (platform.capability_states?.search?.reason === 'browser_tab_unavailable') return '浏览器搜索页无法接管';
    if (platform.capability_states?.search?.reason === 'browser_results_unavailable') return '抖音搜索页未加载视频卡片';
    return platform.verified ? '网页自动搜索样本已通过' : '网页自动搜索待检测';
  }
  if (platform.state === 'ready_unverified' && search?.state === 'limited') {
    return platform.authorization_state === 'authorized' ? '授权已通过，搜索样本受限' : '搜索样本受限';
  }
  if (search?.state === 'available' && platform.verified) return '搜索样本通过';
  if (platform.verified) {
    const limited = Object.values(platform.capability_states || {}).some(capability => capability.state === 'limited');
    return limited ? '已检测，部分样本受限' : '部分能力已通过样本检测';
  }
  if (platform.state === 'ready_unverified' && platform.authorization_state === 'unverified') return '已配置，授权与连通待验证';
  if (platform.state === 'unconfigured' && platform.authorization_state === 'missing') return '缺少授权配置';
  return platformStateLabel(platform.state);
}

export function platformLaunchReadiness(
  selected: string[], domains: Record<string, string[]> | null | undefined,
  state: ReturnType<typeof useNativePlatformInventory>, reusable = false, usableManualPlatforms: string[] = [],
) {
  const pending = selected.length > 0 && state.loading;
  const platforms = state.error ? [] : state.inventory?.platforms || [];
  const unavailable = selected.flatMap(id => {
    const platform = platforms.find(row => row.id === id);
    if (!platform || usableManualPlatforms.includes(id)) return [];
    if (platform.explicit_domains_required && platform.state === 'unconfigured' && domains?.[id]?.length) return [];
    return ['unconfigured', 'not_implemented', 'login_required', 'unavailable', 'blocked', 'quota_exhausted', 'rate_limited'].includes(platform.state)
      || platform.authorization_state === 'expired' ? [platform.label] : [];
  });
  const blocked = selected.length > 0 && unavailable.length === selected.length && !reusable;
  const partial = unavailable.length > 0 && !blocked;
  const unknown = selected.length > 0 && !pending && selected.some(id => !platforms.some(platform => platform.id === id));
  const metadataOnly = platforms.filter(row => selected.includes(row.id) && row.state === 'ready_unverified' &&
    row.capabilities.full_text === false && row.capabilities.abstract !== true && row.capabilities.explicit_abstract !== true);
  const searchLimited = platforms.filter(row => selected.includes(row.id) && row.state === 'ready_unverified' &&
    row.capability_states?.search?.state === 'limited');
  const limited = metadataOnly.length > 0 || searchLimited.length > 0;
  const limits = [
    searchLimited.length > 0 ? searchLimited.map(row => row.label).join('、') + '的近期搜索样本受限，可在设置页查看原因。' : '',
    metadataOnly.length > 0 ? metadataOnly.map(row => row.label + '：' + row.content_scope).join('。') + '。建议保留能够读取正文或摘要的资料来源。' : '',
  ].filter(Boolean).join(' ');
  const message = pending ? '正在读取平台接入状态…'
    : blocked ? '所选平台均未就绪。请配置接入，或选择其他平台后开始。'
    : partial ? unavailable.join('、') + '未就绪。继续后可使用其他可用平台或已存资料。'
    : unknown ? '部分平台接入状态未能读取。继续后以执行记录为准。'
    : limits;
  return {blocked, pending, message, buttonLabel: partial ? '继续（有平台未就绪）' : unknown ? '继续（接入状态未知）' : limited ? '继续（有平台能力受限）' : '确认开始'};
}
export async function loadNativePlatforms(): Promise<NativePlatformInventory> {
  const response = await researchFetch('/api/local/api/native/platforms', {cache: 'no-store'});
  if (!response.ok) throw Error('未能读取平台状态，已选来源仍保留。');
  const result = await response.json() as NativePlatformInventory;
  registerNativePlatformLabels(result.platforms);
  return result;
}

export function useNativePlatformInventory() {
  const [inventory, setInventory] = useState<NativePlatformInventory | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    loadNativePlatforms().then(result => {if (active) setInventory(result);})
      .catch(error => {if (active) setError(error.message);})
      .finally(() => {if (active) setLoading(false);});
    return () => {active = false;};
  }, [attempt]);
  useEffect(() => {
    window.addEventListener(nativePlatformsChangedEvent, refresh);
    return () => window.removeEventListener(nativePlatformsChangedEvent, refresh);
  }, []);
  function refresh() {
    setError('');
    setLoading(true);
    setAttempt(value => value + 1);
  }
  return {inventory, error, loading, refresh};
}

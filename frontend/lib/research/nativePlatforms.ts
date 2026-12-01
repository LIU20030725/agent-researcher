import {researchFetch} from '@/lib/research/hostApp';
import {useEffect, useState} from 'react';
import {registerNativePlatformLabels} from './nativePresentation';
export type NativePlatform = {
  id: string; label: string; category: string; route: string; state: string;
  explicit_domains_required?: boolean; domain_example?: string;
  configuration_state?: string; authorization_state?: string; manual_import_implemented?: boolean;
  implemented: boolean; verified: boolean; content_scope: string; capabilities: Record<string, unknown>; note: string;
};
export type NativePlatformInventory = {platforms: NativePlatform[]; checked_at: string; network_checked: boolean};
export const platformStateLabel = (state: string) => ({ready_unverified: '已接入，连通待验证', not_implemented: '尚未接入', unconfigured: '未配置', rate_limited: '当前限流', login_required: '需要登录或授权', unavailable: '暂不可用', blocked: '访问受限', quota_exhausted: '免费额度用尽'}[state] || '状态待确认');
export function platformPlanReadiness(platform: NativePlatform | undefined, domains: string[] = []) {
  if (!platform) return '接入状态未记录';
  if (platform.explicit_domains_required && platform.state === 'unconfigured') {
    return domains.length ? '已指定域名，连通待验证' : '待填写官网域名';
  }
  if (platform.manual_import_implemented && platform.state === 'unconfigured') return '可手动导入公开页面';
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
    return ['unconfigured', 'not_implemented', 'login_required', 'unavailable'].includes(platform.state) ? [platform.label] : [];
  });
  const blocked = selected.length > 0 && unavailable.length === selected.length && !reusable;
  const partial = unavailable.length > 0 && !blocked;
  const unknown = selected.length > 0 && !pending && selected.some(id => !platforms.some(platform => platform.id === id));
  const message = pending ? '正在读取平台接入状态…'
    : blocked ? '所选平台均未就绪。请配置接入，或选择其他平台后开始。'
    : partial ? unavailable.join('、') + '未就绪。继续后可使用其他可用平台或已存资料。'
    : unknown ? '部分平台接入状态未能读取。继续后以执行记录为准。' : '';
  return {blocked, pending, message, buttonLabel: partial ? '继续（有平台未就绪）' : unknown ? '继续（接入状态未知）' : '确认开始'};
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
  function refresh() {
    setError('');
    setLoading(true);
    setAttempt(value => value + 1);
  }
  return {inventory, error, loading, refresh};
}

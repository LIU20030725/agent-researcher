import {researchFetch} from '@/lib/research/hostApp';
import {registerNativePlatformLabels} from './nativePresentation';
export type NativePlatform = {
  id: string; label: string; category: string; route: string; state: string;
  explicit_domains_required?: boolean; domain_example?: string;
  implemented: boolean; verified: boolean; content_scope: string; capabilities: Record<string, unknown>; note: string;
};
export type NativePlatformInventory = {platforms: NativePlatform[]; checked_at: string; network_checked: boolean};
export const platformStateLabel = (state: string) => ({ready_unverified: '已实现 · 未验证连通', not_implemented: '尚未接入', unconfigured: '未配置', rate_limited: '当前限流', login_required: '需要登录', unavailable: '暂不可用'}[state] || '状态待确认');
export async function loadNativePlatforms(): Promise<NativePlatformInventory> {
  const response = await researchFetch('/api/local/api/native/platforms', {cache: 'no-store'});
  if (!response.ok) throw Error('未能读取平台状态，已选来源仍保留。');
  const result = await response.json() as NativePlatformInventory;
  registerNativePlatformLabels(result.platforms);
  return result;
}

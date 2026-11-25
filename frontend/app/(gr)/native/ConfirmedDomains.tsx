import {nativePlatformName} from '@/lib/research/nativePresentation';
export default function ConfirmedDomains({domains}: {domains?: Record<string,string[]> | null}) {
  if (!domains || !Object.keys(domains).length) return null;
  return <ul className="mt-3 space-y-1 text-xs text-ink/55">{Object.entries(domains).map(([id,hosts])=><li key={id}>{nativePlatformName(id)} · 指定官网：{hosts.join('、')}</li>)}</ul>;
}

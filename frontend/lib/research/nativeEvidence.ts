export type NativeSource = Record<string, any>;
export const escapeHtml = (value: unknown) => String(value ?? '').replace(/[&<>"']/g, char => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[char]!));
export function publicSourceUrl(value: unknown): string | null {
  try {const url = new URL(String(value)); return ['https:', 'http:'].includes(url.protocol) && !url.username && !url.password ? url.href : null;} catch {return null;}
}
function sourceKey(value: unknown) {const safe = publicSourceUrl(value); if (!safe) return ''; const url = new URL(safe); url.hash = ''; return url.href;}
export function sourceLookup(sources: NativeSource[]) {
  const lookup = new Map<string, number>();
  sources.forEach((source, index) => {
    const urls = [source.url, source.representative_url, ...(Array.isArray(source.aliases) ? source.aliases : []), ...(Array.isArray(source.observations) ? source.observations.map((item: NativeSource) => item.url) : [])];
    urls.forEach(url => {const key = sourceKey(url); if (key && !lookup.has(key)) lookup.set(key, index);});
  });
  return (url: unknown) => lookup.get(sourceKey(url));
}

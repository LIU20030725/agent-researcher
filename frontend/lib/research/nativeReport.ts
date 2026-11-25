import {markdownToHtml} from '@/helpers/markdownHelper';
import {nativePlatformName, nativeSourceDepth} from './nativePresentation';
export type NativeSource = Record<string, any>;
export type NativeHeading = {id: string; text: string; level: number; parent: string | null};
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
export async function renderNativeReport(markdown: string, sources: NativeSource[]) {
  const rendered = await markdownToHtml(markdown);
  const body = rendered.trim() || '<pre>' + escapeHtml(markdown) + '</pre>';
  const document = new DOMParser().parseFromString(body, 'text/html');
  const headings: NativeHeading[] = [], stack: NativeHeading[] = [];
  document.querySelectorAll('h1,h2,h3,h4,h5,h6').forEach((element, index) => {
    const level = Number(element.tagName.slice(1));
    while (stack.length && stack[stack.length - 1].level >= level) stack.pop();
    const heading = {id: 'native-section-' + index, text: element.textContent || '', level, parent: stack[stack.length - 1]?.id || null};
    element.id = heading.id; headings.push(heading); stack.push(heading);
  });
  const findSource = sourceLookup(sources);
  document.querySelectorAll('a[href]').forEach(anchor => {
    const url = anchor.getAttribute('href');
    if (!url || url.startsWith('#')) return;
    const sourceIndex = findSource(url);
    if (sourceIndex === undefined) {anchor.setAttribute('title', '本任务没有保存此链接的读取记录'); return;}
    anchor.setAttribute('data-native-source', String(sourceIndex));
    anchor.setAttribute('title', (sources[sourceIndex].title || '资料来源') + ' · ' + nativeSourceDepth(sources[sourceIndex]));
    anchor.setAttribute('aria-label', (anchor.textContent || '引用') + '：查看已保存来源');
  });
  return {html: document.body.innerHTML, headings};
}
export function standaloneNativeReport(title: string, body: string, headings: NativeHeading[], sources: NativeSource[], metadata: {model: string; status: string}) {
  const sourceRows = sources.map((source, index) => {
    const url = publicSourceUrl(source.representative_url || source.url);
    return `<li id="source-${index + 1}"><p>${url ? `<a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(source.title || url)}</a>` : escapeHtml(source.title || '来源链接不可用')}</p><p class="muted">${escapeHtml(nativePlatformName(source.platform))} · ${escapeHtml(nativeSourceDepth(source))}</p>${source.content ? `<details><summary>已保存内容摘录</summary><p class="excerpt">${escapeHtml(String(source.content).slice(0, 1800))}${String(source.content).length > 1800 ? '…' : ''}</p></details>` : '<p class="muted">未保存可展示的内容摘录。</p>'}</li>`;
  }).join('');
  const toc = headings.map(heading => `<li style="margin-left:${Math.max(0, heading.level - 1) * 12}px"><a href="#${heading.id}">${escapeHtml(heading.text)}</a></li>`).join('');
  return `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'"><title>${escapeHtml(title)}</title><style>body{margin:0;background:#eee7d8;color:#2c251f;font:16px/1.8 Georgia,'Noto Serif SC',serif}main{max-width:960px;margin:32px auto;padding:32px 44px;background:#fffdf7}a{color:#8b3e2e;overflow-wrap:anywhere}h1,h2,h3,h4,h5,h6{line-height:1.4;break-after:avoid}h1{font-size:2em}h2{margin-top:2em}table{border-collapse:collapse;width:100%;font-size:.9em}th,td{border:1px solid #cfc5b4;padding:8px;text-align:left;vertical-align:top}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f4efe4;padding:14px}blockquote{border-left:3px solid #b59b7e;padding-left:18px;margin-left:0}.muted{font:12px/1.6 system-ui,sans-serif;color:#6f665d}.excerpt{white-space:pre-wrap;font-size:13px}.toc{list-style:none;padding:0;font:14px/1.8 system-ui,sans-serif}.sources li{padding:12px 0;border-bottom:1px solid #ddd4c6}img,svg{max-width:100%}@media(max-width:600px){main{margin:0;padding:22px}table{display:block;overflow-x:auto}}@media print{body,main{background:white}main{margin:0;max-width:none;padding:0}nav{display:none}a{color:inherit}details{display:block}details>*{display:block}table{display:table;overflow:visible}tr{break-inside:avoid}p,li{orphans:3;widows:3}@page{margin:18mm}}</style></head><body><main><header><h1>${escapeHtml(title)}</h1><p class="muted">${escapeHtml(metadata.status)} · ${escapeHtml(metadata.model)} · 根据本任务已保存报告与来源导出</p></header><nav aria-label="目录"><ol class="toc">${toc}</ol></nav><article>${body}</article><section class="sources"><h2>资料来源与读取范围</h2><ol>${sourceRows}</ol></section></main></body></html>`;
}
export function printNativeHtml(html: string, onError: () => void) {
  const frame = document.createElement('iframe');
  frame.title = '报告打印'; frame.style.cssText = 'position:fixed;left:-10000px;top:0;width:900px;height:1000px;border:0';
  frame.onload = () => {
    try {if (!frame.contentWindow) throw Error('Print frame unavailable'); frame.contentWindow.addEventListener('afterprint', () => frame.remove(), {once: true}); frame.contentWindow.focus(); frame.contentWindow.print();}
    catch {frame.remove(); onError();}
  };
  frame.srcdoc = html; document.body.appendChild(frame);
  // Clean up if the browser never emits afterprint after the dialog closes.
  setTimeout(() => {if (frame.isConnected) frame.remove();}, 300000);
}

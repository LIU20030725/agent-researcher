import {researchFetch, researchHostApp} from './hostApp';
import type {NativeHeading} from './nativeReport';
import {NativeSource, escapeHtml, publicSourceUrl, sourceLookup} from './nativeEvidence';
import {MAX_IMAGE_BYTES} from './imageProxy';

export type NativeReportVisual = {
  visual_id: string; kind: 'image' | 'bar'; heading: string; position: 'after_heading' | 'section_end';
  title: string; caption: string; source_urls: string[]; content_path: string; compat_content_path?: string; width: number; height: number; sha256: string;
  image_request_id?: string; measure?: string; unit?: string; comparability_note?: string;
  rows?: {label: string; value: number; source_url: string; evidence_text: string; series?: string}[];
};
export type NativeReportVisuals = {task_id: string; plan_hash: string; report_hash: string; revision: number; items: NativeReportVisual[]};
export type NativeVisualSnapshot = {manifest: NativeReportVisuals; dataUrls: Record<string, string>};
const hex = (value: unknown, length: number): value is string => typeof value === 'string' && new RegExp('^[a-f0-9]{' + length + '}$').test(value);
const bounded = (value: unknown, max: number): value is string => typeof value === 'string' && value.length <= max;
const normalized = (text: string) => text.trim().replace(/\s+/g, ' ');

export async function reportHash(report: string) {
  const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(report));
  return Array.from(new Uint8Array(bytes)).map(value => value.toString(16).padStart(2, '0')).join('');
}

/** Validate bindings before displaying a local asset. No report-supplied URL becomes an image src. */
export function validateReportVisuals(value: unknown, taskId: string, planHash: string, hash: string, sources: NativeSource[], headings: NativeHeading[]): NativeReportVisuals {
  const data = value as NativeReportVisuals;
  if (!hex(taskId, 32) || !data || data.task_id !== taskId || data.plan_hash !== planHash || data.report_hash !== hash || !Number.isSafeInteger(data.revision) || data.revision < 0 || !Array.isArray(data.items) || data.items.length > 16) throw Error('报告配图版本不一致，请刷新后重试。');
  const seen = new Set<string>(), lookup = sourceLookup(sources);
  for (const item of data.items) {
    if (!item || !hex(item.visual_id, 32) || seen.has(item.visual_id) || !['image', 'bar'].includes(item.kind) || !['after_heading', 'section_end'].includes(item.position) || !bounded(item.heading, 500) || headings.filter(heading => normalized(heading.text) === normalized(item.heading)).length !== 1 || !bounded(item.title, 240) || !item.title.trim() || !bounded(item.caption, 2000) || !Array.isArray(item.source_urls) || !item.source_urls.length || item.source_urls.length > 24 || item.source_urls.some(url => !publicSourceUrl(url) || lookup(url) === undefined) || item.content_path !== '/api/native/tasks/' + taskId + '/visuals/' + item.visual_id + '/content' || !hex(item.sha256, 64) || !Number.isInteger(item.width) || !Number.isInteger(item.height) || item.width < 32 || item.height < 32 || item.width * item.height > 4000000) throw Error('报告配图记录不完整或来源未保存。');
    if (item.kind === 'image' && !hex(item.image_request_id, 32)) throw Error('来源图片没有有效的本地缓存。');
    if (item.compat_content_path !== undefined && item.compat_content_path !== '/api/native/images/' + item.visual_id + '/content') throw Error('报告配图缓存地址与保存记录不一致。');
    if (item.kind === 'bar' && (!bounded(item.measure, 200) || !bounded(item.unit, 40) || !bounded(item.comparability_note, 2000) || !Array.isArray(item.rows) || !item.rows.length || item.rows.length > 24 || item.rows.some(row => !bounded(row.label, 200) || !Number.isFinite(row.value) || !bounded(row.evidence_text, 2000) || !item.source_urls.includes(row.source_url) || (row.series !== undefined && !bounded(row.series, 120))))) throw Error('图表数据或比较口径未保存完整。');
    seen.add(item.visual_id);
  }
  return data;
}

export async function loadReportVisuals(taskId: string, planHash: string, hash: string, sources: NativeSource[], headings: NativeHeading[]): Promise<NativeReportVisuals> {
  const inHost = !!researchHostApp();
  // Existing MCP hosts already permit this read-only inventory and cached-PNG route.
  // Use its bound supplement rather than requiring a chat/plugin restart.
  const response = await researchFetch('/api/local/api/native/tasks/' + taskId + (inHost ? '/images' : '/visuals'), {cache: 'no-store'});
  // Historical servers/reports without this capability continue to read normally.
  if (response.status === 404) return {task_id: taskId, plan_hash: planHash, report_hash: hash, revision: 0, items: []};
  if (!response.ok) throw Error('报告配图清单暂不可读取，请刷新后重试。');
  const body = await response.json(), value = inHost ? body.report_visuals : body;
  if (inHost && !value) return {task_id: taskId, plan_hash: planHash, report_hash: hash, revision: 0, items: []};
  return validateReportVisuals(value, taskId, planHash, hash, sources, headings);
}

export async function embedReportVisuals(manifest: NativeReportVisuals): Promise<Record<string, string>> {
  let total = 0;
  const result: Record<string, string> = {};
  for (const item of manifest.items) {
    const path = researchHostApp() ? item.compat_content_path : item.content_path;
    if (!path || (researchHostApp() && path !== '/api/native/images/' + item.visual_id + '/content')) throw Error('报告配图缺少当前会话可读取的缓存地址。');
    const response = await researchFetch('/api/local' + path, {cache: 'no-store', redirect: 'error'});
    if (!response.ok || response.headers.get('content-type')?.split(';')[0].trim() !== 'image/png') throw Error('报告配图缓存暂不可读取，未生成缺图的导出文件。');
    const blob = await response.blob(); total += blob.size;
    if (!blob.size || blob.size > MAX_IMAGE_BYTES || total > 16 * 1024 * 1024) throw Error('报告配图超过导出大小范围。');
    const bytes = new Uint8Array(await blob.arrayBuffer());
    if (![137, 80, 78, 71, 13, 10, 26, 10].every((byte, index) => bytes[index] === byte)) throw Error('报告配图内容无效。');
    const digest = await crypto.subtle.digest('SHA-256', bytes);
    if (Array.from(new Uint8Array(digest)).map(value => value.toString(16).padStart(2, '0')).join('') !== item.sha256) throw Error('报告配图内容与保存版本不一致。');
    result[item.visual_id] = await new Promise<string>((resolve, reject) => {const reader = new FileReader(); reader.onload = () => resolve(String(reader.result)); reader.onerror = () => reject(Error('无法嵌入报告配图。')); reader.readAsDataURL(blob);});
  }
  return result;
}

export function insertReportVisuals(html: string, manifest: NativeReportVisuals, dataUrls: Record<string, string>, sources: NativeSource[], interactive = false): string {
  if (!manifest.items.length) return html;
  const document = new DOMParser().parseFromString(html, 'text/html');
  document.querySelectorAll('[data-report-visual]').forEach(element => element.remove());
  const headings = [...document.querySelectorAll('h1,h2,h3,h4,h5,h6')], after = new Map<Element, Element>(), lookup = sourceLookup(sources);
  manifest.items.forEach((item, index) => {
    const matches = headings.filter(heading => normalized(heading.getAttribute('data-native-heading-raw') || heading.textContent || '') === normalized(item.heading));
    if (matches.length !== 1 || !/^data:image\/png;base64,[a-zA-Z0-9+/=]+$/.test(dataUrls[item.visual_id] || '')) throw Error('配图位置或本地图片不可用。');
    const heading = matches[0], image = '<img src="' + dataUrls[item.visual_id] + '" alt="' + escapeHtml(item.title) + '" width="' + item.width + '" height="' + item.height + '"' + (interactive ? ' loading="lazy"' : '') + '>';
    const links = item.source_urls.map(url => {const sourceIndex = lookup(url)!; return '<a class="native-citation" data-native-source="' + sourceIndex + '" href="' + escapeHtml(url) + '" target="_blank" rel="noopener noreferrer">' + escapeHtml(sources[sourceIndex].title || '来源 ' + (sourceIndex + 1)) + '</a>';}).join('；');
    const figure = document.createElement('figure');
    figure.className = 'native-report-visual'; figure.setAttribute('data-report-visual', item.visual_id);
    figure.innerHTML = (interactive ? '<button type="button" data-native-visual="' + item.visual_id + '" aria-label="放大' + escapeHtml(item.title) + '">' + image + '</button>' : image) + '<figcaption><span>图 ' + (index + 1) + ' · ' + escapeHtml(item.title) + '</span>' + (item.caption ? '<span class="visual-caption">' + escapeHtml(item.caption) + '</span>' : '') + (item.kind === 'bar' && item.comparability_note ? '<span class="visual-caption">' + escapeHtml(item.comparability_note) + '</span>' : '') + '<span class="visual-source">来源：' + links + '</span></figcaption>';
    if (item.position === 'after_heading') {
      const anchor = after.get(heading) || heading; anchor.after(figure); after.set(heading, figure);
    } else {
      const level = Number(heading.tagName.slice(1)), boundary = headings.slice(headings.indexOf(heading) + 1).find(next => Number(next.tagName.slice(1)) <= level);
      if (boundary) boundary.before(figure); else document.body.appendChild(figure);
    }
  });
  return document.body.innerHTML;
}

import {researchFetch, researchHostApp} from './hostApp';
import type {NativeHeading} from './nativeReport';
import type {CachedNativeImage} from './nativeImages';
import {NativeSource, escapeHtml, publicSourceUrl, sourceLookup} from './nativeEvidence';
import {MAX_IMAGE_BYTES} from './imageProxy';
import {extendedVisuals} from './nativeVisualLimits';
export {nativePdfByteLimit} from './nativeVisualLimits';

export type NativeReportVisual = {
  visual_id: string; kind: 'image' | 'bar' | 'comparison'; heading: string; position: 'after_heading' | 'after_intro' | 'section_end';
  title: string; caption: string; source_urls: string[]; content_path: string; compat_content_path?: string; width: number; height: number; sha256: string;
  image_request_id?: string; crop?: number[]; measure?: string; unit?: string; comparability_note?: string;
  rows?: {label: string; value: number; source_url: string; evidence_text: string; series?: string}[];
};
export type NativeReportVisuals = {task_id: string; plan_hash: string; report_hash: string; report_type?: string; revision: number; items: NativeReportVisual[]};
export type NativeVisualSnapshot = {manifest: NativeReportVisuals; dataUrls: Record<string, string>};
type NativeVisualSpec = Pick<NativeReportVisual, 'kind' | 'heading' | 'position' | 'title' | 'caption' | 'source_urls' |
  'image_request_id' | 'crop' | 'measure' | 'unit' | 'comparability_note' | 'rows'>;
const hex = (value: unknown, length: number): value is string => typeof value === 'string' && new RegExp('^[a-f0-9]{' + length + '}$').test(value);
const bounded = (value: unknown, max: number): value is string => typeof value === 'string' && value.length <= max;
const normalized = (text: string) => text.trim().replace(/\s+/g, ' ');

export function visualChapters(headings: NativeHeading[]) {
  const counts = new Map<string, number>();
  for (const {text} of headings) counts.set(normalized(text), (counts.get(normalized(text)) || 0) + 1);
  return headings.filter(({text}) => !!text.trim() && text.length <= 500 && counts.get(normalized(text)) === 1);
}

export function reportSourceChapters(html: string) {
  const document = new DOMParser().parseFromString(html, 'text/html');
  const result = new Map<number, Set<string>>();
  let chapter = '';
  for (const element of document.querySelectorAll('h1[id],h2[id],h3[id],h4[id],h5[id],h6[id],a[data-native-source]')) {
    if (!element.matches('a')) {chapter = element.id; continue;}
    if (!chapter) continue;
    const index = Number(element.getAttribute('data-native-source'));
    const sections = result.get(index) || new Set<string>();
    sections.add(chapter);
    result.set(index, sections);
  }
  return result;
}

export async function reportHash(report: string) {
  const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(report));
  return Array.from(new Uint8Array(bytes)).map(value => value.toString(16).padStart(2, '0')).join('');
}

/** Validate bindings before displaying a local asset. No report-supplied URL becomes an image src. */
export function validateReportVisuals(value: unknown, taskId: string, planHash: string, hash: string, sources: NativeSource[], headings: NativeHeading[]): NativeReportVisuals {
  const data = value as NativeReportVisuals;
  if (!hex(taskId, 32) || !data || data.task_id !== taskId || data.plan_hash !== planHash || data.report_hash !== hash || !Number.isSafeInteger(data.revision) || data.revision < 0 || !Array.isArray(data.items) || (!extendedVisuals(data.report_type) && data.items.length > 16)) throw Error('报告配图版本不一致，请刷新后重试。');
  const seen = new Set<string>(), lookup = sourceLookup(sources);
  for (const item of data.items) {
    if (!item || !hex(item.visual_id, 32) || seen.has(item.visual_id) || !['image', 'bar', 'comparison'].includes(item.kind) || !['after_heading', 'after_intro', 'section_end'].includes(item.position) || !bounded(item.heading, 500) || headings.filter(heading => normalized(heading.text) === normalized(item.heading)).length !== 1 || !bounded(item.title, 240) || !item.title.trim() || !bounded(item.caption, 2000) || !Array.isArray(item.source_urls) || !item.source_urls.length || item.source_urls.length > 24 || item.source_urls.some(url => !publicSourceUrl(url) || lookup(url) === undefined) || item.content_path !== '/api/native/tasks/' + taskId + '/visuals/' + item.visual_id + '/content' || !hex(item.sha256, 64) || !Number.isInteger(item.width) || !Number.isInteger(item.height) || item.width < 32 || item.height < 32 || item.width * item.height > 4000000) throw Error('报告配图记录不完整或来源未保存。');
    if (item.kind === 'image' && !hex(item.image_request_id, 32)) throw Error('来源图片没有有效的本地缓存。');
    if (item.crop !== undefined && (item.kind !== 'image' || !Array.isArray(item.crop) || item.crop.length !== 4 || !item.crop.every(Number.isSafeInteger))) throw Error('报告配图的裁剪记录不完整。');
    if (item.compat_content_path !== undefined && item.compat_content_path !== '/api/native/images/' + item.visual_id + '/content') throw Error('报告配图缓存地址与保存记录不一致。');
    if (item.kind === 'bar' && (!bounded(item.measure, 200) || !bounded(item.unit, 40) || !bounded(item.comparability_note, 2000) || !Array.isArray(item.rows) || !item.rows.length || item.rows.length > 24 || item.rows.some(row => !bounded(row.label, 200) || !Number.isFinite(row.value) || !bounded(row.evidence_text, 2000) || !item.source_urls.includes(row.source_url) || (row.series !== undefined && !bounded(row.series, 120))))) throw Error('图表数据或比较口径未保存完整。');
    seen.add(item.visual_id);
  }
  return data;
}

export async function attachReportImage(
  taskId: string, planHash: string, report: string, sources: NativeSource[], headings: NativeHeading[],
  image: CachedNativeImage, chapterId: string,
): Promise<NativeReportVisuals> {
  const chapter = visualChapters(headings).find(heading => heading.id === chapterId);
  if (!chapter || image.task_id !== taskId || image.status !== 'cached' ||
    !hex(image.image_request_id, 32) || sourceLookup(sources)(image.source_url) === undefined) {
    throw Error('请选择本报告的已缓存图片和可插入的章节。');
  }
  const hash = await reportHash(report);
  const manifest = await loadReportVisuals(taskId, planHash, hash, sources, headings);
  if (manifest.items.some(item => item.image_request_id === image.image_request_id)) return manifest;
  if (!extendedVisuals(manifest.report_type) && manifest.items.length >= 16) throw Error('本报告已达到 16 张配图的上限。');
  const items: NativeVisualSpec[] = manifest.items.map(({kind, heading, position, title, caption, source_urls, image_request_id, crop, measure, unit, comparability_note, rows}) =>
    ({kind, heading, position, title, caption, source_urls, image_request_id, crop, measure, unit, comparability_note, rows}));
  const title = Array.from(image.sourceTitle || '来源图片').slice(0, 180).join('').trim() || '来源图片';
  const originalCaption = Array.from(image.caption.trim()).slice(0, 1160).join('');
  items.push({
    kind: 'image', heading: chapter.text, position: 'after_intro', title,
    caption: originalCaption,
    source_urls: [image.source_url], image_request_id: image.image_request_id,
  });
  const response = await researchFetch('/api/local/api/native/tasks/' + taskId + '/visuals', {
    method: 'POST', headers: {'Content-Type': 'application/json'}, cache: 'no-store', redirect: 'error',
    body: JSON.stringify({expected_plan_hash: planHash, expected_report_hash: hash, expected_revision: manifest.revision, idempotency_key: crypto.randomUUID().replace(/-/g, ''), confirmed: true, items}),
  });
  if (response.status === 409) throw Error('本报告或配图已变更，请确认当前章节后重试。');
  if (response.status === 403) throw Error('当前预览不允许保存报告配图。');
  if (response.status === 404) throw Error('当前服务版本暂不支持保存报告配图。');
  if (!response.ok) throw Error('报告配图暂未保存，请检查本机服务后重试。');
  return validateReportVisuals(await response.json(), taskId, planHash, hash, sources, headings);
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
  const byteLimit = extendedVisuals(manifest.report_type) ? 64_000_000 : 16 * 1024 * 1024;
  const result: Record<string, string> = {};
  for (const item of manifest.items) {
    const path = researchHostApp() ? item.compat_content_path : item.content_path;
    if (!path || (researchHostApp() && path !== '/api/native/images/' + item.visual_id + '/content')) throw Error('报告配图缺少当前会话可读取的缓存地址。');
    const response = await researchFetch('/api/local' + path, {cache: 'no-store', redirect: 'error'});
    if (!response.ok || response.headers.get('content-type')?.split(';')[0].trim() !== 'image/png') throw Error('报告配图缓存暂不可读取，未生成缺图的导出文件。');
    const blob = await response.blob(); total += blob.size;
    if (!blob.size || blob.size > MAX_IMAGE_BYTES || total > byteLimit) throw Error('报告配图超过导出大小范围。');
    const bytes = new Uint8Array(await blob.arrayBuffer());
    if (![137, 80, 78, 71, 13, 10, 26, 10].every((byte, index) => bytes[index] === byte)) throw Error('报告配图内容无效。');
    const digest = await crypto.subtle.digest('SHA-256', bytes);
    if (Array.from(new Uint8Array(digest)).map(value => value.toString(16).padStart(2, '0')).join('') !== item.sha256) throw Error('报告配图内容与保存版本不一致。');
    result[item.visual_id] = await new Promise<string>((resolve, reject) => {const reader = new FileReader(); reader.onload = () => resolve(String(reader.result)); reader.onerror = () => reject(Error('无法嵌入报告配图。')); reader.readAsDataURL(blob);});
  }
  return result;
}

export function insertReportVisuals(html: string, manifest: NativeReportVisuals, dataUrls: Record<string, string>, sources: NativeSource[], interactive = false, language?: string): string {
  if (!manifest.items.length) return html;
  const document = new DOMParser().parseFromString(html, 'text/html');
  document.querySelectorAll('[data-report-visual]').forEach(element => element.remove());
  const headings = [...document.querySelectorAll('h1,h2,h3,h4,h5,h6')], after = new Map<Element, Element>(), lookup = sourceLookup(sources);
  manifest.items.forEach(item => {
    const matches = headings.filter(heading => normalized(heading.getAttribute('data-native-heading-raw') || heading.textContent || '') === normalized(item.heading));
    if (matches.length !== 1 || !/^data:image\/png;base64,[a-zA-Z0-9+/=]+$/.test(dataUrls[item.visual_id] || '')) throw Error('配图位置或本地图片不可用。');
    const heading = matches[0], image = '<img src="' + dataUrls[item.visual_id] + '" alt="' + escapeHtml(item.title) + '" width="' + item.width + '" height="' + item.height + '"' + (interactive ? ' loading="lazy"' : '') + '>';
    const links = item.source_urls.map(url => {const sourceIndex = lookup(url)!; return '<a class="native-citation" data-native-source="' + sourceIndex + '" href="' + escapeHtml(url) + '" target="_blank" rel="noopener noreferrer">' + escapeHtml(sources[sourceIndex].title || '来源 ' + (sourceIndex + 1)) + '</a>';}).join('；');
    const figure = document.createElement('figure');
    figure.className = 'native-report-visual'; figure.setAttribute('data-report-visual', item.visual_id);
    const provenance = item.kind === 'image'
      ? '<span class="visual-caption">' + (language === 'english' ? 'Image from the cited source. Any screenshots reflect the version shown there.' : '原文配图。截图所示版本以原文为准。') + '</span>'
      : '';
    figure.innerHTML = (interactive ? '<button type="button" data-native-visual="' + item.visual_id + '" aria-label="放大' + escapeHtml(item.title) + '">' + image + '</button>' : image) + '<figcaption><span>' + escapeHtml(item.title) + '</span>' + (item.caption ? '<span class="visual-caption">' + escapeHtml(item.caption) + '</span>' : '') + (item.kind === 'bar' && item.comparability_note ? '<span class="visual-caption">' + escapeHtml(item.comparability_note) + '</span>' : '') + provenance + '<span class="visual-source">来源：' + links + '</span></figcaption>';
    if (item.position === 'section_end') {
      const level = Number(heading.tagName.slice(1)), boundary = headings.slice(headings.indexOf(heading) + 1).find(next => Number(next.tagName.slice(1)) <= level);
      if (boundary) boundary.before(figure); else document.body.appendChild(figure);
    } else {
      let anchor = heading;
      if (item.position === 'after_intro') {
        let intro = heading.nextElementSibling;
        while (intro?.matches('[data-report-visual]')) intro = intro.nextElementSibling;
        if (intro?.matches('p:not(.native-report-note),ul,ol')) anchor = intro;
      }
      (after.get(anchor) || anchor).after(figure);
      after.set(anchor, figure);
    }
  });
  document.querySelectorAll('[data-report-visual] figcaption > span:first-child').forEach((caption, index) => {
    caption.prepend('图 ' + (index + 1) + ' · ');
  });
  return document.body.innerHTML;
}

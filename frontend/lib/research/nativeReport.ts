import {markdownToHtml} from '@/helpers/markdownHelper';
import {nativePlatformName, nativeSourceDepth} from './nativePresentation';
import {NativeSource, escapeHtml, publicSourceUrl, sourceLookup} from './nativeEvidence';
import {prepareControlledDiagrams} from './nativeDiagram';
import {numberDomHeadings, NUMBERED_REPORT_CSS} from './nativeHeadingNumbering';
import {markReportNotes, REPORT_NOTE_CSS} from './nativeReportNotes';
import {nativeReportTitle} from './nativeReportTitle';
export {escapeHtml, publicSourceUrl, sourceLookup} from './nativeEvidence';
export type {NativeSource} from './nativeEvidence';
export type NativeHeading = {id: string; text: string; level: number; parent: string | null; displayText?: string; logicalDepth?: number};
export type RequirementLocation = {heading_index: number; heading: string; excerpt: string; source_urls: string[]};
export type RequirementCoverage = {kind: 'question' | 'requirement'; text: string; status: 'addressed' | 'partial' | 'unsupported' | 'unassessed'; reason: string; locations: RequirementLocation[]};
export type NativeReportQuality = {status: string; issues?: string[]; requirement_coverage?: RequirementCoverage[]};
export const REQUIREMENT_COVERAGE_NOTE = '按正文措辞与就近原文引用定位。结论和证据是否充分仍需复核。';
export const REQUIREMENT_STATUS = {addressed: '已定位回答', partial: '部分回答', unsupported: '资料不足或缺少回答', unassessed: '需人工对照'};
export const REQUIREMENT_REASONS: Record<string, string> = {
  no_checkable_terms: '未提取到可稳定对照的词语。',
  no_matching_passage: '未定位到与确认要求对应的正文。',
  gap_or_mention_only: '定位到的正文只提到要求或说明了资料缺口。',
  incomplete_or_uncited: '定位到部分内容，或对应段落缺少可追溯的引用。',
};

export function requirementHeading(location: RequirementLocation, headings: NativeHeading[]) {
  const normalized = (text: string) => text.normalize('NFC').trim().replace(/\s+/g, ' ');
  const indexed = headings[location.heading_index];
  if (indexed && normalized(indexed.text) === location.heading) return indexed;
  const matches = headings.filter(heading => normalized(heading.text) === location.heading);
  return matches.length === 1 ? matches[0] : undefined;
}

export function nativeReportFilename(report: string, query: string, nodeTitle: string | undefined, createdAt: string | undefined, extension: 'html' | 'pdf') {
  const title = nativeReportTitle(report, nodeTitle?.trim() || query).replace(/[<>:"/\\|?*\u0000-\u001f]/g, ' ').replace(/\s+/g, ' ').trim();
  const short = Array.from(title).slice(0, 32).join('').replace(/[. …]+$/g, '') || '研究报告';
  const date = createdAt?.match(/^\d{4}-\d{2}-\d{2}(?=T|$)/)?.[0] || new Date().toISOString().slice(0, 10);
  return `${short}-${date}.${extension}`;
}

function exportRequirementCoverage(quality: NativeReportQuality | undefined, headings: NativeHeading[], sources: NativeSource[]) {
  if (!quality) return '';
  const review = quality.status === 'needs_revision' ? '<p>报告需要复核。</p>' : quality.status === 'partial' ? '<p>报告当前给出暂定判断。</p>' : '';
  if (!quality.requirement_coverage?.length) return review;
  const findSource = sourceLookup(sources);
  const rows = quality.requirement_coverage.map(row => {
    const locations = row.locations.map(location => {
      const heading = requirementHeading(location, headings);
      const section = heading ? `<a href="#${escapeHtml(heading.id)}">${escapeHtml(heading.displayText || heading.text)}</a>` : escapeHtml(location.heading || '正文摘录');
      const evidence = location.source_urls.map(url => {
        const index = findSource(url);
        return index === undefined ? '' : `<a href="#source-${index + 1}">${escapeHtml(sources[index].title || '资料来源')}</a>`;
      }).filter(Boolean).join(' · ');
      return `<p>${section}<br>${escapeHtml(location.excerpt)}${evidence ? '<br>' + evidence : ''}</p>`;
    }).join('');
    return `<li><strong>${row.kind === 'question' ? '主要问题 · ' : ''}${escapeHtml(row.text)}</strong><br>${escapeHtml(REQUIREMENT_STATUS[row.status])} ${escapeHtml(REQUIREMENT_REASONS[row.reason])}${locations}</li>`;
  }).join('');
  return `<section class="report-requirements"><h2>研究要求覆盖</h2>${review}<p class="muted">${REQUIREMENT_COVERAGE_NOTE}</p><ol>${rows}</ol></section>`;
}

export async function renderNativeReport(markdown: string, sources: NativeSource[], sectionScope = '', reportTitle = '') {
  const diagrams = prepareControlledDiagrams(markdown, sources);
  const rendered = await markdownToHtml(diagrams.markdown);
  const body = rendered.trim() || '<pre>' + escapeHtml(markdown) + '</pre>';
  const document = new DOMParser().parseFromString(body, 'text/html');
  markReportNotes(document.body);
  document.querySelectorAll('p').forEach(element => {const match = /^NATIVE_RESEARCH_DIAGRAM_SLOT_(\d+)$/.exec(element.textContent || ''); if (match && diagrams.figures[Number(match[1])]) element.outerHTML = diagrams.figures[Number(match[1])];});
  let tableIndex = 0, chapter = '';
  for (const element of document.querySelectorAll('h1,h2,h3,h4,h5,h6,table')) {
    if (element.tagName !== 'TABLE') {chapter = element.textContent?.trim() || ''; continue;}
    const table = element as HTMLTableElement;
    const shell = document.createElement('div');
    shell.className = 'native-table';
    const wrapper = document.createElement('div');
    wrapper.className = 'native-table-scroll';
    wrapper.tabIndex = 0;
    wrapper.setAttribute('role', 'region');
    const label = table.caption?.textContent?.trim() || chapter;
    wrapper.setAttribute('aria-label', `报告表格 ${++tableIndex}${label ? ' · ' + label : ''}`);
    const columns = Array.from(table.rows).reduce((max, row) => Math.max(max, row.cells.length), 1);
    if (columns <= 2) table.classList.add('native-table-compact');
    if (columns >= 3) {
      const hint = document.createElement('div');
      hint.className = 'native-table-hint' + (columns <= 3 ? ' native-table-hint-short' : '');
      hint.id = (sectionScope ? 'native-' + sectionScope : 'native') + '-table-hint-' + tableIndex;
      hint.textContent = '首列固定。横向滑动或按 ← / → 查看其余列。';
      shell.appendChild(hint);
      wrapper.setAttribute('aria-describedby', hint.id);
      table.classList.add('native-table-sticky');
    }
    if (columns > 1) {
      table.style.minWidth = Math.min(1100, Math.max(360, columns * 160)) + 'px';
    }
    table.querySelectorAll('thead th').forEach(cell => cell.setAttribute('scope', 'col'));
    table.parentNode?.insertBefore(shell, table);
    shell.appendChild(wrapper);
    wrapper.appendChild(table);
  }
  const headings: NativeHeading[] = [], stack: NativeHeading[] = [];
  const numbered = numberDomHeadings(document.body, reportTitle, true);
  [...document.querySelectorAll('h1,h2,h3,h4,h5,h6')].filter(element => !element.closest('pre,code')).forEach((element, index) => {
    const level = Number(element.tagName.slice(1));
    while (stack.length && stack[stack.length - 1].level >= level) stack.pop();
    const heading = {id: (sectionScope ? 'native-'+sectionScope+'-section-' : 'native-section-') + index, text: numbered[index].text, displayText: numbered[index].displayText, logicalDepth: numbered[index].logicalDepth, level, parent: stack[stack.length - 1]?.id || null};
    element.id = heading.id; headings.push(heading); stack.push(heading);
  });
  const findSource = sourceLookup(sources);
  document.querySelectorAll('a[href]').forEach(anchor => {
    const url = anchor.getAttribute('href');
    if (!url || url.startsWith('#')) return;
    const sourceIndex = findSource(url);
    if (sourceIndex === undefined) {anchor.setAttribute('title', '本任务没有保存此链接的读取记录'); return;}
    anchor.setAttribute('data-native-source', String(sourceIndex));
    anchor.classList.add('native-citation');
    anchor.setAttribute('title', (sources[sourceIndex].title || '资料来源') + ' · ' + nativeSourceDepth(sources[sourceIndex]));
    anchor.setAttribute('aria-label', (anchor.textContent || '引用') + '：查看已保存来源');
  });
  return {html: document.body.innerHTML, headings};
}
const EXPORTED_TABLE_CSS = `
article > p:not(.native-report-note){margin-block:1.1em}
article:lang(zh) > p:not(.native-report-note){text-indent:2em}
.native-table{container:native-table / inline-size;margin:1.25em 0}
.native-table-hint{margin-bottom:.4em;color:#51483d;font:13px/1.5 system-ui,sans-serif}
.native-table-scroll{max-width:100%;overflow-x:auto;overscroll-behavior-x:contain}
.native-table-scroll:focus-visible{outline:2px solid #8b3e2e;outline-offset:2px}
.native-table-scroll th,.native-table-scroll td{min-width:140px;max-width:360px;overflow-wrap:anywhere}
.native-table-scroll .native-table-compact{min-width:0!important;table-layout:fixed}
.native-table-scroll .native-table-compact :is(th,td){min-width:0}
.native-table-sticky{border-collapse:separate;border-spacing:0}
.native-table-sticky tr>:first-child{position:sticky;inset-inline-start:0;z-index:1;min-width:105px;max-width:145px;background:#fffaf0;box-shadow:1px 0 #cfc5b4}
@container native-table (max-width:420px){
  .native-table-scroll :is(th,td){padding:8px}
  .native-table-sticky tr>:first-child{min-width:86px;max-width:110px}
}
@container native-table (min-width:520px){.native-table-hint-short{display:none}}
@container native-table (min-width:1200px){.native-table-hint{display:none}}
@media print{
  .native-table-hint{display:none}
  .native-table-scroll{overflow:visible}
  .native-table-scroll table{min-width:0!important;width:100%;table-layout:fixed}
  .native-table-scroll th,.native-table-scroll td,.native-table-sticky tr>:first-child{position:static;min-width:0;max-width:none;overflow-wrap:anywhere;box-shadow:none;background:white}
}`;

export function standaloneNativeReport(title: string, body: string, headings: NativeHeading[], sources: NativeSource[], metadata: {model: string; status: string; quality?: NativeReportQuality; language?: string}) {
  const sourceRows = sources.map((source, index) => {
    const url = publicSourceUrl(source.representative_url || source.url);
    return `<li id="source-${index + 1}"><p>${url ? `<a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(source.title || url)}</a>` : escapeHtml(source.title || '来源链接不可用')}</p><p class="muted">${escapeHtml(nativePlatformName(source.platform))} · ${escapeHtml(nativeSourceDepth(source))}</p>${source.content ? `<details><summary>已保存内容摘录</summary><p class="excerpt">${escapeHtml(String(source.content).slice(0, 1800))}${String(source.content).length > 1800 ? '…' : ''}</p></details>` : '<p class="muted">未保存可展示的内容摘录。</p>'}</li>`;
  }).join('');
  const toc = headings.map(heading => `<li class="level-${heading.logicalDepth ?? heading.level}" style="margin-left:${Math.max(0, (heading.logicalDepth ?? heading.level) - 1) * 12}px"><a href="#${heading.id}">${escapeHtml(heading.displayText || heading.text)}</a></li>`).join('');
  return `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'"><title>${escapeHtml(title)}</title><style>body{margin:0;background:#eee7d8;color:#2c251f;font:16px/1.8 Georgia,'Noto Serif SC',serif}main{max-width:960px;margin:32px auto;padding:32px 44px;background:#fffdf7;overflow-wrap:anywhere}a{color:#8b3e2e;overflow-wrap:anywhere}.native-citation,.sources li>p:first-child a{font-size:.875em;color:#6f665d;text-decoration-color:#b1a89b}.native-citation:hover,.native-citation:focus-visible{color:#41392f;text-decoration-color:#6f665d}.native-report-visual{margin:1.5em 0;break-inside:avoid}.native-report-visual img{display:block;width:100%;height:auto;max-height:560px;object-fit:contain}.native-report-visual figcaption{font-size:.875em;line-height:1.65;color:#6f665d;margin-top:.65em}.native-report-visual figcaption span{display:block}figcaption .native-citation{font-size:inherit}h1,h2,h3,h4,h5,h6{line-height:1.4;break-after:avoid}h1{font-size:2em}h2{margin-top:2em}table{border-collapse:collapse;width:100%;font-size:.9em}th,td{border:1px solid #cfc5b4;padding:8px;text-align:left;vertical-align:top}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f4efe4;padding:14px}blockquote{border-left:3px solid #b59b7e;padding-left:18px;margin-left:0}.muted{font:12px/1.6 system-ui,sans-serif;color:#6f665d}.excerpt{white-space:pre-wrap;font-size:13px}.toc{list-style:none;padding:0;font:14px/1.8 system-ui,sans-serif}.sources li{padding:12px 0;border-bottom:1px solid #ddd4c6}img,svg{max-width:100%}@media(max-width:600px){main{margin:0;padding:22px}}@media print{body,main{background:white}main{margin:0;max-width:none;padding:0}nav{display:none}a{color:inherit}details{display:block}details>*{display:block}table{display:table;overflow:visible}tr{break-inside:avoid}p,li{orphans:3;widows:3}@page{margin:18mm}}${EXPORTED_TABLE_CSS}${NUMBERED_REPORT_CSS}${REPORT_NOTE_CSS}</style></head><body><main><header><h1>${escapeHtml(title)}</h1><p class="muted">${escapeHtml(metadata.status)} · ${escapeHtml(metadata.model)} · 根据本任务已保存报告与来源导出</p></header><nav aria-label="目录"><ol class="toc">${toc}</ol></nav>${exportRequirementCoverage(metadata.quality, headings, sources)}<article lang="${metadata.language === 'english' ? 'en' : 'zh-CN'}">${body}</article><section class="sources"><h2>资料来源与读取范围</h2><ol>${sourceRows}</ol></section></main></body></html>`;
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

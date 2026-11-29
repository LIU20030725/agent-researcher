import {markdownToHtml} from '@/helpers/markdownHelper';
import {nativePlatformName, nativeSourceDepth} from './nativePresentation';
import {NativeSource, escapeHtml, publicSourceUrl, sourceLookup} from './nativeEvidence';
import {prepareControlledDiagrams} from './nativeDiagram';
import {numberDomHeadings, NUMBERED_REPORT_CSS} from './nativeHeadingNumbering';
import {markReportNotes, REPORT_NOTE_CSS} from './nativeReportNotes';
export {escapeHtml, publicSourceUrl, sourceLookup} from './nativeEvidence';
export type {NativeSource} from './nativeEvidence';
export type NativeHeading = {id: string; text: string; level: number; parent: string | null; displayText?: string; logicalDepth?: number};
export async function renderNativeReport(markdown: string, sources: NativeSource[], sectionScope = '', reportTitle = '') {
  const diagrams = prepareControlledDiagrams(markdown, sources);
  const rendered = await markdownToHtml(diagrams.markdown);
  const body = rendered.trim() || '<pre>' + escapeHtml(markdown) + '</pre>';
  const document = new DOMParser().parseFromString(body, 'text/html');
  markReportNotes(document.body);
  document.querySelectorAll('p').forEach(element => {const match = /^NATIVE_RESEARCH_DIAGRAM_SLOT_(\d+)$/.exec(element.textContent || ''); if (match && diagrams.figures[Number(match[1])]) element.outerHTML = diagrams.figures[Number(match[1])];});
  document.querySelectorAll('table').forEach(table=>{
    const wrapper=document.createElement('div');wrapper.className='native-table-scroll';wrapper.tabIndex=0;wrapper.setAttribute('role','region');wrapper.setAttribute('aria-label','报告表格，可横向滚动');
    const columns=Math.max(1,...Array.from(table.querySelectorAll('tr')).map(row=>row.children.length));
    table.style.minWidth=Math.min(1100,Math.max(360,columns*160))+'px';
    table.parentNode?.insertBefore(wrapper,table);wrapper.appendChild(table);
  });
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
export function standaloneNativeReport(title: string, body: string, headings: NativeHeading[], sources: NativeSource[], metadata: {model: string; status: string}) {
  const sourceRows = sources.map((source, index) => {
    const url = publicSourceUrl(source.representative_url || source.url);
    return `<li id="source-${index + 1}"><p>${url ? `<a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(source.title || url)}</a>` : escapeHtml(source.title || '来源链接不可用')}</p><p class="muted">${escapeHtml(nativePlatformName(source.platform))} · ${escapeHtml(nativeSourceDepth(source))}</p>${source.content ? `<details><summary>已保存内容摘录</summary><p class="excerpt">${escapeHtml(String(source.content).slice(0, 1800))}${String(source.content).length > 1800 ? '…' : ''}</p></details>` : '<p class="muted">未保存可展示的内容摘录。</p>'}</li>`;
  }).join('');
  const toc = headings.map(heading => `<li class="level-${heading.logicalDepth ?? heading.level}" style="margin-left:${Math.max(0, (heading.logicalDepth ?? heading.level) - 1) * 12}px"><a href="#${heading.id}">${escapeHtml(heading.displayText || heading.text)}</a></li>`).join('');
  return `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'"><title>${escapeHtml(title)}</title><style>body{margin:0;background:#eee7d8;color:#2c251f;font:16px/1.8 Georgia,'Noto Serif SC',serif}main{max-width:960px;margin:32px auto;padding:32px 44px;background:#fffdf7}a{color:#8b3e2e;overflow-wrap:anywhere}.native-citation,.sources li>p:first-child a{font-size:.875em;color:#6f665d;text-decoration-color:#b1a89b}.native-citation:hover,.native-citation:focus-visible{color:#41392f;text-decoration-color:#6f665d}.native-report-visual{margin:1.5em 0;break-inside:avoid}.native-report-visual img{display:block;width:100%;height:auto;max-height:560px;object-fit:contain}.native-report-visual figcaption{font-size:.875em;line-height:1.65;color:#6f665d;margin-top:.65em}.native-report-visual figcaption span{display:block}figcaption .native-citation{font-size:inherit}h1,h2,h3,h4,h5,h6{line-height:1.4;break-after:avoid}h1{font-size:2em}h2{margin-top:2em}table{border-collapse:collapse;width:100%;font-size:.9em}th,td{border:1px solid #cfc5b4;padding:8px;text-align:left;vertical-align:top}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f4efe4;padding:14px}blockquote{border-left:3px solid #b59b7e;padding-left:18px;margin-left:0}.muted{font:12px/1.6 system-ui,sans-serif;color:#6f665d}.excerpt{white-space:pre-wrap;font-size:13px}.toc{list-style:none;padding:0;font:14px/1.8 system-ui,sans-serif}.sources li{padding:12px 0;border-bottom:1px solid #ddd4c6}img,svg{max-width:100%}.native-table-scroll{max-width:100%;overflow-x:auto}.native-table-scroll th,.native-table-scroll td{min-width:140px;overflow-wrap:anywhere}@media(max-width:600px){main{margin:0;padding:22px}table{display:block;overflow-x:auto}}@media print{.native-table-scroll{overflow:visible}.native-table-scroll table{min-width:0!important;width:100%;table-layout:fixed}.native-table-scroll th,.native-table-scroll td{min-width:0;max-width:none;overflow-wrap:anywhere}body,main{background:white}main{margin:0;max-width:none;padding:0}nav{display:none}a{color:inherit}details{display:block}details>*{display:block}table{display:table;overflow:visible}tr{break-inside:avoid}p,li{orphans:3;widows:3}@page{margin:18mm}}${NUMBERED_REPORT_CSS}${REPORT_NOTE_CSS}</style></head><body><main><header><h1>${escapeHtml(title)}</h1><p class="muted">${escapeHtml(metadata.status)} · ${escapeHtml(metadata.model)} · 根据本任务已保存报告与来源导出</p></header><nav aria-label="目录"><ol class="toc">${toc}</ol></nav><article>${body}</article><section class="sources"><h2>资料来源与读取范围</h2><ol>${sourceRows}</ol></section></main></body></html>`;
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

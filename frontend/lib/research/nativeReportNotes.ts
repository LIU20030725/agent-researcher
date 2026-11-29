/** Remarks must be explicitly marked; never infer them from negative wording. */
const explicitPrefixes = ['备注：', '日期说明：', '口径说明：', '阅读范围：', '来源说明：'];
const legacyPrefixes = ['研究时间窗口为', '文献元数据校注：'];
export function markReportNotes(root: ParentNode) {
  let count = 0;
  root.querySelectorAll<HTMLElement>('p,blockquote').forEach(element => {
    if (element.parentElement?.closest('table,li,blockquote,figure,pre,code')) return;
    const prefixes = element.tagName === 'BLOCKQUOTE' ? explicitPrefixes : legacyPrefixes;
    if (prefixes.some(prefix => (element.textContent || '').trim().startsWith(prefix))) {
      element.classList.add('native-report-note'); count += 1;
    }
  });
  return count;
}
export const REPORT_NOTE_CSS = '.native-report-note{font-size:.9em;line-height:1.7;color:#6f665d;border-left:1px solid #c9beaa;padding:4px 0 4px 12px;margin:1.2em 0;box-shadow:none;font-style:normal}.native-report-note p{font-size:inherit;color:inherit;margin:.35em 0}.native-report-note a,.native-report-note a.native-citation{font-size:inherit;color:inherit}.native-report-note a:hover,.native-report-note a:focus{color:#433b33;text-decoration:underline}';

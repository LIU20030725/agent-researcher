/** Deterministic display labels only. The raw text and existing anchors remain binding keys. */
const prefixPattern = /^(?:第[零〇一二三四五六七八九十百千两0-9]+[章节篇部]\s*|[零〇一二三四五六七八九十百千两]+[、．.]\s*|[0-9]{1,3}(?:\.[0-9]{1,3})+(?:[、．.)）]\s*|\s+|(?=[\u3400-\u9fff]))|[0-9]{1,3}[、)）]\s*|[0-9]{1,3}\.\s+)/;
const appendices = new Set(['资料来源', '资料来源与读取范围']);
export function splitHeadingPrefix(text: string) {
  if (/^\s*\d+(?:\.\d+)+(?=伏|毫米|厘米|微米|纳米|米|牛顿|瓦|安培|欧姆|赫兹|摄氏|度|秒|分钟|小时|毫克|千克|克|吨|元|美元|人民币|英寸|比特|字节)/.test(text)) return {cleanText:text.trim(),prefixLength:0};
  const leading = text.length - text.trimStart().length, match = prefixPattern.exec(text.slice(leading));
  const count = match ? leading + match[0].length : 0;
  return {cleanText: text.slice(count).trim(), prefixLength: count};
}
export function chineseHeadingNumber(value: number): string {
  const digits = '零一二三四五六七八九';
  if (value < 10) return digits[value];
  if (value < 100) return (value < 20 ? '' : digits[Math.floor(value / 10)]) + '十' + (value % 10 ? digits[value % 10] : '');
  if (value < 1000) {const rest = value % 100; return digits[Math.floor(value / 100)] + '百' + (rest ? (rest < 10 ? '零' : rest < 20 ? '一' : '') + chineseHeadingNumber(rest) : '');}
  return String(value);
}
export function numberedHeadings<T extends {text: string; level: number; appendix?: boolean}>(items: T[], title = '') {
  const stack: number[] = []; let counters: number[] = [];
  const cleanTitle = splitHeadingPrefix(title).cleanText;
  return items.map((item, index) => {
    const {cleanText, prefixLength} = splitHeadingPrefix(item.text);
    const isTitle = index === 0 && item.level === 1 && !!cleanTitle && cleanText === cleanTitle;
    let logicalDepth = 0, prefix = '';
    if (!isTitle && !item.appendix) {
      while (stack.length && stack[stack.length - 1] >= item.level) stack.pop();
      stack.push(item.level); logicalDepth = stack.length;
      counters = counters.slice(0, logicalDepth);
      while (counters.length < logicalDepth) counters.push(0);
      counters[logicalDepth - 1] += 1;
      prefix = logicalDepth === 1 ? chineseHeadingNumber(counters[0]) + '、' : counters.join('.') + ' ';
    }
    return {...item, displayText: prefix + cleanText, logicalDepth, prefix, prefixLength, isTitle};
  });
}

export function numberDomHeadings(root: ParentNode, title = '', fresh = false) {
  const elements = [...root.querySelectorAll<HTMLElement>('h1,h2,h3,h4,h5,h6')].filter(element => !element.closest('pre,code'));
  const entries = elements.map((element, index) => {
    const raw = (!fresh && element.getAttribute('data-native-heading-raw')) || element.textContent || '';
    return {text: raw, level: Number(element.tagName.slice(1)), appendix: element.getAttribute('data-native-appendix') === 'true' || (index === elements.length - 1 && appendices.has(splitHeadingPrefix(raw).cleanText))};
  });
  const labels = numberedHeadings(entries, title);
  elements.forEach((element, index) => {
    const label = labels[index], hadRaw = !fresh && element.hasAttribute('data-native-heading-raw');
    if (!fresh) element.querySelectorAll('[data-native-heading-number]').forEach(node => node.remove());
    if (!hadRaw && label.prefixLength) {
      const walker = element.ownerDocument.createTreeWalker(element, 4), nodes: Text[] = [];
      while (walker.nextNode()) nodes.push(walker.currentNode as Text);
      let remaining = label.prefixLength;
      for (const node of nodes) {const count = Math.min(remaining, node.data.length); node.data = node.data.slice(count); remaining -= count; if (!remaining) break;}
    }
    element.setAttribute('data-native-heading-raw', label.text);
    element.setAttribute('data-native-heading-depth', String(label.logicalDepth));
    [...element.classList].filter(name => name.startsWith('native-heading-depth-') || name === 'native-report-title').forEach(name => element.classList.remove(name));
    if (label.isTitle) element.classList.add('native-report-title');
    else if (label.logicalDepth) element.classList.add('native-heading-depth-' + label.logicalDepth);
    if (label.prefix) {const span = element.ownerDocument.createElement('span'); span.setAttribute('data-native-heading-number', 'true'); span.textContent = label.prefix; element.prepend(span);}
  });
  return labels;
}

export const NUMBERED_REPORT_CSS = '.native-heading-depth-1{font-size:1.8em;line-height:1.3;margin-top:1.8em;font-weight:600}.native-heading-depth-2{font-size:1.45em;line-height:1.35;margin-top:1.7em;font-weight:600}.native-heading-depth-3{font-size:1.2em;line-height:1.4;margin-top:1.5em;font-weight:600}.native-heading-depth-4,.native-heading-depth-5,.native-heading-depth-6{font-size:1.05em;line-height:1.4;font-weight:600}.native-report-title{font-size:2.1em}.toc .level-1{font-size:16px;font-weight:600}.toc .level-2{font-size:14px}.toc .level-3{font-size:13px}.toc .level-4,.toc .level-5,.toc .level-6{font-size:12px}';

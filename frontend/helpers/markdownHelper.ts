import { remark } from 'remark';
import html from 'remark-html';
import remarkGfm from 'remark-gfm';
import { Compatible } from "vfile";
import DOMPurify from 'isomorphic-dompurify';

/**
 * Adds target="_blank" and rel="noopener noreferrer" attributes to all links in HTML content
 * @param htmlContent - The HTML content containing links
 * @returns The processed HTML with target="_blank" added to all links
 */
export const addTargetBlankToLinks = (htmlContent: string): string => {
  return htmlContent.replace(
    /<a(.*?)href="(.*?)"(.*?)>/gi,
    '<a$1href="$2"$3 target="_blank" rel="noopener noreferrer">'
  );
};

/**
 * Fixes the list item paragraph issue in HTML content
 * This specifically addresses the problem where numbered list items with bold text
 * have an extra line break between the marker and content
 * @param htmlContent - The HTML content with possible list formatting issues
 * @returns The processed HTML with fixed list formatting
 */
export const fixListItemParagraphIssue = (htmlContent: string): string => {
  // This regex looks for list items with a paragraph immediately inside
  // and removes the paragraph tags while preserving the content
  return htmlContent.replace(
    /<li>\s*<p>([\s\S]*?)<\/p>/g,
    '<li>$1'
  );
};

// CommonMark rejects a closing strong delimiter after Chinese punctuation when
// the next character is a letter or number. Repair only literal text left by the parser;
// escaped Markdown and code retain their original meaning.
export function remarkChineseStrong() {
  return (tree: any, file: any) => {
    const source = String(file);
    function visit(parent: any) {
      if (!Array.isArray(parent.children)) return;
      parent.children = parent.children.flatMap((node: any) => {
        if (node.type !== 'text') { visit(node); return [node]; }
        const start = node.position?.start?.offset, end = node.position?.end?.offset;
        if (start == null || end == null || source.slice(start, end) !== node.value) return [node];
        const pattern = /\*\*([^*\n]*[。！？；：，、）】》」』])\*\*(?=[\p{L}\p{N}])/gu;
        const parts: any[] = []; let cursor = 0;
        for (const match of node.value.matchAll(pattern)) {
          if (!/\p{Script=Han}/u.test(match[1])) continue;
          const index = match.index!;
          if (index > cursor) parts.push({type: 'text', value: node.value.slice(cursor, index)});
          parts.push({type: 'strong', children: [{type: 'text', value: match[1]}]});
          cursor = index + match[0].length;
        }
        if (!parts.length) return [node];
        if (cursor < node.value.length) parts.push({type: 'text', value: node.value.slice(cursor)});
        return parts;
      });
    }
    visit(tree);
  };
}

/**
 * Converts markdown to HTML with GitHub Flavored Markdown support and adds target="_blank" to links
 * @param markdown - The markdown content to convert
 * @returns Promise with the HTML content
 */
export const markdownToHtml = async (markdown: Compatible | string, numberFor?: (url: string) => number | undefined): Promise<string> => {
  try {
    const result = await remark()
      .use(remarkGfm) // Add GitHub Flavored Markdown support (tables, strikethrough, etc.)
      .use(remarkChineseStrong)
      .use(html, { sanitize: false })
      .process(markdown);
    
    // Get the HTML string
    let htmlString = result.toString();
    
    // Apply fixes
    htmlString = fixListItemParagraphIssue(htmlString);
    htmlString = addTargetBlankToLinks(htmlString);

    // Sanitize the final HTML to prevent XSS. Report content is derived from
    // untrusted sources (scraped web pages and LLM output) and is rendered via
    // dangerouslySetInnerHTML, so it must be sanitized before being returned.
    htmlString = DOMPurify.sanitize(htmlString, {ALLOWED_TAGS:['h1','h2','h3','h4','h5','h6','p','br','hr','pre','code','em','strong','blockquote','ul','ol','li','a','table','thead','tbody','tr','th','td','del'],ALLOWED_ATTR:['href','title','target','rel','colspan','rowspan'],ALLOW_DATA_ATTR:false});

    htmlString = htmlString.replace(/href="(?!https?:\/\/|#)[^"]*"/gi,'');
    // Restore only our fixed interaction attributes after sanitization, and only
    // against the caller's real source map. Never allow arbitrary class/data HTML.
    if (numberFor) htmlString = htmlString.replace(/<a\b((?:"[^"]*"|'[^']*'|[^'">])*)>(\d+)<\/a>/g, (anchor, attrs: string, visible: string) => {
      const href = attrs.match(/\bhref="([^"]*)"/)?.[1];
      const marker = attrs.match(/\btitle="research-citation:(\d+)"/)?.[1];
      const aria = attrs.match(/\baria-label="([^"]*)"/)?.[1];
      const n = Number(visible);
      if (!href || marker !== visible || !Number.isSafeInteger(n) || n < 1) return anchor;
      const decoded = href.replace(/&(?:amp|quot|lt|gt|apos|#39|#\d+|#x[\da-f]+);/gi, (entity: string) => {
        const named: Record<string,string> = {'&amp;':'&','&quot;':'"','&lt;':'<','&gt;':'>','&apos;':"'",'&#39;':"'"};
        if (named[entity.toLowerCase()]) return named[entity.toLowerCase()];
        const code = entity.toLowerCase().startsWith('&#x') ? parseInt(entity.slice(3,-1),16) : parseInt(entity.slice(2,-1),10);
        return code > 0 && code <= 0x10ffff ? String.fromCodePoint(code) : '';
      });
      if (!/^https?:\/\//i.test(decoded) || numberFor(decoded) !== n) return anchor;
      // Values below remain encoded by DOMPurify; only the known prefix is removed.
      const prefix = `来源 ${n}: `;
      const label = aria?.startsWith(prefix) ? aria.slice(prefix.length) : `来源 ${n}`;
      return `<sup class="cites"><a class="cite" href="${href}" data-cite="${n}" data-label="${label}" aria-label="来源 ${n}: ${label}">${n}</a></sup>`;
    });
    return htmlString;
  } catch (error) {
    console.error('Error converting Markdown to HTML:', error);
    return ''; // Handle error gracefully, return empty string or default content
  }
}; 

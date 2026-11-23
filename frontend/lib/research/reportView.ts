import type {Task} from './local';
import {reportPresentation} from './systemPresentation';
import {citationCounts,sourceKey,nonCode} from './citations';

export const readableWords=(text:string)=>{const plain=text.replace(/\[([^\]]*)\]\([^)]*\)/g,(_,label:string)=>/^\d+$/.test(label)?'':label).replace(/https?:\/\/\S+/g,'');return (plain.match(/[\p{Script=Han}]/gu)||[]).length+(plain.match(/[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*/g)||[]).length;};
const safeUrl=(value:unknown)=>{try{const u=new URL(String(value));return ['http:','https:'].includes(u.protocol)&&!u.username&&!u.password?u.href:undefined}catch{return undefined}};
export function reportView(task:Task){
 let markdown:string=reportPresentation(task).text;const origin=task.report_origin_revision??task.revision_id;
 const lineageValid=!task.codex_run||(task.codex_run.status==='success'&&task.codex_run.revision_id===origin);
 const snapshot=!lineageValid?undefined:origin===task.revision_id?task:(task.revisions||[]).find((r:Task)=>r.revision_id===origin&&r.report===task.report&&r.codex_run?.status==='success'&&r.codex_run?.revision_id===origin);
 const docs:Task[]=Array.isArray(snapshot?.documents)?snapshot.documents:(Array.isArray(task.documents)?task.documents:[]);const refs=new Map<string,Task>();const ambiguous=new Set<string>();
 for(const e of snapshot?.evidence||[]){if(refs.has(e.evidence_id))ambiguous.add(e.evidence_id);refs.set(e.evidence_id,e);}
 const sources:Task[]=[];const byUrl=new Map<string,Task>();
 for(const d of docs){const url=safeUrl(d.url);if(!url)continue;const key=sourceKey(url);if(!byUrl.has(key)){const s={n:sources.length+1,url,domain:new URL(url).hostname,path:new URL(url).pathname,addedAt:0,cited:false,citations:0,title:d.title||new URL(url).hostname,documentId:d.document_id,quotes:[] as string[]};sources.push(s);byUrl.set(key,s);}}
 const protectedParts=markdown.split(/(```[\s\S]*?```|~~~[\s\S]*?~~~|`[^`\n]*`)/g);markdown=protectedParts.map((part:string,index:number)=>index%2?part:part.replace(/\[([^\]\n]+)\](?!\()/g,(whole:string,id:string)=>{const e=refs.get(id);if(!e)return (/^[a-f0-9]{24}$/i.test(id)||(id.length>=32&&/^[a-zA-Z0-9:_-]+$/.test(id)))?'[引用未定位]':whole;if(ambiguous.has(id))return '[引用未定位]';const d=docs.find(d=>d.document_id===e.document_id);const url=safeUrl(d?.url);const source=url?byUrl.get(sourceKey(url)):undefined;if(!source)return '[引用未定位：本地或非网页来源]';if(typeof e.quote==='string'&&!source.quotes.includes(e.quote))source.quotes.push(e.quote);return `([${source.n}](${source.url.replace(/\(/g,'%28').replace(/\)/g,'%29')}))`;})).join('');
 markdown=nonCode(markdown,part=>part.replace(/(\(\[\d+\]\(https?:\/\/[^\s)]+\)\))(?:[ \t]+\1)+/g,'$1'));
 const counts=citationCounts(markdown);for(const s of sources){s.citations=counts.get(sourceKey(s.url))||0;s.cited=s.citations>0;}
 if(markdown.trim()){const headings=markdown.split(/(```[\s\S]*?```|~~~[\s\S]*?~~~|`[^`\n]*`)/g).filter((_,i)=>i%2===0).join('\n').match(/^# .+$/gm)||[];if(!headings.length)markdown=`# ${String(task.brief?.query||'研究报告').replace(/[\r\n]/g,' ')}\n\n${markdown}`;else{let first=true;markdown=nonCode(markdown,part=>part.replace(/^# (.+)$/gm,(line:string,title:string)=>{if(first){first=false;return line}return title.trim()===headings[0]!.slice(2).trim()?'':`## ${title}`;}));}}
 const references=sources.filter(s=>s.cited).map(s=>`${s.n}. [${String(s.title).replace(/[\[\]\r\n]/g,' ')}](${s.url})`).join('\n');
 const figureNotes=(task.source_images||[]).filter((a:Task)=>a.status==='cached'&&/^[a-f0-9]{64}$/.test(a.asset_id)).map((a:Task,i:number)=>`图 ${i+1}：${String(a.caption||'来源图片').replace(/[\r\n]/g,' ')}。来源：${safeUrl(a.source_url)||'未记录'}。仅保存来源图，未作视觉分析。`).join('\n\n');
 const exportMarkdown=markdown+(references?'\n\n## 参考来源\n\n'+references:'')+(figureNotes?'\n\n## 图示说明\n\n'+figureNotes:'');
 return {markdown,exportMarkdown,sources,counts,words:readableWords(markdown)};
}

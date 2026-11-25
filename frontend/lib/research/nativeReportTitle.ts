import {remark} from 'remark';
const plain=(node:any):string=>typeof node.value==='string'?node.value:(node.children||[]).map(plain).join('');
/** Navigation label only; report and confirmed query stay byte-for-byte intact. */
export function nativeReportTitle(report:string,query:string,nodeTitle?:string){
 const heading=(remark().parse(report) as any).children.find((node:any)=>node.type==='heading'&&node.depth===1);
 const value=(nodeTitle?.trim()||(heading?plain(heading).trim():'')||query.trim()||'研究报告').replace(/\s+/g,' ');
 return value.length>72?value.slice(0,71)+'…':value;
}

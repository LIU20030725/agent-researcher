import {uiLabel} from './labels';
type ArchiveEntry={status?:string;type:string;title:string;question:string};
export function archiveFilters(rows:ArchiveEntry[],mock:boolean){
 const values=[...new Set(rows.map(r=>mock?r.type:(r.status||'unknown')))];
 return [{value:'all',label:'全部'},...values.map(value=>({value,label:mock?value:uiLabel(value)}))];
}
export function visibleArchiveRows<T extends ArchiveEntry>(rows:T[],filter:string,search:string,mock:boolean){
 const valid=archiveFilters(rows,mock).some(f=>f.value===filter)?filter:'all';
 const term=search.trim().toLowerCase();
 return rows.filter(r=>(valid==='all'||(mock?r.type:r.status||'unknown')===valid)&&(!term||`${r.title} ${r.question}`.toLowerCase().includes(term)));
}

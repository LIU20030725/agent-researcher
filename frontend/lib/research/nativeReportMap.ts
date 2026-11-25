import type {NativeHeading} from './nativeReport';
export function visibleReportHeadings<T extends NativeHeading>(headings:T[],collapsed:string[]){
 const byId=new Map(headings.map(item=>[item.id,item]));
 return headings.filter(item=>{let parent=item.parent;while(parent){if(collapsed.includes(parent))return false;parent=byId.get(parent)?.parent||null;}return true;});
}
export function visibleSectionAncestor(id:string,headings:NativeHeading[],collapsed:string[]){
 const visible=new Set(visibleReportHeadings(headings,collapsed).map(item=>item.id)),byId=new Map(headings.map(item=>[item.id,item]));
 let current=id;while(current&&!visible.has(current))current=byId.get(current)?.parent||'';return current;
}

import {remark} from 'remark';
import remarkGfm from 'remark-gfm';
import {sourceLookup,NativeSource} from './nativeEvidence';
const referenceHeading=(value:string)=>/^(?:[\d一二三四五六七八九十.、\s]+)?(?:参考文献|参考资料|引用来源|资料来源|来源列表|参考链接|参考来源|references|bibliography|sources|works cited)\s*[:：]?$/i.test(value.trim());
const text=(node:any):string=>typeof node.value==='string'?node.value:(node.children||[]).map(text).join('');
/** Parse actual Markdown links, excluding code/images and bibliography sections. */
export function nativeInlineCitations(markdown:string,sources:NativeSource[]):Set<number>{
 const cited=new Set<number>();if(!markdown.trim())return cited;
 const tree=remark().use(remarkGfm).parse(markdown) as any,find=sourceLookup(sources),definitions=new Map<string,string>();
 for(const node of tree.children||[])if(node.type==='definition')definitions.set(String(node.identifier).toLowerCase(),node.url);
 let excludedDepth:number|null=null;
 const visit=(node:any)=>{if(['code','inlineCode','image','imageReference','html','definition','heading'].includes(node.type))return;
  const url=node.type==='link'?node.url:node.type==='linkReference'?definitions.get(String(node.identifier).toLowerCase()):undefined;
  if(url){const index=find(url);if(index!==undefined)cited.add(index);}
  for(const child of node.children||[])visit(child);
 };
 for(const node of tree.children||[]){
  if(node.type==='heading'){
   if(excludedDepth!==null&&node.depth<=excludedDepth)excludedDepth=null;
   if(referenceHeading(text(node)))excludedDepth=node.depth;
  }else if(node.type==='paragraph'&&referenceHeading(text(node)))excludedDepth=7;
  if(excludedDepth===null)visit(node);
 }
 return cited;
}

import type {BriefValue} from './brief';
import type {Task} from './local';
export const PLAN_SOURCES=['web','arxiv','bilibili','youtube','patents','x','local'];
export function sourceRoute(source:string,e:Task,caps:Task){
 const backend=e[source+'_backend']||({web:'public',bilibili:'raw',youtube:'official',patents:'serpapi'} as Task)[source];
 const root=caps[source];
 const info=source==='web'&&backend==='tavily'?root?.tavily:source==='bilibili'&&backend==='cli'?(root?.legacy_cli?{status:root.legacy_cli.available?'unverified':'unconfigured'}:undefined):['youtube','patents'].includes(source)?(root?.backends?.[backend]||(backend===({youtube:'official',patents:'serpapi'} as Task)[source]?root:undefined)):root;
 const status=info?.status||'unknown';
 const path=source==='local'?'本机已授权文件':source==='x'?'显式凭据的实验接口':backend==='public'||source==='arxiv'||backend==='raw'?'公开资料接口（无额外接口费用）':backend==='cli'?'本机命令行（内部请求数未知）':'账户免费额度（需已配置）';
 const reason=status==='unconfigured'?({bilibili:'未配置必要的签名辅助程序',youtube:'所选路径未配置',patents:'所选路径未配置或未启用',x:'实验接口、凭据或辅助程序未配置',local:'未配置允许读取的本地根目录',web:'所选路径未配置',arxiv:'所选路径未配置'} as Task)[source]:status==='unverified'?'已具备配置，真实可达待验证':status==='unknown'?'未取得后端配置状态':status==='disabled'?'后端已禁用此路径':['ready','configured','available'].includes(status)?'配置已就绪，实际访问仍需验证':'配置状态：'+status;
 return {backend,info,status,path,reason,configured:!!info&&!['unconfigured','disabled','unknown','unavailable'].includes(status)};
}
export function sourcePlan(brief:BriefValue,caps:Task={}){
 const e=brief.enhanced||{}, selected:string[]=brief.report_source==='local'?['local']:brief.report_source==='hybrid'?[...new Set([...(e.sources||['web']),'local'])]:(e.sources||['web']).filter((s:string)=>s!=='local');
 const results=Number.isInteger(e.max_results)&&e.max_results>=1?e.max_results:2;let used=0;let unknownPrefix=false;
 const rows=selected.map(source=>{const route=sourceRoute(source,e,caps);const direct=source==='web'&&Array.isArray(e.source_urls)&&e.source_urls.length>0;
let minimum:number|null=null,planned:number|null=null,operation='请求数未确定';
if(source==='local'){minimum=0;planned=0;operation='本地读取，不计HTTP请求'}
else if(direct){minimum=1;planned=e.source_urls.length;operation='直接读取所选网页，不执行搜索'}
else if(source==='arxiv'){minimum=1;planned=1;operation='搜索并保存论文摘要，不读取全文'}
else if(source==='bilibili'&&route.backend==='raw'){minimum=3;planned=2+results;operation='签名准备 搜索 逐条详情'}
else if(source==='web'&&route.backend==='tavily'){minimum=3;planned=2+results;operation='免费额度检查 搜索 逐条读取'}
else if(source==='patents'&&route.backend==='serpapi'){minimum=4;planned=(1+results)*2;operation='每次搜索/详情前分别检查免费额度'}
else if(source==='x'){minimum=4;planned=3+results;operation='主页/脚本准备 搜索 逐条详情'}
else if(['web','youtube','patents'].includes(source)&&['public','official'].includes(route.backend)){minimum=2;planned=1+results;operation='搜索 逐条读取'}
const start=used;if(planned!==null)used+=planned;else unknownPrefix=true;return {source,...route,minimum,planned,operation,start,end:used,covered:!unknownPrefix&&planned!==null&&used<=(e.max_source_calls??0)}});

 return {selected,rows,budget:e.max_source_calls??0,results,total:rows.every(r=>r.planned!==null)?used:null};
}
/** Suggested public routes are applied only by an explicit user action. No budget changes. */
export function suggestedPublicPlan(brief:BriefValue,caps:Task){
 const e={...brief.enhanced,web_backend:'public',bilibili_backend:'raw',youtube_backend:'public',patents_backend:'public'};
 const sources=['web','arxiv','bilibili','youtube','patents'].filter(s=>sourceRoute(s,e,caps).configured);
 return sources.length?{...brief,report_source:'web',enhanced:{...e,sources}}:brief;
}

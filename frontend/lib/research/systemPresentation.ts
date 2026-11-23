import {uiLabel} from './labels';
const messages:Record<string,string>={
 'Task call limit reached; no request sent.':'任务来源调用预算已用尽，未发送请求。',
 'This revision call limit reached; prior unused budget cannot be borrowed.':'本次修订的来源预算已用尽，不能借用历史剩余额度。',
 'Revision reuses saved documents; semantic condition assessment remains unverified. Supplemental search runs only when explicitly requested.':'本次修订复用已保存文档，条件含义仍未经核实；只有明确请求时才执行补充搜索。',
 'Original report retained unchanged; not regenerated for additional URLs/current filters.':'原报告保持不变，尚未根据追加链接或当前筛选重新生成。',
 'Source resume requires explicit queries/source budget and no model budget.':'恢复来源需要明确的检索词或新增来源预算，且不能同时设置模型预算。',
};
/** Only use on protocol-owned diagnostic fields, never source text or model prose. */
export function systemMessage(raw:string):string|undefined{
 if(messages[raw])return messages[raw];
 const prefixed=/^(web|youtube|bilibili|arxiv|patents|x|local): (.*)$/.exec(raw);
 return prefixed&&messages[prefixed[2]]?uiLabel(prefixed[1])+'：'+messages[prefixed[2]]:undefined;
}
export type UiIssue={message:string;detail?:unknown};
export function apiIssue(status:number,raw:any):UiIssue{
 const detail=raw?.detail??raw?.error??raw;
 const texts=typeof detail==='string'?[detail]:Array.isArray(detail)?detail.map(x=>String(x.msg||'')):[];
 const known=texts.map(x=>systemMessage(x.replace(/^Value error, /,''))).filter(Boolean);
 return {message:known.join('；')||`请求未完成（HTTP ${status}），请检查输入、预算和后端状态。`,detail:raw};
}
export function toIssue(error:unknown):UiIssue{
 if(error instanceof Error){const detail=(error as Error&{detail?:unknown}).detail;return {message:systemMessage(error.message)||(/[\u3400-\u9fff]/.test(error.message)?error.message:'操作未完成，请查看原始诊断。'),detail:detail??(!/[\u3400-\u9fff]/.test(error.message)?error.message:undefined)}}
 return {message:'操作未完成，请查看原始诊断。',detail:error};
}
function fixedReport(task:any,zh:boolean):string|null{
 // Legacy snapshots omit gaps. Recover only a closed catalog of system diagnostics;
 // the complete reconstructed report must still match byte-for-byte below.
 if(task.gaps===undefined){
  const report:string=typeof task.report==='string'?task.report:'';
  const marker='\n\n## Gaps';
  const at=report.lastIndexOf(marker);
  if(at<0)return null;
  const tail=report.slice(at+marker.length);
  const rows=tail===''?[]:tail.startsWith('\n')?tail.slice(1).split('\n'):null;
  if(!rows||rows.some(row=>!row.startsWith('- ')||!systemMessage(row.slice(2))))return null;
  task={...task,gaps:rows.map(row=>row.slice(2))};
 }
 if(task.brief?.generate_report!==false||task.model_run||!Array.isArray(task.documents)||!Array.isArray(task.brief.hard_conditions)||!Array.isArray(task.gaps))return null;
 if(task.documents.length&&!Array.isArray(task.source_selection?.excluded))return null;
 const lines=['# '+task.brief.query,'',zh?'系统生成的来源采集记录，未进行模型综合；各来源标注实际读取层级。':'Collected source records; no model synthesis. Reading depth is listed per source.','',zh?'## 硬性条件（未经核实）':'## Hard conditions (unverified)',...task.brief.hard_conditions.map((x:string)=>'- '+x),'',zh?'## 来源':'## Sources','文字排除仅匹配标题/简介，不代表语义理解；日期未知不自动排除。'];
 for(const doc of task.documents){
  const excluded=(task.source_selection?.excluded||[]).find((e:any)=>e.document_id===doc.document_id);const reasons=[];
  for(const reason of excluded?.reasons||[]){
   if(reason.kind==='excluded_literal_match')reasons.push('命中排除词：'+reason.terms.join('、')+'（仅标题/简介文字匹配）');
   else if(reason.kind==='excluded_date')reasons.push('发布日期不在范围内');
   else if(reason.kind==='excluded_domain_scope')reasons.push('不在所选网站范围');
   else return null;
  }
  const label=excluded?'保留原始记录但本轮排除：'+reasons.join('；'):'当前过滤后候选；相关性与硬条件未核实';
  lines.push(`- ${doc.title} — ${doc.url} (${zh?uiLabel(doc.read_depth):doc.read_depth}) — ${label}`);
 }
 lines.push('',zh?'## 缺口':'## Gaps',...task.gaps.map((x:string)=>'- '+(zh?(systemMessage(x)||(/[\u3400-\u9fff]/.test(x)?x:'存在系统诊断，详见下方原始报告。')):x)));
 return lines.join('\n');
}
/** Exact reconstruction, not substring replacement. A matching historical record proves a retained report's template. */
export function reportPresentation(view:any,priorSnapshots:any[]=[]){
 const original=typeof view.report==='string'?view.report:'';
 for(const candidate of [view,...priorSnapshots]){
  if(candidate.report!==original)continue;
  const legacy=fixedReport(candidate,false);
  if(legacy!==null&&original===legacy)return {text:fixedReport(candidate,true)!,systemGenerated:true};
 }
 return {text:original,systemGenerated:false};
}

import {researchFetch} from '@/lib/research/hostApp';
export type ReportQuestion = {expected_report_hash:string; idempotency_key:string; message:string};
export type ReportTurn = {turn_id:string; task_id:string; report_hash:string; status:string; request:ReportQuestion; model?:string; error?:string; outcome_unknown?:boolean; context?:{report_partial?:boolean;report_truncated?:boolean;sources_truncated?:boolean}; answer:null|{answer:string;evidence:string[];inferences:string[];references:{source_id:string;title:string;url:string;read_depth:string}[]}};
export type ReportConversationState = {task_id:string;report_hash:string;available:boolean;reason?:string;turns:ReportTurn[]};
export const reportTurnActive=(turn:ReportTurn)=>['queued','running'].includes(turn.status);
export const reportTurnLabels:Record<string,string>={queued:'等待回答',running:'正在回答',completed:'回答已保存',failed:'回答未完成',cancelled:'已取消',interrupted:'已中断'};
export async function reportChatRequest<T>(path:string,body?:unknown):Promise<T>{
 const response=await researchFetch('/api/local/api/native'+path,{method:body===undefined?'GET':'POST',headers:{'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body),cache:'no-store'});
 if(!response.ok)throw Object.assign(new Error(response.status===409?'报告状态已变化，或已有追问正在处理。请刷新记录后核对。':response.status===422?'追问未受理，请检查消息和报告版本。':response.status===403?'当前服务不允许提交追问。':response.status===404?'未找到这份报告或追问记录。':'请求未完成，请检查研究服务和 API 配置。'),{status:response.status});
 return response.json();
}

import {card,type Task} from './local';
import type {BriefValue} from './brief';
export const CODEX_RESEARCH_SOURCES=['web','arxiv','bilibili','youtube','patents','x'];
export function codexResearchRequest(query:string,brief:BriefValue,model:string,maxTurns:number,key:string){
 const b:Task=card(query.trim(),brief);
 if(!b.query||!model)throw new Error('请填写研究问题并选择 Codex 模型。');
 if(![3,4].includes(maxTurns))throw new Error('Codex 调研最多轮数请选择 3 或 4。');
 if(!/^[a-f0-9]{32}$/.test(key))throw new Error('任务标识无效，请重新打开调研入口。');
 if(!b.sources.length||b.sources.some((s:string)=>!CODEX_RESEARCH_SOURCES.includes(s)))throw new Error('Codex 调研目前支持所选在线平台，请取消本地文件来源。');
 if(b.source_urls?.length||b.local_files?.length)throw new Error('此入口会从问题规划检索，请清空指定网页链接和本地路径，或使用原有资料采集入口。');
 if(!Number.isInteger(b.max_source_calls)||b.max_source_calls<1||b.max_source_calls>10)throw new Error('请将来源请求上限设为 1–10；0 预算不会启动调研。');
 if(b.generate_report)throw new Error('请关闭 API 自动报告，Codex 调研会使用所选 Codex 模型。');
 for(const [source,backend] of Object.entries({web:'public',bilibili:'raw',youtube:'public',patents:'public'})){if(b.sources.includes(source)&&b[source+'_backend']&&b[source+'_backend']!==backend)throw new Error('请明确改用公开免费路径后启动 Codex 调研。')}
 return {brief:b,model,max_turns:maxTurns,idempotency_key:key};
}
export const researchPhaseLabel=(phase?:string)=>({planning:'规划检索',collecting:'采集资料',reviewing:'审阅资料',supplementing:'按缺口补搜',reviewing_supplement:'复核补搜资料',synthesizing:'撰写报告',finished:'流程结束'}[phase||'']||'等待阶段记录');
export const researchStateLabel=(state?:string)=>({queued:'等待开始',running:'调研进行中',success:'调研完成',partial:'本次调研未完整完成',failed:'调研失败',cancelled:'调研已取消'}[state||'']||'状态未记录');

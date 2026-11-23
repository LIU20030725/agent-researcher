 'use client';
import {useRef,useState} from 'react';
import type {BriefValue} from '@/lib/research/brief';
import {card,type Task} from '@/lib/research/local';
import {codexErrorText,codexReady} from '@/lib/research/codex';
import {codexResearchRequest,researchPhaseLabel,researchStateLabel} from '@/lib/research/codexResearch';
import {toIssue,type UiIssue} from '@/lib/research/systemPresentation';
import {uiLabel} from '@/lib/research/labels';
import {ConnectionInfo,ModelChoice,useConnection,useCodexModel} from './Codex';
import {ErrorNotice} from './SystemNotice';
import {Technical} from './Enhanced';

export function CodexResearchStart({query,brief,disabled,onStart,onClose,onUseFreeRoutes}:{query:string;brief:BriefValue;disabled:boolean;onStart:(payload:Task)=>Promise<void>;onClose:()=>void;onUseFreeRoutes:()=>void}){
 const connection=useConnection(),model=useCodexModel(connection.status);
 const [turns,setTurns]=useState(3),[error,setError]=useState<UiIssue>();
 const attempt=useRef<{fingerprint:string;key:string}>();const lock=useRef(false);
 const selected:Task=card(query,brief);
 const incompatible=selected.generate_report||Object.entries({web:'public',bilibili:'raw',youtube:'public',patents:'public'}).some(([source,backend])=>selected.sources.includes(source)&&selected[source+'_backend']&&selected[source+'_backend']!==backend);
 const allowedTurns=connection.status?.research_max_turns||[];
 async function start(){if(lock.current||disabled)return;lock.current=true;setError(undefined);try{
 const fingerprint=JSON.stringify({query,brief,model:model.value,turns});
 if(attempt.current?.fingerprint!==fingerprint)attempt.current={fingerprint,key:crypto.randomUUID().replaceAll('-','')};
 await onStart(codexResearchRequest(query,brief,model.value,turns,attempt.current!.key));
 }catch(e){setError(toIssue(e))}finally{lock.current=false}}
 return <section className="my-6 border-y border-rule py-5" aria-label="使用 Codex 调研">
 <div className="flex items-center justify-between gap-3"><h2 className="font-display text-xl">使用 Codex 调研</h2><button type="button" className="gr-btn-line" disabled={disabled} onClick={onClose}>收起</button></div>
 <p className="my-3 text-sm">从当前问题规划检索、采集所选平台资料、审阅缺口并生成报告。一次确认后自动执行这些步骤。</p>
 <ConnectionInfo {...connection}/><div className="my-4 grid gap-4 sm:grid-cols-2"><ModelChoice status={connection.status} disabled={disabled||connection.checking} value={model.value} onChange={model.setValue}/><label className="text-sm">Codex 最多轮数<select aria-label="Codex 调研最多轮数" className="mt-1 w-full border border-rule bg-paper-hi px-3 py-2" value={turns} disabled={disabled} onChange={e=>setTurns(Number(e.target.value))}><option value={3}>3 轮 · 规划、审阅、报告</option><option value={4}>4 轮 · 额外复核补搜资料</option></select></label></div>
 <p className="text-sm">本次平台：{selected.sources.map(uiLabel).join('、')||'未选择'}。来源请求上限：{selected.max_source_calls} 次；每平台最多 {selected.max_results} 条。</p>
 <p className="mt-2 text-xs text-ink-3">本次采用网页、视频和专利的公开免费路径，B站使用公开签名接口；X仍需已有有效配置。规划与补搜共用当前来源预算，不购买接口或自动切换付费服务。Codex占用现有账号用量，轮数不是固定token金额。</p>
 <p className="mt-2 text-xs text-ink-3">模型只负责规划、审阅和写作；平台资料由本项目免费适配器读取。此入口不是 Codex 原生联网搜索。最多补搜一批，不额外增加来源预算。</p>
 {selected.max_source_calls===0&&<p className="mt-3 text-sm text-rubric">当前来源预算为 0。请在上方来源计划设置 1–10 次后启动。</p>}
 {connection.status&&connection.status.research_enabled!==true&&<p className="mt-3 text-sm text-rubric">{codexErrorText(connection.status.research_disabled_reason)||'当前后端尚未开放 Codex 调研，请更新并检查连接。'}</p>}
 <ErrorNotice issue={error||null}/>{incompatible&&<div className="my-3 text-sm"><p>当前包含账户接口或 API 自动报告设置。Codex 调研需要明确选择公开路径。</p><button type="button" className="gr-btn-line mt-2" disabled={disabled} onClick={onUseFreeRoutes}>改用公开路径并关闭 API 自动报告</button></div>}<button type="button" className="gr-btn mt-4" disabled={disabled||incompatible||connection.checking||!query.trim()||!model.value||!codexReady(connection.status)||connection.status?.research_enabled!==true||!allowedTurns.includes(turns)||selected.max_source_calls===0} onClick={()=>void start()}>{disabled?'正在创建任务…':'确认使用 Codex 调研'}</button>
 </section>
}

export function CodexResearchProgress({task,historical,busy,onCancel}:{task:Task;historical:boolean;busy:boolean;onCancel:()=>void}){
 const run=task.codex_research;if(!run)return null;const running=['queued','running'].includes(run.status);
 return <section className="my-4 border-b border-rule pb-4" aria-label="Codex 调研进度">
 <div className="flex flex-wrap items-center justify-between gap-3"><h2 className="font-display text-lg">Codex 调研 · {researchPhaseLabel(run.phase)}</h2><span role="status" className="text-sm">{researchStateLabel(run.status)}</span></div>
 <p className="mt-2 text-xs text-ink-3">{run.model||'模型未记录'} · 已预留 {run.turns_reserved??'未记录'} / {run.max_turns??'未记录'} 轮 · 来源请求 {task.calls_reserved??'未记录'} / {task.brief?.max_source_calls??'未记录'}</p>
 <ol aria-label="调研阶段" className="my-3 flex flex-wrap gap-3 text-sm">{['planning','collecting','reviewing',...(run.phase==='supplementing'||run.phase==='reviewing_supplement'?['supplementing','reviewing_supplement']:[]),'synthesizing'].map(p=><li key={p} aria-current={run.phase===p?'step':undefined} className={run.phase===p?'text-rubric':'text-ink-3'}>{researchPhaseLabel(p)}</li>)}</ol>
 {run.error&&<ErrorNotice issue={{message:codexErrorText(run.error)||'本次 Codex 调研未完成，请查看运行记录中的具体原因。',detail:run.error}}/>}
 {running&&!historical&&<button type="button" className="gr-btn-line" disabled={busy} onClick={onCancel}>取消本次调研</button>}
 <details className="mt-3"><summary className="cursor-pointer text-sm">查看检索计划与审阅结果</summary>
 {run.plan&&<div className="my-3"><h3 className="font-display text-lg">检索计划</h3><p className="my-2 text-sm">{run.plan.objective}</p><ul className="space-y-2 text-sm">{(run.plan.queries||[]).map((q:Task,i:number)=><li key={i} className="border-t border-rule-soft pt-2"><strong>{uiLabel(q.platform)}</strong> · {q.question}<p className="text-xs text-ink-3">检索词：{q.query} · 最多 {q.max_results} 条</p></li>)}</ul></div>}
 <ResearchReview review={run.review} task={task} title="资料审阅"/>
 <ResearchReview review={run.supplement_review} task={task} title="补搜复核"/>
 {!run.plan&&<p className="my-3 text-sm text-ink-3">尚未保存检索计划。</p>}
 <Technical title="Codex轮次记录" value={run.turns}/></details>

 </section>
}

function ResearchReview({review,task,title}:{review:Task|undefined;task:Task;title:string}){
 if(!review)return null;
 return <div className="my-4"><h3 className="font-display text-lg">{title}</h3><ul className="my-2 space-y-2 text-sm">{(review.documents||[]).map((r:Task,i:number)=><li key={i}><span className="font-medium">{(task.documents||[]).find((d:Task)=>d.document_id===r.document_id)?.title||'资料标识未匹配'}</span> · {({relevant:'相关',uncertain:'待确认',irrelevant:'不相关'} as Task)[r.relevance]||'未记录'}<p className="text-ink-3">{r.reason}</p></li>)}</ul>{!!review.gaps?.length&&<><h4 className="text-sm">待补证据</h4><ul className="my-2 list-disc pl-5 text-sm">{review.gaps.map((g:string,i:number)=><li key={i}>{g}</li>)}</ul></>}{!!review.supplemental_queries?.length&&<details><summary className="cursor-pointer text-sm">补搜建议（执行结果以来源记录为准）</summary><ul className="mt-2 text-sm">{review.supplemental_queries.map((q:Task,i:number)=><li key={i}>{uiLabel(q.platform)}：{q.query} · 最多 {q.max_results} 条</li>)}</ul></details>}</div>
}

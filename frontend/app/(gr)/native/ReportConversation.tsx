'use client';
import {useEffect,useRef,useState} from 'react';
import {ReportQuestion,ReportTurn,ReportConversationState,reportChatRequest,reportTurnActive,reportTurnLabels} from '@/lib/research/nativeReportConversation';
import {nativeModelFailure,nativeSourceDepth} from '@/lib/research/nativePresentation';
import {publicSourceUrl} from '@/lib/research/nativeReport';

export default function ReportConversation({taskId}:{taskId:string}){
 const [state,setState]=useState<ReportConversationState|null>(null),[message,setMessage]=useState(''),[error,setError]=useState(''),[syncError,setSyncError]=useState('');
 const [busy,setBusy]=useState(false),[pending,setPending]=useState<ReportQuestion|null>(null),[refresh,setRefresh]=useState(0);
 const lock=useRef(false),pendingRef=useRef<ReportQuestion|null>(null);
 const storageKey='native-report-question:'+taskId;
 function clearPending(){pendingRef.current=null;setPending(null);try{localStorage.removeItem(storageKey);}catch{}}
 useEffect(()=>{try{const saved=JSON.parse(localStorage.getItem(storageKey)||'null');if(saved&&/^[a-f0-9]{32}$/.test(saved.idempotency_key)&&/^[a-f0-9]{64}$/.test(saved.expected_report_hash)&&typeof saved.message==='string'){pendingRef.current=saved;setPending(saved);}}catch{}},[storageKey]);
 useEffect(()=>{let disposed=false,inflight=false;
  async function load(){if(inflight)return;inflight=true;try{const row=await reportChatRequest<ReportConversationState>('/tasks/'+taskId+'/report-turns');if(!disposed){setState(row);setSyncError('');if(pendingRef.current&&row.turns.some(turn=>turn.request.idempotency_key===pendingRef.current?.idempotency_key))clearPending();}}catch(e){if(!disposed)setSyncError(e instanceof Error?e.message:'对话同步失败。');}finally{inflight=false;}}
  void load();const timer=setInterval(()=>void load(),2500);return()=>{disposed=true;clearInterval(timer);};
 },[taskId,refresh,storageKey]);
 const active=state?.turns.some(reportTurnActive);
 async function send(original?:ReportQuestion){
  if(lock.current||active||(!original&&(!state?.available||!message.trim()||pending)))return;
  lock.current=true;setBusy(true);setError('');
  const request=original||{expected_report_hash:state!.report_hash,idempotency_key:crypto.randomUUID().replace(/-/g,''),message:message.trim()};
  try{localStorage.setItem(storageKey,JSON.stringify(request));pendingRef.current=request;setPending(request);
   const turn=await reportChatRequest<ReportTurn>('/tasks/'+taskId+'/report-turns',request);
   setState(row=>row?{...row,turns:[...row.turns.filter(item=>item.turn_id!==turn.turn_id),turn]}:row);clearPending();setMessage('');setRefresh(v=>v+1);
  }catch(e){if([403,404,409,422].includes((e as {status?:number}).status||0)){clearPending();setMessage(request.message);setRefresh(v=>v+1);}setError(e instanceof Error?e.message:'发送结果尚未确认。');}finally{lock.current=false;setBusy(false);}
 }
 async function cancel(turn:ReportTurn){if(lock.current)return;lock.current=true;setBusy(true);setError('');try{const updated=await reportChatRequest<ReportTurn>('/report-turns/'+turn.turn_id+'/cancel',{});setState(row=>row?{...row,turns:row.turns.map(item=>item.turn_id===turn.turn_id?updated:item)}:row);setRefresh(v=>v+1);}catch(e){setError(e instanceof Error?e.message:'取消结果未确认，请刷新查看。');}finally{lock.current=false;setBusy(false);}}
 return <details className="mt-10 border-t border-ink/20 pt-5"><summary className="cursor-pointer font-display text-xl">追问这份报告</summary>
  <p className="mt-3 text-xs text-ink/55">基于固定报告与已保存来源回答。发送使用已配置 API，产生模型 token 费用；不会修改报告或开始新调研。</p>
  {syncError&&<p role="alert" className="mt-3 text-xs text-rubric">{syncError}</p>}
  <div className="mt-5 max-h-[640px] space-y-6 overflow-y-auto" aria-live="polite">{!state?<p className="text-sm text-ink/55">正在读取追问记录…</p>:state.turns.map(turn=><article key={turn.turn_id} className="border-b border-ink/10 pb-5">
   <p className="text-[11px] text-ink/45">你</p><p className="mt-2 whitespace-pre-wrap break-words text-sm">{turn.request.message}</p>
   <p className="mt-4 text-[11px] text-ink/45">{turn.model||'模型'} · {reportTurnLabels[turn.status]||'状态待确认'}</p>
   {turn.answer&&<div className="mt-2 space-y-3 text-sm leading-relaxed text-ink/75"><p className="whitespace-pre-wrap break-words">{turn.answer.answer}</p>{turn.answer.evidence?.length>0&&<div><p className="text-xs text-ink/50">资料依据</p><ul className="mt-2 list-disc space-y-1 pl-5">{turn.answer.evidence.map((item,index)=><li key={index}>{item}</li>)}</ul></div>}{turn.answer.inferences?.length>0&&<div><p className="text-xs text-ink/50">推断 · 未独立验证</p><ul className="mt-2 list-disc space-y-1 pl-5">{turn.answer.inferences.map((item,index)=><li key={index}>{item}</li>)}</ul></div>}<ul className="space-y-2 text-xs">{turn.answer.references?.map((reference,index)=><li key={reference.source_id||index}>{publicSourceUrl(reference.url)?<a className="text-rubric underline underline-offset-4" href={publicSourceUrl(reference.url)!} target="_blank" rel="noopener noreferrer">{reference.title||reference.url} ↗</a>:reference.title} · {nativeSourceDepth(reference)}</li>)}</ul></div>}
   {turn.status==='failed'&&<p className="mt-2 text-xs text-rubric">{turn.error==='unconfigured'?'本机 API 尚未配置。':turn.error==='invalid_model_response'?'模型回答格式无效，未保存为有效回答。':nativeModelFailure(turn.error).message}</p>}
   {['cancelled','interrupted'].includes(turn.status)&&<p className="mt-2 text-xs text-ink/55">已保存记录仍可查看，未自动重发。</p>}
   {turn.outcome_unknown&&<p className="mt-2 text-xs text-ink/55">模型请求可能已发送，结果未确认。</p>}
   {(turn.context?.report_partial||turn.context?.report_truncated||turn.context?.sources_truncated)&&<p className="mt-2 text-xs text-ink/50">本次回答使用了范围受限的报告或来源内容。</p>}
   {reportTurnActive(turn)&&<button type="button" disabled={busy} onClick={()=>void cancel(turn)} className="mt-3 text-xs text-rubric underline disabled:opacity-40">取消本次回答</button>}
  </article>)}</div>
  {error&&<p role="alert" className="mt-4 text-xs text-rubric">{error}</p>}
  {pending&&<div className="mt-4 text-xs text-ink/65"><p>上次发送结果尚未确认，重试会复用同一请求。</p><details className="mt-2"><summary className="cursor-pointer">查看原消息</summary><p className="mt-2 whitespace-pre-wrap">{pending.message}</p></details><button type="button" disabled={busy||active} onClick={()=>void send(pending)} className="mt-2 underline disabled:opacity-40">重试原消息</button></div>}
  <form className="mt-5" onSubmit={event=>{event.preventDefault();void send();}}><label className="sr-only" htmlFor={'report-question-'+taskId}>追问这份报告</label><textarea id={'report-question-'+taskId} className="min-h-24 w-full border border-ink/25 bg-paper-hi px-3 py-2 text-sm disabled:opacity-50" placeholder="例如：这项结论有哪些证据和局限？" maxLength={8000} value={message} onChange={event=>setMessage(event.target.value)} disabled={busy||active||!!pending}/><div className="mt-3 flex items-center justify-between gap-3"><p className="text-xs text-ink/50">{active?'正在回答':state&&!state.available?(state.reason==='api_provider_required'?'请在原 Codex 对话中继续解释报告。':state.reason==='report_unavailable'?'尚无已保存报告可供追问。':'当前报告暂不可追问。'):'如需新增资料，请另建深入研究。'}</p><button className="gr-btn disabled:opacity-40" type="submit" disabled={busy||active||!!pending||!state?.available||!message.trim()}>发送</button></div></form>
 </details>;
}

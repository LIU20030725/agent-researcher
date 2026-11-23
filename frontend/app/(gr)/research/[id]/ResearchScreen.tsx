 'use client';
import {toIssue,reportPresentation} from '@/lib/research/systemPresentation';
import {ErrorNotice,SystemNotice} from '../../_components/SystemNotice';
import {uiLabel,uiDate} from '@/lib/research/labels';
import {useEffect,useRef,useState} from 'react';
import {api,active,taskRun,download,type Task} from '@/lib/research/local';
import {reportLabel} from '@/lib/research/brief';
import RunScreen from '../../_components/RunScreen';
import TaskEvidence,{EvidenceRecords} from '../../_components/TaskEvidence';
import ResearchCoverage from '../../_components/ResearchCoverage';
import SourceImages from '../../_components/SourceImages';
import {CodexResearchProgress} from '../../_components/CodexResearch';
import {CodexReport} from '../../_components/Codex';
import {Field,Technical,lines} from '../../_components/Enhanced';
export default function ResearchScreen({id}:{id:string}){
 const [task,setTask]=useState<Task>(),[error,setError]=useState<any>(''),[revision,setRevision]=useState('current'),[busy,setBusy]=useState(false),[caps,setCaps]=useState<Task>({}),[conditions,setConditions]=useState(''),[exclusions,setExclusions]=useState(''),[urls,setUrls]=useState(''),[queries,setQueries]=useState(''),[budget,setBudget]=useState(0),[modelLimit,setModelLimit]=useState(1);const [panel,setPanel]=useState('');const generation=useRef(0),locked=useRef(false),loaded=useRef(false);
 async function refresh(){const g=++generation.current;try{const t=await api('/api/research/'+id);if(g===generation.current&&!locked.current){setTask(t);if(!loaded.current){setConditions((t.brief.hard_conditions||[]).join('\n'));setExclusions((t.brief.exclusions||[]).join('\n'));loaded.current=true}}}catch(e){if(g===generation.current)setError(toIssue(e))}}
 useEffect(()=>{api('/api/sources').then(setCaps).catch(()=>{});void refresh();const timer=setInterval(()=>{if(!locked.current)void refresh()},2000);return()=>{generation.current++;clearInterval(timer)}},[id]);
 async function mutate(action:string,payload:Task={}){if(locked.current||revision!=='current')return;locked.current=true;setBusy(true);generation.current++;setError('');try{const t=await api('/api/research/'+id+'/'+action,payload);setTask(t);setUrls('')}catch(e){setError(toIssue(e))}finally{locked.current=false;setBusy(false)}}
 function additions(){const list=lines(urls);if(list.length>5)throw new Error("最多追加 5 个链接。");if(list.length&&!caps.web?.additional_source_urls)throw new Error("后端不支持追加链接。");if(!Number.isInteger(budget)||budget<0||budget>10)throw new Error("新增来源预算必须为 0–10。");const q:Task={};for(const row of lines(queries)){const at=row.indexOf(':');if(at<1)throw new Error("请使用“来源标识: 检索词”，每行一项。");q[row.slice(0,at).trim()]=row.slice(at+1).trim()}return {supplemental_queries:q,additional_source_calls:budget,...(list.length?{additional_source_urls:list}:{})}}
 function action(fn:()=>void){try{fn()}catch(e){setError(toIssue(e))}}
 if(!task)return <main className="mx-auto max-w-[860px] px-8 py-16"><ErrorNotice issue={error}/>{!error&&<p>正在打开任务…</p>}<button className="gr-btn-line mt-4" onClick={refresh}>刷新</button></main>;
 const historical=revision!=='current',view=historical?(task.revisions||[]).find((r:Task)=>String(r.revision_id)===revision):task;if(!view)return <p>历史快照不可用。</p>;const blocked=busy||historical||active(task);const display=reportPresentation(view,historical?[]:task.revisions||[]);const run=taskRun({...view,report:display.text});
 return <>
 <section className="mx-auto max-w-[1280px] px-5 pt-6 sm:px-8">
 <div className="flex flex-wrap items-center gap-3 border-b border-rule pb-4">
 <span className="gr-meta">{historical?'历史快照':uiLabel(task.status)}</span>
 <select aria-label="查看修订版本" className="border border-rule bg-paper px-2 py-1" value={revision} disabled={busy} onChange={e=>setRevision(e.target.value)}><option value="current">当前版本 {task.revision_id}</option>{(task.revisions||[]).map((r:Task)=><option key={r.revision_id} value={r.revision_id}>V{r.revision_id} · 只读</option>)}</select>
 {[["report",view.report?'更新报告':'生成报告'],["sources","补充资料"],["requirements","编辑要求"]].map(([key,label])=><button key={key} type="button" className="gr-btn-line" aria-expanded={panel===key} onClick={()=>setPanel(panel===key?'':key)}>{label}</button>)}
 {active(task)&&!historical&&<button className="gr-btn-line" disabled={busy} onClick={()=>mutate('cancel')}>取消任务</button>}
 </div>
 <ErrorNotice issue={error}/><CodexResearchProgress task={view} historical={historical} busy={busy} onCancel={()=>void mutate('cancel')}/>

 {historical&&<p className="my-3 text-sm text-ink-3">历史版本只读，请切换当前版本后操作。</p>}
 {panel==='report'&&<div className="my-4 border-y border-rule-soft py-4" aria-label="生成或更新报告">
 <CodexReport key={id+":"+revision} task={view} historical={historical} blocked={blocked} busy={busy} expanded onStart={payload=>mutate('codex-report',payload)} onCancel={()=>void mutate('cancel')}/>
 <details className="mt-4"><summary className="cursor-pointer text-sm">使用已配置的 API 模型</summary><fieldset disabled={blocked} className="mt-3 space-y-3"><p className="text-xs text-ink-3">使用服务端现有模型配置，可能产生模型 token 费用；本页尚未验证其可用性。仅基于已有资料生成，不切换提供商或自动增加预算。</p><Field label="本次模型调用上限（1–10）" type="number" value={modelLimit} onChange={setModelLimit}/><button className="gr-btn-line" onClick={()=>action(()=>{if(!Number.isInteger(modelLimit)||modelLimit<1||modelLimit>10)throw new Error('模型调用上限必须为 1–10。');void mutate('resume',{mode:'report',model_call_limit:modelLimit})})}>确认调用已配置 API 生成报告</button></fieldset></details></div>}
 {panel==='sources'&&<fieldset disabled={blocked} className="my-4 space-y-4 border-y border-rule-soft py-4"><legend className="font-display text-lg">补充资料</legend><Field label="补充网页链接（每行一个，最多 5 个）" disabled={!caps.web?.additional_source_urls} multiline value={urls} onChange={setUrls}/>
 {(view.brief?.sources||[]).filter((p:string)=>p!=='local').map((p:string)=><Field key={p} label={uiLabel(p)+' 补充检索词'} value={lines(queries).find((q:string)=>q.startsWith(p+':'))?.slice(p.length+1)||''} onChange={v=>setQueries([...lines(queries).filter((q:string)=>!q.startsWith(p+':')),...(v.trim()?[p+':'+v]:[])].join('\n'))}/>)}
 <Field label="新增来源请求上限（0–10）" type="number" value={budget} onChange={setBudget}/><p className="text-xs text-ink-3">0 次仅保存链接；新增请求共用此预算，不自动启动模型。</p><div className="flex flex-wrap gap-3"><button className="gr-btn-line" onClick={()=>action(()=>void mutate('revise',{hard_conditions:lines(conditions),exclusions:lines(exclusions),...additions()}))}>确认补充资料</button><button className="gr-btn-line" onClick={()=>action(()=>void mutate('resume',{mode:'sources',...additions()}))}>继续未完成的读取</button></div></fieldset>}
 {panel==='requirements'&&<fieldset disabled={blocked} className="my-4 space-y-4 border-y border-rule-soft py-4"><legend className="font-display text-lg">编辑要求</legend><Field label="硬性条件（每行一项）" multiline value={conditions} onChange={setConditions}/><Field label="排除词（字面匹配，每行一项）" multiline value={exclusions} onChange={setExclusions}/><button className="gr-btn-line" onClick={()=>mutate('revise',{hard_conditions:lines(conditions),exclusions:lines(exclusions)})}>保存要求，不启动搜索或模型</button><details><summary className="cursor-pointer text-sm">单独评估条件（API 模型）</summary><Field label="条件评估模型调用上限（1–10）" type="number" value={modelLimit} onChange={setModelLimit}/><p className="my-2 text-xs text-ink-3">使用服务端已配置模型，可能产生模型 token 费用，仅评估条件并保留报告；模型建议不是事实核实。</p><button className="gr-btn-line" onClick={()=>action(()=>{if(!Number.isInteger(modelLimit)||modelLimit<1||modelLimit>10)throw new Error('模型调用上限必须为 1–10。');void mutate('resume',{mode:'assessment',model_call_limit:modelLimit})})}>确认评估条件</button></details></fieldset>}
 </section>
 <RunScreen run={run} label={reportLabel(view.brief?.report_type)} date={view.created_at?uiDate(view.created_at):''} sharePath={'/research/'+id} onStop={historical?undefined:()=>mutate('cancel')}
 reportExtras={<SourceImages key={id+":"+revision+":images"} task={view} blocked={blocked} historical={historical} onAction={mutate} enabled={caps.source_images?.fetch===true} discoverEnabled={caps.source_images?.discover===true}/>}
 readDetails={<><ResearchCoverage task={view} supported={Object.keys(caps).filter(k=>k!=='source_images'&&Array.isArray(caps[k]?.capabilities))}/><TaskEvidence key={id+":"+revision} task={view}/>
 <details className="my-6 border-t border-rule pt-4"><summary className="cursor-pointer font-display text-lg">运行记录与原始数据</summary><p className="my-3 text-xs">任务 {task.task_id} · 已预留来源请求 {view.calls_reserved??'未记录'} / {view.brief?.max_source_calls??'未知'}；包含失败或结果未知的请求。</p><div className="flex gap-3"><button className="gr-btn-line" disabled={busy} onClick={refresh}>刷新记录</button><button className="gr-btn-line" onClick={()=>download('research-'+id+'.json',JSON.stringify(view,null,2))}>导出此版本 JSON</button></div><EvidenceRecords task={view}/>{!!view.gaps?.length&&<details className="my-3"><summary className="cursor-pointer text-sm">调研说明与历史记录</summary>{view.gaps.map((g:string,i:number)=><SystemNotice key={i} text={g}/>)}</details>}<Technical title="来源和模型运行记录" value={{source_runs:view.source_runs,model_run:view.model_run,codex_run:view.codex_run,assessment_run:view.assessment_run}}/>{view.url_ingestion?.length>0&&<Technical title="链接队列与尝试记录" value={view.url_ingestion}/>}{display.systemGenerated&&<Technical title="原始固定采集模板（尚未模型综合）" value={view.report}/>}</details></>}/>
 </>;
}

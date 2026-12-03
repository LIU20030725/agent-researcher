'use client';
import {navigateResearch, replaceResearch, researchHostApp} from '@/lib/research/hostApp';
import Link from 'next/link';
import {useEffect,useRef,useState} from 'react';
import {liveNativeTask,canPauseNativeTask,canResumeNativeTask,acceptNativeTask} from '@/lib/research/nativeTaskControl';
import {nativeReportTitle} from '@/lib/research/nativeReportTitle';
import {api} from '@/lib/research/local';
import {nodeHref, taskHref, projectRequest, ResearchNodeDetail, ResearchTaskVersion} from '@/lib/research/nativeProjects';
import type {ContinuationRetrieval, NativeOutlineItem} from '@/lib/research/nativeDraft';
import {nativeModes as modes} from '@/lib/research/nativeDraft';
import ConfirmedDomains from './ConfirmedDomains';
import ResearchOutline from './ResearchOutline';
import ParallelAgents from './ParallelAgents';
import LeafModelPool from './LeafModelPool';
import NativeContinuation from './NativeContinuation';
import NativeReport from './NativeReport';
import NativeTaskProgress from './NativeTaskProgress';
import NativeReportCoverage from './NativeReportCoverage';
import ReportConversation from './ReportConversation';
import PlatformPicker from './PlatformPicker';
import {platformLaunchReadiness, useNativePlatformInventory} from '@/lib/research/nativePlatforms';
import {ErrorNotice} from '../_components/SystemNotice';
import {nativeCoverage,nativeTaskFailure,nativePlatformName} from '@/lib/research/nativePresentation';
import {nativeTaskProgress, type SavedNativeTaskProgress} from '@/lib/research/nativeTaskProgress';

type Plan={source_domains?:Record<string,string[]>|null;query:string;purpose:string;outline:string[];outline_tree?:NativeOutlineItem[]|null;sources:string[];report_type:string;language:string;max_results:number;max_parallel_agents?:number|null;region?:string;date_from?:string|null;date_to?:string|null;hard_conditions?:string[];exclusions?:string[]};
type SavedPlan={plan_id:string;plan_hash:string;plan:Plan};
type Task={control_seq?:number;pause_requested?:boolean;node?:{node_id:string;root_id:string;title:string};task_id:string;plan_hash:string;created_at?:string;previous_task_id?:string;status:string;plan:Plan;model:string;provider?:'codex'|'api';report:string;error?:string;model_calls:number;source_calls:number;events:(Record<string,any>&{event:string;sequence:number;time?:string})[];sources:Record<string,any>[];continuation_sources?:string[];worker_cleanup_pending?:boolean};
const idPattern=/^[a-f0-9]{32}$/;
const input='w-full border border-ink/25 bg-paper-hi px-3 py-2 text-sm outline-none focus:border-rubric';
const statusNames:Record<string,string>={queued:'等待开始',running:'正在研究',pausing:'正在暂停',paused:'已暂停',completed:'已完成',failed:'研究未完成',cancelled:'已停止',interrupted:'执行中断'};
function Constraints({plan}:{plan:Plan}){const rows=[plan.region&&'地域：'+plan.region,(plan.date_from||plan.date_to)&&'时间：'+(plan.date_from||'不限')+' 至 '+(plan.date_to||'不限'),...(plan.hard_conditions||[]).map(s=>'要求：'+s),...(plan.exclusions||[]).map(s=>'排除：'+s)].filter(Boolean);return rows.length?<ul className="mt-4 space-y-1 text-sm text-ink/65">{rows.map((row,i)=><li key={i}>{row}</li>)}</ul>:null}
function safeUrl(value:unknown){try{const u=new URL(String(value));return ['https:','http:'].includes(u.protocol)&&!u.username&&!u.password?u.href:null}catch{return null}}
function message(error:unknown){return error instanceof Error?error.message:'请求未完成，请稍后重试。'}
function isTaskReadRetryable(error:unknown){
 const status=error instanceof Error && 'status' in error ? error.status : undefined;
 return typeof status!=='number'||status>=500;
}
function savedProgressTime(time:string|null){
 return time ? ' · '+new Date(time).toLocaleTimeString('zh-CN') : '';
}

export default function NativeScreen({planId,taskId,rootId,nodeId}:{planId?:string;taskId?:string;rootId?:string;nodeId?:string}){
 const [plan,setPlan]=useState<SavedPlan|null>(null),[task,setTask]=useState<Task|null>(null);
 const [models,setModels]=useState<{id:string;display_name:string}[]>([]),[model,setModel]=useState('');
 const [provider,setProvider]=useState<'codex'|'api'>('codex'),[apiStatus,setApiStatus]=useState<Record<string,any>|null>(null),[reportType,setReportType]=useState('research_report');
 const [authenticated,setAuthenticated]=useState(false),[connectionLoaded,setConnectionLoaded]=useState(false);
 const [sources,setSources]=useState<string[]>([]),[error,setError]=useState(''),[busy,setBusy]=useState(false),[loading,setLoading]=useState(true);
 const [parallelism,setParallelism]=useState<number|null>(null);
 const [leafModels,setLeafModels]=useState<string[]>([]);
 const [domains,setDomains]=useState<Record<string,string[]>>({});
 const [attemptedKey,setAttemptedKey]=useState('');
 const [openId,setOpenId]=useState('');
 const [versions,setVersions]=useState<ResearchTaskVersion[]>([]);
 const platformState = useNativePlatformInventory();
 const coverageDisclosure = useRef<HTMLDetailsElement>(null);
 const [coverageOpen, setCoverageOpen] = useState(false);
 const [savedProgress,setSavedProgress]=useState<{taskId:string;summary:SavedNativeTaskProgress}|null>(null);
 const [taskReadFailure,setTaskReadFailure]=useState<{taskId:string;message:string;retry:boolean}|null>(null);
 const currentReadFailure=taskReadFailure?.taskId===taskId ? taskReadFailure : null;
 const currentSavedProgress=currentReadFailure?.retry && savedProgress && savedProgress.taskId===taskId ? savedProgress.summary : null;
 const lock=useRef(false);
 useEffect(()=>{let disposed=false;setLoading(true);setError('');setPlan(null);setTask(null);setSavedProgress(null);setTaskReadFailure(null);
   const load=async()=>{try{if(taskId){if(!idPattern.test(taskId))throw Error('任务编号无效。');const row=await api('/api/native/tasks/'+taskId);if(!disposed)setTask(current=>acceptNativeTask(current,row))}else if(planId){if(!idPattern.test(planId))throw Error('方案编号无效。');const row=await api('/api/native/plans/'+planId);if(!disposed){setPlan(row);setSources(row.plan.sources);setDomains(row.plan.source_domains || {});setReportType(row.plan.report_type);setParallelism(row.plan.max_parallel_agents ?? null)}}}catch(e){if(!disposed){if(taskId&&idPattern.test(taskId))setTaskReadFailure({taskId,message:message(e),retry:isTaskReadRetryable(e)});else setError(message(e))}}finally{if(!disposed)setLoading(false)}};
   void load();return()=>{disposed=true};
 },[planId,taskId]);
 useEffect(()=>{
   if(!taskId||!currentReadFailure?.retry)return;
   let disposed=false;
   let timer:ReturnType<typeof setTimeout>;
   let retryTimer:ReturnType<typeof setTimeout>;
   const poll=async()=>{
     try{const summary:SavedNativeTaskProgress=await api('/api/native/tasks/'+taskId+'/saved-progress');if(!disposed)setSavedProgress({taskId,summary})}catch(e){if(!isTaskReadRetryable(e))return}
     if(!disposed)timer=setTimeout(poll,3000);
   };
   const retryLoad=async()=>{
     try{const row=await api('/api/native/tasks/'+taskId);if(!disposed){setTask(current=>acceptNativeTask(current,row));setTaskReadFailure(null)}}catch(e){
       if(!disposed){
         if(isTaskReadRetryable(e))retryTimer=setTimeout(retryLoad,5000);
         else setTaskReadFailure({taskId,message:message(e),retry:false});
       }
     }
   };
   if(!researchHostApp())void poll();
   if(!task)retryTimer=setTimeout(retryLoad,5000);
   return()=>{disposed=true;clearTimeout(timer);clearTimeout(retryTimer)};
 },[taskId,currentReadFailure?.retry,task?.task_id]);
 useEffect(()=>{let disposed=false;api('/api/native/api-status').then(s=>{if(!disposed)setApiStatus(typeof s.model==='string'&&s.model.trim()?s:{credential_present:false})}).catch(()=>{if(!disposed)setApiStatus({credential_present:false})});return()=>{disposed=true}},[]);
 useEffect(()=>{let disposed=false;api('/api/codex/status').then(s=>{if(disposed)return;setAuthenticated(s.authenticated===true&&s.auth_mode==='chatgpt');setModels(Array.isArray(s.models)?s.models:[]);setModel(s.models?.[0]?.id||'')}).catch(()=>{if(!disposed)setAuthenticated(false)}).finally(()=>{if(!disposed)setConnectionLoaded(true)});return()=>{disposed=true}},[]);
 useEffect(()=>{if(!task||!liveNativeTask(task.status))return;let disposed=false;let timer:ReturnType<typeof setTimeout>;const poll=async()=>{try{const row=await api('/api/native/tasks/'+task.task_id);if(!disposed){setTask(current=>acceptNativeTask(current,row));setTaskReadFailure(null)}}catch(e){if(!disposed)setTaskReadFailure({taskId:task.task_id,message:message(e),retry:isTaskReadRetryable(e)})}finally{if(!disposed)timer=setTimeout(poll,2000)}};timer=setTimeout(poll,1200);return()=>{disposed=true;clearTimeout(timer)}},[task?.task_id,task?.status]);
 const selectedDomains = Object.fromEntries(Object.entries(domains).filter(([id]) => sources.includes(id)));
 const domainsChanged = sources.some(id => JSON.stringify(selectedDomains[id] || []) !== JSON.stringify(plan?.plan.source_domains?.[id] || []));
 const changed=!!plan&&(JSON.stringify([...sources].sort())!==JSON.stringify([...plan.plan.sources].sort())||reportType!==plan.plan.report_type||parallelism!==(plan.plan.max_parallel_agents ?? null)||domainsChanged);
 const selectedModel=provider==='api'?(apiStatus?.model||''):model;
 const ready=provider==='api'?apiStatus?.credential_present===true&&!!selectedModel:authenticated&&!!selectedModel;
 const showLeafPool=provider==='codex' && (reportType==='detailed_report'||reportType==='deep');
 const activeLeafModels=showLeafPool ? leafModels : [];
 const storageKey=plan&&selectedModel?'native-launch:'+plan.plan_id+':'+plan.plan_hash+':'+provider+':'+selectedModel
   +(activeLeafModels.length ? ':'+JSON.stringify(activeLeafModels) : ''):'';
 useEffect(()=>{try{setAttemptedKey(storageKey&&localStorage.getItem(storageKey)?storageKey:'')}catch{setAttemptedKey('')}},[storageKey]);
 const retry = !!storageKey && storageKey === attemptedKey;
 const platformPreflight = platformLaunchReadiness(sources, selectedDomains, platformState);
 const cannotStart = busy || changed || !ready || !sources.length || (!retry && (platformPreflight.blocked || platformPreflight.pending));
 async function saveSources(){if(!plan||lock.current)return;lock.current=true;setBusy(true);setError('');try{const row=await api('/api/native/plans',{...plan.plan,sources,source_domains:selectedDomains,report_type:reportType,max_parallel_agents:parallelism});setPlan(row);setSources(row.plan.sources);setDomains(row.plan.source_domains || {});replaceResearch('/native?plan_id='+row.plan_id)}catch(e){setError(message(e))}finally{lock.current=false;setBusy(false)}}
 async function start(){if(!plan||lock.current||cannotStart)return;lock.current=true;setBusy(true);setError('');try{let key=localStorage.getItem(storageKey);if(!key){key=crypto.randomUUID().replace(/-/g,'');localStorage.setItem(storageKey,key)}setAttemptedKey(storageKey);const row=await api('/api/native/plans/'+plan.plan_id+'/start',{expected_hash:plan.plan_hash,idempotency_key:key,provider,model:selectedModel,confirmed:true,...(activeLeafModels.length?{leaf_models:activeLeafModels}:{})});setTask(current=>acceptNativeTask(current,row));replaceResearch('/native?task_id='+row.task_id)}catch(e){setError(message(e))}finally{lock.current=false;setBusy(false)}}
 async function control(action:'pause'|'resume'){if(!task||lock.current)return;lock.current=true;setBusy(true);setError('');try{const row=await api('/api/native/tasks/'+task.task_id+'/'+action,{});setTask(current=>acceptNativeTask(current,row))}catch(e){setError(message(e))}finally{lock.current=false;setBusy(false)}}
 async function cancel(){if(!task||lock.current)return;lock.current=true;setBusy(true);try{const row=await api('/api/native/tasks/'+task.task_id+'/cancel',{});setTask(current=>acceptNativeTask(current,row))}catch(e){setError(message(e))}finally{lock.current=false;setBusy(false)}}
 async function continueResearch(retrieval: ContinuationRetrieval) {
   if (!task || lock.current || task.worker_cleanup_pending || !['failed','interrupted','cancelled'].includes(task.status)) return;
   lock.current = true;
   setBusy(true);
   setError('');
   try {
     const signature = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(JSON.stringify(retrieval)));
     const fingerprint = Array.from(new Uint8Array(signature), byte => byte.toString(16).padStart(2, '0')).join('');
     const storageKey = 'native-continue:' + task.task_id + ':' + fingerprint;
     let key = localStorage.getItem(storageKey);
     if (!key) {
       key = crypto.randomUUID().replace(/-/g, '');
       localStorage.setItem(storageKey, key);
     }
     const result = await api('/api/native/tasks/' + task.task_id + '/continue', {idempotency_key: key, retrieval});
     if (!idPattern.test(result.draft?.draft_id)) throw Error('服务没有返回有效草稿。');
     if (result.continuation?.provider) localStorage.setItem('native-draft-provider:' + result.draft.draft_id, result.continuation.provider);
     navigateResearch('/native/drafts/' + result.draft.draft_id);
   } catch (e) {
     setError(message(e));
   } finally {
     lock.current = false;
     setBusy(false);
   }
 }
 const taskNode=task?.node||(rootId&&nodeId&&idPattern.test(rootId)&&idPattern.test(nodeId)?{root_id:rootId,node_id:nodeId}:null);
 useEffect(()=>{let disposed=false;setVersions([]);if(taskNode)projectRequest<ResearchNodeDetail>('/nodes/'+taskNode.node_id).then(result=>{if(!disposed&&result.node.root_id===taskNode.root_id)setVersions(result.versions.filter((row):row is ResearchTaskVersion=>!!row.task_id).sort((a,b)=>b.version-a.version));}).catch(()=>{});return()=>{disposed=true}},[taskNode?.node_id,taskNode?.root_id,task?.status]);
 const current=task?.plan||plan?.plan;
 const coverage=task?nativeCoverage(task.plan.sources,task.events,task.sources,task.status,task.report):[];
 const failure=task&&(task.error||['failed','interrupted'].includes(task.status))?nativeTaskFailure(task):null;
 const incompleteChannels=coverage.filter(row=>row.failures.some(event=>event.fatal===false)).length;
 function showCoverage() {
   const details = coverageDisclosure.current;
   if (!details) return;
   details.open = true;
   setCoverageOpen(true);
   const summary = details.querySelector('summary');
   summary?.focus({preventScroll: true});
   summary?.scrollIntoView({block: 'nearest', behavior: 'instant'});
 }
 if(task)return <main className="mx-auto w-full max-w-[1800px] px-3 py-3 sm:px-5">
   <header className="mb-3 flex min-w-0 flex-wrap items-center gap-3 border-b border-ink/20 pb-3"><Link href={taskNode?nodeHref(taskNode):'/native/projects'} className="shrink-0 text-xs text-ink/60">← 项目画布</Link><h1 title={task.plan.query} className="min-w-0 flex-1 truncate font-display text-xl">{nativeReportTitle(task.report,task.plan.query,task.node?.title)}</h1><span role="status" className="text-xs text-ink/55">{statusNames[task.status]||'状态待确认'}</span>{taskNode&&versions.length>0&&<select aria-label="报告版本" className="max-w-40 border border-ink/20 bg-transparent px-2 py-1 text-xs" value={task.task_id} onChange={e=>navigateResearch(taskHref(e.target.value,taskNode))}>{versions.map(v=><option key={v.task_id} value={v.task_id}>版本 {v.version}{v.has_report?'':' · '+(statusNames[v.status]||'未成文')}</option>)}</select>}{canPauseNativeTask(task.status)&&<button disabled={busy} onClick={()=>void control('pause')} className="border border-ink/25 px-3 py-1.5 text-xs">暂停</button>}{canResumeNativeTask(task.status)&&<button disabled={busy} onClick={()=>void control('resume')} className="border border-ink/25 px-3 py-1.5 text-xs">继续</button>}{liveNativeTask(task.status)&&<button disabled={busy} onClick={cancel} className="border border-ink/25 px-3 py-1.5 text-xs">停止</button>}</header>
   <NativeTaskProgress {...(currentSavedProgress ?? nativeTaskProgress(task.status,task.events))}/>
   {currentSavedProgress&&<p className="mb-3 text-xs text-ink/60">最近保存的进度{savedProgressTime(currentSavedProgress.updated_at)}</p>}
   <ErrorNotice issue={error||currentReadFailure?.message||null}/>{failure&&<><ErrorNotice issue={{message:failure.message}}/>{failure.detail&&<p className="mt-2 text-xs text-ink/60">{failure.detail}</p>}</>}
   {!!incompleteChannels&&['queued','running','completed'].includes(task.status)&&<p role="status" className="mb-3 text-xs text-ink/60">{task.status==='completed'?'报告已生成，'+incompleteChannels+' 个渠道仍有资料缺口。':incompleteChannels+' 个渠道未完成，调研继续。'}详情见研究过程与来源覆盖。</p>}
   {['failed','interrupted','cancelled'].includes(task.status) && <NativeContinuation key={'continue-' + task.task_id} sources={(task.continuation_sources || []).map(url => {
     const source = task.sources.find(item => item.url === url);
     return {url, title: source?.title, platform: source?.platform, read_depth: source?.read_depth};
   })}
     platforms={task.plan.sources} busy={busy} cleanupPending={task.worker_cleanup_pending} onPrepare={continueResearch}/>}
   <NativeReport key={task.task_id} task={task} onCoverage={showCoverage} coverageOpen={coverageOpen}
     coverage={<NativeReportCoverage disclosure={coverageDisclosure} rows={coverage} inventory={platformState.inventory} sourceCount={task.sources.length} onToggle={setCoverageOpen}/>}/>
   <details className="mt-5 min-w-0 text-xs text-ink/70"><summary className="cursor-pointer font-medium text-ink">已确认方案</summary><p className="mt-3 max-w-3xl whitespace-pre-wrap leading-relaxed">{task.plan.query}</p><Constraints plan={task.plan}/><div className="mt-4"><ResearchOutline outline={task.plan.outline} tree={task.plan.outline_tree} compact/></div><p className="mt-3">{task.plan.sources.length ? task.plan.sources.map(nativePlatformName).join(' · ') : '未选择在线检索平台'} · {modes[task.plan.report_type]} · {task.model}</p><ConfirmedDomains domains={task.plan.source_domains}/></details>
   {task.report&&task.provider==='api'&&<details className="mt-5 border-t border-ink/15 pt-4 text-sm"><summary className="cursor-pointer">继续讨论报告</summary><ReportConversation key={'chat-'+task.task_id} taskId={task.task_id}/></details>}
 </main>;
 if(currentSavedProgress)return <main className="mx-auto max-w-[1100px] px-5 py-7 sm:px-8">
   <Link href="/native/projects" className="text-xs text-ink/60">← 项目库</Link>
   <h1 className="my-3 font-display text-xl">调研进度</h1>
   <NativeTaskProgress {...currentSavedProgress}/>
   <p className="text-xs text-ink/60">最近保存的进度{savedProgressTime(currentSavedProgress.updated_at)} · 任务详情暂时不可用</p>
 </main>;
 return <main className="mx-auto max-w-[1100px] px-5 py-7 sm:px-8">
   <Link href="/native/projects" className="text-xs text-ink/60">← 项目库</Link>
   <ErrorNotice issue={error||currentReadFailure?.message||null}/>
   {loading ? <p role="status" className="py-12">正在读取研究记录…</p> : !current ? <section className="mx-auto max-w-xl py-12">
     <h1 className="font-display text-3xl">研究方案</h1><p className="mt-5 text-sm text-ink/65">在 Agent 对话中确定问题与提纲。</p>
     <form className="mt-7 flex gap-3" onSubmit={e=>{e.preventDefault();if(idPattern.test(openId.trim()))navigateResearch('/native?plan_id='+openId.trim());else setError('请输入有效的方案编号。')}}><input aria-label="固定方案编号" className={input} placeholder="固定方案编号" value={openId} onChange={e=>setOpenId(e.target.value)}/><button className="gr-btn">打开</button></form>
   </section> : plan && <>
     <h1 className="my-7 font-display text-2xl">{current.query}</h1>
     <ResearchOutline outline={current.outline} tree={current.outline_tree}/><Constraints plan={current}/>
     <details className="my-7 border-t border-ink/20 pt-4 text-sm">
       <summary className="cursor-pointer">范围与模型</summary>
       <div className="mt-5 space-y-5">
         <PlatformPicker state={platformState} value={sources} disabled={busy} onChange={setSources} domains={domains} onDomainsChange={setDomains}/>
         <label className="block">深度<select className={input} value={reportType} onChange={e=>{const value=e.target.value;setReportType(value);if(value==='detailed_report'&&(parallelism||0)>5)setParallelism(5)}}>{Object.entries(modes).map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></label>
         <ParallelAgents reportType={reportType} value={parallelism} disabled={busy} onChange={setParallelism}/>
         {changed && <button onClick={saveSources} disabled={busy} className="gr-btn">保存选项</button>}
         <label className="block">模型来源<select className={input} value={provider} onChange={e=>setProvider(e.target.value as 'codex'|'api')}><option value="codex">Codex</option><option value="api">已配置 API</option></select></label>
         {provider==='codex'?<select aria-label="Codex 模型" className={input} value={model} disabled={!authenticated} onChange={e=>setModel(e.target.value)}>{models.map(m=><option key={m.id} value={m.id}>{m.display_name}</option>)}</select>:<p>{apiStatus?.model||'API 未配置'}</p>}
         {showLeafPool && authenticated && <LeafModelPool models={models} value={leafModels} disabled={busy} onChange={setLeafModels}/>}
       </div>
     </details>
     {!sources.length && <p className="mb-3 text-xs text-ink/70">选择至少一个平台后可开始调研</p>}
     {!retry && platformPreflight.message && <p role="status" className="mb-3 text-xs text-ink/70">{platformPreflight.message}</p>}
     <button className="gr-btn disabled:opacity-40" disabled={cannotStart} onClick={start}>{retry ? '重试原确认请求' : platformPreflight.buttonLabel}</button>
   </>}
 </main>;
}

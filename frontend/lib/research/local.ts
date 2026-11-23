import {codexEvidenceCoverage} from './coverage';
import {apiIssue,reportPresentation,systemMessage} from './systemPresentation';
import {uiLabel} from './labels';
import type {BriefValue} from './brief';
import {reduceRun, type RunState} from './run';
export type Task=Record<string,any>;
export const active=(t:Task)=>['queued','running'].includes(t.status);
export async function api(path:string,data?:unknown):Promise<any>{const r=await fetch('/api/local'+path,{method:data===undefined?'GET':'POST',headers:{'Content-Type':'application/json'},body:data===undefined?undefined:JSON.stringify(data),cache:'no-store'});const v=await r.json();if(!r.ok){const issue=apiIssue(r.status,v);throw Object.assign(new Error(issue.message),{detail:issue.detail})}return v;}
export function card(query:string,brief:BriefValue){const e=brief.enhanced||{};const selected=e.sources||['web'];const sources=brief.report_source==='local'?['local']:brief.report_source==='hybrid'?[...new Set([...selected,'local'])]:selected.filter((s:string)=>s!=='local');return {...e,query,sources,report_type:brief.report_type,tone:brief.tone,query_domains:brief.domains,max_source_calls:e.max_source_calls??0,max_results:e.max_results??2,generate_report:e.generate_report??false};}
export async function validateCapabilities(value:Task){const c=await api('/api/sources');if(value.host_discovery&&!c.web?.host_discovery)throw new Error('后端不支持宿主发现记录，未丢弃任何字段。');for(const name of ['youtube','patents'])if(value[name+'_backend']==='public'&&!c[name]?.backends?.public)throw new Error('后端未声明 '+uiLabel(name)+' 的公开来源接口。');return c;}
export function taskRun(task:Task):RunState{
 const r=reduceRun(task.brief?.query||'研究',[]);const busy=active(task);const full=task.status==='completed'&&(task.model_run?.status==='success'||['success','completed'].includes(task.codex_run?.status));const writing=task.model_run?.status==='running'||task.codex_run?.status==='running';
 r.status=busy?(writing?'writing':'researching'):full?'done':task.status==='completed'?'collected':task.status==='partial'?'partial':task.status==='failed'?'failed':['cancelled','canceled','stopped'].includes(task.status)?'stopped':'unknown';
 r.report=reportPresentation(task).text;r.words=r.report.trim()?r.report.trim().split(/\s+/).length:0;r.sections=(r.report.match(/^## /gm)||[]).length;
 r.error=task.status==='failed'?(task.gaps||[]).map((g:string)=>systemMessage(g)||'存在系统诊断，请查看缺口中的原始记录。').join('；'):undefined;
 r.subqueries=task.brief?.outline||[];r.questions=r.subqueries.map(text=>({text,status:'queued'}));
 const citedDocuments=codexEvidenceCoverage(task).citedDocumentIds;
 r.sources=(task.documents||[]).filter((d:Task)=>{try{return ['http:','https:'].includes(new URL(d.url).protocol)}catch{return false}}).map((d:Task,i:number)=>({n:i+1,url:d.url,domain:new URL(d.url).hostname,path:new URL(d.url).pathname,addedAt:0,cited:citedDocuments?.includes(d.document_id)??false,citations:citedDocuments?.includes(d.document_id)?(task.codex_run?.evidence_ids||[]).filter((id:string)=>(task.evidence||[]).some((e:Task)=>e.evidence_id===id&&e.document_id===d.document_id)).length:0}));r.pagesScraped=(task.documents||[]).length;
 r.activity=(task.source_runs||[]).map((s:Task)=>({t:0,kind:'read',text:`${uiLabel(s.platform)} · ${uiLabel(s.operation||'configuration')} · ${uiLabel(s.status)}`}));r.log=r.activity.map(a=>({t:0,key:'source',text:a.text}));
 r.stages=r.stages.filter(s=>(s.id==='read'&&((task.source_runs||[]).length>0||r.pagesScraped>0))||(s.id==='write'&&!!(task.model_run||task.codex_run))).map(s=>({...s,label:uiLabel(s.id),status:s.id==='read'&&(task.source_runs||[]).some((x:Task)=>x.status==='running')?'active':s.id==='write'&&writing?'active':s.id==='write'&&full?'done':'waiting',detail:'仅显示后端已记录的阶段状态。'}));r.elapsed=0;r.files={};return r;
}
export function download(name:string,text:string,type='application/json'){const url=URL.createObjectURL(new Blob([text],{type}));const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
export function provenanceMarkdown(t:Task){const d=t.brief?.host_discovery;if(!d)return '';const clean={...d,runs:d.runs.map((r:Task)=>({...r,results:r.results.map(({snippet,title,...c}:Task)=>c)})),plugin_reads:[...(t.host_discovery_reads||[]),...(t.url_ingestion||[])]};const text=JSON.stringify(clean,null,2),fence='`'.repeat(Math.max(3,...(text.match(/`+/g)||[]).map(x=>x.length+1)));return '\n\n## 宿主发现（声明信息，未经认证）\n\n'+fence+'json\n'+text+'\n'+fence+'\n';}

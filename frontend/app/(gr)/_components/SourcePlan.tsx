'use client';
import {useEffect,useState} from 'react';
import {api,type Task} from '@/lib/research/local';
import type {BriefValue} from '@/lib/research/brief';
import {PLAN_SOURCES,sourcePlan,sourceRoute,suggestedPublicPlan} from '@/lib/research/sourcePlan';
import {uiLabel} from '@/lib/research/labels';
import {openSettings} from './preferences';

export default function SourcePlan({brief,onChange,disabled=false,mock=false}:{brief:BriefValue;onChange:(b:BriefValue)=>void;disabled?:boolean;mock?:boolean}){
 const [caps,setCaps]=useState<Task>({});const [problem,setProblem]=useState('');
 useEffect(()=>{if(mock)return;let live=true;api('/api/sources').then(v=>{if(live)setCaps(v)}).catch(()=>{if(live)setProblem('未取得来源配置状态，请先检查后端连接。')});return()=>{live=false}},[mock]);
 const plan=sourcePlan(brief,caps),e=brief.enhanced||{},suggestion=suggestedPublicPlan(brief,caps);const hasSuggestion=suggestion!==brief;
 function setSelected(source:string,checked:boolean){if(!checked&&plan.selected.length===1)return;const sources=checked?[...new Set([...plan.selected,source])]:plan.selected.filter(s=>s!==source);onChange({...brief,report_source:sources.includes('local')?(sources.length===1?'local':'hybrid'):'web',enhanced:{...e,sources}})}
 return <fieldset disabled={disabled} className="my-6 border-y border-rule py-4" aria-label="开始前来源计划">
 <legend className="font-display text-lg">开始前来源计划</legend>
 <p className="text-[13px] text-ink-3">“在线来源”只表示来源类型，不代表搜索所有平台。当前已选：{plan.selected.map(uiLabel).join('、')||'无'}。下面是执行计划，不是已执行结果。</p>
 {problem&&<p role="alert" className="mt-2 text-sm text-rubric">{problem}</p>}
 <div className="my-3 grid gap-2 sm:grid-cols-2">{PLAN_SOURCES.map(s=>{const route=sourceRoute(s,e,caps);return <label key={s} className="flex items-start gap-2 border border-rule-soft bg-paper p-3 text-sm"><input type="checkbox" disabled={plan.selected.length===1&&plan.selected.includes(s)} className="mt-1" checked={plan.selected.includes(s)} onChange={x=>setSelected(s,x.target.checked)}/><span>{uiLabel(s)}<span className="mt-1 block text-xs text-ink-3">{route.path} · {uiLabel(route.status)}<br/>{route.reason}</span></span></label>})}</div>
 <p className="text-xs text-ink-3">建议研究行业时结合网页、论文、视频及专利。仅将后端已配置的公开路径列入建议，仍不保证联网成功；X 与本地文件需自行明确选择。</p>
 <div className="my-3 flex flex-wrap gap-2"><button type="button" className="gr-btn-line" disabled={!hasSuggestion} onClick={()=>onChange(suggestion)}>应用公开来源建议（{hasSuggestion?suggestion.enhanced?.sources.map(uiLabel).join('、'):'暂无已配置路径'}）</button><button type="button" className="gr-btn-line" onClick={()=>openSettings('research')}>配置接口与检索词</button></div>
 <div className="grid gap-3 sm:grid-cols-2"><label className="text-sm">来源调用总上限（0–10）<input type="number" min={0} max={10} value={plan.budget} className="mt-1 w-full border border-rule bg-paper-hi p-2" onChange={x=>onChange({...brief,enhanced:{...e,max_source_calls:Number(x.target.value)}})}/></label><label className="text-sm">每个平台最多结果（1–5）<input type="number" min={1} max={5} value={plan.results} className="mt-1 w-full border border-rule bg-paper-hi p-2" onChange={x=>onChange({...brief,enhanced:{...e,max_results:Number(x.target.value)}})}/></label></div>
 <p className="mt-3 text-xs text-ink-3">预算为请求次数，不是金额。按所选平台顺序共用预算，没有为每个平台独立保留；前面的平台可能耗尽预算。建议先每平台 1 条结果。失败请求也占次数，未使用预算不会自动转为额外搜索。</p>
 <ol className="mt-2 space-y-1 text-xs">{plan.rows.map((r,i)=><li key={r.source}>{i+1}. {uiLabel(r.source)}：{r.source==='local'?'本地读取，不计外部请求':r.planned===null?'内部 HTTP 次数未知，无法估算':`${r.operation}；最低 ${r.minimum} 次，当前计划约 ${r.planned} 次`}；{!r.configured?'配置尚不可用':r.source==='local'?'仍需明确文件路径':r.covered?'按顺序预计预算可覆盖':'按顺序预算可能不足'}。</li>)}</ol>
 <p className="mt-2 text-sm text-rubric">{plan.budget===0?'当前预算为 0，不会执行外部来源搜索。':plan.total===null?'存在无法估算请求数的路径，请先核对配置。':`当前计划约需 ${plan.total} 次，预算 ${plan.budget} 次。${plan.total>plan.budget?'不足以覆盖全部所选平台。':'这是计划估算，不保证全部取得结果。'}`}</p>
 </fieldset>
}

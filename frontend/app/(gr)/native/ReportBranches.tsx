'use client';
import {useState} from 'react';
import NativeActivity from './NativeActivity';
export default function ReportBranches({task}:{task:any}){
 const [selected,setSelected]=useState('');
 const events=Array.isArray(task.events)?task.events:[];
 const rootIds=new Set(events.filter((e:any)=>e.event==='research_branch_added'&&e.origin==='root').map((e:any)=>e.branch_id));
 const branches=events.filter((e:any)=>e.event==='research_branch_added'&&e.origin!=='root'&&typeof e.branch_id==='string');
 const branch=branches.find((e:any)=>e.branch_id===selected);
 const scoped=branch?events.filter((e:any)=>e.branch_id===branch.branch_id):events.filter((e:any)=>!e.branch_id||rootIds.has(e.branch_id));
 return <div className="h-full overflow-y-auto p-4"><p className="mb-3 text-xs text-ink/55">只按后台记录的分支归属回看；研究分支不是报告章节。</p><label className="block text-xs">研究活动<select value={branch?.branch_id||''} onChange={event=>setSelected(event.target.value)} className="mt-2 w-full border border-ink/20 bg-paper-hi p-2"><option value="">任务级活动{!branches.length?' · 尚无分支记录':''}</option>{branches.map((item:any)=><option key={item.branch_id} value={item.branch_id}>{item.question||'已记录研究分支'}</option>)}</select></label>{branch&&<p className="mt-3 whitespace-pre-wrap text-sm">{branch.question}</p>}<NativeActivity key={branch?.branch_id||'task'} task={{...task,report:'',events:scoped}}/></div>;
}

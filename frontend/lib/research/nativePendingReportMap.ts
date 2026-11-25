import type {NativeHeading} from './nativeReport';
export type WorkHeading=NativeHeading & {kind:'plan'|'branch'|'group';phase?:string;branchId?:string};
export function pendingReportHeadings(taskId:string,plan:{outline?:string[];outline_tree?:any},events:any[],taskStatus?:string):WorkHeading[]{
 const nodes:WorkHeading[]=[],planRoot='plan-'+taskId,branchRoot='branches-'+taskId;
 nodes.push({id:planRoot,text:'已确认提纲',parent:null,level:1,kind:'group'});
 function walk(items:any[],parent:string,path:number[]){items.forEach((item,index)=>{const next=[...path,index],id=planRoot+'-'+next.join('-');nodes.push({id,text:typeof item==='string'?item:item.title,parent,level:next.length+1,kind:'plan'});if(Array.isArray(item.children))walk(item.children,id,next);});}
 walk(Array.isArray(plan.outline_tree)?plan.outline_tree:plan.outline||[],planRoot,[]);
 const branches=new Map<string,any>();for(const event of events)if(event.event==='research_branch_added'&&event.origin!=='root'&&typeof event.branch_id==='string'&&typeof event.question==='string')branches.set(event.branch_id,event);
 if(branches.size){nodes.push({id:branchRoot,text:'实际研究问题',parent:null,level:1,kind:'group'});
  const phases=new Map<string,string>();for(const event of events)if(event.event==='research_branch_progress'&&typeof event.branch_id==='string')phases.set(event.branch_id,event.phase);
  for(const [id,event] of branches){let parent=event.parent_branch_id,level=2;const visited=new Set([id]);let cursor=parent;while(cursor&&branches.has(cursor)){if(visited.has(cursor)){parent=null;break;}visited.add(cursor);level++;cursor=branches.get(cursor).parent_branch_id;}
   const recordedPhase=phases.get(id),taskPhase=taskStatus==='completed'?'ended':taskStatus&&!['queued','running','cancelled','failed','paused','pausing','interrupted'].includes(taskStatus)?'unknown':taskStatus,phase=recordedPhase!=='completed'&&recordedPhase!=='failed'&&taskPhase&&['cancelled','failed','paused','pausing','interrupted','ended','unknown'].includes(taskPhase)?taskPhase:recordedPhase;
   nodes.push({id:'branch-'+taskId+'-'+id,text:event.question,parent:parent&&branches.has(parent)?'branch-'+taskId+'-'+parent:branchRoot,level,kind:'branch',branchId:id,phase});
  }
 }
 return nodes;
}

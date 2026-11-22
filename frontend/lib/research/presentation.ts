/** Merge only validated suggestions belonging to the selected snapshot. Raw records remain untouched. */
export function conditionRows(task:Record<string,any>){
 const base=Array.isArray(task.assessments)?task.assessments:task.assessments?.assessments||[];
 const run=task.assessment_run;
 const usable=run&&['completed','partial'].includes(run.status)&&['valid','partial'].includes(run.result?.validation_status)&&(run.revision_id==null||run.revision_id===task.revision_id);
 if(!usable)return base;
 const suggested=new Map<string,any>((run.result.assessments||[]).map((r:any)=>[r.document_id,r]));
 const evidence=new Map<string,any>((task.evidence||[]).map((e:any)=>[e.evidence_id,e]));
 return base.map((row:any)=>({...row,conditions:(row.conditions||[]).map((cell:any,index:number)=>{
   const candidate=(suggested.get(row.document_id)?.conditions||[]).find((c:any)=>c.condition_id===(cell.condition_id||`c${String(index).padStart(3,'0')}`)&&c.condition===cell.condition);
   if(!candidate||candidate.validation!=='schema_and_provenance_valid_not_fact_checked'||!['supported','contradicted','unknown'].includes(candidate.status))return cell;
   if(!Array.isArray(candidate.evidence_ids)||candidate.evidence_ids.some((id:string)=>evidence.get(id)?.document_id!==row.document_id))return cell;
   if(candidate.status!=='unknown'&&!candidate.evidence_ids.length)return cell;
   return {...cell,status:candidate.status,reason:candidate.reason,evidence_ids:candidate.evidence_ids,judgment_origin:'model_suggestion'};
 })}));
}

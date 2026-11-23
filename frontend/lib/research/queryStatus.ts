import type {QuestionStatus} from './run';
/** Match the actual platform/query execution; a finished task is never still queued. */
export function plannedQueryStatus(query:Record<string,any>,research:Record<string,any>,taskStatus?:string):QuestionStatus{
 const live=['queued','running'].includes(taskStatus||'')&&['queued','running'].includes(research.status);
 if(!Array.isArray(research.executions))return live?'queued':'unknown';
 const execution=research.executions.find((e:Record<string,any>)=>e.platform===query.platform&&e.query===query.query);
 if(!execution)return live?'queued':'not_run';
 switch(execution.status){
 case 'completed':return 'executed';
 case 'budget_skipped':return 'skipped';
 case 'cancelled':case 'canceled':return 'stopped';
 case 'running':return live?'searching':'unknown';
 case 'pending':return live?'queued':'unknown';
 case 'failed':case 'network_error':case 'timeout':case 'quota_exhausted':case 'unconfigured':case 'rate_limited':case 'forbidden':case 'invalid_response':case 'redirect_required':case 'unsupported':return 'failed';
 default:return typeof execution.error==='string'&&execution.error.trim()?'failed':'unknown';
 }
}

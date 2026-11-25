export const liveNativeTask = (status:string)=>['queued','running','pausing','paused'].includes(status);
export const canPauseNativeTask = (status:string)=>['queued','running'].includes(status);
export const canResumeNativeTask = (status:string)=>['pausing','paused'].includes(status);
export function acceptNativeTask<T extends {task_id:string;control_seq?:number;status?:string}>(current:T|null,next:T):T {
  if(current?.task_id===next.task_id&&current.status&&next.status&&!liveNativeTask(current.status)&&liveNativeTask(next.status))return current;
  return current?.task_id===next.task_id&&(current.control_seq||0)>(next.control_seq||0)?current:next;
}

import NativeScreen from './NativeScreen';
export default function Page({searchParams}:{searchParams:{plan_id?:string;task_id?:string}}){
  return <NativeScreen planId={searchParams.plan_id} taskId={searchParams.task_id}/>;
}

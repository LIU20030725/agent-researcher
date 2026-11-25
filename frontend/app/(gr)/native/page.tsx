import NativeScreen from './NativeScreen';
import DraftLibrary from './DraftLibrary';
import DraftScreen from './DraftScreen';
export default function Page({searchParams}:{searchParams:{plan_id?:string;task_id?:string;draft_id?:string;root_id?:string;node_id?:string}}){
  if(searchParams.task_id||searchParams.plan_id)return <NativeScreen planId={searchParams.plan_id} taskId={searchParams.task_id} rootId={searchParams.root_id} nodeId={searchParams.node_id}/>;
  if(searchParams.draft_id)return <DraftScreen key={searchParams.draft_id} draftId={searchParams.draft_id}/>;
  return <DraftLibrary/>;
}

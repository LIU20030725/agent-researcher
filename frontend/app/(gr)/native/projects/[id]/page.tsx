import ProjectScreen from '../../ProjectScreen';
export default function Page({params, searchParams}: {params: {id: string}; searchParams: {node_id?: string}}) {return <ProjectScreen key={params.id} rootId={params.id} initialNodeId={searchParams.node_id}/>;}

import DraftScreen from '../../DraftScreen';
export default function Page({params}: {params: {id: string}}) {return <DraftScreen key={params.id} draftId={params.id}/>;}

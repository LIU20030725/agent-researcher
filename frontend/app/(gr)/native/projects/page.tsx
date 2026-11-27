import ProjectLibrary from '../ProjectLibrary';
export default function Page({searchParams}: {searchParams: {new?: string}}) {return <ProjectLibrary initialCreating={searchParams.new === '1'}/>;}

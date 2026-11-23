import type {Task} from './local';
const assetId=(id:unknown):id is string=>typeof id==='string'&&/^[a-f0-9]{64}$/.test(id);
const publicLink=(value:unknown)=>{try{const u=new URL(String(value));return ['http:','https:'].includes(u.protocol)&&!u.username&&!u.password}catch{return false}};
export function sourceImages(task:Task){
 const docs=Array.isArray(task.documents)?task.documents:[];
 const candidates=docs.flatMap((d:Task)=>(Array.isArray(d.image_candidates)?d.image_candidates:[]).filter((a:Task)=>assetId(a.asset_id)&&publicLink(a.source_url)&&publicLink(a.url)&&a.document_id===d.document_id&&a.source_url===d.url).map((a:Task)=>({...a,source_title:d.title||d.url})));
 const records=Array.isArray(task.source_images)?task.source_images:[];
 const linked=records.filter((a:Task)=>assetId(a.asset_id)&&publicLink(a.source_url)&&docs.some((d:Task)=>a.document_id===d.document_id&&a.source_url===d.url));
 const cached=linked.filter((a:Task)=>a.status==='cached'&&assetId(a.sha256)&&a.mime_type==='image/png'&&a.width>0&&a.height>0&&/^[a-f0-9]{32}$/.test(task.task_id||'')).map((a:Task)=>({...a,source_title:docs.find((d:Task)=>d.document_id===a.document_id)?.title||a.source_url,cache_url:`/api/local/api/research/${task.task_id}/images/${a.asset_id}`}));
 return {candidates,records:linked,cached};
}

export function imageRequest(task:Task,asset:string){
 if(!assetId(asset)||!Number.isInteger(task.revision_id))throw Error('图片标识或任务版本无效，请刷新任务。');
 return {asset_id:asset,expected_revision:task.revision_id,additional_source_calls:1};
}

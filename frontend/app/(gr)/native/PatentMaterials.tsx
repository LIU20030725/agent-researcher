'use client';
import {useEffect,useRef,useState} from 'react';
import {NativeDraft,draftRequest,DraftRequestError} from '@/lib/research/nativeDraft';
import {nativeSourceDepth} from '@/lib/research/nativePresentation';
type ImportRequest={expected_version:number;expected_hash:string;idempotency_key:string;platform:string;official_url:string;expected_publication:string;html_base64:string;provided_by_user:true};
export default function PatentMaterials({draft,disabled,onApplied,onBusy}:{draft:NativeDraft;disabled:boolean;onApplied:()=>void;onBusy:(busy:boolean)=>void}){
 const [platform,setPlatform]=useState('espacenet'),[url,setUrl]=useState(''),[publication,setPublication]=useState(''),[file,setFile]=useState<File|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[pending,setPending]=useState<ImportRequest|null>(null);const lock=useRef(false);const key='patent-import:'+draft.draft_id;
 useEffect(()=>{try{const saved=JSON.parse(sessionStorage.getItem(key)||'null');if(saved&&/^[a-f0-9]{32}$/.test(saved.idempotency_key)&&typeof saved.html_base64==='string'&&saved.html_base64.length<2800000)setPending(saved);}catch{}},[key]);
 useEffect(()=>{onBusy(busy||!!pending);return()=>onBusy(false);},[busy,pending,onBusy]);
 function clear(){setPending(null);try{sessionStorage.removeItem(key);}catch{}}
 async function submit(original?:ImportRequest){if(lock.current||disabled)return;lock.current=true;setBusy(true);setError('');
  try{
   let request=original;
   if(!request){if(!file||!/^.*\.html?$/i.test(file.name)||file.size>2*1024*1024)throw Error('请选择不超过 2 MB 的 HTML 文件。');
    if(!draft.plan.sources.includes(platform))throw Error('请先在资料来源中选择并保存对应专利平台。');
    const bytes=new Uint8Array(await file.arrayBuffer());new TextDecoder('utf-8',{fatal:true}).decode(bytes);
    let raw='';for(let offset=0;offset<bytes.length;offset+=8192)raw+=String.fromCharCode(...bytes.subarray(offset,offset+8192));
    request={expected_version:draft.version,expected_hash:draft.plan_hash,idempotency_key:crypto.randomUUID().replace(/-/g,''),platform,official_url:url.trim(),expected_publication:publication.trim(),html_base64:btoa(raw),provided_by_user:true};
   }
   sessionStorage.setItem(key,JSON.stringify(request));setPending(request);
   await draftRequest<NativeDraft>('/'+draft.draft_id+'/patent-imports',request);clear();setFile(null);onApplied();
  }catch(e){if(e instanceof DraftRequestError&&[403,404,409,422].includes(e.status)){clear();onApplied();setError(e.status===422?'文件未通过专利记录校验，请核对 UTF-8 文件、官方记录 URL、公开号和页面文档标识。':e.status===409?'方案已变更或对应来源尚未选择。请核对当前草稿后再导入。':e.message);}else setError(e instanceof TypeError?'文件不是有效 UTF-8 HTML，未导入。':e instanceof Error?e.message:'导入结果尚未确认，请重试原请求。');}finally{lock.current=false;setBusy(false);}}
 async function remove(id:string){if(lock.current||disabled||pending)return;lock.current=true;setBusy(true);setError('');try{await draftRequest('/'+draft.draft_id+'/patent-imports/'+id+'/remove',{expected_version:draft.version,expected_hash:draft.plan_hash});onApplied();}catch(e){setError(e instanceof Error?e.message:'移除结果未确认，请刷新核对。');}finally{lock.current=false;setBusy(false);}}
 return <details className="mt-6 border-t border-ink/15 pt-4 text-sm"><summary className="cursor-pointer">用户提供的专利页面{draft.provided_materials?.length?' · '+draft.provided_materials.length:''}</summary><p className="mt-3 text-xs text-ink/55">仅导入你主动保存的官方 HTML，按公开号和页面标识核对；不代表在线核验。不会加载文件中的脚本、链接或图片。</p>
  <ul className="mt-4 space-y-3">{draft.provided_materials?.map(item=><li key={item.import_id}><p>{item.title} · {item.publication_number}</p><p className="mt-1 text-xs text-ink/55">{nativeSourceDepth(item)} · 未在线核验{!item.usable_body?' · 仅基础信息':''}</p><button type="button" disabled={busy||disabled||!!pending} onClick={()=>void remove(item.import_id)} className="mt-2 text-xs underline disabled:opacity-40">从当前草稿移除</button></li>)}</ul>
  {error&&<p role="alert" className="mt-3 text-xs text-rubric">{error}</p>}{pending&&<div className="mt-3 text-xs"><p>上次导入结果未确认：{pending.expected_publication}。重试沿用原请求。</p><button type="button" disabled={busy||disabled} onClick={()=>void submit(pending)} className="mt-2 underline">重试原导入</button></div>}
  <form className="mt-4 space-y-3" onSubmit={event=>{event.preventDefault();void submit();}}><fieldset disabled={busy||disabled||!!pending} className="space-y-3"><label className="block text-xs">官方平台<select className="ml-3 border border-ink/25 bg-paper-hi p-2" value={platform} onChange={event=>setPlatform(event.target.value)}><option value="espacenet">Espacenet</option><option value="wipo">WIPO PATENTSCOPE</option></select></label><label className="block text-xs">官方专利记录 URL<input type="url" required value={url} onChange={event=>setUrl(event.target.value)} className="mt-1 w-full border border-ink/25 bg-paper-hi p-2"/></label><label className="block text-xs">公开号<input required value={publication} maxLength={50} placeholder="例如 EP1234567A1" onChange={event=>setPublication(event.target.value)} className="mt-1 w-full border border-ink/25 bg-paper-hi p-2"/></label><label className="block text-xs">保存的 HTML 文件<input type="file" accept=".html,.htm,text/html" onChange={event=>setFile(event.target.files?.[0]||null)} className="mt-2 block w-full text-xs"/></label><button type="submit" disabled={!file} className="border border-ink/25 px-3 py-2 text-xs disabled:opacity-40">{busy?'正在核对…':'核对并加入当前草稿'}</button></fieldset></form>
 </details>;
}

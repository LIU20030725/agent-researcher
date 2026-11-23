'use client';
import {useState} from 'react';
import {sourceImages,imageRequest} from '@/lib/research/images';
import type {Task} from '@/lib/research/local';
import {uiLabel} from '@/lib/research/labels';
import {Plate} from './Sheet';
import Lightbox from './Lightbox';

export default function SourceImages({task,blocked,historical,onAction,enabled,discoverEnabled}:{task:Task;blocked:boolean;historical:boolean;onAction:(action:string,payload:Task)=>Promise<void>;enabled:boolean;discoverEnabled:boolean}){
 const images=sourceImages(task);const [documentId,setDocumentId]=useState('');const webDocs=(task.documents||[]).filter((d:Task)=>d.platform==='web'&&typeof d.document_id==='string');const [index,setIndex]=useState<number|null>(null);
 return <section aria-label="来源图片" className="mt-6 border-t border-rule pt-4">
 <h2 className="font-display text-xl">来源图片</h2>

 {!!images.cached.length&&<><Plate label="来源图片" minWidth={0} images={images.cached.map((a:Task)=>a.cache_url)} sources={[]} onOpen={setIndex}/><ul className="my-3 space-y-3 text-sm">{images.cached.map((a:Task,i:number)=><li key={a.asset_id}>图 {i+1} · {a.caption||'来源未提供标题'}<br/><a href={a.source_url} target="_blank" rel="noopener noreferrer" className="underline decoration-rule underline-offset-4">{a.source_title}</a><span className="block text-xs text-ink-3">网页图片 · {a.width}×{a.height} · 已缓存，未进行视觉分析</span></li>)}</ul></>}
 {index!==null&&images.cached[index]&&<Lightbox images={images.cached.map((a:Task)=>a.cache_url)} index={index} onIndex={setIndex} onClose={()=>setIndex(null)} cached/>}
 <details className="my-4 border-t border-rule-soft pt-3"><summary className="cursor-pointer text-sm">管理配图 · {images.cached.length} 张已缓存</summary> <p className="mt-2 text-sm text-ink-3">已缓存 {images.cached.length} 张，未缓存候选 {images.candidates.filter((a:Task)=>!images.cached.some((c:Task)=>c.asset_id===a.asset_id)).length} 条。未缓存候选只有地址，没有可展示的缓存图片；只有明确点击读取才增加 1 次来源请求。缓存图片仅用于展示，未进行视觉分析，也不是自动核实的产品图。</p> {!images.candidates.length&&<p className="my-3 text-sm">此版本未保存图片候选。旧任务需明确重新读取来源页面以发现候选，打开报告不会自动抓图。</p>}
 {!historical&&webDocs.length>0&&<div className="my-3 space-y-2"><label className="block text-sm">重新读取哪个网页以发现图片候选？<select aria-label="图片候选来源网页" className="mt-1 w-full border border-rule bg-paper p-2" disabled={blocked||!discoverEnabled} value={documentId} onChange={e=>setDocumentId(e.target.value)}><option value="">请选择已保存的网页</option>{webDocs.map((d:Task)=><option key={d.document_id} value={d.document_id}>{d.title||d.url}</option>)}</select></label><p className="text-xs text-ink-3">新增 1 次网页请求，只更新图片候选；页面可能已变化，不替换原正文或报告，也不会自动下载图片。</p><button type="button" className="gr-btn-line" disabled={blocked||!discoverEnabled||!webDocs.some((d:Task)=>d.document_id===documentId)} onClick={()=>void onAction('images/discover',{document_id:documentId,expected_revision:task.revision_id,additional_source_calls:1})}>重新发现候选（新增 1 次请求）</button></div>}<ul className="mt-3 space-y-3">{images.candidates.map((a:Task)=>{const saved=images.records.find((r:Task)=>r.asset_id===a.asset_id);return <li key={a.asset_id} className="border-b border-rule-soft pb-3 text-sm"><p>{a.caption||'来源图片候选'} · {a.source_title}</p><p className="text-xs text-ink-3">网页图片；{saved?uiLabel(saved.status):'只记录地址，未读取'}{saved?.error?` · ${uiLabel(saved.error)}`:''}</p>{saved?.status!=='cached'&&<button type="button" disabled={blocked||historical||!enabled} className="gr-btn-line mt-2" onClick={()=>void onAction('images',imageRequest(task,a.asset_id))}>读取并缓存此图（新增 1 次请求）</button>}</li>})}</ul>
 {!enabled&&!historical&&<p className="mt-2 text-xs text-ink-3">当前后端尚未声明图片采集能力，读取按钮不可用。</p>}
 </details>
 </section>
}

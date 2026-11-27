'use client';
import Link from 'next/link';
import {useEffect, useRef, useState} from 'react';
import {ResearchNode, projectRequest} from '@/lib/research/nativeProjects';
const field = 'mt-2 w-full border border-ink/25 bg-paper-hi px-3 py-2 text-sm outline-none focus:border-rubric disabled:opacity-40';
export default function ProjectStorage({node, onSaved}: {node:ResearchNode; onSaved:()=>void}) {
  const [path,setPath]=useState(node.storage_dir || ''),[busy,setBusy]=useState(false),[message,setMessage]=useState(''),[error,setError]=useState('');
  useEffect(()=>{setPath(node.storage_dir || '');},[node.node_id,node.storage_dir]);
  useEffect(()=>{setMessage('');setError('');},[node.node_id]);
  const lock=useRef(false);
  const inherited=node.node_id!==node.root_id, result=node.storage_export;
  async function run(kind:'config'|'export') {
    if(lock.current)return;lock.current=true;setBusy(true);setError('');setMessage('');
    try {
      if(kind==='config'){await projectRequest('/nodes/'+node.root_id+'/storage',{storage_dir:path.trim() || null});setMessage(path.trim()?'保存目录已设置。':'已取消自动保存目录。');}
      else {const saved=await projectRequest<{status:string;saved_count:number;failed_count:number}>('/nodes/'+node.root_id+'/storage/export',{});if(saved.status==='saved')setMessage('已保存 '+saved.saved_count+' 份报告。');else if(saved.status==='empty')setMessage('暂无已完成的报告可保存。');else setError(saved.status==='partial'?'已保存 '+saved.saved_count+' 份，'+saved.failed_count+' 份保存失败，请检查目录权限后重试。':'报告未保存，请检查目录与写入权限后重试。');}
      onSaved();
    }catch(e){const status=(e as {status?:number})?.status;setError(status===422?'目录无效，请填写允许写入的本机绝对路径。':status===409?'当前项目状态不允许此操作，请刷新后重试。':status===403?'当前连接不允许保存，请检查写入配置。':e instanceof Error?e.message:'保存未完成，请重试。');}
    finally{lock.current=false;setBusy(false);}
  }
  const statusText=result?.status==='saved'?'已保存 '+result.saved_count+' 份报告':result?.status==='partial'?'部分保存：'+result.saved_count+' 份成功，'+result.failed_count+' 份失败':result?.status==='failed'?'保存失败，请检查目录权限':result?.status==='empty'?'暂无已完成报告': '尚未保存报告';
  return <section className="mt-6 border-t border-ink/15 pt-4"><h3 className="text-xs text-ink/55">本地保存文件夹</h3>{inherited?<><p className="mt-2 break-all text-sm">{node.storage_dir || '未设置'} · 继承项目设置</p><Link className="mt-2 inline-block text-xs underline underline-offset-4" href={'/native/projects/'+node.root_id+'?node_id='+node.root_id}>设置项目目录</Link></>:<form onSubmit={event=>{event.preventDefault();void run('config');}}><label><span className="sr-only">本机文件夹绝对路径</span><input className={field} value={path} disabled={busy} onChange={event=>setPath(event.target.value)} placeholder="例如 H:\Research\关节电机"/></label><p className="mt-2 text-xs text-ink/50">请输入运行服务这台电脑的本机绝对路径，新目录会自动创建；子研究沿用此目录。</p><button type="submit" className="mt-2 text-xs underline underline-offset-4 disabled:opacity-40" disabled={busy || path.trim()===(node.storage_dir || '')}>保存目录</button></form>}<p className="mt-3 text-xs text-ink/55">{statusText}{result?.updated_at?' · '+new Date(result.updated_at).toLocaleString('zh-CN',{hour12:false}):''}</p><button type="button" disabled={busy || !node.storage_dir} onClick={()=>void run('export')} className="mt-2 text-xs underline underline-offset-4 disabled:opacity-40">{busy?'正在保存…':'保存项目现有报告'}</button>{message&&<p role="status" className="mt-3 text-xs">{message}</p>}{error&&<p role="alert" className="mt-3 text-xs text-rubric">{error}</p>}</section>;
}

import {NextRequest, NextResponse} from 'next/server';
import {isAbsolute} from 'node:path';
import {isLocalSameOrigin} from '@/lib/research/origin';
import {cachedImageResponse} from '@/lib/research/imageProxy';
import {MAX_NATIVE_PDF_BYTES} from '@/lib/research/nativeVisualLimits';
import {nativeTaskProgress, type SavedNativeTaskProgress} from '@/lib/research/nativeTaskProgress';
export const dynamic='force-dynamic';
async function proxy(req:NextRequest,{params}:{params:{path:string[]}}){
 const path='/'+params.path.join('/');
 const progress=/^\/api\/native\/tasks\/([a-f0-9]{32})\/saved-progress$/.exec(path);
 if(progress){
  if(req.method!=='GET')return NextResponse.json({detail:'Unsupported progress method'},{status:405});
  if(!isLocalSameOrigin(req.headers,req.method))return NextResponse.json({detail:'Same origin required'},{status:403});
  const database=process.env.RESEARCH_UI_PROGRESS_DB;
  if(!database)return NextResponse.json({detail:'Saved progress unavailable'},{status:404});
  if(!isAbsolute(database))return NextResponse.json({detail:'Saved progress unavailable'},{status:503});
  try{
   const {DatabaseSync}=process.getBuiltinModule('node:sqlite') as typeof import('node:sqlite');
   const db=new DatabaseSync(database,{readOnly:true});
   try{
    const row=db.prepare('SELECT data FROM native_tasks WHERE id=?').get(progress[1]);
    if(!row)return NextResponse.json({detail:'Task not found'},{status:404});
    const task=JSON.parse(String(row.data));
    const updatedAt = typeof task.updated_at === 'string' ? Date.parse(task.updated_at) : NaN;
    const summary: SavedNativeTaskProgress = {
     ...nativeTaskProgress(task.status, Array.isArray(task.events) ? task.events : []),
     updated_at: Number.isFinite(updatedAt) ? new Date(updatedAt).toISOString() : null,
    };
    return NextResponse.json(summary,{headers:{'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'}});
   }finally{db.close()}
  }catch{return NextResponse.json({detail:'Saved progress unavailable'},{status:503})}
 }
 const codexResearch=path==='/api/codex/research';
 const draftCollection=path==='/api/native/drafts';
 const relayWrite=/^\/api\/native\/relay\/(?:exchange|status|enqueue|result)$/.test(path);
 if(relayWrite&&req.method!=='POST')return NextResponse.json({detail:'Unsupported relay method'},{status:405});
 const patentImportWrite=/^\/api\/native\/drafts\/[a-f0-9]{32}\/patent-imports(?:\/[a-f0-9]{32}\/remove)?$/.test(path);
 if(patentImportWrite&&req.method!=='POST')return NextResponse.json({detail:'Unsupported patent import method'},{status:405});
 const nativePdfWrite=/^\/api\/native\/tasks\/[a-f0-9]{32}\/pdf$/.test(path);
 if(nativePdfWrite&&req.method!=='POST')return NextResponse.json({detail:'Unsupported PDF export method'},{status:405});
 const platformConnection=/^\/api\/native\/platforms\/[a-z][a-z0-9_]{0,63}\/connection$/.test(path);
 const douyinBrowser='/api/native/platforms/douyin/browser-connection';
 const platformRead=(platformConnection&&req.method==='GET')||path===douyinBrowser||/^\/api\/native\/platforms\/[a-z][a-z0-9_]{0,63}\/(?:login|checks)\/[a-f0-9]{32}$/.test(path);
 const browserLoginWrite=req.method==='POST'&&/^\/api\/native\/platforms\/(?:bilibili|xiaohongshu|zhihu)\/browser-login\/(?:open|finish|cancel)$/.test(path);
 const douyinBrowserWrite=[`${douyinBrowser}/open`,`${douyinBrowser}/pair`,`${douyinBrowser}/preference`].includes(path);
 const credentialWrite=douyinBrowserWrite||browserLoginWrite||(req.method==='POST'&&/^\/api\/native\/platforms\/(?:(?:github|epo_ops|douyin|x)\/credentials|(?:bilibili|xiaohongshu|zhihu)\/session-import)$/.test(path));
 const platformWrite=credentialWrite||path===`${douyinBrowser}/warmup`||(platformConnection&&req.method==='POST')||/^\/api\/native\/platforms\/[a-z][a-z0-9_]{0,63}\/(?:login|checks|disconnect|checks\/[a-f0-9]{32}\/cancel)$/.test(path);
 const nativeRead=platformRead||['/api/native/api-status','/api/native/platforms','/api/native/research-roles'].includes(path)||(draftCollection&&req.method==='GET')||/^\/api\/native\/(?:plans|tasks|drafts)\/[a-f0-9]{32}$/.test(path);
 const nativeWrite=platformWrite||path==='/api/native/plans'||(draftCollection&&req.method==='POST')||/^\/api\/native\/(?:plans|drafts)\/[a-f0-9]{32}\/start$/.test(path)||/^\/api\/native\/drafts\/[a-f0-9]{32}\/(?:update|role-preview|role-apply)$/.test(path)||/^\/api\/native\/tasks\/[a-f0-9]{32}\/(?:cancel|continue|pause|resume)$/.test(path);
 const projectRead=path==='/api/native/library'||/^\/api\/native\/nodes\/[a-f0-9]{32}(?:\/tree)?$/.test(path);
 const projectWrite=/^\/api\/native\/(?:categories|nodes)$/.test(path)||/^\/api\/native\/categories\/[a-f0-9]{32}\/(?:update|delete)$/.test(path)||/^\/api\/native\/nodes\/[a-f0-9]{32}\/(?:update|open|drafts|import|summaries|delete|storage(?:\/export)?)$/.test(path);
 const reportTurnsCollection=/^\/api\/native\/tasks\/[a-f0-9]{32}\/report-turns$/.test(path);
 const reportChatRead=(reportTurnsCollection&&req.method==='GET')||/^\/api\/native\/report-turns\/[a-f0-9]{32}$/.test(path);
 const reportChatWrite=(reportTurnsCollection&&req.method==='POST')||/^\/api\/native\/report-turns\/[a-f0-9]{32}\/cancel$/.test(path);
 if((reportChatRead&&req.method!=='GET')||(reportChatWrite&&req.method!=='POST'))return NextResponse.json({detail:'Unsupported report question method'},{status:405});
 const turnsCollection=/^\/api\/native\/drafts\/[a-f0-9]{32}\/turns$/.test(path);
 const conversationRead=(turnsCollection&&req.method==='GET')||/^\/api\/native\/turns\/[a-f0-9]{32}$/.test(path);
 const conversationWrite=(turnsCollection&&req.method==='POST')||/^\/api\/native\/turns\/[a-f0-9]{32}\/(?:cancel|apply)$/.test(path);
 if((conversationRead&&req.method!=='GET')||(conversationWrite&&req.method!=='POST'))return NextResponse.json({detail:'Unsupported conversation method'},{status:405});
 if((projectRead&&req.method!=='GET')||(projectWrite&&req.method!=='POST'))return NextResponse.json({detail:'Unsupported project method'},{status:405});
 if((nativeRead&&req.method!=='GET')||(nativeWrite&&req.method!=='POST'))return NextResponse.json({detail:'Unsupported native research method'},{status:405});
 if(codexResearch&&req.method!=='POST')return NextResponse.json({detail:'Unsupported research method'},{status:405});
 const imageRead=/^\/api\/research\/[a-f0-9]{32}\/images\/[a-f0-9]{64}$/.test(path);
 const imageWrite=/^\/api\/research\/[a-f0-9]{32}\/images(?:\/discover)?$/.test(path);
 const nativeImageContent=/^\/api\/native\/images\/[a-f0-9]{32}\/content$/.test(path);
 const visualCollection=/^\/api\/native\/tasks\/[a-f0-9]{32}\/visuals$/.test(path);
 const visualContent=/^\/api\/native\/tasks\/[a-f0-9]{32}\/visuals\/[a-f0-9]{32}\/content$/.test(path);
 const visualRead=(visualCollection&&req.method==='GET')||visualContent;
 const visualWrite=visualCollection&&req.method==='POST';
 if((visualContent&&req.method!=='GET')||(visualCollection&&!['GET','POST'].includes(req.method)))return NextResponse.json({detail:'Unsupported report visual method'},{status:405});
 const nativeImageRead=nativeImageContent||/^\/api\/native\/images\/[a-f0-9]{32}$/.test(path)||/^\/api\/native\/tasks\/[a-f0-9]{32}\/images$/.test(path);
 const nativeImageWrite=/^\/api\/native\/tasks\/[a-f0-9]{32}\/images\/[a-f0-9]{64}\/fetch$/.test(path)||/^\/api\/native\/images\/[a-f0-9]{32}\/cancel$/.test(path);
 if((nativeImageRead&&req.method!=='GET')||(nativeImageWrite&&req.method!=='POST'))return NextResponse.json({detail:'Unsupported native image method'},{status:405});
 if((imageRead&&req.method!=='GET')||(imageWrite&&req.method!=='POST'))return NextResponse.json({detail:'Unsupported image method'},{status:405});
 if(!visualRead&&!visualWrite&&!relayWrite&&!patentImportWrite&&!nativePdfWrite&&!reportChatRead&&!reportChatWrite&&!nativeRead&&!nativeWrite&&!projectRead&&!projectWrite&&!conversationRead&&!conversationWrite&&!nativeImageRead&&!nativeImageWrite&&!codexResearch&&!imageRead&&!imageWrite&&!/^\/(health|api\/(codex\/status|sources|quota|clarification-recovery|research(?:\/[a-f0-9]{32}(?:\/(?:cancel|revise|resume|export|codex-report))?)?|clarifications(?:\/[a-f0-9]{32}(?:\/(?:update|start))?)?))$/.test(path))return NextResponse.json({detail:'Unsupported local API route'},{status:404});
 if(!isLocalSameOrigin(req.headers,req.method))return NextResponse.json({detail:'Same origin required'},{status:403});
 const backend=new URL(process.env.RESEARCH_UI_BACKEND||'http://127.0.0.1:8767');
 if(backend.protocol!=='http:'||!['127.0.0.1','localhost'].includes(backend.hostname)||backend.username||backend.password)return NextResponse.json({detail:'Explicit loopback backend required'},{status:503});
 if(req.method!=='GET'&&process.env.RESEARCH_UI_ALLOW_WRITES!=='1')return NextResponse.json({detail:'Preview is read-only. Enable writes only for an explicitly selected backend.'},{status:403});
 const headers=new Headers({'Content-Type':'application/json'});
 if(credentialWrite)headers.set('X-Research-Local-Authorization','1');
 const timeout=nativePdfWrite?95000:path===`${douyinBrowser}/pair`?55000:credentialWrite?35000:15000;
 try {
  const r=await fetch(backend.origin+path+req.nextUrl.search,{method:req.method,headers,body:req.method==='GET'?undefined:await req.text(),cache:'no-store',redirect:'error',signal:AbortSignal.timeout(timeout)});
  if(nativePdfWrite&&r.ok){
   const invalidPdf=()=>NextResponse.json({detail:'Invalid PDF response'},{status:502});
   if(Number(r.headers.get('content-length'))>MAX_NATIVE_PDF_BYTES){
    await r.body?.cancel();
    return invalidPdf();
   }
   const bytes=await r.arrayBuffer();
   if(bytes.byteLength>MAX_NATIVE_PDF_BYTES||new TextDecoder().decode(bytes.slice(0,5))!=='%PDF-')return invalidPdf();
   return new NextResponse(bytes,{status:200,headers:{'Content-Type':'application/pdf','Content-Disposition':'attachment; filename=research-report.pdf','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'}});
  }
  if((imageRead||nativeImageContent||visualContent)&&r.ok)return await cachedImageResponse(r);
  return new NextResponse(await r.text(),{status:r.status,headers:{'Content-Type':r.headers.get('content-type')||'application/json','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'}});
 }catch{return NextResponse.json({detail:'Selected local backend is unavailable.'},{status:503})}
}
export {proxy as GET,proxy as POST};

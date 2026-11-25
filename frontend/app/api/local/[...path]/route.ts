import {NextRequest, NextResponse} from 'next/server';
import {isLocalSameOrigin} from '@/lib/research/origin';
import {cachedImageResponse} from '@/lib/research/imageProxy';
export const dynamic='force-dynamic';
async function proxy(req:NextRequest,{params}:{params:{path:string[]}}){
 const path='/'+params.path.join('/');
 const codexResearch=path==='/api/codex/research';
 const draftCollection=path==='/api/native/drafts';
 const nativeRead=['/api/native/api-status','/api/native/platforms'].includes(path)||(draftCollection&&req.method==='GET')||/^\/api\/native\/(?:plans|tasks|drafts)\/[a-f0-9]{32}$/.test(path);
 const nativeWrite=path==='/api/native/plans'||(draftCollection&&req.method==='POST')||/^\/api\/native\/(?:plans|drafts)\/[a-f0-9]{32}\/start$/.test(path)||/^\/api\/native\/drafts\/[a-f0-9]{32}\/update$/.test(path)||/^\/api\/native\/tasks\/[a-f0-9]{32}\/(?:cancel|continue)$/.test(path);
 const projectRead=path==='/api/native/library'||/^\/api\/native\/nodes\/[a-f0-9]{32}(?:\/tree)?$/.test(path);
 const projectWrite=/^\/api\/native\/(?:categories|nodes)$/.test(path)||/^\/api\/native\/categories\/[a-f0-9]{32}\/update$/.test(path)||/^\/api\/native\/nodes\/[a-f0-9]{32}\/(?:update|open|drafts|import|summaries)$/.test(path);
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
 const nativeImageRead=nativeImageContent||/^\/api\/native\/images\/[a-f0-9]{32}$/.test(path)||/^\/api\/native\/tasks\/[a-f0-9]{32}\/images$/.test(path);
 const nativeImageWrite=/^\/api\/native\/tasks\/[a-f0-9]{32}\/images\/[a-f0-9]{64}\/fetch$/.test(path)||/^\/api\/native\/images\/[a-f0-9]{32}\/cancel$/.test(path);
 if((nativeImageRead&&req.method!=='GET')||(nativeImageWrite&&req.method!=='POST'))return NextResponse.json({detail:'Unsupported native image method'},{status:405});
 if((imageRead&&req.method!=='GET')||(imageWrite&&req.method!=='POST'))return NextResponse.json({detail:'Unsupported image method'},{status:405});
 if(!reportChatRead&&!reportChatWrite&&!nativeRead&&!nativeWrite&&!projectRead&&!projectWrite&&!conversationRead&&!conversationWrite&&!nativeImageRead&&!nativeImageWrite&&!codexResearch&&!imageRead&&!imageWrite&&!/^\/(health|api\/(codex\/status|sources|quota|clarification-recovery|research(?:\/[a-f0-9]{32}(?:\/(?:cancel|revise|resume|export|codex-report))?)?|clarifications(?:\/[a-f0-9]{32}(?:\/(?:update|start))?)?))$/.test(path))return NextResponse.json({detail:'Unsupported local API route'},{status:404});
 if(!isLocalSameOrigin(req.headers,req.method))return NextResponse.json({detail:'Same origin required'},{status:403});
 const backend=new URL(process.env.RESEARCH_UI_BACKEND||'http://127.0.0.1:8767');
 if(backend.protocol!=='http:'||!['127.0.0.1','localhost'].includes(backend.hostname)||backend.username||backend.password)return NextResponse.json({detail:'Explicit loopback backend required'},{status:503});
 if(req.method!=='GET'&&process.env.RESEARCH_UI_ALLOW_WRITES!=='1')return NextResponse.json({detail:'Preview is read-only. Enable writes only for an explicitly selected backend.'},{status:403});
 try{const r=await fetch(backend.origin+path+req.nextUrl.search,{method:req.method,headers:{'Content-Type':'application/json'},body:req.method==='GET'?undefined:await req.text(),cache:'no-store',redirect:'error',signal:AbortSignal.timeout(15000)});if((imageRead||nativeImageContent)&&r.ok)return await cachedImageResponse(r);return new NextResponse(await r.text(),{status:r.status,headers:{'Content-Type':r.headers.get('content-type')||'application/json','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'}})}catch{return NextResponse.json({detail:'Selected local backend is unavailable.'},{status:503})}
}
export {proxy as GET,proxy as POST};

// Execute actual Next proxy with local mocks; no server, source or model requests.
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const root=path.resolve(__dirname,'..'),ts=require(path.join(root,'frontend/node_modules/typescript'));
const source=fs.readFileSync(path.join(root,'frontend/app/api/local/[...path]/route.ts'),'utf8');
const code=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020}}).outputText;
let forwarded=[];const exported={exports:{}};
class Reply {constructor(body,options){this.body=body;this.status=options.status;}static json(body,options){return new Reply(body,options);}}
const context={exports:exported.exports,require:name=>name==='next/server'?{NextResponse:Reply}:name.includes('origin')?{isLocalSameOrigin:()=>true}:{cachedImageResponse:()=>{throw Error('Unexpected image route');}},process:{env:{RESEARCH_UI_BACKEND:'http://127.0.0.1:8774',RESEARCH_UI_ALLOW_WRITES:'1'}},URL,AbortSignal,TextDecoder,fetch:async(url,options)=>{forwarded.push({url,options});return {arrayBuffer:async()=>new TextEncoder().encode('%PDF-fixture').buffer,status:200,headers:{get:()=> 'application/json'},text:async()=>'{"ok":true}'};}};
vm.runInNewContext(code,context);
async function call(route,method){return context.exports[method]({method,headers:{},nextUrl:{search:''},text:async()=>'{"message":"fixture"}'},{params:{path:route.split('/').filter(Boolean)}});}
(async()=>{const id='a'.repeat(32);
 for(const [route,method] of [[`/api/native/tasks/${id}/report-turns`,'GET'],[`/api/native/tasks/${id}/report-turns`,'POST'],[`/api/native/report-turns/${id}`,'GET'],[`/api/native/report-turns/${id}/cancel`,'POST']]){const result=await call(route,method);assert.equal(result.status,200);assert.equal(forwarded.at(-1).url,'http://127.0.0.1:8774'+route);}
 assert.equal((await call(`/api/native/tasks/${id}/pdf`,'POST')).status,200);
 assert.equal((await call(`/api/native/tasks/${id}/pause`,'POST')).status,200);
 assert.equal((await call(`/api/native/tasks/${id}/resume`,'POST')).status,200);
 assert.equal((await call(`/api/native/drafts/${id}/patent-imports`,'POST')).status,200);
 assert.equal((await call(`/api/native/drafts/${id}/patent-imports/${id}/remove`,'POST')).status,200);
 const before=forwarded.length;
 assert.equal((await call(`/api/native/drafts/${id}/patent-imports`,'GET')).status,405);
 assert.equal((await call(`/api/native/tasks/${id}/pause`,'GET')).status,405);
 assert.equal((await call(`/api/native/tasks/${id}/resume`,'GET')).status,405);
 assert.equal((await call(`/api/native/tasks/${id}/pdf`,'GET')).status,405);
 assert.equal((await call(`/api/native/report-turns/${id}/cancel`,'GET')).status,405);
 assert.equal((await call(`/api/native/report-turns/${id}`,'POST')).status,405);
 assert.equal((await call('/api/native/tasks/not-an-id/report-turns','POST')).status,404);
 assert.equal(forwarded.length,before);
 context.process.env.RESEARCH_UI_ALLOW_WRITES='0';assert.equal((await call(`/api/native/tasks/${id}/report-turns`,'POST')).status,403);
 console.log('Native report-chat proxy routes/methods/write guard passed');
})().catch(e=>{console.error(e);process.exitCode=1});

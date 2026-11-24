// Offline component checks. No source/model/backend requests, no browser claim.
const fs=require('fs'),path=require('path'),Module=require('module');
const root=path.resolve(__dirname,'../frontend'),req=Module.createRequire(path.join(root,'package.json'));
const ts=req('typescript'),React=req('react'),{JSDOM}=req('jsdom'),{act}=React;
const dom=new JSDOM('<div id="root"></div>',{url:'http://127.0.0.1:3100/native'});
Object.assign(global,{window:dom.window,document:dom.window.document,location:dom.window.location,history:dom.window.history,localStorage:dom.window.localStorage,DOMParser:dom.window.DOMParser,IS_REACT_ACT_ENVIRONMENT:true});
Object.defineProperty(global,'navigator',{value:dom.window.navigator,configurable:true});
global.IntersectionObserver=class{observe(){}disconnect(){}};
const {createRoot}=req('react-dom/client'),mount=createRoot(document.getElementById('root'));
const id='a'.repeat(32),hash='b'.repeat(64),calls=[],checks=[];
let row={plan_id:id,plan_hash:hash,plan:{query:'触觉方案测试',purpose:'比较技术路线',outline:['材料','性能'],sources:['web','arxiv'],report_type:'research_report',language:'chinese',max_results:3,region:'中国',date_from:'2025-01-01',date_to:'2026-11-25',hard_conditions:['可追溯'],exclusions:['不含广告']}};
let apiConfigured=true,failureTask=null;
const api=async(p,data)=>{calls.push({p,data});if(p.startsWith('/api/native/tasks/')&&failureTask)return failureTask;if(p==='/api/native/api-status')return{provider:'api',model:'configured-api',credential_present:apiConfigured,verified:false};if(p==='/api/codex/status')return{authenticated:true,auth_mode:'chatgpt',models:[{id:'actual-model',display_name:'实际模型'}]};if(p==='/api/native/plans'&&data){row={plan_id:'c'.repeat(32),plan_hash:'d'.repeat(64),plan:data};return row}if(p.endsWith('/start'))return{task_id:'e'.repeat(32),plan:row.plan,status:'completed',model:data.model,provider:data.provider,report:'# 完成',events:[],sources:[{url:'javascript:alert(1)',title:'危险链接',read_depth:'search_excerpt',platform:'web'}]};return row};
const helperModule={exports:{}};new Function('require','module','exports',ts.transpileModule(fs.readFileSync(path.join(root,'lib/research/nativePresentation.ts'),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText)(req,helperModule,helperModule.exports);
const file=path.join(root,'app/(gr)/native/NativeScreen.tsx');
const code=ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX,esModuleInterop:true}}).outputText;
const mod={exports:{}};const imports=n=>n==='@/lib/research/nativePresentation'?helperModule.exports:n==='@/lib/research/local'?{api}:n==='@/helpers/markdownHelper'?{markdownToHtml:async()=>'<h1>报告</h1><h2>结论</h2><p>内容</p>'}:n==='../_components/SystemNotice'?{ErrorNotice:({issue})=>issue?React.createElement('div',{role:'alert'},typeof issue==='string'?issue:issue.message):null}:n==='next/link'?{__esModule:true,default:({children,...props})=>React.createElement('a',props,children)}:req(n);
new Function('require','module','exports',code)(imports,mod,mod.exports);
const Screen=mod.exports.default;
const assert=(name,pass)=>{checks.push({name,pass:!!pass});if(!pass)throw Error(name)};
async function settle(fn){await act(async()=>{if(fn)fn();await new Promise(r=>setTimeout(r,25))})}
(async()=>{try{
 await settle(()=>mount.render(React.createElement(Screen,{planId:id})));
 assert('Agent saved outline and constraints displayed',document.body.textContent.includes('材料')&&document.body.textContent.includes('中国')&&document.body.textContent.includes('可追溯')&&document.body.textContent.includes('不含广告'));
 assert('No required manual outline field',!document.querySelector('textarea'));
 assert('Opening plan never starts research',!calls.some(c=>c.p.endsWith('/start')));
 await settle(()=>document.querySelectorAll('input[type=checkbox]')[1].click());
 let start=[...document.querySelectorAll('button')].find(b=>b.textContent==='确认开始');
 assert('Changed sources block launch until saved',start.disabled);
 await settle(()=>[...document.querySelectorAll('button')].find(b=>b.textContent==='保存方案选择').click());
 assert('Saving source change preserves constraints',calls.find(c=>c.p==='/api/native/plans').data.hard_conditions[0]==='可追溯');
 await settle(()=>[...document.querySelectorAll('button')].find(b=>b.textContent==='确认开始').click());
 const launch=calls.find(c=>c.p.endsWith('/start'));
 assert('Launch binds newly saved plan hash and actual model',launch.data.expected_hash==='d'.repeat(64)&&launch.data.model==='actual-model'&&launch.data.confirmed===true&&/^[a-f0-9]{32}$/.test(launch.data.idempotency_key));
 assert('Report TOC has unique anchors',document.querySelector('#native-section-1')&&document.querySelector('a[href="#native-section-1"]'));
 assert('Unsafe source URL not rendered as link',![...document.querySelectorAll('a')].some(a=>a.href.startsWith('javascript:')));
 assert('Search excerpt explicitly not full text',document.body.textContent.includes('搜索摘要（未读取正文）'));
 assert('Task persisted in navigation URL',location.search.includes('task_id='));

 for(const mode of ['research_report','detailed_report','deep']){
  row={...row,plan_id:id,plan_hash:hash,plan:{...row.plan,report_type:'research_report'}};
  await settle(()=>mount.render(React.createElement(Screen,{key:mode,planId:id})));
  const select=async(index,value)=>settle(()=>{const el=document.querySelectorAll('select')[index];el.value=value;el.dispatchEvent(new window.Event('change',{bubbles:true}))});
  await select(0,mode);await select(1,'api');
  assert(mode+' shows configured API and unverified connectivity',document.body.textContent.includes('configured-api')&&document.body.textContent.includes('尚未验证连通')&&!document.querySelector('input[type=password]'));
  if(mode!=='research_report'){
   assert(mode+' blocks unsaved mode launch',[...document.querySelectorAll('button')].find(b=>b.textContent==='确认开始').disabled);
   await settle(()=>[...document.querySelectorAll('button')].find(b=>b.textContent==='保存方案选择').click());
   assert(mode+' preserves source and constraints',row.plan.report_type===mode&&row.plan.hard_conditions[0]==='可追溯');
  }
  await settle(()=>[...document.querySelectorAll('button')].find(b=>b.textContent==='确认开始').click());
  const request=calls.filter(c=>c.p.endsWith('/start')).at(-1).data;
  assert(mode+' explicitly launches API configured model',request.provider==='api'&&request.model==='configured-api');
  assert(mode+' execution has no provider switch',document.querySelectorAll('select').length===0&&document.body.textContent.includes('API / configured-api'));
 }
 apiConfigured=false;await settle(()=>mount.render(React.createElement(Screen,{key:'unconfigured',planId:id})));
 await settle(()=>{const el=document.querySelectorAll('select')[1];el.value='api';el.dispatchEvent(new window.Event('change',{bubbles:true}))});
 assert('Unavailable API does not fall back to Codex',[...document.querySelectorAll('button')].find(b=>b.textContent==='确认开始').disabled&&document.body.textContent.includes('配置或凭据不可用'));

 for(const [code,label] of [['api_output_limit','模型输出达到上限'],['api_http_429','模型接口请求失败'],['private raw response','模型执行未完成']]){
  failureTask={task_id:id,plan:row.plan,status:'failed',model:'configured-api',provider:'api',report:'',error:code,events:[{sequence:1,event:'model_failed',error_code:code}],sources:[]};
  await settle(()=>mount.render(React.createElement(Screen,{key:code,taskId:id})));
  assert('Failed task/event localized '+code,document.body.textContent.includes(label)&&!document.body.textContent.includes(code));
  if(code==='api_http_429')assert('HTTP code available in collapsed details',document.body.textContent.includes('HTTP 状态码：429')&&document.querySelector('details details:not([open])'));
 }
 await settle(()=>mount.unmount());
 fs.writeFileSync(path.join(__dirname,'phase1-frontend-check.json'),JSON.stringify({scope:'offline React DOM with mocked API and Markdown rendering, not browser/backend/model verification',checks},null,2));
 console.log(JSON.stringify({passed:checks.length,checks}));
 }catch(e){console.error(e);process.exitCode=1}})();

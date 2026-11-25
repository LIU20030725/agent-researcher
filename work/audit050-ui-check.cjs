// Real React components, controlled promises and JSDOM; no service/browser/model calls.
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..'),mods=path.join(root,'frontend/node_modules');
const ts=require(path.join(mods,'typescript')),React=require(path.join(mods,'react')),{act}=React;
const {JSDOM}=require(path.join(mods,'jsdom')),dom=new JSDOM('<div id="root"></div>',{url:'http://127.0.0.1/native'});
Object.assign(global,{window:dom.window,document:dom.window.document,HTMLElement:dom.window.HTMLElement,localStorage:dom.window.localStorage,sessionStorage:dom.window.sessionStorage,IS_REACT_ACT_ENVIRONMENT:true});
const {createRoot}=require(path.join(mods,'react-dom/client'));
let timers=new Map(),timerId=0;
function load(relative,overrides={}){const filename=path.join(root,'frontend',relative),exports={};vm.runInNewContext(ts.transpileModule(fs.readFileSync(filename,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020,jsx:ts.JsxEmit.React,esModuleInterop:true}}).outputText,{exports,React,require:id=>id in overrides?overrides[id]:id==='react'?React:require(id),window,document,localStorage,sessionStorage,URL,URLSearchParams,history:window.history,location:{assign(){}},crypto:require('node:crypto').webcrypto,setInterval:(fn,ms)=>{const id=++timerId;timers.set(id,{fn,ms});return id},clearInterval:id=>timers.delete(id),setTimeout,clearTimeout,ResizeObserver:class{observe(){}disconnect(){}}});return exports;}
const deferred=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b});return {promise,resolve,reject}};
const flush=async fn=>act(async()=>{if(fn)await fn();await Promise.resolve()});
const id='a'.repeat(32),tid='b'.repeat(32),hash='f'.repeat(64);
const draft={draft_id:id,version:1,plan_hash:hash};
const turn={turn_id:tid,draft_id:id,request:{message:'研究问题',idempotency_key:'c'.repeat(32)},status:'running',model:'fixture',proposal:null,applied_version:null,events:[]};
let cases=[];
async function check(name,fn){try{await fn();cases.push({name,status:'pass'});}catch(e){cases.push({name,status:'fail',message:e.message});}finally{timers.clear();document.getElementById('root').replaceChildren();localStorage.clear();}}
async function conversationRace(){
 let gets=[],active=false;const requests=[];
 const helpers=load('lib/research/nativeConversation.ts');
 const C=load('app/(gr)/native/DraftConversation.tsx',{'@/lib/research/nativeDraft':{nativeIdPattern:/^[a-f0-9]{32}$/},'@/lib/research/nativeConversation':{...helpers,conversationRequest:(url,body)=>{requests.push({url,body});if(body)return Promise.resolve({...turn,status:'cancelled'});const p=deferred();gets.push(p);return p.promise}},'./ResearchOutline':()=>null}).default;
 const app=createRoot(document.getElementById('root'));
 try{
 await flush(()=>app.render(React.createElement(C,{draft,disabled:false,apiReady:true,onApplied:()=>{},onActive:v=>active=v})));
 await flush(()=>gets[0].resolve({turns:[turn]}));assert(active);
 const poll=[...timers.values()][0].fn;
 await flush(()=>{poll();}); // A read of running state is in flight when cancellation starts.
 await flush(()=>[...document.querySelectorAll('button')].find(b=>b.textContent==='取消本次整理').click());
 const newest=gets.at(-1);if(newest!==gets[1])await flush(()=>newest.resolve({turns:[{...turn,status:'cancelled'}]}));
 await flush(()=>gets[1].resolve({turns:[turn]}));
 assert(!active,'old polling response must not restore running after cancellation');
 // Polls must be serialized: otherwise a slower old snapshot can win.
 const before=gets.length,currentPoll=[...timers.values()][0].fn;
 await flush(()=>{currentPoll();currentPoll();});
 assert.equal(gets.length-before,1,'one GET at a time, even when response takes > polling interval');
 await flush(()=>gets.at(-1).resolve({turns:[{...turn,status:'failed',error:'api_content_filtered'},{...turn,turn_id:'e'.repeat(32),status:'failed',error:'api_unexpected_tool_call'}]}));
 assert(document.body.textContent.includes('模型输出被接口过滤，未应用修改。'));assert(document.body.textContent.includes('模型返回了不支持的工具调用，未应用修改。'));
 assert(requests.filter(r=>r.body).every(r=>r.url.endsWith('/cancel')));
 }finally{await flush(()=>app.unmount());}
}
async function draftEditing(){
 const base={...draft,updated_at:'2026-11-26',manual_fields:[],missing_fields:[],ready:true,launch:null,plan:{query:'问题',purpose:'用途',outline:['方向'],sources:['web'],report_type:'research_report',language:'zh',max_results:3,region:'中国',date_from:null,date_to:null,hard_conditions:[],exclusions:[]}};
 const helper=load('lib/research/nativeDraft.ts');let row=base,updates=[],polls=[],slowPoll=false,navLocked=false;
 const C=load('app/(gr)/native/DraftScreen.tsx',{'next/link':({href,children,...props})=>React.createElement('a',{href,...props},children),'@/lib/research/local':{api:async()=>({authenticated:true,auth_mode:'chatgpt',models:[{id:'fixture',display_name:'fixture'}]})},'@/lib/research/nativeDraft':{...helper,draftRequest:(url,body)=>{if(body){const p=deferred();updates.push({url,body,...p});return p.promise;}if(slowPoll){const p=deferred();polls.push(p);return p.promise;}return Promise.resolve(row);}},'@/lib/research/nativeProjects':{nodeHref:()=>'/native/projects',taskHref:()=>'/native'},'./ResearchOutline':()=>null,'./DraftConversation':()=>null,'./PatentMaterials':()=>null,'./PlatformPicker':({onChange,value})=>React.createElement('button',{onClick:()=>onChange(value.length===1?['web','arxiv']:['web','github'])},'更改来源')}).default;
 const app=createRoot(document.getElementById('root'));const click=async text=>flush(()=>[...document.querySelectorAll('button')].find(e=>e.textContent===text).click());
 const waitSave=()=>flush(()=>new Promise(r=>setTimeout(r,700)));
 try{
 await flush(()=>app.render(React.createElement(C,{draftId:id,embedded:true,onNavigationLock:v=>navLocked=v})));
 const poll=[...timers.values()].find(t=>t.ms===2500).fn;slowPoll=true;await flush(()=>{poll();});
 await click('更改来源');assert(navLocked);await flush(()=>polls[0].resolve({...row,version:10,plan:{...row.plan,sources:['youtube']}}));
 await waitSave();assert.deepEqual(JSON.parse(JSON.stringify(updates[0].body)),{expected_version:1,patch:{sources:['web','arxiv']},actor:'user'},'late poll cannot replace dirty base');
 await click('更改来源');row={...base,version:2,plan:{...base.plan,sources:['web','arxiv']}};await flush(()=>updates[0].resolve(row));assert(navLocked,'edits made during save stay dirty');
 await waitSave();assert.equal(updates[1].body.expected_version,2);assert.equal(updates[1].body.patch.sources[1],'github');
 await flush(()=>updates[1].reject(new helper.DraftRequestError(409,'版本冲突')));
 assert(document.body.textContent.includes('你的选择仍保留'));assert(document.body.textContent.includes('载入最新方案并放弃未保存选择'));assert(!document.body.textContent.includes('重试保存'),'CAS conflict must require explicit refresh');assert(navLocked);
 slowPoll=false;row={...row,version:3};await click('载入最新方案并放弃未保存选择');assert(!navLocked);assert(document.body.textContent.includes('已保存 · 版本 3'));
 await click('确认开始');const first=updates.at(-1);assert(first.url.endsWith('/start'));assert.equal(first.body.expected_version,3);assert.equal(first.body.confirmed,true);assert(navLocked);
 await flush(()=>first.reject(Error('模拟响应丢失')));assert(document.body.textContent.includes('重试原确认请求'));assert(!navLocked);
 await click('重试原确认请求');const retry=updates.at(-1);assert.deepEqual(JSON.parse(JSON.stringify(retry.body)),JSON.parse(JSON.stringify(first.body)),'unknown confirmation outcome reuses exact request / idempotency key');
 await flush(()=>retry.resolve({task_id:'d'.repeat(32)}));
 }finally{await flush(()=>app.unmount());}
}
async function projectPolling(){
 const gets=[];const node={node_id:id,root_id:id,title:'根项目',path:[{node_id:id,title:'根项目'}],inflight:[],latest_readable:null};
 const C=load('app/(gr)/native/ProjectScreen.tsx',{'next/link':({href,children,...props})=>React.createElement('a',{href,...props},children),'@/lib/research/local':{api:async()=>({report:''})},'@/lib/research/nativeDraft':{nativeIdPattern:/^[a-f0-9]{32}$/},'@/lib/research/nativeProjects':{projectRequest:(url,body)=>{if(body)return Promise.resolve({});if(url==='/library')return Promise.resolve({categories:[],nodes:[]});let p=deferred();gets.push({url,...p});return p.promise},researchStatuses:{},nodeHref:()=>'',taskHref:()=>'',draftHref:()=>''},'./ResearchMap':()=>null,'./DraftScreen':()=>null,'@/lib/research/nativeProjectNavigation':{nodeReadingHref:()=>null}}).default;
 const app=createRoot(document.getElementById('root'));
 try{await flush(()=>app.render(React.createElement(C,{rootId:id})));await flush(()=>{for(const p of gets)p.resolve(p.url.endsWith('/tree')?{nodes:[node]}:{node,versions:[],drafts:[]});});
 const before=gets.length;await flush(()=>{for(const t of timers.values()){t.fn();t.fn();}});assert.equal(gets.length-before,2,'tree and detail each allow just one in-flight GET');
 }finally{await flush(()=>app.unmount());}
}
async function mapInteraction(){
 const helpers=load('lib/research/nativeProjectNavigation.ts',{'./nativeProjects':load('lib/research/nativeProjects.ts')});
 const C=load('app/(gr)/native/ResearchMap.tsx',{'@/lib/research/nativeProjectNavigation':helpers}).default;
 const node={node_id:id,root_id:id,title:'同名研究',parent_id:null,inflight:[],latest_readable:null,latest_task:{task_id:'d'.repeat(32),version:1,status:'failed'}},child={...node,node_id:tid,parent_id:id,latest_readable:{task_id:'c'.repeat(32),version:2}};
 let chosen='',opened='';const app=createRoot(document.getElementById('root'));
 try{await flush(()=>app.render(React.createElement(C,{nodes:[node,child],selectedId:id,onSelect:v=>chosen=v,onOpen:v=>opened=v,storageKey:'audit-map'})));
 const nodes=()=>[...document.querySelectorAll('[data-map-node] button[aria-pressed]')];assert.equal(nodes().length,2);assert(nodes()[0].textContent.includes('研究未完成'));assert.equal(helpers.nodeProgressLabel({...node,pending_draft:{draft_id:tid}}),'待确认方案');assert.equal(helpers.nodeProgressLabel({...node,latest_task:{status:'cancelled'}}),'已停止');assert.equal(helpers.nodeProgressLabel({...node,latest_task:{status:'future_status'}}),'状态待确认');assert.equal(helpers.nodeProgressLabel({...node,latest_task:undefined}),'状态待确认');assert.equal(helpers.nodeProgressLabel({...node,inflight:[{status:'paused',version:2}]}),'已暂停');await flush(()=>nodes()[1].click());assert.equal(chosen,tid);assert.equal(opened,'');
 await flush(()=>nodes()[1].dispatchEvent(new window.MouseEvent('dblclick',{bubbles:true})));assert.equal(opened,tid);
 opened='';await flush(()=>nodes()[1].dispatchEvent(new window.KeyboardEvent('keydown',{key:'Enter',bubbles:true})));assert.equal(opened,tid);
 await flush(()=>document.querySelector('button[aria-expanded]').click());assert.equal(nodes().length,1);
 await flush(()=>document.querySelector('button[aria-expanded]').click());assert.equal(nodes().length,2);
 await flush(()=>document.querySelector('[aria-label="放大地图"]').click());assert.equal(JSON.parse(sessionStorage.getItem('audit-map')).camera.scale,1.2);
 const stored=sessionStorage.getItem('audit-map');await flush(()=>app.unmount());const restored=createRoot(document.getElementById('root'));await flush(()=>restored.render(React.createElement(C,{nodes:[node,child],selectedId:tid,onSelect:()=>{},onOpen:()=>{},storageKey:'audit-map'})));assert.equal(sessionStorage.getItem('audit-map'),stored);await flush(()=>restored.unmount());
 }finally{try{await flush(()=>app.unmount());}catch{}}
}
async function libraryFiltering(){
 const helpers=load('lib/research/nativeProjects.ts'),requests=[];
 const C=load('app/(gr)/native/ProjectLibrary.tsx',{'next/link':({href,children,...props})=>React.createElement('a',{href,...props},children),'@/lib/research/nativeProjects':{...helpers,projectRequest:url=>{const p=deferred();requests.push({url,...p});return p.promise}}}).default;
 const category={category_id:tid,title:'技术',root_count:1};const node={node_id:id,root_id:id,title:'根研究',path:[{node_id:id,title:'根研究'}],inflight:[],latest_readable:null};
 const app=createRoot(document.getElementById('root')),wait=()=>flush(()=>new Promise(r=>setTimeout(r,350)));
 try{await flush(()=>app.render(React.createElement(C)));await wait();await flush(()=>requests.at(-1).resolve({categories:[category],nodes:[node]}));
 await flush(()=>[...document.querySelectorAll('button')].find(b=>b.textContent==='最近打开').click());await wait();assert(requests.at(-1).url.includes('recent=true'));const stale=requests.at(-1);
 await flush(()=>[...document.querySelectorAll('button')].find(b=>b.textContent==='技术1').click());await wait();assert.equal(requests.at(-1).url,'/library?category_id='+tid);
 await flush(()=>requests.at(-1).resolve({categories:[category],nodes:[]}));await flush(()=>stale.resolve({categories:[category],nodes:[node]}));assert(!document.querySelector('h2'),'obsolete recent response cannot overwrite category result');
 const {Simulate}=require(path.join(mods,'react-dom/test-utils'));
 await flush(()=>Simulate.change(document.querySelector('input[type=search]'),{target:{value:'子报告'}}));await wait();assert(requests.at(-1).url.includes('q=%E5%AD%90%E6%8A%A5%E5%91%8A'));
 const child={...node,node_id:'c'.repeat(32),title:'子报告',path:[{node_id:id,title:'根研究'},{node_id:'c'.repeat(32),title:'子报告'}]};await flush(()=>requests.at(-1).resolve({categories:[category],nodes:[child]}));assert(document.body.textContent.includes('根研究 / 子报告'));assert(document.querySelector('h2').closest('a').href.endsWith('?node_id='+'c'.repeat(32)));
 }finally{await flush(()=>app.unmount());}
}
async function activityFragments(){
 const presentation=load('lib/research/nativePresentation.ts',{'./nativeCitations':{nativeInlineCitations:()=>new Set()}});
 const C=load('app/(gr)/native/NativeActivity.tsx',{'@/lib/research/nativePresentation':presentation,'@/lib/research/nativeReport':{publicSourceUrl:()=>null},'./ConfirmedDomains':()=>null,'./ResearchOutline':()=>null,'@/lib/research/nativePlatforms':{platformStateLabel:()=>''}}).default;
 const fragment={event:'research_branch_fragment',branch_id:'branch-a',sequence:1,markdown:'## 阶段文字\n<script>fixture</script>',validation:'pending_final_report',final_report:false};
 const task={task_id:id,plan:{query:'问题',sources:[]},status:'running',report:'',events:[fragment,{event:'research_branch_fragment_rejected',sequence:2,reason_code:'fragment_source_citations_unverified'}]};const app=createRoot(document.getElementById('root'));
 try{await flush(()=>app.render(React.createElement(C,{task})));assert(document.body.textContent.includes('阶段内容未保存：引用未核对'));await flush(()=>document.querySelector('button[aria-pressed]').click());assert(document.body.textContent.includes('阶段内容'),'history fragment must be labelled provisional');assert(!document.body.textContent.includes('查看当时的报告文本'),'stage content must not be called report text');assert.equal(document.querySelectorAll('script').length,0);
 await flush(()=>app.render(React.createElement(C,{task:{...task,events:[{...fragment,markdown:'新来的内容'}]}})));assert(document.body.textContent.includes('阶段文字'));assert(!document.body.textContent.includes('新来的内容'),'historical snapshot stays fixed');
 assert.equal(presentation.nativeModelFailure('api_content_filtered').message,'模型输出被接口过滤');assert.equal(presentation.nativeModelFailure('api_unexpected_tool_call').message,'模型返回了不支持的工具调用');
 assert.equal(presentation.nativeModelFailure('api_unknown_finish_reason').message,'模型返回了未知结束状态');
 await flush(()=>app.render(React.createElement(C,{task:{...task,events:[{event:'source_excluded',sequence:3},{event:'source_component_status',sequence:4,component:'discussions',state:'unconfigured'},{event:'source_route_selected',sequence:5,access_mode:'site_discovery'}]}})));assert(document.body.textContent.includes('按日期范围排除来源'));await flush(()=>[...document.querySelectorAll('button')].find(b=>b.textContent.includes('记录来源分项状态')).click());assert(document.body.textContent.includes('讨论'));assert(document.body.textContent.includes('未配置'));await flush(()=>[...document.querySelectorAll('button')].find(b=>b.textContent.includes('选择资料检索路径')).click());assert(document.body.textContent.includes('指定站点发现'));
 }finally{await flush(()=>app.unmount());}
}
async function readablePrecedence(){
 const version={task_id:'c'.repeat(32),version:1,status:'completed',has_report:true,created_at:'2026-11-26'};
 const node={node_id:id,root_id:id,title:'有报告项目',path:[{node_id:id,title:'有报告项目'}],inflight:[],latest_readable:version};
 const pending={...draft,updated_at:'2026-11-26',plan:{query:'待确认草稿'},launch:null};
 const C=load('app/(gr)/native/ProjectScreen.tsx',{'next/link':({href,children,...props})=>React.createElement('a',{href,...props},children),'@/lib/research/local':{api:async()=>({report:'# 标题\n\n```research-diagram\n{"title":"INTERNAL_DIAGRAM_JSON"}\n```\n\n| 项目 | 结果 |\n| --- | --- |\n| A | B |\n\n已保存正文概要。'})},'@/lib/research/nativeDraft':{nativeIdPattern:/^[a-f0-9]{32}$/},'@/lib/research/nativeProjects':{projectRequest:async url=>url==='/library'?{categories:[],nodes:[node]}:url.endsWith('/tree')?{nodes:[node]}:{node,versions:[version],drafts:[pending]},researchStatuses:{completed:'已完成'},nodeHref:()=>'',taskHref:()=>'/native?task_id='+version.task_id,draftHref:()=>''},'./ResearchMap':()=>null,'./DraftScreen':()=>React.createElement('div',{'data-test-draft':true},'待确认组件'),'@/lib/research/nativeProjectNavigation':{nodeReadingHref:()=>'/native?task_id='+version.task_id}}).default;
 const app=createRoot(document.getElementById('root'));try{await flush(()=>app.render(React.createElement(C,{rootId:id})));assert(!document.querySelector('[data-test-draft]'),'readable node must default to summary, even with pending draft');assert(document.body.textContent.includes('阅读独立报告'));assert(!document.body.textContent.includes('INTERNAL_DIAGRAM_JSON'),'project excerpt omits diagram/code blocks');assert(!document.body.textContent.includes('| 项目 |'),'project excerpt omits raw table syntax');assert(document.body.textContent.includes('已保存正文概要。'));
 await flush(()=>[...document.querySelectorAll('button')].find(b=>b.textContent==='待确认草稿 · 待确认').click());assert(document.querySelector('[data-test-draft]'));await flush(()=>{for(const t of timers.values())t.fn();});assert(document.querySelector('[data-test-draft]'),'poll must keep explicit draft selection');
 }finally{await flush(()=>app.unmount());}
}
async function settingsRouting(){
 let pathname='/native/projects',tab='research';const stub=()=>null;
 const C=load('app/(gr)/_components/Settings.tsx',{'next/navigation':{usePathname:()=>pathname},'@/lib/research/labels':{uiLabel:v=>v},'./Enhanced':{EnhancedSettings:()=>React.createElement('p',null,'OLD_TAVILY_BUDGET')},'./Codex':{CodexConnection:()=>React.createElement('p',null,'OLD_CODEX_LIMIT')},'./NativeModelSettings':()=>React.createElement('p',null,'NATIVE_MODEL_STATUS'),'@/lib/research/brief':{reportLabel:()=>''},'@/lib/research/mcp':{checkMcp:()=>({servers:[]})},'./Brief':{MCP_STRATEGIES:[],REPORT_TYPES:[],SOURCES:[],TONES:[],SitesEditor:stub},'./backend':{useBackend:()=>({status:'online',documents:[],check:stub})},'./preferences':{closeSettings:stub,openSettings:v=>tab=v,useBrief:()=>[{mcp_configs:'',domains:[]},stub],useSettingsTab:()=>tab}}).SettingsDialog;
 const app=createRoot(document.getElementById('root'));try{await flush(()=>app.render(React.createElement(C)));assert.equal(document.querySelectorAll('[role=tab]').length,2,'native must only expose relevant settings');assert(document.body.textContent.includes('NATIVE_MODEL_STATUS'));assert(!document.body.textContent.includes('OLD_TAVILY_BUDGET'));
 pathname='/archive';await flush(()=>app.render(React.createElement(C)));assert.equal(document.querySelectorAll('[role=tab]').length,5);assert(document.body.textContent.includes('OLD_TAVILY_BUDGET'));
 pathname='/native';tab='documents';await flush(()=>app.render(React.createElement(C)));assert(!document.body.textContent.includes('OLD_TAVILY_BUDGET'));assert(document.body.textContent.includes('NATIVE_MODEL_STATUS'));
 }finally{await flush(()=>app.unmount());}
}
async function modelSettingsRecovery(){
 let fail=true;const requests=[];const C=load('app/(gr)/_components/NativeModelSettings.tsx',{'@/lib/research/local':{api:async(url,body)=>{requests.push({url,body});if(fail)throw Error('offline');return url.includes('codex')?{authenticated:true,auth_mode:'chatgpt'}:{model:'fixture-model',credential_present:true};}}}).default;
 const app=createRoot(document.getElementById('root'));try{await flush(()=>app.render(React.createElement(C)));assert(document.body.textContent.includes('API 配置状态读取失败'));assert(!document.querySelector('input'),'settings never asks for secrets');fail=false;await flush(()=>[...document.querySelectorAll('button')].find(b=>b.textContent==='刷新状态').click());assert(document.body.textContent.includes('已配置：fixture-model'));assert(document.body.textContent.includes('已连接本机 ChatGPT 授权'));assert(!document.querySelector('[role=alert]'));assert(requests.every(r=>r.body===undefined&&['/api/codex/status','/api/native/api-status'].includes(r.url)));
 }finally{await flush(()=>app.unmount());}
}
async function platformSelection(){
 let ready=false,selected=['existing'];const C=load('app/(gr)/native/PlatformPicker.tsx',{'@/lib/research/nativePlatforms':{loadNativePlatforms:async()=>{if(!ready)throw Error('读取失败，保留已选');return {platforms:[{id:'existing',label:'已有来源',category:'资料',state:'unconfigured'},{id:'web',label:'网页',category:'资料',state:'ready_unverified'}]};},platformStateLabel:v=>v},'@/lib/research/nativePresentation':{nativePlatformName:v=>v}}).default;
 function Wrapper(){const [value,setValue]=React.useState(selected);return React.createElement(C,{value,onChange:v=>{selected=v;setValue(v)}})}
 const app=createRoot(document.getElementById('root'));try{await flush(()=>app.render(React.createElement(Wrapper)));assert(document.querySelector('input').checked);assert.equal(selected[0],'existing');ready=true;await flush(()=>[...document.querySelectorAll('button')].find(b=>b.textContent==='重读平台状态').click());assert(document.querySelector('input').checked);await flush(()=>document.querySelectorAll('input')[1].click());assert.deepEqual(Array.from(selected),['existing','web']);
 }finally{await flush(()=>app.unmount());}
}
async function branchTaskStates(){
 const {pendingReportHeadings}=load('lib/research/nativePendingReportMap.ts');const events=[{event:'research_branch_added',branch_id:'one',question:'未完成分支'},{event:'research_branch_progress',branch_id:'one',phase:'writing'},{event:'research_branch_added',branch_id:'done',question:'已完成分支'},{event:'research_branch_progress',branch_id:'done',phase:'completed'}];const original=JSON.stringify(events);
 for(const status of ['cancelled','failed','paused','pausing','interrupted']){const rows=pendingReportHeadings(id,{},events,status);assert.equal(rows.find(r=>r.branchId==='one').phase,status,'unfinished branch reflects '+status);assert.equal(rows.find(r=>r.branchId==='done').phase,'completed');}
 assert.equal(pendingReportHeadings(id,{},events,'running').find(r=>r.branchId==='one').phase,'writing');assert.equal(JSON.stringify(events),original,'historical events remain unchanged');
 const Map=load('app/(gr)/native/ReportStructureMap.tsx',{'@/lib/research/nativeReportMap':load('lib/research/nativeReportMap.ts')}).default;const app=createRoot(document.getElementById('root'));try{for(const [status,label] of [['cancelled','已停止'],['failed','未完成'],['paused','已暂停'],['pausing','正在暂停'],['interrupted','执行中断'],['running','写作中'],['completed','已结束'],['future_status','状态待确认']]){await flush(()=>app.render(React.createElement(Map,{headings:pendingReportHeadings(id,{},events,status),selected:'',onSelect:()=>{},taskId:id})));assert(document.querySelector('[title=未完成分支]').textContent.includes(label));assert(document.querySelector('[title=已完成分支]').textContent.includes('已完成'));}}finally{await flush(()=>app.unmount());}
}
(async()=>{await check('conversation cancel / delayed polling / overlapping GET',conversationRace);await check('manual edit / save CAS / reload / unknown confirmation exact retry',draftEditing);await check('project tree and detail polling serialization',projectPolling);await check('root-child map select / double-click / Enter / collapse / restore',mapInteraction);await check('library recent / category / search child paths / stale response',libraryFiltering);await check('branch stage label / safe text / fixed history / API Chinese errors',activityFragments);await check('readable report default / explicit draft entry preserved on poll',readablePrecedence);await check('native vs legacy settings route isolation',settingsRouting);await check('model metadata errors / explicit refresh / no credential inputs or writes',modelSettingsRecovery);await check('manual platforms retained across unavailable inventory and refresh',platformSelection);await check('unfinished branch uses task state; completed and history unchanged',branchTaskStates);console.log(JSON.stringify(cases,null,2));if(cases.some(c=>c.status==='fail'))process.exitCode=1;})();

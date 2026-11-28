// Real presentation functions and React components with isolated task payloads.
// SSR verifies rendered feedback, not browser interaction or live research.
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const root=path.resolve(__dirname,'..'),front=path.join(root,'frontend');
const ts=require(path.join(front,'node_modules/typescript'));
const React=require(path.join(front,'node_modules/react'));
const {renderToStaticMarkup}=require(path.join(front,'node_modules/react-dom/server'));
let injectedTask=null,stateIndex=0;
const react={...React,useState(initial){const [value,set]=React.useState(initial);return [injectedTask&&stateIndex++===1?injectedTask:value,set];}};
const empty=()=>null;
const cache=new Map();
function load(relative){
 let filename=path.resolve(front,relative);
 if(!path.extname(filename))filename+=fs.existsSync(filename+'.tsx')?'.tsx':'.ts';
 if(cache.has(filename))return cache.get(filename).exports;
 const module={exports:{}};cache.set(filename,module);
 const code=ts.transpileModule(fs.readFileSync(filename,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020,jsx:ts.JsxEmit.ReactJSX,esModuleInterop:true}}).outputText;
 const local=name=>{
  if(name==='react')return react;
  if(name==='next/link')return props=>React.createElement('a',{href:props.href},props.children);
  if(name==='@/lib/research/nativeReportTitle')return {nativeReportTitle:(_report,query)=>query};
  if(name==='@/lib/research/local')return {api:()=>{throw Error('No API requests allowed')},download:()=>{throw Error('No download allowed')}};
  if(name==='@/lib/research/nativeReport')return {renderNativeReport:()=>{throw Error('No effect should run')},publicSourceUrl:()=>null};
  if(name==='./NativeReport'&&filename.endsWith('NativeScreen.tsx'))return empty;
  if(['./ReportConversation','./PlatformPicker','./ReportStructureMap','./ReportBranches','./NativeSourceImages'].includes(name))return empty;
  if(name.startsWith('@/'))return load(name.slice(2));
  if(name.startsWith('.'))return load(path.relative(front,path.resolve(path.dirname(filename),name)));
  return require(require.resolve(name,{paths:[path.join(front,'node_modules')]}));
 };
 vm.runInThisContext('(function(require,module,exports){'+code+'\n})',{filename})(local,module,module.exports);
 return module.exports;
}
const p=load('lib/research/nativePresentation');
const task={task_id:'a'.repeat(32),plan_hash:'b'.repeat(64),status:'running',plan:{query:'关节电机',outline:['概览'],sources:['web'],report_type:'deep'},model:'fixture',report:'',events:[],sources:[]};
const localFailure={sequence:2,event:'source_failed',platform:'web',error_code:'native_search_results_unavailable',error:'RuntimeError',fatal:false,error_message:'secret must not appear'};
assert.equal(p.nativeFailure(localFailure),'未取得可核验的原生搜索结果');
assert.equal(p.nativeFailure({error:'native_search_results_unavailable'}),p.nativeFailure(localFailure));
assert.match(p.nativeFailureOutcome(localFailure,'running'),/调研继续/);
assert.match(p.nativeFailureOutcome(localFailure,'completed'),/资料缺口/);
assert.equal(p.nativeFailureOutcome({...localFailure,fatal:undefined},'running'),'');
assert.equal(p.nativeFailureOutcome({...localFailure,fatal:true},'failed'),'本次研究已停止。');
assert.match(p.nativeFailure({error_code:'something-secret',error_message:'secret'}),/原因未记录/);
const failed={...task,status:'failed',error:'RuntimeError',events:[localFailure,{sequence:3,event:'failed',error:'RuntimeError'}]};
assert.match(p.nativeTaskFailure(failed).message,/具体失败原因未记录/);
assert.match(p.nativeTaskFailure(failed).detail,/最后记录的来源问题/);
assert.equal(p.nativeTaskFailure({...failed,events:[localFailure,{sequence:3,event:'failed',error:'RuntimeError',error_code:'codex_quota_exhausted'}]}).message,'Codex 额度不足，研究已停止');
assert.match(p.nativeReportPending('failed'),/研究已失败/);
assert.doesNotMatch(p.nativeReportPending('failed'),/同步在左侧/);
assert.match(p.nativeReportPending('running'),/同步在左侧/);
assert.equal(p.nativeModelFailure('unknown').message,'模型执行未完成');
const inherited={event:'continuation_channels_reused',channel_outcomes:[{event:'source_failed',platform:'web',fatal:true,error_code:'timeout',time:'2026-11-28T17:28:10Z'}]};
const reused=[inherited,{event:'source_skipped',platform:'web',reason:'continuation_reuse_first'}];
assert.equal(p.nativeCoverage(['web'],reused,[],'running','')[0].label,'本轮未补查');
assert.equal(p.nativeCoverage(['web'],reused,[{platform:'web',url:'https://example.invalid/saved'}],'running','')[0].label,'沿用已存资料，本轮未补查');
assert.equal(p.nativeCoverage(['web'],reused,[],'running','')[0].failures.length,0);
for(const code of ['native_transport_error','native_turn_timeout','native_turn_failed','native_tools_not_isolated','native_unexpected_tool_activity','native_input_too_large','empty_report','report_unknown_source_citations','report_missing_source_citations','continuation_no_usable_sources','continuation_retrieval_invalid','research_context_hash_mismatch','api_configuration_changed'])assert.doesNotMatch(p.nativeModelFailure(code).message,/原因未记录/,code);
const Screen=load('app/(gr)/native/NativeScreen.tsx').default;
function screen(value){injectedTask=value;stateIndex=0;try{return renderToStaticMarkup(React.createElement(Screen,{taskId:value.task_id}));}finally{injectedTask=null;}}
let html=screen({...task,events:[localFailure]});
assert.match(html,/1 个渠道未完成，调研继续/);assert.doesNotMatch(html,/研究未完成，具体失败原因未记录|secret must not appear/);
html=screen({...task,status:'completed',report:'报告正文',events:[localFailure]});
assert.match(html,/报告已生成，1 个渠道仍有资料缺口/);assert.doesNotMatch(html,/调研继续/);
html=screen(failed);assert.match(html,/具体失败原因未记录/);assert.match(html,/最后记录的来源问题/);assert.match(html,/保留资料并准备继续/);assert.doesNotMatch(html,/调研继续|secret must not appear/);
const Activity=load('app/(gr)/native/NativeActivity.tsx').default;
html=renderToStaticMarkup(React.createElement(Activity,{task:{...task,events:[localFailure]}}));
assert.match(html,/未取得可核验的原生搜索结果/);assert.match(html,/该渠道未完成，调研继续/);assert.doesNotMatch(html,/secret must not appear/);
html=renderToStaticMarkup(React.createElement(Activity,{task:{...task,events:[{event:'native_search_empty',sequence:1,result_count:0}]}}));assert.match(html,/原生搜索未返回结果/);
const Report=load('app/(gr)/native/NativeReport.tsx').default;
html=renderToStaticMarkup(React.createElement(Report,{task:failed}));assert.match(html,/研究已失败，未生成报告/);assert.doesNotMatch(html,/研究进展同步在左侧/);
console.log(JSON.stringify({passed:['safe reason code priority and fallback','nonfatal/fatal/unknown distinction','legacy task cause remains unknown','known terminal codes localized','actual NativeScreen running/completed/failed SSR','actual NativeActivity failure SSR','actual NativeReport failed empty state SSR'],scope:'isolated payloads, real React SSR; no browser, server, source or model requests'}));


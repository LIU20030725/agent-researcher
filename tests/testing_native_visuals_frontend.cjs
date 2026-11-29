// Offline DOM and local-asset contracts. This does not claim browser/live-source acceptance.
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert'),crypto=require('crypto');
const root=path.resolve(__dirname,'..'),front=path.join(root,'frontend');
const ts=require(path.join(front,'node_modules/typescript'));
const {JSDOM}=require(path.join(front,'node_modules/jsdom'));
const dom=new JSDOM('');global.DOMParser=dom.window.DOMParser;global.FileReader=dom.window.FileReader;global.crypto=crypto.webcrypto;
let responses=[],requests=[],inHost=false;
const cache=new Map();
function load(name){
 let filename=path.join(front,name);if(!path.extname(filename))filename+='.ts';
 if(cache.has(filename))return cache.get(filename).exports;
 const module={exports:{}};cache.set(filename,module);
 const code=ts.transpileModule(fs.readFileSync(filename,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020}}).outputText;
 const local=n=>{
  if(n==='./hostApp')return {researchHostApp:()=>inHost?{}:undefined,researchFetch:async(input,init)=>{requests.push({input,init});assert.ok(input.startsWith('/api/local/api/native/'));if(!responses.length)throw Error('Unplanned request');return responses.shift()}};
  if(n==='@/helpers/markdownHelper')return {markdownToHtml:async value=>value};
  if(n==='./nativePresentation')return {nativePlatformName:()=> '公开网页',nativeSourceDepth:()=> '网页正文'};
  if(n.startsWith('./'))return load(path.relative(front,path.join(path.dirname(filename),n)));
  return require(require.resolve(n,{paths:[path.join(front,'node_modules')]}));
 };
 vm.runInThisContext('(function(require,module,exports){'+code+'\n})',{filename})(local,module,module.exports);
 return module.exports;
}
const visuals=load('lib/research/nativeVisuals'),report=load('lib/research/nativeReport');
const task='a'.repeat(32),plan='b'.repeat(64),hash='c'.repeat(64),source='https://vendor.example/product';
const sources=[{url:source,title:'产品手册',platform:'web',content:'额定扭矩 9 Nm'}];
const headings=[{id:'a',text:'概要',level:1,parent:null},{id:'b',text:'产品比较',level:2,parent:'a'},{id:'c',text:'其他',level:2,parent:'a'}];
const png=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aCKEAAAAASUVORK5CYII=','base64');
const base={visual_id:'d'.repeat(32),kind:'image',heading:'产品比较',position:'after_heading',title:'产品照片',caption:'厂商原图',source_urls:[source],content_path:`/api/native/tasks/${task}/visuals/${'d'.repeat(32)}/content`,width:300,height:200,sha256:crypto.createHash('sha256').update(png).digest('hex'),image_request_id:'e'.repeat(32)};
const bar={...base,visual_id:'f'.repeat(32),kind:'bar',position:'section_end',title:'额定扭矩',image_request_id:undefined,content_path:`/api/native/tasks/${task}/visuals/${'f'.repeat(32)}/content`,measure:'额定扭矩',unit:'N·m',comparability_note:'按产品页额定值比较，测试条件见来源',rows:[{label:'型号A',value:9,source_url:source,evidence_text:'额定扭矩 9 Nm'}]};
const manifest={task_id:task,plan_hash:plan,report_hash:hash,revision:1,items:[base,bar]};
const baseHtml='<h1 id="a">概要</h1><h2 id="b">产品比较</h2><p id="intro">说明</p><table><tr><td>9</td></tr></table><h2 id="c">其他</h2><p>结尾</p>';
const dataUrl='data:image/png;base64,'+png.toString('base64'),urls={[base.visual_id]:dataUrl,[bar.visual_id]:dataUrl};
async function main(){
 assert.deepEqual(visuals.validateReportVisuals(manifest,task,plan,hash,sources,headings),manifest);
 for(const bad of [{...manifest,task_id:'1'.repeat(32)},{...manifest,report_hash:'2'.repeat(64)},{...manifest,items:[{...base,content_path:'https://vendor.example/image.png'}]},{...manifest,items:[{...base,source_urls:['https://other.example']}]}])assert.throws(()=>visuals.validateReportVisuals(bad,task,plan,hash,sources,headings));
 assert.throws(()=>visuals.validateReportVisuals(manifest,task,plan,hash,sources,[...headings,{...headings[1],id:'duplicate'}]));
 assert.throws(()=>visuals.validateReportVisuals({...manifest,items:[{...bar,rows:[{...bar.rows[0],value:Infinity}]}]},task,plan,hash,sources,headings));
 const illustrated=visuals.insertReportVisuals(baseHtml,manifest,urls,sources,true),doc=new DOMParser().parseFromString(illustrated,'text/html');
 assert.equal(doc.querySelector('#b').nextElementSibling.dataset.reportVisual,base.visual_id);
 assert.equal(doc.querySelector('#c').previousElementSibling.dataset.reportVisual,bar.visual_id);
 assert.deepEqual([...doc.querySelectorAll('h1,h2')].map(h=>h.id),['a','b','c']);assert.equal(doc.querySelectorAll('table').length,1);
 assert.equal(doc.querySelectorAll('figure').length,2);assert.equal(doc.querySelectorAll('a.native-citation[data-native-source="0"]').length,2);
 const repeated=visuals.insertReportVisuals(illustrated,manifest,urls,sources,true);assert.equal(new DOMParser().parseFromString(repeated,'text/html').querySelectorAll('figure').length,2);
 const exported=visuals.insertReportVisuals(baseHtml,manifest,urls,sources,false);assert.doesNotMatch(exported,/loading="lazy"|data-native-visual=|<button/);assert.equal(new DOMParser().parseFromString(exported,'text/html').querySelectorAll('img[src^="data:image/png;base64,"]').length,2);
 assert.throws(()=>visuals.insertReportVisuals(baseHtml,manifest,{[base.visual_id]:'https://vendor.example/image.png'},sources));
 const formatted=await report.renderNativeReport('<h1>概要</h1><p>数据 <a href="'+source+'">来源</a> · <a href="#section">章节</a></p>',sources,task);
 const classified=new DOMParser().parseFromString(formatted.html,'text/html');assert.ok(classified.querySelector('a[data-native-source]').classList.contains('native-citation'));assert.ok(!classified.querySelector('a[href="#section"]').classList.contains('native-citation'));
 const standalone=report.standaloneNativeReport('报告',exported,headings,sources,{model:'fixture',status:'已完成'});assert.match(standalone,/font-size:\.875em;color:#6f665d/);assert.match(standalone,/figcaption \.native-citation\{font-size:inherit\}/);assert.equal(new DOMParser().parseFromString(standalone,'text/html').querySelectorAll('article figure').length,2);
 responses=[{ok:true,json:async()=>manifest,status:200}];assert.equal((await visuals.loadReportVisuals(task,plan,hash,sources,headings)).revision,1);
 responses=[{ok:false,status:404}];assert.equal((await visuals.loadReportVisuals(task,plan,hash,sources,headings)).items.length,0);
 const imageResponse=()=>({ok:true,headers:{get:()=> 'image/png'},blob:async()=>{const blob=new dom.window.Blob([png],{type:'image/png'});blob.arrayBuffer=async()=>Uint8Array.from(png).buffer;return blob;}});
 responses=[imageResponse(),imageResponse()];const embedded=await visuals.embedReportVisuals(manifest);assert.equal(embedded[base.visual_id],dataUrl);assert.equal(embedded[bar.visual_id],dataUrl);
 responses=[imageResponse()];await assert.rejects(visuals.embedReportVisuals({...manifest,items:[{...base,sha256:'0'.repeat(64)}]}),/版本不一致/);
 inHost=true;
 const compatible={...manifest,items:manifest.items.map(item=>({...item,compat_content_path:'/api/native/images/'+item.visual_id+'/content'}))};
 requests=[];responses=[{ok:true,status:200,json:async()=>({candidates:[],requests:[],report_visuals:compatible})},imageResponse(),imageResponse()];
 const fromHost=await visuals.loadReportVisuals(task,plan,hash,sources,headings);await visuals.embedReportVisuals(fromHost);
 assert.deepEqual(requests.map(row=>row.input),['/api/local/api/native/tasks/'+task+'/images',...compatible.items.map(item=>'/api/local'+item.compat_content_path)]);
 responses=[{ok:true,status:200,json:async()=>({candidates:[],requests:[]})}];assert.equal((await visuals.loadReportVisuals(task,plan,hash,sources,headings)).items.length,0);
 await assert.rejects(visuals.embedReportVisuals(manifest),/缓存地址/);inHost=false;
 assert.equal(responses.length,0);assert.ok(requests.every(row=>!row.input.includes('vendor.example')));
 const component=fs.readFileSync(path.join(front,'app/(gr)/native/NativeReport.tsx'),'utf8'),gallery=fs.readFileSync(path.join(front,'app/(gr)/native/NativeSourceImages.tsx'),'utf8');
 assert.match(component,/hideGallery=\{!!currentVisuals\?\.manifest\.items\.length\}/);assert.match(gallery,/displayCached = hideGallery \? \[\]/);assert.match(component,/manifest\.items\.length \? \[\] : await embedCachedImages/);
 console.log(JSON.stringify({passed:['manifest task/plan/report/source/path validation','unique chapter insertion and unchanged navigation/table','repeat rendering without duplicate figures','same PNGs inline in online and standalone export','citation-only small gray styling','local PNG signature and content hash validation','historical empty manifests','manifest hides old appendix gallery','existing MCP read-only image inventory/content compatibility'],external_requests:0,browser_acceptance:false}));
}
main().catch(error=>{console.error(error);process.exitCode=1});

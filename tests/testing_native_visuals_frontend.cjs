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
 const reverseOrder=new DOMParser().parseFromString(visuals.insertReportVisuals(baseHtml,{...manifest,items:[bar,base]},urls,sources),'text/html');
 assert.deepEqual([...reverseOrder.querySelectorAll('figure')].map(figure=>[figure.dataset.reportVisual,figure.querySelector('figcaption span').textContent]),
                  [[base.visual_id,'图 1 · '+base.title],[bar.visual_id,'图 2 · '+bar.title]]);
 const repeated=visuals.insertReportVisuals(illustrated,manifest,urls,sources,true);assert.equal(new DOMParser().parseFromString(repeated,'text/html').querySelectorAll('figure').length,2);
 const afterIntro={...base,position:'after_intro'};
 const placed=visuals.validateReportVisuals({...manifest,items:[afterIntro,bar]},task,plan,hash,sources,headings);
 const rhythm=new DOMParser().parseFromString(visuals.insertReportVisuals(baseHtml,placed,urls,sources),'text/html');
 assert.equal(rhythm.querySelector('#b').nextElementSibling.id,'intro');
 assert.equal(rhythm.querySelector('#intro').nextElementSibling.dataset.reportVisual,base.visual_id);
 assert.equal(rhythm.querySelector('#intro').nextElementSibling.nextElementSibling.tagName,'TABLE');
 assert.equal(rhythm.querySelectorAll('figure').length,2);
 const emptyChapter=new DOMParser().parseFromString(visuals.insertReportVisuals('<h2 id="b">产品比较</h2><h2 id="c">其他</h2>',{...placed,items:[afterIntro]},urls,sources),'text/html');
 assert.equal(emptyChapter.querySelector('#b').nextElementSibling.dataset.reportVisual,base.visual_id);
 const withBrief=new DOMParser().parseFromString(visuals.insertReportVisuals('<h1 id="b">产品比较</h1><ul><li>判断</li><li>条件</li><li>下一步</li></ul><h2 id="c">其他</h2>',{...placed,items:[afterIntro]},urls,sources),'text/html');
 assert.equal(withBrief.querySelector('ul').nextElementSibling.dataset.reportVisual,base.visual_id);
 const exported=visuals.insertReportVisuals(baseHtml,manifest,urls,sources,false);assert.doesNotMatch(exported,/loading="lazy"|data-native-visual=|<button/);assert.equal(new DOMParser().parseFromString(exported,'text/html').querySelectorAll('img[src^="data:image/png;base64,"]').length,2);
 assert.match(exported,/原文配图。截图所示版本以原文为准。/);
 assert.match(visuals.insertReportVisuals(baseHtml,manifest,urls,sources,false,'english'),/Any screenshots reflect the version shown there/);
 assert.throws(()=>visuals.insertReportVisuals(baseHtml,manifest,{[base.visual_id]:'https://vendor.example/image.png'},sources));
 const formatted=await report.renderNativeReport('<h1>概要</h1><p>数据 <a href="'+source+'">来源</a> · <a href="#section">章节</a></p>',sources,task);
 const classified=new DOMParser().parseFromString(formatted.html,'text/html');assert.ok(classified.querySelector('a[data-native-source]').classList.contains('native-citation'));assert.ok(!classified.querySelector('a[href="#section"]').classList.contains('native-citation'));
 const standalone=report.standaloneNativeReport('报告',exported,headings,sources,{language:'chinese'});assert.match(standalone,/font-size:\.875em;color:#6f665d/);assert.match(standalone,/figcaption \.native-citation\{font-size:inherit\}/);assert.equal(new DOMParser().parseFromString(standalone,'text/html').querySelectorAll('article figure').length,2);
 const hiddenDiagram=load('lib/research/nativeDiagram').prepareControlledDiagrams('Before\n```research-diagram\n{"material":"invalid"}\n```\nAfter',sources);
 assert.deepEqual(hiddenDiagram.figures,[]);assert.doesNotMatch(hiddenDiagram.markdown,/material|图解|SLOT/);
 responses=[{ok:true,json:async()=>manifest,status:200}];assert.equal((await visuals.loadReportVisuals(task,plan,hash,sources,headings)).revision,1);
 responses=[{ok:false,status:404}];assert.equal((await visuals.loadReportVisuals(task,plan,hash,sources,headings)).items.length,0);
 const imageResponse=()=>({ok:true,headers:{get:()=> 'image/png'},blob:async()=>{const blob=new dom.window.Blob([png],{type:'image/png'});blob.arrayBuffer=async()=>Uint8Array.from(png).buffer;return blob;}});
 responses=[imageResponse(),imageResponse()];const embedded=await visuals.embedReportVisuals(manifest);assert.equal(embedded[base.visual_id],dataUrl);assert.equal(embedded[bar.visual_id],dataUrl);
 const manyHeadings=Array.from({length:20},(_,index)=>({id:'child-'+index,text:'子节 '+index,level:3,parent:null}));
 const manyItems=manyHeadings.map((heading,index)=>{
  const id=index.toString(16).padStart(32,'0');
  return {...base,heading:heading.text,visual_id:id,content_path:`/api/native/tasks/${task}/visuals/${id}/content`};
 });
 assert.throws(()=>visuals.validateReportVisuals({...manifest,items:manyItems},task,plan,hash,sources,manyHeadings));
 for(const reportType of ['detailed_report','deep']){
  const many=visuals.validateReportVisuals({...manifest,report_type:reportType,items:manyItems},task,plan,hash,sources,manyHeadings);
  responses=manyItems.map(imageResponse);
  const assets=await visuals.embedReportVisuals(many);
  const html=visuals.insertReportVisuals(manyHeadings.map(heading=>`<h3 id="${heading.id}">${heading.text}</h3>`).join(''),many,assets,sources);
  const full=new DOMParser().parseFromString(report.standaloneNativeReport('报告',html,manyHeadings,sources,{}),'text/html');
  assert.equal(full.querySelectorAll('article figure img[src^="data:image/png;base64,"]').length,20);
  assert.deepEqual([...full.querySelectorAll('article figure figcaption span:first-child')].map(caption=>caption.textContent),
                   manyItems.map((item,index)=>'图 '+(index+1)+' · '+item.title));
  assert.equal(responses.length,0);
 }
 assert.equal(visuals.nativePdfByteLimit('deep'),80*1024*1024);
 assert.equal(visuals.nativePdfByteLimit('research_report'),32*1024*1024);
 if(process.env.REPORT_TEST_FULL_VISUAL_CAPACITY==='1'){
  const padding=Buffer.alloc(2_000_000-png.length);
  padding.writeUInt32BE(padding.length-12);
  padding.write('tEXt',4); padding.write('padding\x00',8);
  padding.writeUInt32BE(require('node:zlib').crc32(padding.subarray(4,-4)),padding.length-4);
  const fullPng=Buffer.concat([png.subarray(0,-12),padding,png.subarray(-12)]);
  assert.equal(fullPng.length,2_000_000);
  const fullSha=crypto.createHash('sha256').update(fullPng).digest('hex');
  const fullHeadings=Array.from({length:32},(_,index)=>({id:'full-'+index,text:'容量子节 '+index,level:3,parent:null}));
  const fullItems=fullHeadings.map((heading,index)=>{
   const id=index.toString(16).padStart(32,'0');
   return {...base,heading:heading.text,visual_id:id,sha256:fullSha,content_path:`/api/native/tasks/${task}/visuals/${id}/content`};
  });
  const fullManifest=visuals.validateReportVisuals({...manifest,report_type:'deep',items:fullItems},task,plan,hash,sources,fullHeadings);
  const blob=new dom.window.Blob([fullPng],{type:'image/png'});blob.arrayBuffer=async()=>Uint8Array.from(fullPng).buffer;
  const pngAtLimit=()=>({ok:true,headers:{get:()=> 'image/png'},blob:async()=>blob});
  responses=fullItems.map(pngAtLimit);
  const fullAssets=await visuals.embedReportVisuals(fullManifest);
  const richBody=visuals.insertReportVisuals(fullHeadings.map(heading=>`<h3 id="${heading.id}">${heading.text}</h3>`).join(''),
                                          fullManifest,fullAssets,sources);
  const fullArtifact=report.standaloneNativeReport('容量检查',richBody,fullHeadings,sources,{});
  assert.equal((fullArtifact.match(/data-report-visual=/g)||[]).length,32);
  assert.equal((fullArtifact.match(/data:image\/png;base64,/g)||[]).length,32);
  if (process.env.REPORT_FULL_VISUAL_HTML) fs.writeFileSync(process.env.REPORT_FULL_VISUAL_HTML,fullArtifact);
  responses=[...fullItems.map(pngAtLimit),imageResponse()];
  await assert.rejects(visuals.embedReportVisuals({...fullManifest,items:[...fullItems,base]}),/超过导出大小/);
 }
 responses=[imageResponse()];await assert.rejects(visuals.embedReportVisuals({...manifest,items:[{...base,sha256:'0'.repeat(64)}]}),/版本不一致/);
 inHost=true;
 const compatible={...manifest,items:manifest.items.map(item=>({...item,compat_content_path:'/api/native/images/'+item.visual_id+'/content'}))};
 requests=[];responses=[{ok:true,status:200,json:async()=>({candidates:[],requests:[],report_visuals:compatible})},imageResponse(),imageResponse()];
 const fromHost=await visuals.loadReportVisuals(task,plan,hash,sources,headings);await visuals.embedReportVisuals(fromHost);
 assert.deepEqual(requests.map(row=>row.input),['/api/local/api/native/tasks/'+task+'/images',...compatible.items.map(item=>'/api/local'+item.compat_content_path)]);
 responses=[{ok:true,status:200,json:async()=>({candidates:[],requests:[]})}];assert.equal((await visuals.loadReportVisuals(task,plan,hash,sources,headings)).items.length,0);
 await assert.rejects(visuals.embedReportVisuals(manifest),/缓存地址/);inHost=false;
 assert.equal(responses.length,0);assert.ok(requests.every(row=>!row.input.includes('vendor.example')));
 const reportMarkdown = '# 报告\n\n## 产品比较', reportDigest = await visuals.reportHash(reportMarkdown);
 const cachedImage = {task_id:task,status:'cached',image_request_id:'1'.repeat(32),source_url:source,caption:'原始设备结构图',sourceTitle:'产品手册'};
 const withCrop = {...manifest, report_hash:reportDigest,items:[{...base,crop:[2,3,40,70]},bar]};
 const attached = {...base,visual_id:'3'.repeat(32),image_request_id:cachedImage.image_request_id,
   content_path:`/api/native/tasks/${task}/visuals/${'3'.repeat(32)}/content`};
 const saved = {...withCrop, revision:2,items:[...withCrop.items,attached]};
 const json = body => ({ok:true,status:200,json:async()=>body});
 requests=[];responses=[json(withCrop),json(saved)];
 assert.deepEqual(await visuals.attachReportImage(task,plan,reportMarkdown,sources,headings,cachedImage,'b'),saved);
 const payload = JSON.parse(requests[1].init.body);
 assert.equal(requests[1].init.method,'POST');
 assert.equal(payload.expected_revision,1);
 assert.equal(payload.expected_report_hash,reportDigest);
 assert.equal(payload.confirmed,true);
 assert.match(payload.idempotency_key,/^[a-f0-9]{32}$/);
 assert.deepEqual(payload.items[0].crop,[2,3,40,70]);
 assert.deepEqual(payload.items[1].rows,bar.rows);
 assert.equal(payload.items[1].position,'section_end');
 assert.equal(payload.items[2].heading,headings[1].text);
 assert.equal(payload.items[2].position,'after_intro');
 assert.deepEqual(payload.items[2].source_urls,[source]);
 assert.equal(payload.items[2].caption,'原始设备结构图');
 assert.ok(payload.items.every(item=>!('content_path' in item)));
 requests=[];responses=[json(saved)];
 await visuals.attachReportImage(task,plan,reportMarkdown,sources,headings,cachedImage,'b');
 assert.equal(requests.length,1,'an already attached cached image is only read');
 await assert.rejects(visuals.attachReportImage(task,plan,reportMarkdown,sources,headings,cachedImage,'invalid'),/可插入的章节/);
 assert.equal(requests.length,1);
 requests=[];responses=[json(withCrop),{ok:false,status:409}];
 await assert.rejects(visuals.attachReportImage(task,plan,reportMarkdown,sources,headings,cachedImage,'b'),/配图已变更/);
 assert.equal(requests.length,2,'a conflicting revision never retries its write automatically');
 assert.deepEqual(visuals.visualChapters([...headings,{...headings[1],id:'duplicate'}]).map(item=>item.id),['a','c']);
 assert.deepEqual([...visuals.reportSourceChapters('<h2 id="a">First</h2><a data-native-source="0"></a><h2 id="b">Second</h2><a data-native-source="1"></a>').get(1)],['b']);
 const component=fs.readFileSync(path.join(front,'app/(gr)/native/NativeReport.tsx'),'utf8'),gallery=fs.readFileSync(path.join(front,'app/(gr)/native/NativeSourceImages.tsx'),'utf8');
 assert.match(component,/hideGallery=\{!!currentVisuals\?\.manifest\.items\.length\}/);assert.match(gallery,/displayCached = hideGallery \? \[\] : cached\.filter\(image => image\.origin !== 'report_automatic'/);assert.match(component,/manifest\.items\.length \? \[\] : await embedCachedImages\(images\.filter\(image => image\.origin !== 'report_automatic'/);
 console.log(JSON.stringify({passed:['manifest task/plan/report/source/path validation','unique chapter insertion and unchanged navigation/table','repeat rendering without duplicate figures','same PNGs inline in online and standalone export','citation-only small gray styling','local PNG signature and content hash validation','historical empty manifests','manifest hides old appendix gallery','existing MCP read-only image inventory/content compatibility','explicit cached-image attachment preserves existing chart and crop and uses latest revision','source citations resolve to their chapters'],external_requests:0,browser_acceptance:false}));
}
main().catch(error=>{console.error(error);process.exitCode=1});

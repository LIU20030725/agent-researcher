// Actual remark -> report renderer -> inline visuals. Offline, no host or source calls.
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert'),crypto=require('crypto');
const {pathToFileURL}=require('url');
const root=path.resolve(__dirname,'..'),front=path.join(root,'frontend');
const ts=require(path.join(front,'node_modules/typescript')),{JSDOM}=require(path.join(front,'node_modules/jsdom'));
const dom=new JSDOM('');global.DOMParser=dom.window.DOMParser;
const cache=new Map(),esm={};
function load(name){
 let filename=path.join(front,name);if(!path.extname(filename))filename+='.ts';
 if(cache.has(filename))return cache.get(filename).exports;
 const module={exports:{}};cache.set(filename,module);
 const code=ts.transpileModule(fs.readFileSync(filename,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020,esModuleInterop:true}}).outputText;
 const local=n=>{
  if(esm[n])return esm[n];
  if(n==='./hostApp')return {researchHostApp:()=>undefined,researchFetch:()=>{throw Error('Network forbidden')}};
  if(n==='./nativePresentation')return {nativePlatformName:()=> '公开网页',nativeSourceDepth:()=> '网页正文'};
  if(n.startsWith('@/'))return load(n.slice(2));
  if(n.startsWith('./'))return load(path.relative(front,path.join(path.dirname(filename),n)));
  return require(require.resolve(n,{paths:[path.join(front,'node_modules')]}));
 };
 vm.runInThisContext('(function(require,module,exports){'+code+'\n})',{filename})(local,module,module.exports);
 return module.exports;
}
async function main(){
 for(const name of ['remark','remark-html','remark-gfm'])esm[name]={__esModule:true,...await import(pathToFileURL(require.resolve(name,{paths:[front]})).href)};
 const report=load('lib/research/nativeReport'),visuals=load('lib/research/nativeVisuals'),numbering=load('lib/research/nativeHeadingNumbering');
 const task=JSON.parse(fs.readFileSync(path.join(root,'work/joint-motor-review-0218-completed.json'),'utf8').replace(/^\uFEFF/,''));
 const manifest=JSON.parse(fs.readFileSync(path.join(root,'work/joint-motor-visuals-0219-saved.json'),'utf8').replace(/^\uFEFF/,''));
 assert.equal(crypto.createHash('sha256').update(task.report).digest('hex'),'938eb2f906145398a1cc5a31ee067eacc24fd9834caedb7668701dc29794398f');
 const rendered=await report.renderNativeReport(task.report,task.sources,task.task_id,task.plan.query);
 assert.equal(rendered.headings.length,24);assert.equal(rendered.headings[0].text,'行业概览与关键结论');
 assert.equal(rendered.headings[0].displayText,'一、行业概览与关键结论');assert.equal(rendered.headings[3].displayText,'1.2.1 主要厂商与产品布局');
 assert.equal(rendered.headings[7].displayText,'二、技术路线与系统构成');
 assert.deepEqual(rendered.headings.map(h=>h.id),Array.from({length:24},(_,i)=>'native-'+task.task_id+'-section-'+i));
 visuals.validateReportVisuals(manifest,task.task_id,manifest.plan_hash,manifest.report_hash,task.sources,rendered.headings);
 const old=new DOMParser().parseFromString(fs.readFileSync(path.join(root,'work/joint-motor-v3-before-numbering.html'),'utf8'),'text/html');
 const urls=Object.fromEntries(manifest.items.map(item=>[item.visual_id,old.querySelector('[data-report-visual="'+item.visual_id+'"] img').src]));
 const final=visuals.insertReportVisuals(rendered.html,manifest,urls,task.sources),doc=new DOMParser().parseFromString(final,'text/html');
 assert.equal(doc.querySelectorAll('.native-report-note').length,1);assert.ok(doc.querySelector('.native-report-note').textContent.startsWith('研究时间窗口为'));
 assert.equal(doc.querySelectorAll('figure[data-report-visual]').length,7);assert.equal(doc.querySelectorAll('table').length,13);
 assert.deepEqual([...doc.querySelectorAll('figure[data-report-visual] img')].map(i=>i.src),Object.values(urls));
 assert.deepEqual([...doc.querySelectorAll('[data-native-heading-raw]')].map(h=>h.id),rendered.headings.map(h=>h.id));
 const standalone=report.standaloneNativeReport(task.plan.query,final,rendered.headings,task.sources,{});
 const exportDoc=new DOMParser().parseFromString(standalone,'text/html');
 assert.deepEqual([...exportDoc.querySelectorAll('.toc a')].map(a=>a.textContent),rendered.headings.map(h=>h.displayText));
 assert.match(standalone,/level-1\{font-size:16px/);assert.match(standalone,/level-2\{font-size:14px/);assert.match(standalone,/native-citation[^{}]*\{font-size:\.875em;color:#6f665d/);
 const edge=new DOMParser().parseFromString('<h1 id="t"><strong>一、报告</strong></h1><h2 id="a">1.1调研范围</h2><h4 id="b"><em>1.1.1材料</em></h4><h2 id="c">1.5mm 公差</h2><pre><h2>代码</h2></pre><h2>资料来源</h2>','text/html');
 numbering.numberDomHeadings(edge.body,'报告');const once=edge.body.innerHTML;numbering.numberDomHeadings(edge.body,'报告');assert.equal(edge.body.innerHTML,once);
 assert.equal(edge.querySelector('#t').textContent,'报告');assert.ok(edge.querySelector('#t strong'));
 assert.equal(edge.querySelector('#a').textContent,'一、调研范围');assert.equal(edge.querySelector('#b').textContent,'1.1 材料');assert.ok(edge.querySelector('#b em'));
 assert.equal(edge.querySelector('#c').textContent,'二、1.5mm 公差');assert.equal(edge.querySelector('pre h2').textContent,'代码');
 for(const text of ['3D 结构','1.5mm 公差','3.3V 电源','3.3伏供电','1.5毫米材料'])assert.equal(numbering.splitHeadingPrefix(text).prefixLength,0);
 const notes=load('lib/research/nativeReportNotes'),noteDoc=new DOMParser().parseFromString('<blockquote>备注：日期口径<a href="https://example.org">出处</a></blockquote><blockquote>扭矩不能满足要求</blockquote><p>以下为保存页面中的价格与规格，不是当前有效报价。</p><p>需要保留四种区别</p><p>文献元数据校注：作者</p><table><tr><td><p>研究时间窗口为近五年，关键限制</p></td></tr></table>','text/html');
 assert.equal(notes.markReportNotes(noteDoc.body),2);const noteOnce=noteDoc.body.innerHTML;notes.markReportNotes(noteDoc.body);assert.equal(noteDoc.body.innerHTML,noteOnce);assert.equal(noteDoc.querySelector('a').href,'https://example.org/');assert.equal(noteDoc.querySelectorAll('table .native-report-note').length,0);assert.match(notes.REPORT_NOTE_CSS,/native-report-note a\.native-citation\{font-size:inherit/);
 console.log(JSON.stringify({passed:['actual remark24 labels and stable IDs','numbered render -> validate -> hydrate7 images','13 tables preserved','TOC labels and gray citations','title/appendix/inline/idempotence/code','technical no-space prefixes']}));
}
main().catch(error=>{console.error(error.stack?.split("\n").slice(0,3).join("\n"));process.exitCode=1});

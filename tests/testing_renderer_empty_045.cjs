const fs=require('fs'),path=require('path'),http=require('http'),assert=require('assert'),crypto=require('crypto'),cp=require('child_process');
const {chromium}=require('C:/Users/liuchengji/.codex/skills/guizang-social-card-skill/node_modules/playwright');
const ROOT=path.resolve(__dirname,'..'),COMMIT='09e5edd',PIN='ddd4db36208d9c8e49f3b2436efda97baecb5433',checks=[],hits=[],requests=[],errors=[];
const git=(args)=>cp.execFileSync('git',args,{cwd:ROOT,maxBuffer:10000000});
const js=git(['show',COMMIT+':research_service/static/research.js']),css=git(['show',COMMIT+':research_service/static/research.css']);
const upstream=(p)=>git(['-C','upstream','show',PIN+':frontend/'+p]);
const html=upstream('index.html').toString().replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi,'');
const assets={'/site/vendor/js/showdown.min.js':upstream('vendor/js/showdown.min.js'),'/site/vendor/js/purify.min.js':upstream('vendor/js/purify.min.js'),'/site/styles.css':upstream('styles.css'),'/site/vendor/css/bootstrap.min.css':upstream('vendor/css/bootstrap.min.css'),'/site/vendor/css/fontawesome.min.css':upstream('vendor/css/fontawesome.min.css')};
const hash=b=>crypto.createHash('sha256').update(b).digest('hex');
async function check(name,fn){try{await fn();checks.push({name,status:'pass'})}catch(e){checks.push({name,status:'fail',error:String(e)})}}
(async()=>{let report,base;const task={task_id:'c'.repeat(32),revision_id:2,status:'partial',calls_reserved:0,brief:{query:'离线模拟/验收夹具 renderer',sources:['web'],hard_conditions:[],exclusions:[],max_source_calls:0},documents:[],evidence:[],assessments:[],source_groups:[],source_groups_revision_id:2,revisions:[]};
const server=http.createServer((req,res)=>{const u=new URL(req.url,base||'http://127.0.0.1');requests.push({method:req.method,url:u.pathname});if(u.pathname.startsWith('/probe/')){hits.push(u.pathname);res.end('probe');return}let body,type='text/plain; charset=utf-8';if(u.pathname==='/'){body=html.replace('</body>',(u.searchParams.has('fallback')?'':'<script src="/site/vendor/js/showdown.min.js"></script><script src="/site/vendor/js/purify.min.js"></script>')+'<script src="/extension/research.js"></script></body>');type='text/html; charset=utf-8'}else if(u.pathname==='/extension/research.js'){body=js;type='application/javascript; charset=utf-8'}else if(u.pathname==='/extension/research.css'){body=css;type='text/css; charset=utf-8'}else if(assets[u.pathname]){body=assets[u.pathname];type=u.pathname.endsWith('.js')?'application/javascript; charset=utf-8':'text/css; charset=utf-8'}else if(u.pathname==='/api/research/'+task.task_id||u.pathname.endsWith('/export')){body=JSON.stringify(task);type='application/json; charset=utf-8'}else if(u.pathname==='/api/sources'){body='{}';type='application/json'}else{res.writeHead(404);res.end();return}res.writeHead(200,{'Content-Type':type});res.end(body)});
await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));base='http://127.0.0.1:'+server.address().port;
task.report='';task.revisions=[{...structuredClone(task),revision_id:1,revisions:[]}];delete task.revisions[0].report;const saved=JSON.stringify(task);
const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',args:['--disable-background-networking']});const context=await browser.newContext({serviceWorkers:'block',acceptDownloads:true});const page=await context.newPage();page.on('pageerror',e=>errors.push(String(e)));const external=[];await context.route('**/*',route=>{if(new URL(route.request().url()).origin!==base){external.push(route.request().url());return route.abort()}return route.continue()});

const samples=[];
try {
  await page.goto(base+'/?task_id='+task.task_id);
  await page.locator('.rx-report-text pre').waitFor();
  async function sample(name,expected){
    await check(name,async()=>{
      const pre=page.locator('#reportContainer .rx-report-text pre');
      const observed=await pre.evaluate(e=>{
        const s=getComputedStyle(e), ancestors=[];
        for(let a=e;a;a=a.parentElement){const st=getComputedStyle(a);ancestors.push({tag:a.tagName,id:a.id,className:a.className,opacity:st.opacity,filter:st.filter,color:st.color,background:st.backgroundColor,backgroundImage:st.backgroundImage});}
        return {text:e.textContent,html:e.outerHTML,color:s.color,background:s.backgroundColor,fontSize:s.fontSize,fontWeight:s.fontWeight,ancestors};
      });
      const lum=c=>{const v=c.match(/[\d.]+/g).slice(0,3).map(Number).map(v=>{v/=255;return v<=.04045?v/12.92:((v+.055)/1.055)**2.4});return .2126*v[0]+.7152*v[1]+.0722*v[2]};
      observed.ratio=(Math.max(lum(observed.color),lum(observed.background))+.05)/(Math.min(lum(observed.color),lum(observed.background))+.05);
      observed.name=name;observed.expected=expected;observed.screenshot='reports/testing-045-'+name+'.png';samples.push(observed);
      await page.locator('#reportContainer').screenshot({path:path.join(ROOT,observed.screenshot)});
      assert.equal(observed.text,expected);assert(observed.ratio>=4.5);
      assert(!observed.background.startsWith('rgba')); // Opaque local background makes outer gradient irrelevant.
      assert(observed.ancestors.every(a=>a.opacity==='1'&&a.filter==='none'));
    });
  }
  await sample('current-empty','尚无报告；请查看真实来源状态。');
  const beforeHistory=requests.length;
  await page.locator('#rx-view-revision').selectOption('1');
  await sample('historical-unknown','本历史版本未保存报告：unknown。');
  await check('isolated read-only and no source-model requests',async()=>{
    assert.equal(requests.length,beforeHistory);assert.deepEqual(external,[]);assert.deepEqual(hits,[]);assert.deepEqual(errors,[]);
    assert(requests.every(r=>r.method==='GET'));assert.deepEqual(requests.filter(r=>r.url.startsWith('/api/')).map(r=>r.url).sort(),['/api/research/'+task.task_id,'/api/sources'].sort());assert.equal(JSON.stringify(task),saved);
  });
} finally {await browser.close();await new Promise(resolve=>server.close(resolve));}
const data={role:'testing',iteration:45,snapshot_commit:COMMIT,snapshot_hashes:{js:hash(js),css:hash(css),upstream_html:hash(Buffer.from(html))},snapshot_unchanged:js.equals(git(['show',COMMIT+':research_service/static/research.js']))&&css.equals(git(['show',COMMIT+':research_service/static/research.css'])),checks,samples,requests,external_attempts:external,errors,loopback_port:Number(base.split(':').pop()),expected:'Both actual empty-report messages are exact and computed contrast >=4.5:1 with no ancestor opacity/filter reduction',severity:'Prior low-contrast issue; focused fixed-snapshot verification only',status:checks.every(c=>c.status==='pass')?'passed':'failed',report:'reports/testing-045.html',release_verdict:'not_ready',limits:['Isolated renderer: original upstream application scripts removed; fixed09e5edd JS/CSS plus pinned upstream HTML/styles and vendor libraries','Installed Edge headless with random loopback fixture; no live model/source/service/database access;8765/8766 unused','Only current empty report and historical missing-report unknown copy measured; integrated UI acceptance remains separate; clarification integration not tested']};
const str=JSON.stringify(data,null,2);fs.writeFileSync(path.join(ROOT,'reports/testing-045-evidence.json'),str);fs.writeFileSync(path.join(ROOT,'reports/testing-045.html'),'<!doctype html><meta charset="utf-8"><h1>045 空报告提示对比度专项验收</h1><p>复现：node tests/testing_renderer_empty_045.cjs。固定09e5edd；实际DOM computed style；当前空字符串与历史缺失report字段。阈值4.5:1。保留047原失败；本轮不代表完整UI或澄清集成验收。</p>'+samples.map(s=>'<h2>'+s.name+'</h2><img style="max-width:100%" src="'+path.basename(s.screenshot)+'">').join('')+'<pre>'+str.replaceAll('&','&amp;').replaceAll('<','&lt;')+'</pre>');fs.writeFileSync(path.join(ROOT,'coordination/testing-status.json'),str);console.log(JSON.stringify({checks,samples:samples.map(({name,text,color,background,ratio})=>({name,text,color,background,ratio})),snapshot_unchanged:data.snapshot_unchanged},null,2));if(data.status==='failed')process.exitCode=1;
})().catch(e=>{console.error(e);process.exitCode=1});

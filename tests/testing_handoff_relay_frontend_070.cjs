// Offline behavioral tests of the real TS relay client. No DOM/browser claims.
const fs = require('fs'), vm = require('vm'), assert = require('assert');
const ts = require('../frontend/node_modules/typescript');
const source = fs.readFileSync('frontend/lib/research/relay.ts', 'utf8');
const compiled = ts.transpileModule(source, {compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020}}).outputText;
const reference = {draft_id:'c'.repeat(32), version:3, expected_hash:'a'.repeat(64)};
const sender = 'e'.repeat(64), code = 'f'.repeat(64);
function sandbox(options = {}) {
  let now = 100000, serial = 0;
  const requests = [], storage = new Map(options.storage || []), exports = {};
  const location = {hash: options.fragment === undefined ? '#research_pair='+code : options.fragment,
    pathname:'/native/projects', search:''};
  const history = {state:null, replaceState(_state,_title,url) {location.hash=url.includes('#')?url.slice(url.indexOf('#')):'';}};
  const response = (status, value) => ({ok:status>=200&&status<300, status, json:async()=>value});
  const context = {exports, URLSearchParams, Number, JSON, Error, Set, Map,
    window:{location,history}, sessionStorage:{getItem:k=>storage.get(k)??null,setItem:(k,v)=>{if(options.rejectAttempts&&k.endsWith(':attempts'))throw Error('storage unavailable'); storage.set(k,v);},removeItem:k=>storage.delete(k)},
    crypto:{randomUUID:()=> (++serial).toString(16).padStart(32,'0')},
    Date:{now:()=>now}, AbortSignal:{timeout:()=>({})},
    setTimeout:fn=>{now+=1000; queueMicrotask(fn);},
    fetch:async(url, init)=> {
      const name=url.split('/').at(-1), body=JSON.parse(init.body);
      requests.push({name,body});
      assert(!location.hash.includes('research_pair'), 'Pair code must be removed before fetch');
      assert.equal(init.method,'POST'); assert.equal(init.redirect,'error');
      if(options.handle) {const handled=await options.handle(name,body,response); if(handled) return handled;}
      if(name==='exchange') return response(200,{sender_token:sender,expires_in:7200});
      if(name==='status') return response(200,{connected:true,expires_in:7200});
      if(name==='enqueue') return response(200,{request_id:body.request_id,status:'queued'});
      if(name==='result') return response(200,{request_id:body.request_id,status:'received'});
      throw Error('unexpected request '+name);
    }};
  vm.runInNewContext(compiled,context,{filename:'relay.ts'});
  return {api:exports, requests, storage, location};
}
async function run() {
  let count=0;
  async function test(name, fn) {await fn(); count++; console.log('PASS '+name);}
  await test('single-use pairing and fragment cleared before request', async()=>{
    const s=sandbox(); await Promise.all([s.api.initializeRelay(),s.api.initializeRelay()]);
    assert.equal(s.requests.filter(r=>r.name==='exchange').length,1);
    assert.equal(s.location.hash,''); assert.equal(s.api.relaySnapshot().phase,'connected');
  });
  await test('rapid same-plan clicks enqueue only once',async()=>{
    const s=sandbox(); await s.api.initializeRelay();
    const first=s.api.sendRelayDraft(reference), second=s.api.sendRelayDraft(reference);
    await Promise.all([first,second]);
    assert.equal(s.requests.filter(r=>r.name==='enqueue').length,1);
    assert.equal(s.api.relayAttempt(reference).status,'received');
  });
  await test('enqueue is not received; receipt controls success',async()=>{
    let reads=0;
    const s=sandbox({handle:(name,b,response)=>name==='result'?response(200,{request_id:b.request_id,status:++reads===1?'dispatching':'received'}):null});
    await s.api.initializeRelay(); const pending=s.api.sendRelayDraft(reference);
    assert.equal(s.api.relayAttempt(reference).status,'queued');
    assert.equal((await pending).status,'received'); assert.equal(reads,2);
  });
  await test('ambiguous enqueue 503 checks same request instead of declaring failed',async()=>{
    const s=sandbox({handle:(name,b,response)=>name==='enqueue'?response(503,{detail:'Selected local backend is unavailable.'}):null});
    await s.api.initializeRelay(); assert.equal((await s.api.sendRelayDraft(reference)).status,'received');
    assert.equal(s.requests.filter(r=>r.name==='enqueue').length,1);
    assert.equal(s.requests.filter(r=>r.name==='result').length,1);
  });
  await test('malformed success response also checks original receipt',async()=>{
    const s=sandbox({handle:(name,b,response)=>name==='enqueue'?response(200,{unexpected:true}):null});
    await s.api.initializeRelay(); assert.equal((await s.api.sendRelayDraft(reference)).status,'received');
    assert.equal(s.requests.filter(r=>r.name==='enqueue').length,1);
  });
  await test('unknown is terminal without automatic or manual retry',async()=>{
    const s=sandbox({handle:(name,b,response)=>name==='result'?response(200,{request_id:b.request_id,status:'unknown'}):null});
    await s.api.initializeRelay(); assert.equal((await s.api.sendRelayDraft(reference)).status,'unknown');
    s.api.retryRelayDraft(reference); await s.api.sendRelayDraft(reference);
    assert.equal(s.requests.filter(r=>r.name==='enqueue').length,1);
  });
  await test('reload of pending attempt is unknown and never re-enqueues',async()=>{
    const key=reference.draft_id+':3:'+reference.expected_hash;
    const s=sandbox({fragment:'',storage:[['agent-researcher:relay:sender',JSON.stringify({sender_token:sender,expires_at:999999})],
      ['agent-researcher:relay:attempts',JSON.stringify({[key]:{request_id:'b'.repeat(32),status:'dispatching'}})]]});
    await s.api.initializeRelay(); assert.equal((await s.api.sendRelayDraft(reference)).status,'unknown');
    assert.equal(s.requests.filter(r=>r.name==='enqueue').length,0);
  });
  await test('no credential or stale heartbeat blocks enqueue',async()=>{
    const s=sandbox({fragment:''}); await s.api.initializeRelay();
    await assert.rejects(s.api.sendRelayDraft(reference));
    assert.equal(s.requests.length,0);
    const t=sandbox({handle:(name,b,response)=>name==='status'?response(200,{connected:false,expires_in:7200}):null});
    await t.api.initializeRelay(); await assert.rejects(t.api.sendRelayDraft(reference));
    assert.equal(t.requests.filter(r=>r.name==='enqueue').length,0);
  });
  await test('request persistence failure blocks network enqueue',async()=>{
    const s=sandbox({rejectAttempts:true}); await s.api.initializeRelay();
    await assert.rejects(s.api.sendRelayDraft(reference));
    assert.equal(s.requests.filter(r=>r.name==='enqueue').length,0);
  });
  console.log(`${count} offline frontend relay cases passed`);
}
run().catch(error=>{console.error(error.stack); process.exitCode=1;});

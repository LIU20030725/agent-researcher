const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const root=path.resolve(__dirname,'..'),modules=path.join(root,'frontend/node_modules'),ts=require(path.join(modules,'typescript')),cache=new Map();
function load(file){if(!path.extname(file))file+='.ts';if(cache.has(file))return cache.get(file).exports;const module={exports:{}};cache.set(file,module);const code=ts.transpileModule(fs.readFileSync(path.join(root,'frontend',file),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020,esModuleInterop:true}}).outputText;const local=name=>name.startsWith('.')?load(path.posix.join(path.posix.dirname(file),name)):require(require.resolve(name,{paths:[modules]}));vm.runInThisContext('(function(require,module,exports){'+code+'\n})')(local,module,module.exports);return module.exports;}
const {nativeInlineCitations}=load('lib/research/nativeCitations'),{nativeCoverage}=load('lib/research/nativePresentation');
const sources=[{url:'https://a.example/article',aliases:['https://a.example/alias'],platform:'web'},{url:'https://b.example/paper',platform:'arxiv'},{url:'https://c.example/code',platform:'github'}];
const md='A statement [a](https://a.example/alias#part) and [again][saved].\n\n`[fake](https://b.example/paper)`\n\n![image](https://c.example/code)\n\n```text\n[fake](https://c.example/code)\n```\n\n## References\n\n[b](https://b.example/paper)\n\n[saved]: https://a.example/article';
assert.deepEqual([...nativeInlineCitations(md,sources)],[0]);
assert.equal(nativeInlineCitations('Text [wrong](https://a.example/article-extra)',sources).size,0);
assert.equal(nativeInlineCitations('## Sources\n[b](https://b.example/paper)\n## Conclusion\nClaim [c](https://c.example/code)',sources).has(2),true);
const rows=nativeCoverage(['web','arxiv'],[],sources,'completed',md);assert.equal(rows[0].referenced,1);assert.equal(rows[1].referenced,0);assert.equal(rows[1].count,1);
assert.equal(nativeCoverage(['web'],[],sources,'running','')[0].citationStatus,'no_report');assert.equal(nativeCoverage(['web'],[],sources,'completed')[0].citationStatus,'unknown');
const events=[
  {event:'source_candidate_rejected',platform:'web',url:'https://video.example/watch',reason:'outside_confirmed_platform_scope'},
  {event:'search_completed',platform:'web',candidate_count:8,adopted_count:1,scope_rejected_count:3},
  {event:'source_read_failed',platform:'web',url:'https://gap.example/saved',error_code:'access_denied'},
  {event:'source_candidate',platform:'web',url:'https://gap.example/saved',title:'Blocked detail'},
  {event:'source_candidate',platform:'web',url:'https://a.example/alias',title:'Later saved'},
  {event:'search_completed',platform:'arxiv',candidate_count:1,adopted_count:1},
  {event:'shared_evidence_selected',selection_mode:'explicit_saved_evidence',source_inventory:[{url:sources[1].url,context_retained_bytes:50}]},
];
const [web,papers]=nativeCoverage(['web','arxiv'],events,sources,'completed',md);
assert.equal(web.evidence[0].cited,true);
assert.equal(web.additionalRejections,2);
assert.equal(web.rejected[0].reason,'outside_confirmed_platform_scope');
assert.equal(web.candidateOnly.length,1);
assert.equal(web.candidateOnly[0].failure.error_code,'access_denied');
assert.equal(papers.evidence[0].inContext,true);
assert.equal(papers.evidence[0].cited,false);
console.log('Native body citations distinguish saved, context-only, candidate-only, and scope-rejected sources');

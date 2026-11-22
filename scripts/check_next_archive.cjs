const fs=require('fs'),ts=require('../frontend/node_modules/typescript'),vm=require('vm'),assert=require('assert');
function load(name){const exports={};vm.runInNewContext(ts.transpileModule(fs.readFileSync('frontend/lib/research/'+name+'.ts','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020}}).outputText,{exports,require:p=>load(p.replace('./',''))});return exports;}
const {archiveFilters,visibleArchiveRows}=load('archive');
const rows=[{id:'a',status:'completed',type:'已完成',title:'Alpha',question:'中文问题'},{id:'b',status:'failed',type:'失败',title:'Beta',question:'other'},{id:'c',status:'completed',type:'已完成',title:'Gamma',question:'other'}];
assert.equal(JSON.stringify(archiveFilters(rows,false)),JSON.stringify([{value:'all',label:'全部'},{value:'completed',label:'已完成'},{value:'failed',label:'失败'}]));
assert.equal(visibleArchiveRows(rows,'completed','',false).length,2);assert.equal(visibleArchiveRows(rows,'completed','中文',false)[0].id,'a');assert.equal(visibleArchiveRows(rows,'failed',' ALPHA ',false).length,0);
assert.equal(visibleArchiveRows(rows,'running','',false).length,3);assert.equal(archiveFilters([{type:'',title:'',question:''}],false)[1].label,'未知');
const mocks=[{type:'Summary',title:'demo',question:''},{type:'Deep',title:'demo2',question:''}];assert.equal(visibleArchiveRows(mocks,'Deep','',true).length,1);assert.equal(archiveFilters(mocks,true)[1].label,'Summary');assert.equal(rows[0].status,'completed');
console.log('4 archive groups passed: actual state options, combined search, vanished/unknown state, mock type preservation. No network or browser.');

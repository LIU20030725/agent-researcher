const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');const root=path.resolve(__dirname,'..'),ts=require(path.join(root,'frontend/node_modules/typescript'));
const context={exports:{}};vm.runInNewContext(ts.transpileModule(fs.readFileSync(path.join(root,'frontend/lib/research/nativeReportMap.ts'),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020}}).outputText,context);
const {visibleReportHeadings,visibleSectionAncestor}=context.exports;
const headings=[{id:'task1-section-0',text:'重复标题',level:1,parent:null},{id:'task1-section-1',text:'重复标题',level:2,parent:'task1-section-0'},{id:'task1-section-2',text:'内部小节',level:3,parent:'task1-section-1'},{id:'task1-section-3',text:'另一个章节',level:2,parent:'task1-section-0'}];
assert.deepEqual(Array.from(visibleReportHeadings(headings,['task1-section-1']),row=>row.id),['task1-section-0','task1-section-1','task1-section-3']);
assert.equal(visibleSectionAncestor('task1-section-2',headings,['task1-section-1']),'task1-section-1');assert.equal(visibleSectionAncestor('task1-section-2',headings,['task1-section-0']),'task1-section-0');assert.equal(visibleSectionAncestor('task2-section-2',headings,[]),'');assert.equal(headings.length,4);
console.log('Report section identity, repeated titles and collapsed visible ancestor passed');
const pendingContext={exports:{}};vm.runInNewContext(ts.transpileModule(fs.readFileSync(path.join(root,'frontend/lib/research/nativePendingReportMap.ts'),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020}}).outputText,pendingContext);
const events=[{event:'research_branch_added',branch_id:'b_root',origin:'root',question:'任务根问题'},{event:'research_branch_added',branch_id:'b_a',parent_branch_id:'b_root',question:'重复标题'},{event:'research_branch_added',branch_id:'b_b',parent_branch_id:'b_a',question:'子问题'},{event:'research_branch_progress',branch_id:'b_b',phase:'writing'},{event:'source',title:'不是分支'},{event:'model_started'}];
const pending=pendingContext.exports.pendingReportHeadings('task1',{outline:['重复标题']},events);
const plan=pending.find(x=>x.kind==='plan'),branch=pending.find(x=>x.branchId==='b_a'),child=pending.find(x=>x.branchId==='b_b');
assert.notEqual(plan.id,branch.id);assert.equal(child.parent,branch.id);assert.equal(child.phase,'writing');assert.equal(pending.filter(x=>x.kind==='branch').length,2);assert(!pending.some(x=>x.text==='不是分支'));
console.log('Pending plan/actual branch identities and explicit parent/phase binding passed');

assert(!pending.some(x=>x.text==='任务根问题'));assert.equal(branch.parent,'branches-task1');

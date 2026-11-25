const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const root=path.resolve(__dirname,'..'),ts=require(path.join(root,'frontend/node_modules/typescript'));
const code=ts.transpileModule(fs.readFileSync(path.join(root,'frontend/lib/research/nativeTaskControl.ts'),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText;
const context={exports:{}};vm.runInNewContext(code,context);const c=context.exports;
for(const state of ['queued','running']){assert(c.canPauseNativeTask(state));assert(!c.canResumeNativeTask(state));assert(c.liveNativeTask(state));}
for(const state of ['pausing','paused']){assert(!c.canPauseNativeTask(state));assert(c.canResumeNativeTask(state));assert(c.liveNativeTask(state));}
for(const state of ['cancelled','interrupted','failed','completed']){assert(!c.canPauseNativeTask(state));assert(!c.canResumeNativeTask(state));assert(!c.liveNativeTask(state));}
const paused={task_id:'same',control_seq:2,status:'paused'},old={task_id:'same',control_seq:1,status:'running'};
assert.strictEqual(c.acceptNativeTask(paused,old),paused);
const resumed={task_id:'same',control_seq:3,status:'running'};assert.strictEqual(c.acceptNativeTask(paused,resumed),resumed);
assert.strictEqual(c.acceptNativeTask(null,old),old);
const cancelled={task_id:'same',control_seq:3,status:'cancelled'};assert.strictEqual(c.acceptNativeTask(cancelled,resumed),cancelled);
console.log('Native pause/resume controls and stale-response guard passed');

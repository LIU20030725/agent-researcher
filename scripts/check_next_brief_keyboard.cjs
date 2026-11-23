const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert'),ts=require('../frontend/node_modules/typescript');const root=path.resolve('frontend'),modules=path.join(root,'node_modules'),cache=new Map();
function load(file){if(!path.extname(file))file+=fs.existsSync(file+'.ts')?'.ts':'.tsx';if(cache.has(file))return cache.get(file);const exports={};cache.set(file,exports);const out=ts.transpileModule(fs.readFileSync(file,'utf8'),{fileName:file,compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020,jsx:ts.JsxEmit.ReactJSX,esModuleInterop:true}}).outputText;vm.runInThisContext('(function(exports,require){'+out+'\n})',{filename:file})(exports,n=>n.startsWith('@/')?load(path.join(root,n.slice(2))):n.startsWith('.')?load(path.resolve(path.dirname(file),n)):require(require.resolve(n,{paths:[modules]})));return exports;}

const {JSDOM}=require('../frontend/node_modules/jsdom');
const dom=new JSDOM('<div id="root"></div>',{url:'http://localhost/'});
Object.assign(global,{window:dom.window,document:dom.window.document,Node:dom.window.Node,HTMLElement:dom.window.HTMLElement,IS_REACT_ACT_ENVIRONMENT:true});
const React=require('../frontend/node_modules/react'),{act}=React,{createRoot}=require('../frontend/node_modules/react-dom/client');
const {default:Brief,DEFAULT_BRIEF}=load(path.join(root,'app/(gr)/_components/Brief.tsx'));
let latest;
function Harness(){const [value,setValue]=React.useState(DEFAULT_BRIEF);latest=value;return React.createElement(React.Fragment,null,React.createElement('button',{id:'before'},'before'),React.createElement(Brief,{value,onChange:setValue}),React.createElement('button',{id:'after'},'after'));}
const app=createRoot(document.getElementById('root'));act(()=>app.render(React.createElement(Harness)));
const triggers=()=>[...document.querySelectorAll('[aria-haspopup="listbox"]')];
const options=()=>[...document.querySelectorAll('[role="option"]')];
const press=(key)=>{const e=new window.KeyboardEvent('keydown',{key,bubbles:true,cancelable:true});act(()=>document.activeElement.dispatchEvent(e));return e;};
for(let group=0;group<3;group++){
 const trigger=triggers()[group];act(()=>{trigger.focus();trigger.click()});
 assert.equal(document.activeElement,options().find(o=>o.getAttribute('aria-selected')==='true'));
 const first=options()[0],last=options().at(-1);
 press('ArrowDown');assert.equal(document.activeElement,options()[1]);
 press('End');assert.equal(document.activeElement,last);
 press('ArrowDown');assert.equal(document.activeElement,first);
 press('ArrowUp');assert.equal(document.activeElement,last);
 press('Home');assert.equal(document.activeElement,first);
 press('Escape');assert.equal(options().length,0);assert.equal(document.activeElement,trigger);
 press('ArrowDown');assert(options().length);press('ArrowDown');
 // JSDOM does not synthesize native Enter/Space clicks; dispatch the native activation result.
 const selectedText=document.activeElement.textContent;act(()=>document.activeElement.click());
 assert.equal(options().length,0);assert.equal(document.activeElement,trigger);assert(trigger.textContent&&selectedText.startsWith(trigger.textContent));
 act(()=>trigger.click());assert(!press('Tab').defaultPrevented);
 assert(options().every(o=>o.tabIndex===-1));
 const next=triggers()[group+1]||document.getElementById('after');act(()=>next.focus());
 assert.equal(options().length,0);assert.equal(document.activeElement,next);
 act(()=>trigger.click());const shiftTab=new window.KeyboardEvent('keydown',{key:'Tab',shiftKey:true,bubbles:true,cancelable:true});act(()=>document.activeElement.dispatchEvent(shiftTab));assert(!shiftTab.defaultPrevented);
 act(()=>trigger.focus());assert.equal(options().length,0);assert.equal(document.activeElement,trigger);
}
assert.equal(latest.report_type,'detailed_report');assert.equal(latest.report_source,'local');assert.equal(latest.tone,'Formal');
act(()=>app.unmount());console.log('PASS: 3 real Choice components; selected focus, arrows/wrap/Home/End, Escape, selection/refocus, unprevented Tab/Shift+Tab and blur close. Native keyboard activation/tab traversal require browser confirmation.');


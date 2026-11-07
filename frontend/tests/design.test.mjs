import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { build } from 'esbuild';
import { createRequire } from 'node:module';
import { runInNewContext } from 'node:vm';
import { fileURLToPath } from 'node:url';
const tokens=await readFile(new URL('../src/styles/tokens.css',import.meta.url),'utf8');
const colors=Object.fromEntries([...tokens.matchAll(/--([\w-]+):\s*(#[\da-f]{6})/gi)].map(match=>[match[1],match[2]]));
function light(hex) {const rgb=[1,3,5].map(index=>parseInt(hex.slice(index,index+2),16)/255).map(value=>value<=.04045?value/12.92:((value+.055)/1.055)**2.4);return rgb[0]*.2126+rgb[1]*.7152+rgb[2]*.0722;}
function ratio(a,b){const x=light(a),y=light(b);return (Math.max(x,y)+.05)/(Math.min(x,y)+.05);}
test('ordinary text, unavailable reasons and primary action meet 4.5 contrast',()=>{
 for(const [text,background] of [['text','surface'],['text-secondary','surface'],['text-muted','surface-subtle'],['canvas-text','canvas-bg'],['surface','primary'],['navigation-active-text','navigation-active-bg']]) assert.ok(ratio(colors[text],colors[background])>=4.5,`${text}/${background}: ${ratio(colors[text],colors[background])}`);
});
const bundle=await build({stdin:{contents:'const React=require("react");const {renderToStaticMarkup}=require("react-dom/server");const MethodSelector=require("./src/components/MethodSelector.tsx").default;const ProcessingPanel=require("./src/components/ProcessingPanel.tsx").default;const AppShell=require("./src/components/AppShell.tsx").default;module.exports={shell:(props)=>renderToStaticMarkup(React.createElement(AppShell,props)),methods:(props)=>renderToStaticMarkup(React.createElement(MethodSelector,props)),panel:(props)=>renderToStaticMarkup(React.createElement(ProcessingPanel,props))};',resolveDir:fileURLToPath(new URL('..',import.meta.url)),loader:'tsx'},bundle:true,write:false,platform:'node',format:'cjs',jsx:'automatic'});
const module={exports:{}};runInNewContext(bundle.outputFiles[0].text,{module,exports:module.exports,require:createRequire(import.meta.url),process,console,TextEncoder,TextDecoder,setTimeout,clearTimeout,queueMicrotask,setImmediate,clearImmediate});
const render=module.exports.methods;
test('loading does not flash no-methods or unready state',()=>{
 const html=render({models:[],selected:[],onChange:()=>{},maximum:4,disabled:false,loading:true});
 assert.match(html,/正在读取方法/);assert.doesNotMatch(html,/没有可用方法|尚未就绪/);
});
test('only registered ready methods are selectable and unavailable list starts folded',()=>{
 const html=render({models:[{model_id:'dcp_guided',available:true},{model_id:'full',available:false}],selected:['dcp_guided'],onChange:()=>{},maximum:4,disabled:false,loading:false});
 assert.equal((html.match(/type="checkbox"/g)||[]).length,1);assert.match(html,/尚未就绪/);assert.doesNotMatch(html,/<details[^>]*open/);assert.match(html,/权重尚未就绪/);
});

test('batch ZIP remains available when selected image failed without leaking another result',()=>{
 const html=module.exports.panel({name:'corrupt.png',count:0,models:[],selected:[],onMethods:()=>{},health:null,connection:'connected',batch:{id:'partial',created:0,expires:100,expired:false,attempt:0,retry_of:null,status:'failed',total:4,completed:4,succeeded:3,failed:1,cancelled:0,partial_failure:true,items:[]},items:[{id:'failed',model_id:'dcp_guided',status:'failed',error_message:'图片无法处理',download_url:null,metadata:null}],busy:false,actionBusy:false,onStart:()=>{},onAction:()=>{},onUpload:()=>{},onCompare:()=>{}});
 assert.match(html,/href="\/api\/jobs\/partial\/download"/);assert.match(html,/ZIP 包含 3 个成功结果/);assert.doesNotMatch(html,/比较结果|下载当前结果|\/api\/items\//);assert.match(html,/<button[^>]*disabled[^>]*>开始去雾/);
});

test('offline help never presents cached worker or neural readiness as current',()=>{
 const props={page:'workspace',onNavigate:()=>{},health:{device:'cpu',worker_alive:true,neural_model_ready:true,retention_days:7},connection:'offline',onReconnect:()=>{},children:null};
 const offline=module.exports.shell(props);
 assert.match(offline,/<dt>处理进程<\/dt><dd>未确认<\/dd>/);assert.match(offline,/<dt>神经模型<\/dt><dd>未确认<\/dd>/);assert.match(offline,/上次连接：CPU/);assert.doesNotMatch(offline,/<dd>运行中<\/dd>|<dd>权重已就绪<\/dd>/);
 const online=module.exports.shell({...props,connection:'connected'});assert.match(online,/<dt>处理进程<\/dt><dd>运行中<\/dd>/);assert.match(online,/<dt>神经模型<\/dt><dd>权重已就绪<\/dd>/);
});

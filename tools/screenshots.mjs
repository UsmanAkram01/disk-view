// Takes the README pictures in the real app window, on the made-up drive from demo.py. node tools/screenshots.mjs
import {spawn} from 'node:child_process';import {writeFileSync} from 'node:fs';
const port = 9412, py = spawn('py', ['-3.15', 'tools/demo.py', String(port)]);
const sl = t => new Promise(r => setTimeout(r, t)), quit = c => { py.kill(); process.exit(c); };
setTimeout(() => { console.log('TIMEOUT'); quit(1); }, 60000);
py.stderr.on('data', d => console.log('PY', String(d).slice(0, 900)));
let t;
for (let i = 0; i < 60 && !t; i++) { await sl(250); try { t = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find(x => x.type === 'page' && x.url.startsWith('file:')); } catch {} }
if (!t) { console.log('the window never opened'); quit(1); }
const ws = new WebSocket(t.webSocketDebuggerUrl), wait = {}; let id = 0;
await new Promise(r => ws.onopen = r);
ws.onmessage = m => { m = JSON.parse(m.data); wait[m.id]?.(m.result || m); };
const c = (method, params = {}) => new Promise(r => { wait[++id] = r; ws.send(JSON.stringify({id, method, params})); });
const ev = async e => { const r = await c('Runtime.evaluate', {expression: e, returnByValue: true, awaitPromise: true}); if (r.exceptionDetails) { console.log(r.exceptionDetails.exception.description); quit(1); } return r.result.value; };
const move = (x, y) => c('Input.dispatchMouseEvent', {type: 'mouseMoved', x, y});
const spot = n => ev(`(()=>{draw();const n=items.find(n=>n.name===${JSON.stringify(n)});return [n.sx,n.sy]})()`);
const fly = async n => { await ev(`act(items.find(n=>n.name===${JSON.stringify(n)}),{})`); await sl(2500); };
const shot = async n => { await ev('document.activeElement.blur()'); await sl(1500); writeFileSync(`docs/screenshots/${n}.jpg`, Buffer.from((await c('Page.captureScreenshot', {format: 'jpeg', quality: 88})).data, 'base64')); console.log(n); };
await sl(2500); await move(5, 5); await shot('drive');
await fly('Users'); await shot('folder');
await ev(`pickDrive('C')`); await sl(2000); await ev(`setMode('clear')`); await sl(2500); await move(...await spot('Gradle cache')); await shot('leftovers');
await move(5, 5); await ev(`setMode('items')`); await sl(2500);
const tab = n => ev(`closePop();$('#gear').click();[...document.querySelectorAll('.tabs button')].find(b=>b.textContent==='${n}').click()`);
await tab('General'); await shot('settings'); await tab('Shortcuts'); await shot('shortcuts');
await tab('Colours'); await ev(`$('[data-id=ember]').click()`); await sl(600); await shot('colours');
quit(0);

// Helper of exe_check.ps1: presses "Scan" in the running exe. node exe_check.mjs scan <files> | midscan | alive | explorer | here
const [, , what, files] = process.argv, sl = t => new Promise(r => setTimeout(r, t)), t0 = Date.now();
setTimeout(() => { console.log('FAIL: no answer in 40 s'); process.exit(1); }, 40000);
let t; while (!t) { await sl(150); try { t = (await (await fetch('http://127.0.0.1:9421/json')).json()).find(x => x.url.startsWith('file:')); } catch { } }
const ws = new WebSocket(t.webSocketDebuggerUrl); await new Promise(r => ws.onopen = r); let id = 0; const w = {};
ws.onmessage = m => { m = JSON.parse(m.data); w[m.id]?.(m.result); };
const ev = async e => { const r = await new Promise(r => { w[++id] = r; ws.send(JSON.stringify({ id, method: 'Runtime.evaluate', params: { expression: e, returnByValue: true, awaitPromise: true } })); }); return r.exceptionDetails ? 'EXC ' + r.exceptionDetails.exception.description : r.result.value; };
while (await ev(`!!(state && $('#ttl').textContent)`) !== true) await sl(100);
console.log(`window ready after ${((Date.now() - t0) / 1000).toFixed(1)} s`);
if (what === 'alive') { // after minimising and restoring: still drawn, still answers
  const ok = await ev(`(async () => { await poll(); draw(); return !!gl && !gl.isContextLost() && !document.hidden && items.length > 0 && $('#ttl').textContent !== '' && !!(await api('view', { drive, id: 0, gen: view.gen, mode: 'files', n: 5 })).folder; })()`);
  console.log(`${ok === true ? 'ok  ' : 'FAIL'} works after minimising and restoring ${ok === true ? '' : ok}`); process.exit(0);
}
if (what === 'explorer') { // clicks the real button on the biggest thing in the list; exe_check.ps1 looks for the window
  console.log(await ev(`(async () => { card(items.find(n => !n.grey), $('#gear')); [...document.querySelectorAll('#pop button')].find(b => b.textContent === 'Show in Explorer').click();
    for (let i = 0; i < 50 && !$('#pop').hidden; i++) await new Promise(r => setTimeout(r, 100)); return $('#pop').hidden ? 'clicked Show in Explorer' : 'FAIL Show in Explorer was refused'; })()`)); process.exit(0);
}
if (what === 'here') { // goes into the biggest folder and clicks "Show in Explorer" on its own screen
  console.log(await ev(`(async () => { const n = items.find(n => n.dir && !n.grey); await load({ id: n.open, path: n.path }, 'swap'); const b = $('#here'), shown = !b.hidden; b.click();
    await new Promise(r => setTimeout(r, 1000)); return shown && $('#msg').hidden ? 'clicked Show in Explorer inside ' + view.folder.path : 'FAIL ' + $('#msg').textContent; })()`)); process.exit(0);
}
const gen = await ev('view ? view.gen : 0');
await ev('scan()');
if (what === 'midscan') { while (!(await ev('state.running && state.running.files > 5000'))) { await ev('poll()'); await sl(30); } console.log('scan under way'); }
else {
  while (!(await ev(`!!view && view.gen > ${gen}`))) await sl(100);
  const n = await ev('view.folder.files'), s = await ev('state.drives[0].scan');
  console.log(`${n === +files ? 'ok  ' : 'FAIL'} scanned ${n} files in ${s.seconds} s; self-check: ${s.check.wrong} wrong of ${s.check.asked}`);
}
process.exit(0);

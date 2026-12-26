'use strict';
const $ = s => document.querySelector(s);
const calm = matchMedia('(prefers-reduced-motion:reduce)');
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const size = b => { const a = Math.abs(b); return a >= 2 ** 40 ? (b / 2 ** 40).toFixed(2) + ' TB' : a >= 100 * 2 ** 30 ? Math.round(b / 2 ** 30) + ' GB' : a >= 2 ** 30 ? (b / 2 ** 30).toFixed(1) + ' GB' : a >= 2 ** 20 ? Math.round(b / 2 ** 20) + ' MB' : a ? Math.max(1, Math.round(a / 1024)) * Math.sign(b) + ' KB' : 'no space'; };
const num = n => n.toLocaleString('en'), plural = (n, w) => `${num(n)} ${w}${n === 1 ? '' : 's'}`;
const when = t => { const s = Date.now() / 1000 - t; if (s < 90) return 'just now'; if (s < 5400) return plural(Math.round(s / 60), 'minute') + ' ago'; if (s < 129600) return plural(Math.round(s / 3600), 'hour') + ' ago'; return plural(Math.round(s / 86400), 'day') + ' ago'; };
const date = t => new Date(t * 1000).toLocaleString('en-GB', { day: 'numeric', month: 'short', year: new Date(t * 1000).getFullYear() === new Date().getFullYear() ? undefined : 'numeric', hour: '2-digit', minute: '2-digit' });
const MODES = { items: 'items here', files: 'files anywhere inside', old: 'things unchanged for 6 months', clear: 'things that can probably go', grew: 'things that grew' };

const SHORT = { items: 'items', files: 'files', old: 'old items', clear: 'leftovers', grew: 'increases', search: 'matches' };

let state = null, drive = null, mode = 'items', back = 'items', since = null, X = 8, view = null, items = [], hot = null, ticket = 0, failed = 0, lastGen = {};

const ready = new Promise(go => window.pywebview?.api?.call ? go() : addEventListener('pywebviewready', go, { once: true }));
async function api(path, body = {}) {
  await ready; const r = await window.pywebview.api.call(path, body);
  if (r.status !== 200) throw Object.assign(new Error(r.data.error || 'Something went wrong.'), { code: r.status });
  return r.data;
}
let msgTimer;
function tell(text, ok) { const m = $('#msg'); clearTimeout(msgTimer); m.hidden = !text; m.className = ok ? 'ok' : ''; m.textContent = text || ''; if (text) msgTimer = setTimeout(() => m.hidden = true, ok ? 2500 : 9000); }

/* ---------- star field ---------- */
const cv = $('#c'), N = 52000, F = 1500, RGB = { folder: [.42, .6, 1], file: [1, .58, .2], sys: [.15, .78, .62], rest: [.46, .49, .6] };
let gl, U, A, W, H, cx, cy, yaw = 0, pitch = 0, zoom = 1, px = 0, py = 0, now = null, old = null, T = 1, raf = 0, flight = 0, seed = 1;
const rnd = () => (seed = seed * 16807 % 2147483647) / 2147483647;
const VS = `attribute vec3 fr,to,col;attribute vec2 al;uniform float t,dpr,fade;uniform vec2 rot;uniform vec4 v;uniform vec2 wh;uniform vec4 hp;varying vec4 c;
void main(){vec3 p=mix(fr,to,t);float on=hp.w>0.?(distance(to,hp.xyz)<hp.w*1.35?1.35:.28):1.;float cy=cos(rot.x),sy=sin(rot.x),cp=cos(rot.y),sp=sin(rot.y);
vec3 q=vec3(p.x*cy-p.z*sy,p.y,p.x*sy+p.z*cy);q=vec3(q.x,q.y*cp-q.z*sp,q.y*sp+q.z*cp);float k=1500./max(200.,1500.+q.z);vec2 s=v.xy+q.xy*k*v.z;
gl_Position=vec4(s.x*2./wh.x-1.,1.-s.y*2./wh.y,0.,1.);gl_PointSize=clamp(2.5*k*sqrt(v.z),1.4,7.)*dpr;c=vec4(col,mix(al.x,al.y,t)*fade*on*v.w*mix(.7,1.15,clamp((k-.8)*2.2,0.,1.)));}`;
const FS = `precision mediump float;varying vec4 c;void main(){float d=length(gl_PointCoord-.5)*2.;float a=smoothstep(1.,.1,d)*c.a;gl_FragColor=vec4(c.rgb*a,a*.6);}`;
function startGL() {
  gl = cv.getContext('webgl', { antialias: false, premultipliedAlpha: true, powerPreference: 'high-performance' });
  if (!gl) return;
  const P = gl.createProgram();
  for (const [t, s] of [[gl.VERTEX_SHADER, VS], [gl.FRAGMENT_SHADER, FS]]) { const o = gl.createShader(t); gl.shaderSource(o, s); gl.compileShader(o); gl.attachShader(P, o); }
  gl.linkProgram(P);
  if (!gl.getProgramParameter(P, gl.LINK_STATUS)) { gl = null; return; }
  gl.useProgram(P); U = {}; for (const n of ['t', 'dpr', 'fade', 'rot', 'v', 'wh', 'hp']) U[n] = gl.getUniformLocation(P, n);
  A = ['fr', 'to', 'col', 'al'].map(n => gl.getAttribLocation(P, n)); A.forEach(a => gl.enableVertexAttribArray(a)); gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE);
}
cv.addEventListener('webglcontextlost', e => { e.preventDefault(); gl = null; });
cv.addEventListener('webglcontextrestored', () => { startGL(); now = old = null; if (view) show(view, 'swap'); });
const buf = a => { const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, a, gl.STATIC_DRAW); return b; };
const drop = o => { if (gl) o?.b.forEach(b => gl.deleteBuffer(b)); };
const side = () => $('#side').getBoundingClientRect().right;
const mc = el('canvas').getContext('2d');

function place() { // pack clusters and their names so nothing collides head-on
  const aw = W - side() - 100, ah = H - 160, tot = items.reduce((a, n) => a + n.size, 0) || 1;
  mc.font = '600 15px "Segoe UI Variable Text","Segoe UI"';
  items.forEach((n, i) => { n.t = n.name.length > 26 ? n.name.slice(0, 14) + '…' + n.name.slice(-9) : n.name; n.named = i < 14 || !!n.grey; n.lw = Math.max(mc.measureText(n.t).width, 60) + 22; });
  for (let K = Math.min(aw, ah) * .52; K > 8; K *= .93) {
    const done = []; let ok = true;
    for (const n of items) {
      n.r = Math.max(Math.min(7, K / 4), K * Math.cbrt(n.size / tot)); const pr = n.r * 1.12, hw = Math.max(pr, n.named ? n.lw / 2 : 0), bot = n.r * 1.05 + (n.named ? 50 : 6); let hit = true;
      for (let i = 0; i < 1500 && hit; i++) {
        const a = i * 2.39996 + .6, d = Math.sqrt(i / 1500), x = Math.cos(a) * d * aw * .5, y = Math.sin(a) * d * ah * .5;
        if (Math.abs(x) + hw > aw / 2 || y - pr < -ah / 2 || y + bot > ah / 2) continue;
        hit = done.some(o => Math.hypot(o.x - x, o.y - y) < o.pr + pr + 16 || (n.named && Math.abs(o.x - x) < n.lw / 2 + o.hw && y + n.r < o.y + o.bot && y + bot > o.y - o.pr) || (o.named && Math.abs(o.x - x) < o.lw / 2 + hw && o.y + o.r < y + bot && o.y + o.bot > y - pr));
        if (!hit) Object.assign(n, { x, y, pr, hw, bot });
      }
      if (hit) { if (K * .93 > 8) { ok = false; break; } Object.assign(n, { x: 0, y: 0, pr, hw, bot, named: false }); }
      done.push(n);
    }
    if (ok) break;
  }
  let a = 1e9, b = -1e9, c = 1e9, d = -1e9; for (const n of items) { a = Math.min(a, n.x - n.hw); b = Math.max(b, n.x + n.hw); c = Math.min(c, n.y - n.pr); d = Math.max(d, n.y + n.bot); }
  seed = 7; for (const n of items) { n.x -= (a + b) / 2; n.y -= (c + d) / 2; n.z = (rnd() - .5) * 260; }
}
function inner(n) { // the lumps inside a cluster are its own biggest items
  const k = []; let left = n.size; seed = 11;
  if (!n.subs?.length) { n.lumps = [{ r: n.r, x: 0, y: 0, z: 0, size: n.size, kind: n.kind, id: n.open, halo: n.grey }]; n.tone = n.kind; return; }
  for (const s of n.subs) {
    const r = n.r * .86 * Math.cbrt(Math.min(1, s.size / n.size)); let best = null;
    for (let i = 0; i < 60; i++) { const u = rnd() * 2 - 1, a = rnd() * 6.283, d = Math.max(0, n.r - r) * Math.cbrt(rnd()) * (k.length ? 1 : .35), q = Math.sqrt(1 - u * u), p = { x: Math.cos(a) * q * d, y: u * d, z: Math.sin(a) * q * d }; const o = k.reduce((m, b) => m + Math.max(0, b.r + r - Math.hypot(b.x - p.x, b.y - p.y, b.z - p.z)), 0); if (!best || o < best.o) { best = { ...p, o }; if (!o) break; } }
    k.push({ ...best, r, size: s.size, id: s.id, kind: n.kind === 'sys' ? 'sys' : s.kind }); left -= s.size;
  }
  if (left > n.size * .01) k.push({ x: 0, y: 0, z: 0, r: n.r * 1.05, size: left, kind: n.kind, halo: true });
  const t = {}; for (const b of k) if (!b.halo) t[b.kind] = (t[b.kind] || 0) + b.size;
  n.tone = Object.keys(t).sort((a, b) => t[b] - t[a])[0] || n.kind; n.lumps = k;
}
function build(prev, how) {
  const to = new Float32Array(N * 3), col = new Float32Array(N * 3), al = new Float32Array(N * 2).fill(0), tot = items.reduce((a, n) => a + n.size, 0) || 1; let i = 0;
  seed = 23;
  items.forEach((n, ni) => {
    const cnt = Math.max(18, Math.round(N * n.size / tot)), end = ni === items.length - 1 ? N : Math.min(N - 18 * (items.length - 1 - ni), i + cnt); let j = n.i0 = i;
    n.lumps.forEach((b, bi) => {
      const e = bi === n.lumps.length - 1 ? end : Math.min(end, j + Math.round((end - i) * b.size / n.size)), c = RGB[b.kind]; b.i0 = j;
      for (; j < e; j++) {
        const u = rnd() * 2 - 1, a = rnd() * 6.283, s = Math.sqrt(1 - u * u), core = b.halo ? Math.cbrt(rnd()) : Math.pow(rnd(), .72) * (rnd() < .1 ? 1.22 : 1), d = b.r * core, v = .62 + rnd() * .5, w = Math.max(0, 1 - core * 1.5) * .55;
        to[j * 3] = n.x + b.x + Math.cos(a) * s * d; to[j * 3 + 1] = n.y + b.y + u * d; to[j * 3 + 2] = n.z + b.z + Math.sin(a) * s * d;
        for (let k = 0; k < 3; k++) col[j * 3 + k] = (c[k] * (1 - w) + w) * v; al[j * 2] = al[j * 2 + 1] = b.halo ? .5 : 1;
      }
      b.i1 = j;
    }); n.i1 = i = end;
  });
  const fr = to.slice();
  if (prev && items.length) {
    if (how === 'in') { const k = prev.k; for (const n of items) { const b = k.lumps.find(b => b.id === n.id) || k, z = Math.max(b.i0 + 1, b.i1); for (let j = n.i0; j < n.i1; j++) { const o = (b.i0 + (j - n.i0) % (z - b.i0)) * 3; for (let c = 0; c < 3; c++) fr[j * 3 + c] = prev.to[o + c]; al[j * 2] = Math.max(.05, (k.i1 - k.i0) / N); } } }
    else if (how === 'out') { const k = items.find(n => prev.chain.includes(n.id)); for (const n of items) for (let j = n.i0; j < n.i1; j++) { if (n === k) { const o = (rnd() * N | 0) * 3; for (let c = 0; c < 3; c++) fr[j * 3 + c] = prev.to[o + c]; } else { fr[j * 3] += (n.x - (k?.x || 0)) * 3; fr[j * 3 + 1] += (n.y - (k?.y || 0)) * 3; al[j * 2] = 0; } } }
    else fr.set(prev.to);
  }
  return { to, col, b: [buf(fr), buf(to), buf(col), buf(al)], n: items.length ? N : 0, chain: view.chain.map(c => c.id) };
}
const proj = n => { const Y = yaw + px, Q = pitch + py, a = n.x * Math.cos(Y) - n.z * Math.sin(Y), b = n.x * Math.sin(Y) + n.z * Math.cos(Y), c = n.y * Math.cos(Q) - b * Math.sin(Q), d = n.y * Math.sin(Q) + b * Math.cos(Q), k = F / Math.max(200, F + d); return [cx + a * k * zoom, cy + c * k * zoom, k * zoom, d]; };
const pass = (o, t, fade) => { o.b.forEach((b, i) => { gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.vertexAttribPointer(A[i], i === 3 ? 2 : 3, gl.FLOAT, false, 0, 0); }); gl.uniform1f(U.t, t); gl.uniform1f(U.fade, fade); gl.drawArrays(gl.POINTS, 0, o.n); };
function draw() {
  if (!gl) return;
  gl.viewport(0, 0, cv.width, cv.height); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
  gl.uniform1f(U.dpr, devicePixelRatio || 1); gl.uniform2f(U.rot, yaw + px, pitch + py); gl.uniform4f(U.v, cx, cy, zoom, .5); gl.uniform2f(U.wh, W, H); gl.uniform4f(U.hp, hot?.x || 0, hot?.y || 0, hot?.z || 0, hot && T >= 1 ? hot.r : 0);
  const e = T < .5 ? 4 * T ** 3 : 1 - (-2 * T + 2) ** 3 / 2; if (old) pass(old, e, 1 - Math.min(1, e * 1.4)); if (now?.n) pass(now, e, 1);
  const seen = [];
  for (const n of items) {
    const p = proj(n), y = p[1] + n.r * p[2] * 1.05 + 8, hw = n.lw / 2 - 9; n.sx = p[0]; n.sy = p[1]; n.sr = n.r * p[2]; n.sd = p[3];
    const clash = !n.named || seen.some(b => Math.abs(b[0] - p[0]) < b[2] + hw && Math.abs(b[1] - y) < 41); if (!clash) seen.push([p[0], y, hw]);
    n.lab.style.transform = `translate(${p[0]}px,${y}px) translateX(-50%)`; n.lab.style.opacity = T < 1 ? (clash ? 0 : Math.max(0, (T - .75) * 4)) : hot ? (hot === n ? 1 : clash ? 0 : .25) : clash ? 0 : 1;
  }
}
const ask = () => { raf ||= requestAnimationFrame(() => { raf = 0; draw(); }); };
function fly() {
  const me = ++flight, end = () => { T = 1; drop(old); old = null; draw(); };
  if (calm.matches || document.hidden || !gl) return end();
  T = 0; const t0 = performance.now(); (function f(t) { if (me !== flight) return; T = Math.min(1, Math.max(0, t - t0) / 950); T < 1 ? (draw(), requestAnimationFrame(f)) : end(); })(t0);
  setTimeout(() => { if (me === flight && T < 1) { flight++; end(); } }, 2500); // a window in the background gets no frames
}

/* ---------- showing a view ---------- */
function show(v, how, k) {
  const same = view && view.drive === v.drive && view.gen === v.gen; view = v; hot = null; say(); closePop();
  items = v.items.map(n => ({ ...n }));
  if (v.rest) items.push({ name: v.rest.name, size: v.rest.size, kind: 'rest', grey: true });
  if (v.gap > 2 ** 20) items.push({ name: 'not visible to apps', size: v.gap, kind: 'rest', grey: true, why: 'Space Windows counts as used but doesn\'t let normal apps see: restore points, space reserved for updates, the file system\'s own records and locked folders.' });
  if (how !== 'swap' && how !== 'out') yaw = pitch = 0, zoom = 1;
  size_(); place(); items.forEach(inner); panel();
  if (gl) {
    if (!same && how !== 'swap') how = 'swap';
    const prev = now && now.n ? { ...now, k } : null; drop(old); old = null;
    if (prev && how === 'in' && k) { // everything outside the clicked cluster drifts away
      const m = N - (k.i1 - k.i0), f = new Float32Array(m * 3), t = new Float32Array(m * 3), c = new Float32Array(m * 3), p = [k.x, k.y, k.z]; let j = 0;
      for (let i = 0; i < N; i++) { if (i >= k.i0 && i < k.i1) continue; for (let b = 0; b < 3; b++) { const o = now.to[i * 3 + b]; f[j * 3 + b] = o; t[j * 3 + b] = o + (o - p[b]) * 2.6; c[j * 3 + b] = now.col[i * 3 + b]; } j++; }
      if (m) old = { b: [buf(f), buf(t), buf(c), buf(new Float32Array(m * 2).fill(1))], n: m };
    }
    const was = now; now = build(prev && (how !== 'in' || k) ? prev : null, how); drop(was);
  }
  $('#labels').hidden = !gl; fly();
}
const EMPTY = { items: 'This folder is empty.', files: 'There are no files in here.', old: 'Everything in here was added or changed in the last 6 months.', clear: 'Nothing I know to be safe to clear in here. Go up to the drive to see the rest.', grew: 'Nothing in here grew by more than 5 MB.', search: 'Nothing on this drive has that in its name.' };
function panel() {
  const v = view, f = v.folder, atRoot = v.chain.length === 1, steps = v.chain.slice(0, -1), cr = steps.length > 4 ? [steps[0], null, ...steps.slice(-2)] : steps;
  $('#path').replaceChildren(...(v.mode === 'search' ? [] : cr.flatMap(n => { if (!n) return [el('span', '', '…'), el('span', '', '/')]; const b = el('button', '', n.name); b.title = n.name; b.onclick = () => load({ id: n.id }, 'out'); return [b, el('span', '', '/')]; })));
  $('#ttl').textContent = v.mode === 'search' ? `“${$('#q').value.trim()}”` : atRoot ? 'Drive ' + f.name : f.name;
  const b = t => el('b', '', t), sum = $('#sum');
  if (v.mode === 'items' || v.mode === 'files') sum.replaceChildren(b(size(f.size)), ` in ${plural(f.files, 'file')}`);
  else if (v.mode === 'old') sum.replaceChildren(b(size(v.total)), ` of ${size(f.size)} not added or changed in 6 months`);
  else if (v.mode === 'clear') sum.replaceChildren(b(size(v.total)), ' in caches, old temp files and other leftovers. Hover one to see what it is.');
  else if (v.mode === 'search') sum.replaceChildren(b(plural(v.count, 'match').replace('matchs', 'matches')), ` on drive ${v.drive}:`);
  else { const s = el('button', 'link', date(v.since)); s.onclick = e => historyMenu(e.currentTarget); const n = v.extra.net; sum.replaceChildren(b(n === 0 ? 'No change' : (n > 0 ? '+' : '−') + size(Math.abs(n))), ' overall since ', s); }
  $('#mode').textContent = SHORT[v.mode]; if (document.activeElement !== $('#x')) $('#x').value = X; $('#q').classList.toggle('on', v.mode === 'search');
  const mx = items.reduce((a, n) => n.grey ? a : Math.max(a, n.size), 0) || 1, plus = v.mode === 'grew' ? '+' : '', rows = $('#rows'); rows.classList.remove('dim'); rows.scrollTop = 0;
  rows.replaceChildren(...items.map(n => {
    const r = el('div', 'row'), g = el('button', 'go'); r.style.cssText = `--c:var(--${n.tone});--w:${Math.min(100, Math.max(.6, n.size / mx * 100))}%`; g.title = n.path || '';
    g.append(el('span', 'n', n.name), el('span', 's', plus + size(n.size))); if (n.where) g.append(el('span', 'w', n.where)); g.append(el('i')); r.append(g); n.el = r;
    g.onmouseenter = g.onfocus = () => hover(n); g.onmouseleave = g.onblur = () => hover(null); g.onclick = e => act(n, e);
    if (!n.grey) { const m = el('button', 'more', '⋮'); m.setAttribute('aria-label', 'More about ' + n.name); m.onclick = e => { e.stopPropagation(); card(n, e.currentTarget); }; r.append(m); r.oncontextmenu = e => { e.preventDefault(); card(n, null, e); }; }
    return r;
  }));
  if (!items.length) rows.append(el('p', 'none', EMPTY[v.mode]));
  $('#labels').replaceChildren(...items.map(n => { const l = n.lab = el('div', 'lab'); l.append(el('b', '', n.t), el('span', '', plus + size(n.size))); return l; }));
  const ks = new Set(items.flatMap(n => n.lumps.filter(b => b.kind !== 'rest').map(b => b.kind))), tot = items.reduce((a, n) => a + n.size, 0);
  $('#key').replaceChildren(...[['folder', 'Subfolders'], ['file', 'Files'], ['sys', 'Windows, leave alone']].filter(k => ks.has(k[0])).map(k => { const u = el('u', '', k[1]); u.style.setProperty('--c', `var(--${k[0]})`); return u; }), ...(gl ? tot ? [el('span', '', '1 star is about ' + size(tot / N))] : [] : [el('span', '', 'The star view needs WebGL, which isn\'t working on this PC. The list still works.')]));
  status();
}
function status() { // drive buttons, free space, scan line
  $('#back').hidden = !canGoBack(); $('#here').hidden = !view || view.mode === 'search' || view.chain.length < 2; $('#here').title = `Opens this folder (${keyOf('explorer')})`;
  if (!state) return; const d = state.drives.find(d => d.letter === drive), run = state.running;
  $('#drv').replaceChildren(...state.drives.map(d => { const b = el('button', '', d.letter + ':'); b.title = d.label; b.setAttribute('aria-pressed', d.letter === drive); b.onclick = () => pickDrive(d.letter); return b; }));
  const root = d && (!view || (view.chain.length === 1 && view.mode !== 'search')); $('#space').hidden = !root;
  if (root) { $('#space i').style.setProperty('--w', (1 - d.free / d.total) * 100 + '%'); $('#space span').textContent = `${size(d.free)} free of ${size(d.total)}`; }
  const s = $('#scan'), link = (t, f) => { const b = el('button', 'link', t); b.onclick = f; return b; }; if (!d) return s.replaceChildren();
  if (run && run.letter === drive) { const pc = Math.min(99, Math.floor(run.bytes / Math.max(1, run.used) * 100)); return s.replaceChildren(run.phase === 'reading' ? `Scanning: ${run.files ? num(run.files) + ' files, ' : ''}about ${pc}%  ` : `Scanning: ${run.phase}  `, link('Cancel', () => api('cancel').catch(e => tell(e.message)))); }
  if (!d.scan) return s.replaceChildren();
  const parts = [`Scanned ${when(d.scan.time)}  `, link('Rescan', scan)];
  if (root) { const c = d.scan.check, bad = c.asked && c.wrong > c.asked * .01, a = link(bad ? 'Some sizes may be off' : d.scan.unread ? `${plural(d.scan.unread, 'folder')} couldn't be opened` : 'How accurate is this?', e => accuracy(e.currentTarget, d.scan)); parts.push(el('br'), a); }
  s.replaceChildren(...parts);
}
function blank() { // a drive that was never scanned
  const d = state.drives.find(d => d.letter === drive); view = null; items = []; hot = null; ticket++; flight++; T = 1; drop(now); drop(old); now = old = null; draw(); say();
  for (const s of ['#path', '#labels', '#key']) $(s).replaceChildren();
  $('#ttl').textContent = d ? 'Drive ' + d.letter + ':' : 'No drives found'; $('#sum').textContent = d ? d.label : ''; $('#mode').textContent = SHORT[mode]; $('#x').value = X;
  const b = el('button', 'big', 'Scan this drive'); b.onclick = scan; b.hidden = !d || state.running?.letter === drive;
  const p = el('p', 'none', 'Reads names, sizes and dates only. It never opens your files, and nothing leaves this PC.'); $('#rows').replaceChildren(p, b); status();
}
async function load(to, how, k) {
  const me = ++ticket, base = view && view.drive === drive ? { gen: view.gen, id: view.folder.id, path: view.folder.path } : { id: 0, path: drive + ':\\' };
  if (to && view) { const n = [...view.chain, ...view.items].find(n => n.id === to.id); if (to.id !== undefined) base.id = to.id; const i = view.chain.findIndex(c => c.id === base.id); base.path = to.path || (i >= 0 ? view.chain.slice(0, i + 1).map(c => c.name).join('\\') + (i ? '' : '\\') : n?.path) || base.path; }
  try { const v = await api('view', { drive, mode, n: X, since, text: $('#q').value, ...base }); if (me === ticket) { lastGen[drive] = v.gen; show(v, how || 'swap', k); } return true; }
  catch (e) { if (me === ticket) { if (mode === 'grew' && e.code === 409) { mode = 'items'; } tell(e.message); } return false; }
}
async function scan() { try { await api('scan', { drive }); await poll(); if (!view) blank(); } catch (e) { tell(e.message); } }
function pickDrive(L) { drive = L; since = null; view = null; if (mode === 'search') { mode = back; $('#q').value = ''; } state.drives.find(d => d.letter === L)?.scan ? load(null, 'swap') : blank(); status(); }
function setMode(m) { if (m !== 'search') { back = m; $('#q').value = ''; } mode = m; if (view) load(null, 'swap'); else $('#mode').textContent = SHORT[m]; }

let polling, shownError = '';
async function poll() {
  clearTimeout(polling);
  try {
    state = await api('state'); if (failed) tell(''); failed = 0;
    paint(state.settings);
    if (!drive || !state.drives.some(d => d.letter === drive)) { drive = (state.drives.find(d => d.scan) || state.drives[0])?.letter || null; view = null; }
    const d = state.drives.find(d => d.letter === drive);
    if (d?.scan && (!view || view.gen !== d.scan.gen) && lastGen[drive] !== d.scan.gen + '!') { if (!(await load(null, 'swap'))) lastGen[drive] = d.scan.gen + '!'; } else if (!d?.scan && (view || !$('#ttl').textContent || $('.big')?.hidden !== (state.running?.letter === drive))) blank();
    const err = state.error || state.warning[drive] || ''; if (err !== shownError) { shownError = err; if (err) tell(err); } status();
  } catch (e) { failed++; tell(e.message); }
  clearTimeout(polling); polling = setTimeout(poll, state?.running ? 500 : 4000);
}

/* ---------- pop-ups ---------- */
let popFrom;
function pop(node, from, ev) {
  const p = $('#pop'); p.replaceChildren(node); p.hidden = false; popFrom = from; const r = from?.getBoundingClientRect(), b = p.getBoundingClientRect(), x = ev ? ev.clientX : r.left, y = ev ? ev.clientY : r.bottom + 8;
  p.style.left = Math.max(16, Math.min(x, innerWidth - b.width - 16)) + 'px'; p.style.top = Math.max(16, Math.min(y, innerHeight - b.height - 16)) + 'px'; p.querySelector('button')?.focus({ preventScroll: true });
}
function closePop() { const p = $('#pop'); if (p.hidden) return false; recording = null; p.hidden = true; popFrom?.isConnected && popFrom.focus({ preventScroll: true }); popFrom = null; return true; }
addEventListener('pointerdown', e => { if (!$('#pop').hidden && !$('#pop').contains(e.target)) { popFrom = null; closePop(); } }, true);
function menu(from, list, chosen, pick) { const m = el('div'); m.setAttribute('role', 'menu'); for (const [k, t] of list) { const b = el('button', 'opt', t); b.setAttribute('role', 'menuitemradio'); b.setAttribute('aria-checked', k === chosen); b.onclick = () => { closePop(); pick(k); }; m.append(b); } m.onkeydown = e => { const o = [...m.children], i = o.indexOf(document.activeElement); if (e.key === 'ArrowDown') o[(i + 1) % o.length].focus(); if (e.key === 'ArrowUp') o[(i + o.length - 1) % o.length].focus(); }; pop(m, from); }
const historyMenu = from => { const h = state.drives.find(d => d.letter === drive).scan.history.filter(t => t < Math.floor(view.scanned)); menu(from, h.slice(0, 12).map(t => [t, date(t)]), view.since, t => { since = t; load(null, 'swap'); }); };
function card(n, from, ev) {
  const c = el('div', 'card'), acts = el('div', 'acts'), add = (t, f) => { const b = el('button', 'link', t); b.onclick = f; acts.append(b); }, gen = view.gen, d = drive;
  c.append(el('h2', '', n.name), el('div', 'd', n.path)); const bits = view.mode === 'grew' ? `Grew by ${size(n.size)}, now ${size(n.now)}` : size(n.size); c.append(el('p', '', bits + (n.dir ? `, ${plural(n.files, 'file')}` : '') + (n.stamp ? `. Last added to or changed ${date(n.stamp)}.` : '.')));
  if (n.why) c.append(el('p', '', n.why)); if (n.how) c.append(el('p', '', 'How to clear it: ' + n.how));
  add('Show in Explorer', async () => { try { await api('reveal', { drive: d, gen, id: n.id }); closePop(); } catch (e) { tell(e.message); } });
  add('Copy path', async () => { try { await api('copy', { drive: d, gen, id: n.id }); tell('Path copied', true); closePop(); } catch (e) { tell(e.message); } });
  if (view.mode !== 'items' || n.dir) add(n.dir ? 'Look inside' : 'Go to its folder', () => { closePop(); const special = view.mode !== 'items'; if (special) leave(); mode = back = 'items'; $('#q').value = ''; load(n.dir ? { id: n.open, path: n.path } : { id: n.id, path: n.path }, 'swap').then(ok => { if (ok && special) origin.inside = view.folder.path; }).then(status); });
  if (state.settings.recycle && n.path.length > 3) add('Move to Recycle Bin…', () => confirmMove(n, d, gen));
  c.append(acts); pop(c, from, ev);
}
function confirmMove(n, d, gen) {
  const c = el('div', 'card'), acts = el('div', 'acts'), keep = el('button', 'link', 'Keep it'), go = el('button', 'link', 'Move to Recycle Bin');
  c.append(el('h2', '', `Move “${n.path.split('\\').pop()}” to the Recycle Bin?`), el('div', 'd', n.path), el('p', '', (n.dir ? `The whole folder, ${plural(n.files, 'file')}, ` : '') + size(n.now ?? n.whole ?? n.size) + '.'));
  if (n.why) c.append(el('p', '', n.why));
  c.append(el('p', 'd', 'You can restore it from the Recycle Bin. The space comes free when you empty the bin.'));
  keep.onclick = closePop; go.onclick = async () => { go.disabled = keep.disabled = true; try { await api('recycle', { drive: d, gen, id: n.id, path: n.path }); closePop(); await load(null, 'swap'); tell('Moved to the Recycle Bin', true); } catch (e) { closePop(); tell(e.message); } };
  acts.append(keep, go); c.append(acts); const b = $('#pop').getBoundingClientRect(); pop(c, null, { clientX: b.left, clientY: b.top });
}
let recording = null, tab = 'General';
async function choose(change) { try { state.settings = (await api('settings', change)).settings; paint(state.settings); return true; } catch (e) { tell(e.message); return false; } }
function settings(from) {
  const c = el('div', 'card'), tabs = el('div', 'tabs'), body = el('div', 'set'); tabs.setAttribute('role', 'tablist'); body.setAttribute('role', 'tabpanel');
  const open = name => {
    recording = null; tab = name; [...tabs.children].forEach(b => b.setAttribute('aria-selected', b.textContent === name)); body.replaceChildren(); body.scrollTop = 0; TABS[name](body);
  };
  for (const name of Object.keys(TABS)) { const b = el('button', '', name); b.setAttribute('role', 'tab'); b.onclick = () => open(name); tabs.append(b); }
  c.append(tabs, body); open(tab); pop(c, from); [...tabs.children].find(b => b.textContent === tab).focus();
}
const TABS = {
  General(body) {
    const row = (key, name, text) => { const l = el('label', 'sw'), i = el('input'); i.type = 'checkbox'; i.checked = state.settings[key]; l.append(i, el('span', '', name), el('span', 'd', text)); i.onchange = async () => { await choose({ [key]: i.checked }); i.checked = state.settings[key]; }; body.append(l); };
    row('fast', 'Fast scan', 'Reads the drive\'s own index instead of every folder. Windows asks for admin permission each time. Only a small separate reader gets it, it can only read, and it closes right after.');
    row('recycle', 'Allow moving items to the Recycle Bin', 'Off: Disk View can only look. On: the ⋮ card of an item also offers “Move to Recycle Bin”. It always asks first, Windows and program folders stay blocked, and it never deletes for good.');
  },
  Shortcuts(body) {
    const note = el('span', '', 'Click a key to change it. Esc always goes back.'), all = el('button', 'link', 'Reset all'), rows = {};
    const fresh = () => { for (const a in rows) { rows[a].textContent = keyOf(a); rows[a].classList.remove('rec'); } all.hidden = !Object.keys(state.settings.keys).length; };
    for (const a in KEYS) {
      const r = el('div', 'key'), b = rows[a] = el('button'); r.append(el('span', '', KEYS[a][0]), b); body.append(r); b.setAttribute('aria-label', KEYS[a][0] + ': change shortcut');
      b.onclick = () => { fresh(); recording = a; b.textContent = 'Press a key…'; b.classList.add('rec'); note.textContent = 'Press the new key, or Esc to keep the old one.'; };
      b.onblur = () => { if (recording === a) { recording = null; fresh(); } };
      b.onkeydown = async e => {
        if (recording !== a) return; e.preventDefault(); e.stopPropagation(); const k = combo(e); if (!k) return;
        if (e.key === 'Escape') { recording = null; note.textContent = 'Nothing changed.'; return fresh(); }
        const taken = Object.keys(KEYS).find(x => x !== a && keyOf(x) === k);
        if (/(Enter|Tab|Space)$/.test(k) || /^Alt\+(F4|Left)$/.test(k)) { note.textContent = `${k} is needed for something else. Try another key.`; return; }
        if (taken) { note.textContent = `${k} is already used for “${KEYS[taken][0]}”. Try another key.`; return; }
        recording = null; const keys = { ...state.settings.keys }; if (k === KEYS[a][1]) delete keys[a]; else keys[a] = k;
        if (await choose({ keys })) note.textContent = `${KEYS[a][0]} is now ${k}.`; else note.textContent = 'That key can\'t be used.'; fresh();
      };
    }
    all.onclick = async () => { await choose({ keys: {} }); note.textContent = 'All shortcuts are back to normal.'; fresh(); };
    const f = el('div', 'foot'); note.setAttribute('aria-live', 'polite'); f.append(note, all); body.append(f); fresh();
  },
  Colours(body) {
    const group = el('div'), own = el('div', 'own'); group.setAttribute('role', 'radiogroup');
    const add = (id, name) => {
      const b = el('button', 'pal'), sky = el('span', 'sky'), [c, g] = coloursOf({ palette: id, own: state.settings.own }); b.setAttribute('role', 'radio'); b.dataset.id = id; sky.style.setProperty('--b', g[1]);
      c.forEach(x => { const i = el('i'); i.style.setProperty('--c', x); sky.append(i); }); b.append(sky, el('span', '', name)); b.onclick = async () => { await choose({ palette: id }); mark(); }; group.append(b);
    };
    const mark = () => { [...group.children].forEach(b => b.setAttribute('aria-checked', b.dataset.id === state.settings.palette)); own.hidden = state.settings.palette !== 'own'; };
    for (const id in PALETTES) add(id, PALETTES[id][0]); add('own', 'Your own');
    ['Folders', 'Files', 'Windows'].forEach((t, n) => { const k = ['folder', 'file', 'sys'][n], l = el('label'), i = el('input'); i.type = 'color'; i.value = state.settings.own[k]; l.append(i, t); own.append(l); let wait; i.oninput = () => { clearTimeout(wait); wait = setTimeout(async () => { await choose({ own: { ...state.settings.own, [k]: i.value } }); group.lastChild.querySelectorAll('i')[n].style.setProperty('--c', i.value); }, 120); }; });
    body.append(group, own); mark();
  },
};
$('#gear').onclick = e => settings(e.currentTarget);
async function accuracy(from, s) {
  const c = el('div', 'card'), k = s.check; c.append(el('h2', '', 'How accurate is this?'));
  c.append(el('p', '', !k.asked ? 'There were no files to double-check.' : k.wrong ? `After scanning, I asked Windows about ${plural(k.asked, 'random file')} directly. ${num(k.wrong)} had a different size. Together: ${size(k.ours)} here, ${size(k.windows)} according to Windows.` : `After scanning, I asked Windows about ${plural(k.asked, 'random file')} directly. Every size matched.`));
  c.append(el('p', 'd', 'Sizes are the space really used on the disk. A file that appears in several folders is counted once. Files can change after a scan.'));
  if (s.unread) try { const u = await api('unread', { drive }); c.append(el('p', '', `Windows didn't let me open ${plural(u.items.length, 'folder')}. That space is part of “not visible to apps”.`)); const l = el('ul'); u.items.slice(0, 500).forEach(i => l.append(el('li', '', i.path))); c.append(l); } catch (e) { return tell(e.message); }
  pop(c, from);
}

/* ---------- hands ---------- */
function say(n) { const t = !n ? '' : n.why || (n.subs?.length ? 'Mostly ' + n.subs.slice(0, 3).map(s => s.name.length > 34 ? s.name.slice(0, 32) + '…' : s.name).join(', ') : n.where ? 'In ' + n.where : ''); if (t) $('#say').textContent = t; $('#say').classList.toggle('on', !!t); $('#key').classList.toggle('off', !!t); }
/* ---------- shortcuts ---------- */
const KEYS = { back: ['Go back', 'Backspace'], top: ['Go to the top of the drive', 'Home'], drive: ['Next drive', 'D'], search: ['Search', 'Ctrl+F'], view: ['Next view (items, files, old…)', 'V'], more: ['Show more', '+'], fewer: ['Show fewer', '-'], straighten: ['Straighten the stars', 'S'], explorer: ['Show this folder in Explorer', 'E'], rescan: ['Rescan', 'F5'], settings: ['Settings', 'Ctrl+,'] };
const NAMED = { ' ': 'Space', ArrowUp: 'Up', ArrowDown: 'Down', ArrowLeft: 'Left', ArrowRight: 'Right' };
function combo(e) { // what was pressed, written the way people say it; '' for a lone Ctrl, Alt or Shift
  if (['Control', 'Alt', 'Shift', 'Meta', 'AltGraph', 'CapsLock', 'NumLock', 'Dead', 'Unidentified', 'Process'].includes(e.key) || e.metaKey) return '';
  const one = e.key.length === 1 && e.key !== ' ', letter = one && e.key.toLowerCase() !== e.key.toUpperCase();
  return (e.ctrlKey ? 'Ctrl+' : '') + (e.altKey ? 'Alt+' : '') + (e.shiftKey && (!one || letter) ? 'Shift+' : '') + (one ? e.key.toUpperCase() : NAMED[e.key] || e.key);
}
const keyOf = a => state?.settings.keys[a] || KEYS[a][1];
const DO = {
  back: () => up(), top: () => { if (view) { land(); if (mode === 'search') { mode = back; $('#q').value = ''; } if (view.chain.length > 1 || view.mode === 'search') load({ id: 0, path: drive + ':\\' }, 'out'); } },
  drive: () => { const d = state.drives, i = d.findIndex(x => x.letter === drive); if (d.length > 1) pickDrive(d[(i + 1) % d.length].letter); },
  search: () => { qi.focus(); qi.select(); }, view: () => { const m = Object.keys(MODES), i = m.indexOf(mode === 'search' ? back : mode); if (view) { land(); since = null; setMode(m[(i + 1) % m.length]); } },
  more: () => setX(Math.min(200, X + 1)), fewer: () => setX(Math.max(1, X - 1)), straighten: () => { yaw = pitch = 0; zoom = 1; ask(); },
  explorer: async () => { if (view) try { await api('reveal', { drive, gen: view.gen, id: view.folder.id, inside: true }); } catch (e) { tell(e.message); } },
  rescan: () => { if (state && !state.running) scan(); }, settings: () => settings($('#gear')),
};

/* ---------- colours ---------- */
const PALETTES = {
  space: ['Deep space', ['#86adff', '#ffab52', '#3fcfae'], ['#0c1130', '#060817', '#020308', '#10162f', '#1c2548', '#2a3050']],
  aurora: ['Aurora', ['#35d49a', '#a77bff', '#ffe08a'], ['#0a2a26', '#04120f', '#010504', '#0b2320', '#15403a', '#1f4640']],
  ember: ['Ember', ['#ff7a45', '#ffe19a', '#7f9dff'], ['#2c0f10', '#140707', '#050202', '#281214', '#472024', '#4a2a2c']],
  candy: ['Candy', ['#ff5fa8', '#58c4ff', '#fff0a0'], ['#2a0f36', '#120617', '#050207', '#26112f', '#431f52', '#46284f']],
  clear: ['Easiest to tell apart', ['#56b4e9', '#e0701a', '#f5e960'], ['#141a24', '#070a10', '#020304', '#141a24', '#26303f', '#2f3949']],
};
const coloursOf = s => s.palette === 'own' ? [['folder', 'file', 'sys'].map(k => s.own[k]), PALETTES.space[2]] : PALETTES[s.palette].slice(1);
let painted = '';
function paint(s) {
  const [c, sky] = coloursOf(s), now_ = JSON.stringify([c, sky]); if (now_ === painted) return; painted = now_;
  const r = document.documentElement.style; ['folder', 'file', 'sys'].forEach((k, i) => { r.setProperty('--' + k, c[i]); RGB[k] = [1, 3, 5].map(p => (parseInt(c[i].slice(p, p + 2), 16) / 255) ** 1.4); });
  ['g1', 'g2', 'g3', 'card', 'hi', 'faint'].forEach((k, i) => r.setProperty('--' + k, sky[i]));
  if (gl && view && now) { land(); const was = now; now = build(null, 'swap'); drop(was); draw(); }
}

function hover(n) { if (hot === n || T < 1) return; hot?.el.classList.remove('on'); hot = n; n?.el.classList.add('on'); $('#rows').classList.toggle('dim', !!n); cv.classList.toggle('hot', !!n && !n.grey); say(n); ask(); }
function act(n, ev) { if (!n || n.grey || T < 1) return; if (n.dir) { const m = view.mode; if (m === 'files' || m === 'search' || m === 'clear') { leave(); mode = back = 'items'; $('#q').value = ''; } load({ id: n.open, path: n.path }, m === mode ? 'in' : 'swap', n).then(ok => { if (ok && origin && m !== mode) origin.inside = view.folder.path; }).then(status); } else card(n, null, ev.clientX || ev.clientY ? ev : { clientX: side() + 20, clientY: n.el.getBoundingClientRect().top }); }
let origin = null; // the list (files, leftovers, search) that the current folder was opened from
const leave = () => { origin = { drive, mode: view.mode, back, since, text: $('#q').value, id: view.folder.id, path: view.folder.path, inside: null }; };
const canGoBack = () => !!view && (view.mode === 'search' || view.up !== null || cameFrom());
const cameFrom = () => origin && origin.drive === drive && origin.inside === view.folder.path && view.mode === 'items';
function land() { if (T < 1) { flight++; T = 1; drop(old); old = null; draw(); } } // don't make anyone wait for the flight
function up() {
  if (!view) return; land();
  if (cameFrom()) { const o = origin; origin = null; mode = o.mode; back = o.back; since = o.since; $('#q').value = o.text; return load({ id: o.id, path: o.path }, 'swap'); }
  if (view.mode === 'search') return setMode(back);
  if (view.up !== null) load({ id: view.up }, 'out');
}
$('#back').onclick = up; $('#here').onclick = () => DO.explorer();
addEventListener('mouseup', e => { if (e.button === 3) { e.preventDefault(); if (!closePop()) up(); } });
const at = e => [...items].sort((a, b) => a.sd - b.sd).find(n => Math.hypot(n.sx - e.clientX, n.sy - e.clientY) < Math.max(n.sr, 14) * 1.05) || null; let drag = null;
cv.onpointerdown = e => { if (e.button) return; drag = { x: e.clientX, y: e.clientY, yaw, pitch, m: 0 }; cv.setPointerCapture(e.pointerId); };
cv.onpointermove = e => { if (drag) { const a = e.clientX - drag.x, b = e.clientY - drag.y; drag.m = Math.max(drag.m, Math.abs(a) + Math.abs(b)); if (drag.m > 4) { hover(null); yaw = drag.yaw - a * .005; pitch = Math.max(-1.2, Math.min(1.2, drag.pitch - b * .005)); ask(); } } else { if (!calm.matches) { px = (.5 - e.clientX / W) * .16; py = (.5 - e.clientY / H) * .1; } hover(at(e)); ask(); } };
cv.onpointerup = e => { const d = drag; drag = null; if (d && d.m <= 4) act(at(e), e); }; cv.onpointercancel = () => drag = null; cv.onpointerleave = () => { if (!drag) hover(null); };
cv.oncontextmenu = e => { e.preventDefault(); const n = at(e); if (n && !n.grey) card(n, null, e); }; cv.ondblclick = e => { if (!at(e)) { yaw = pitch = 0; zoom = 1; ask(); } };
cv.addEventListener('wheel', e => { e.preventDefault(); zoom = Math.max(.6, Math.min(4, zoom * Math.exp(-e.deltaY * .001))); ask(); }, { passive: false });
const xi = $('#x'), setX = v => { if (v !== X) { X = v; if (view) load(null, 'swap'); } }; let xt;
xi.onfocus = () => xi.select(); xi.oninput = () => { clearTimeout(xt); const v = parseInt(xi.value, 10); if (v >= 1 && v <= 200) xt = setTimeout(() => setX(v), 250); };
xi.onblur = () => { clearTimeout(xt); const v = parseInt(xi.value, 10); if (v >= 1) setX(Math.min(200, v)); xi.value = X; };
xi.onkeydown = e => { const d = e.key === 'ArrowUp' ? 1 : e.key === 'ArrowDown' ? -1 : 0; if (d) { e.preventDefault(); clearTimeout(xt); setX(Math.max(1, Math.min(200, X + d))); xi.value = X; } if (e.key === 'Enter') xi.blur(); };
const qi = $('#q'); let qt; const find = () => { clearTimeout(qt); if (!view) return; if (qi.value.trim()) setMode('search'); else if (mode === 'search') setMode(back); };
qi.oninput = () => { clearTimeout(qt); qt = setTimeout(find, 350); }; qi.onkeydown = e => { if (e.key === 'Enter') find(); if (e.key === 'Escape') { e.stopPropagation(); qi.value = ''; find(); qi.blur(); } };
$('#mode').onclick = e => menu(e.currentTarget, Object.entries(MODES), view?.mode || mode, m => { since = null; setMode(m); });
addEventListener('keydown', e => {
  if (recording) return;
  if (e.key === 'Escape') { if (closePop() || document.activeElement.tagName === 'INPUT') return; return up(); }
  const k = combo(e), typing = document.activeElement.tagName === 'INPUT' && document.activeElement.type === 'text';
  if (/^(F5|Ctrl\+(Shift\+)?R|Ctrl\+[FGPSUJ0+=-]|F3|F7|Alt\+(Left|Right))$/.test(k)) e.preventDefault(); // the window engine's own keys: reload, print, zoom…
  if (!k || e.repeat && !/more|fewer/.test(Object.keys(KEYS).find(a => keyOf(a) === k))) return;
  const a = Object.keys(KEYS).find(a => keyOf(a) === k) || (k === 'Alt+Left' ? 'back' : k === '=' && keyOf('more') === '+' ? 'more' : null);
  if (!a || (typing && !/^(Ctrl|Alt|F\d)/.test(k)) || (!$('#pop').hidden && a !== 'settings')) return;
  e.preventDefault(); DO[a]();
});
function size_() { W = innerWidth; H = innerHeight; const d = devicePixelRatio || 1, w = Math.round(W * d), h = Math.round(H * d); if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; } cx = (W + side()) / 2; cy = H / 2 + 18; }
let rt; addEventListener('resize', () => { clearTimeout(rt); rt = setTimeout(() => view ? show(view, 'swap') : size_(), 120); });
startGL(); size_(); poll();

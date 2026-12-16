'use strict';
{
const $ = id => document.getElementById(id);
const cv = $('cv'), ctx = cv.getContext('2d');
const mini = $('mini'), mctx = mini.getContext('2d');
const clamp = (v, a, b) => (v < a ? a : v > b ? b : v);
const lerp = (a, b, t) => a + (b - a) * t;
const rnd = (a, b) => a + Math.random() * (b - a);
const TAU = Math.PI * 2;

let DPR = 1, VW = 0, VH = 0, vignette = null;
function resize() {
  DPR = Math.min(2, window.devicePixelRatio || 1);
  VW = innerWidth; VH = innerHeight;
  cv.width = VW * DPR; cv.height = VH * DPR;
  vignette = ctx.createRadialGradient(VW / 2, VH / 2, Math.min(VW, VH) * 0.35, VW / 2, VH / 2, Math.max(VW, VH) * 0.75);
  vignette.addColorStop(0, 'rgba(0,0,0,0)');
  vignette.addColorStop(1, 'rgba(0,0,0,.55)');
}
resize();
addEventListener('resize', resize);
const touch = 'ontouchstart' in window || navigator.maxTouchPoints > 0;
if (touch) document.body.classList.add('touch');

// ---------- 상태 ----------
let ws = null, myId = 0, W = 4000, H = 4000, TYPES = [];
const snaps = [];
const TICK_MS = 1000 / 30, DELAY = 120;
let offset = null, lastMe = null, deadShown = false;
let lb = [], mm = [];
const cam = { x: 2000, y: 2000, z: 1 };
const mouse = { x: 0, y: 0, down: false };
const keys = new Set();
let btnBoost = false, touchAng = null;
const particles = [], popups = [], rings = [], loops = [], decals = [], pending = [];
let shake = 0;
const RAR_C = ['#cfcfcf', '#4aa8ff', '#b06bff', '#ffc83d'];
const RAR_N = ['일반', '희귀', '영웅', '전설'];

// ---------- 소리 ----------
let actx = null;
function beep(f, dur = 0.12, type = 'square', vol = 0.06, slide = 0, delay = 0) {
  if (!actx) return;
  const t = actx.currentTime + delay;
  const o = actx.createOscillator(), g = actx.createGain();
  o.type = type; o.frequency.setValueAtTime(f, t);
  if (slide) o.frequency.exponentialRampToValueAtTime(Math.max(30, f * slide), t + dur);
  g.gain.setValueAtTime(vol, t); g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
  o.connect(g).connect(actx.destination); o.start(t); o.stop(t + dur + 0.02);
}
const sfx = {
  rescue: r => [0, 1, 2, 3].slice(0, r + 2).forEach((i, k) => beep(440 * 2 ** (i * 4 / 12), 0.12, 'triangle', 0.07, 0, k * 0.06)),
  merge: () => [523, 659, 784, 1047].forEach((f, k) => beep(f, 0.22, 'square', 0.05, 0, k * 0.05)),
  kill: () => { beep(180, 0.25, 'sawtooth', 0.09, 0.3); beep(880, 0.15, 'square', 0.05, 1.5, 0.05); },
  loop: () => beep(200, 0.5, 'sawtooth', 0.08, 6),
  boom: () => beep(90, 0.3, 'sawtooth', 0.07, 0.4),
  cut: () => beep(300, 0.3, 'square', 0.06, 0.4),
  dead: () => beep(220, 0.9, 'sawtooth', 0.1, 0.15),
};

// ---------- 배경 장식 (고정 시드) ----------
const decor = [];
const ROADS_H = [1000, 2600], ROADS_V = [1400, 3000];
{
  let s = 7;
  const r = () => ((s = (s * 16807) % 2147483647) / 2147483647);
  for (let i = 0; i < 620; i++) {
    const q = r();
    const d = { k: q < 0.3 ? 0 : q < 0.55 ? 1 : q < 0.82 ? 2 : q < 0.92 ? 3 : q < 0.96 ? 4 : 5, x: r() * 4000, y: r() * 4000, a: r() * TAU, s: 0.7 + r() * 0.7 };
    if (d.k === 2) d.pts = Array.from({ length: 9 }, (_, j) => { const a = j / 9 * TAU, rr = 22 * (0.75 + r() * 0.4); return [Math.cos(a) * rr, Math.sin(a) * rr]; });
    if (d.k === 0) d.pts = Array.from({ length: 5 }, (_, j) => [-30 + j * 15, (r() - 0.5) * 16]);
    decor.push(d);
  }
}

// ---------- 네트워크 ----------
function connect(name) {
  const proto = location.protocol === 'https:' ? 'wss' : 'ws';
  ws = new WebSocket(`${proto}://${location.host}/ws`);
  $('conn').hidden = false;
  ws.onopen = () => ws.send(JSON.stringify({ t: 'join', name }));
  ws.onmessage = e => {
    const m = JSON.parse(e.data);
    if (m.t === 'init') { myId = m.id; W = m.W; H = m.H; TYPES = m.types; $('conn').hidden = true; }
    else if (m.t === 's') onSnap(m);
  };
  ws.onclose = () => { $('conn').hidden = false; $('conn').textContent = '서버 연결이 끊겼어요. 새로고침 해주세요.'; };
}

function onSnap(m) {
  const now = performance.now();
  m.st = m.tk * TICK_MS;
  const o = now - m.st;
  if (offset === null || o < offset) offset = o; else offset += (o - offset) * 0.02;
  m.pm = new Map();
  for (const p of m.p) for (const mb of p.m) m.pm.set(mb[0], mb);
  m.zm = new Map();
  for (const z of m.z) m.zm.set(z[0], z);
  snaps.push(m);
  while (snaps.length > 14) snaps.shift();
  if (m.lb) { lb = m.lb; mm = m.mm; renderLB(); }
  lastMe = m.me;
  updateHUD(m);
  if (m.ev) for (const e of m.ev) onEvent(e);
  if (m.f) for (const f of m.f) addFeed(f);
  for (const f of m.fx) pending.push({ st: m.st, f });
  if (m.h) for (const h of m.h) pending.push({ st: m.st, h });
  for (const p of m.p) for (const mb of p.m) if (mb[9]) pending.push({ st: m.st, s: [mb[0], mb[1], mb[3], mb[4], mb[6] / 100, mb[8]] });
}

// ---------- 이벤트 / 이펙트 ----------
let toastT = 0;
function toast(big, small, color) {
  const el = $('toast');
  el.textContent = big;
  if (small) { const s = document.createElement('small'); s.textContent = small; el.appendChild(s); }
  el.style.color = color || '';
  el.classList.remove('show'); void el.offsetWidth; el.classList.add('show');
  toastT = performance.now();
}
function onEvent(e) {
  const T = TYPES[TYPES.findIndex(t => t.key === e.type)];
  if (e.t === 'rescue') {
    sfx.rescue(T.rar);
    if (T.rar >= 2) toast(`${RAR_N[T.rar]} 합류!`, `${T.name} — 화력 대폭 상승`, RAR_C[T.rar]);
    if (T.rar === 3) shake = Math.max(shake, 10);
  } else if (e.t === 'merge') {
    sfx.merge(); toast(`합체! ${'★'.repeat(e.star)}`, `${T.name} ${e.star}성 탄생`, '#ffc83d'); shake = Math.max(shake, 8);
  } else if (e.t === 'kill') {
    sfx.kill(); toast(`${e.name} 처치!`, '생존자들이 흩어졌다 — 주워 담아라', '#ff6b4d'); shake = Math.max(shake, 14);
  } else if (e.t === 'loop') {
    sfx.loop(); toast(`포위 섬멸 ×${e.n}`, null, '#7dffb0'); shake = Math.max(shake, 12);
  } else if (e.t === 'cut') {
    sfx.cut(); toast(`행렬 절단 −${e.n}`, '끊긴 생존자를 다시 구출하세요', '#ff4d4d');
  } else if (e.t === 'dead') {
    sfx.dead(); shake = 22;
    $('dBy').textContent = `${e.by}에게 당했습니다`;
    $('dScore').textContent = e.score; $('dKills').textContent = e.kills; $('dBest').textContent = e.best;
    deadShown = true;
    setTimeout(() => { $('dead').hidden = false; $('again').focus(); }, 1200);
  }
}
const P = o => particles.push(Object.assign({ t: 0, z: 0, vz: 0, r: 4 }, o));
const beams = [], flashes = [];
function spray(x, y, n, k, c, sp, r, l) {
  for (let i = 0; i < n; i++) {
    const a = Math.random() * TAU, v = rnd(0.35, 1) * sp;
    P({ k, c, x, y, vx: Math.cos(a) * v, vy: Math.sin(a) * v, vz: rnd(80, 200), z: 10, l: l * rnd(0.7, 1.2), r: r * rnd(0.7, 1.3) });
  }
}
function near(x, y, r) { return (x - cam.x) ** 2 + (y - cam.y) ** 2 < r * r; }
function onFx(f) {
  const [k, x, y] = f;
  if (k === 0) {
    const big = f[3] === 2 ? 1.7 : 1;
    for (let i = 0; i < 5; i++) P({ k: 'poof', c: '#e9efe0', x: x + rnd(-10, 10), y: y + rnd(-10, 10), vx: rnd(-40, 40), vy: rnd(-40, 40), l: rnd(0.35, 0.55), r: rnd(9, 14) * big });
    spray(x, y, 8, 'goo', '#7fbf4d', 190, 3.5, 0.7);
    decals.push({ x, y, r: 16 * big, a: Math.random() * TAU, t: 0, c: '#4f7a2a' });
    rings.push({ x, y, t: 0, l: 0.25, r: 34 * big, c: '#c7ff8a', w: 4 });
  } else if (k === 1) {
    for (let i = 0; i < 5; i++) P({ k: 'poof', c: '#ffd9d0', x: x + rnd(-10, 10), y: y + rnd(-10, 10), vx: rnd(-40, 40), vy: rnd(-40, 40), l: 0.5, r: rnd(9, 14) });
    spray(x, y, 10, 'goo', '#d23232', 200, 3.5, 0.7);
    decals.push({ x, y, r: 16, a: Math.random() * TAU, t: 0, c: '#7a1616' });
  } else if (k === 2) {
    rings.push({ x, y, t: 0, l: 0.35, r: 120, c: '#fff0b0', w: 8 });
    for (let i = 0; i < 18; i++) { const a = Math.random() * TAU, v = rnd(60, 280); P({ k: 'fire', x, y, vx: Math.cos(a) * v, vy: Math.sin(a) * v, l: rnd(0.3, 0.55), r: rnd(9, 17) }); }
    for (let i = 0; i < 10; i++) P({ k: 'smoke', x: x + rnd(-25, 25), y: y + rnd(-25, 25), vx: rnd(-20, 20), vy: rnd(-40, -10), l: rnd(0.8, 1.2), r: rnd(13, 22) });
    decals.push({ x, y, r: 44, a: 0, t: 0, c: '#1d1a16', scorch: 1 });
    if (near(x, y, 600)) { shake = Math.max(shake, 8); sfx.boom(); }
  } else if (k === 3) {
    loops.push({ poly: f[3], t: 0 });
    rings.push({ x, y, t: 0, l: 0.6, r: 220, c: '#7dffb0', w: 8 });
  } else if (k === 4) {
    beams.push({ x, y, t: 0, l: 0.9, c: '255,200,61', w: 36 });
    setTimeout(() => {
      rings.push({ x, y, t: 0, l: 0.45, r: 95, c: '#ffc83d', w: 7 });
      for (let i = 0; i < 16; i++) { const a = i / 16 * TAU; P({ k: 'spark', x, y, vx: Math.cos(a) * 230, vy: Math.sin(a) * 230, l: 0.5, r: 4 }); }
    }, 300);
  } else if (k === 5) {
    rings.push({ x, y, t: 0, l: 0.7, r: 260, c: '#ffffff', w: 9 });
    for (let i = 0; i < 10; i++) P({ k: 'poof', c: '#f0f0f0', x: x + rnd(-30, 30), y: y + rnd(-30, 30), vx: rnd(-80, 80), vy: rnd(-80, 80), l: rnd(0.5, 0.8), r: rnd(14, 22) });
    spray(x, y, 16, 'goo', '#d23232', 300, 4, 0.8);
    for (let i = 0; i < 20; i++) { const a = Math.random() * TAU, v = rnd(150, 380); P({ k: 'spark', x, y, vx: Math.cos(a) * v, vy: Math.sin(a) * v, l: 0.6, r: 4 }); }
    if (near(x, y, 900)) shake = Math.max(shake, 10);
  }
  if (decals.length > 260) decals.splice(0, decals.length - 260);
}
const SHELL = new Set(['pistol', 'rifle', 'shotgun', 'sniper', 'medic', 'minigun']);
function onShot(id, ti, x, y, ang, leader) {
  const T = TYPES[ti];
  if (!T || !near(x, y, 1500)) return;
  const a = anim.get(id); if (a) a.recoil = 1;
  const [tx, ty] = ART.tip(T.key, leader ? 78 : 64, ang);
  flashes.push({ x: x + tx, y: y + ty, a: ang, t: 0, big: T.key === 'shotgun' || T.key === 'rocket' || T.key === 'sniper' });
  if (SHELL.has(T.key) && (T.key !== 'minigun' || Math.random() < 0.4)) {
    const s = ang + Math.PI / 2 * (Math.random() < 0.5 ? 1 : -1);
    P({ k: 'casing', x, y, vx: Math.cos(s) * rnd(60, 110), vy: Math.sin(s) * rnd(60, 110), vz: rnd(120, 180), z: 14, l: 0.9, rot: 0, vr: rnd(-20, 20) });
  }
}

// ---------- HUD ----------
function updateHUD(m) {
  $('sScore').textContent = m.me.s;
  $('sLen').textContent = m.me.l;
  $('sKill').textContent = m.me.k;
  $('boostFill').style.width = m.me.e + '%';
  const me = m.p.find(p => p.i === myId);
  const comp = $('comp');
  if (!me || !TYPES.length) { comp.textContent = ''; return; }
  const g = new Map();
  for (const mb of me.m) { if (mb[8]) continue; const k = mb[1] * 10 + mb[2]; g.set(k, (g.get(k) || 0) + 1); }
  comp.replaceChildren(...[...g].sort((a, b) => b[0] - a[0]).map(([k, n]) => {
    const T = TYPES[(k / 10) | 0], star = k % 10;
    const s = document.createElement('span');
    s.style.color = RAR_C[T.rar];
    s.textContent = `${T.name}${'★'.repeat(star)} ×${n}${n === 2 && star < 3 ? ' (합체 1명 남음)' : ''}`;
    return s;
  }));
}
function renderLB() {
  const list = $('lbList');
  const rows = lb.map((r, i) => {
    const d = document.createElement('div');
    if (r[0] === myId) d.className = 'me';
    const a = document.createElement('span'); a.textContent = `${i + 1}. ${r[1]}`;
    const b = document.createElement('span'); b.textContent = r[2];
    a.style.color = r[0] === myId ? '' : r[3];
    d.append(a, b); return d;
  });
  if (lastMe && lastMe.a && !lb.some(r => r[0] === myId)) {
    const d = document.createElement('div'); d.className = 'me';
    const a = document.createElement('span'); a.textContent = '… 나';
    const b = document.createElement('span'); b.textContent = lastMe.s;
    d.append(a, b); rows.push(d);
  }
  list.replaceChildren(...rows);
}
function addFeed(f) {
  const d = document.createElement('div');
  if (f.sys) { d.className = 'sys'; d.textContent = f.sys; }
  else {
    const a = document.createElement('b'); a.textContent = f.k; a.style.color = f.kc;
    const b = document.createElement('b'); b.textContent = f.v; b.style.color = f.vc;
    d.append(a, ' ➜ ', b);
  }
  const feed = $('feed');
  feed.prepend(d);
  while (feed.children.length > 5) feed.lastChild.remove();
  setTimeout(() => { d.style.opacity = 0; setTimeout(() => d.remove(), 700); }, 6000);
}

// ---------- 그리기 (2D 카툰 벡터) ----------
const OUT = '#1a1a1a';
let groundPat = null, frameNo = 0, curDt = 0;
const anim = new Map();
function animOf(id, x, y) {
  let a = anim.get(id);
  if (!a) { a = { x, y, face: 0, phase: Math.random() * TAU, recoil: 0, seen: 0 }; anim.set(id, a); }
  const dx = x - a.x, dy = y - a.y, d = Math.hypot(dx, dy);
  if (d > 0.2 && d < 80) { a.face = Math.atan2(dy, dx); a.phase += d * 0.09; }
  a.x = x; a.y = y; a.seen = frameNo;
  return a;
}
function circle(x, y, r) { ctx.beginPath(); ctx.arc(x, y, r, 0, TAU); ctx.fill(); }
function shadow(x, y, rx) { ctx.fillStyle = 'rgba(0,0,0,.32)'; ctx.beginPath(); ctx.ellipse(x + 3, y + 6, rx, rx * 0.62, 0, 0, TAU); ctx.fill(); }
function txt(s, x, y, size, fill, line) {
  ctx.font = `900 ${size}px "Noto Sans KR",sans-serif`; ctx.textAlign = 'center'; ctx.lineJoin = 'round';
  ctx.lineWidth = line; ctx.strokeStyle = OUT; ctx.strokeText(s, x, y); ctx.fillStyle = fill; ctx.fillText(s, x, y);
}
function drawMember(mb, x, y, team, ghost) {
  const T = TYPES[mb[1]]; if (!T) return;
  const a = animOf(mb[0], x, y);
  a.recoil *= Math.pow(0.0005, curDt);
  const leader = mb[8], size = leader ? 78 : 64;
  const alpha = ghost ? 0.45 + 0.25 * Math.sin(performance.now() / 80) : 1;
  shadow(x, y, size * 0.28);
  if (T.rar === 3) { ctx.fillStyle = `rgba(255,200,61,${0.22 + 0.08 * Math.sin(performance.now() / 150)})`; ctx.beginPath(); ctx.ellipse(x, y + 3, size * 0.46, size * 0.32, 0, 0, TAU); ctx.fill(); }
  ctx.globalAlpha = alpha; ctx.strokeStyle = team; ctx.lineWidth = leader ? 4 : 3;
  ctx.beginPath(); ctx.ellipse(x, y + 4, size * 0.36, size * 0.24, 0, 0, TAU); ctx.stroke(); ctx.globalAlpha = 1;
  ART.feet(ctx, x, y, a.face, a.phase, 'foot', size * 0.125, size / 64);
  const sq = Math.sin(a.phase * 2) * 0.06, ang = mb[6] / 100;
  ART.sprite(ctx, T.key, x - Math.cos(ang) * a.recoil * 5, y - Math.sin(ang) * a.recoil * 5, ang, size, 1 + sq, 1 - sq, mb[7] ? 0.8 : 0, alpha);
  if (mb[2] > 1) txt('★'.repeat(mb[2]), x, y + size * 0.52, 13, '#ffc83d', 4);
  if (mb[5] < 100) {
    const w = 30, by = y - size * 0.42;
    ctx.fillStyle = OUT; ctx.fillRect(x - w / 2 - 1.5, by - 1.5, w + 3, 7);
    ctx.fillStyle = mb[5] > 50 ? '#5ee06e' : mb[5] > 25 ? '#ffc83d' : '#ff4d4d';
    ctx.fillRect(x - w / 2, by, w * mb[5] / 100, 4);
  }
}
const ZSIZE = [66, 56, 104];
function drawZombieC(zb, x, y) {
  const a = animOf('z' + zb[0], x, y), k = zb[1], size = ZSIZE[k];
  shadow(x, y, size * 0.27);
  ART.feet(ctx, x, y, a.face, a.phase, 'zfoot', size * 0.12, size / 66);
  const sq = Math.sin(a.phase * 2) * 0.05;
  ART.sprite(ctx, 'z' + k, x, y, a.face + Math.sin(a.phase) * 0.12, size, 1 + sq, 1 - sq);
}
function drawGround(x0, y0, x1, y1) {
  ctx.fillStyle = '#0f120f'; ctx.fillRect(x0, y0, x1 - x0, y1 - y0);
  if (!groundPat) groundPat = ctx.createPattern(ART.groundTile(), 'repeat');
  const gx0 = Math.max(0, x0), gy0 = Math.max(0, y0), gx1 = Math.min(W, x1), gy1 = Math.min(H, y1);
  ctx.fillStyle = groundPat; ctx.fillRect(gx0, gy0, gx1 - gx0, gy1 - gy0);
  // 도로
  for (const ry of ROADS_H) if (ry + 120 > y0 && ry - 120 < y1) {
    ctx.fillStyle = '#323830'; ctx.fillRect(gx0, ry - 110, gx1 - gx0, 220);
    ctx.fillStyle = '#4c5447'; ctx.fillRect(gx0, ry - 114, gx1 - gx0, 6); ctx.fillRect(gx0, ry + 108, gx1 - gx0, 6);
    ctx.fillStyle = '#e8c547'; for (let x = Math.floor(gx0 / 90) * 90; x < gx1; x += 90) ctx.fillRect(x, ry - 4, 50, 8);
  }
  for (const rx of ROADS_V) if (rx + 120 > x0 && rx - 120 < x1) {
    ctx.fillStyle = '#323830'; ctx.fillRect(rx - 110, gy0, 220, gy1 - gy0);
    ctx.fillStyle = '#4c5447'; ctx.fillRect(rx - 114, gy0, 6, gy1 - gy0); ctx.fillRect(rx + 108, gy0, 6, gy1 - gy0);
    ctx.fillStyle = '#e8c547'; for (let y = Math.floor(gy0 / 90) * 90; y < gy1; y += 90) ctx.fillRect(rx - 4, y, 8, 50);
  }
  ctx.lineJoin = 'round';
  for (const d of decor) {
    if (d.x < x0 - 80 || d.x > x1 + 80 || d.y < y0 - 80 || d.y > y1 + 80) continue;
    ctx.save(); ctx.translate(d.x, d.y); ctx.rotate(d.a); ctx.scale(d.s, d.s);
    ctx.strokeStyle = OUT; ctx.lineWidth = 3;
    switch (d.k) {
      case 0: ctx.strokeStyle = 'rgba(0,0,0,.4)'; ctx.lineWidth = 2; ctx.beginPath(); d.pts.forEach(([x, y], i) => i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)); ctx.stroke(); break;
      case 1: ctx.fillStyle = 'rgba(0,0,0,.22)'; ctx.beginPath(); ctx.ellipse(0, 0, 40, 22, 0, 0, TAU); ctx.fill(); break;
      case 2:
        ctx.fillStyle = 'rgba(0,0,0,.25)'; ctx.beginPath(); d.pts.forEach(([x, y], i) => i ? ctx.lineTo(x + 4, y + 6) : ctx.moveTo(x + 4, y + 6)); ctx.fill();
        ctx.fillStyle = '#4f6b35'; ctx.beginPath(); d.pts.forEach(([x, y], i) => i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)); ctx.closePath(); ctx.fill(); ctx.stroke();
        ctx.fillStyle = '#6a8c4a'; ctx.beginPath(); d.pts.forEach(([x, y], i) => i ? ctx.lineTo(x * 0.5 - 5, y * 0.5 - 5) : ctx.moveTo(x * 0.5 - 5, y * 0.5 - 5)); ctx.fill();
        break;
      case 3:
        ctx.fillStyle = 'rgba(0,0,0,.25)'; ctx.fillRect(-12, -10, 30, 30);
        ctx.fillStyle = '#a8743e'; ctx.fillRect(-15, -15, 30, 30); ctx.strokeRect(-15, -15, 30, 30);
        ctx.strokeStyle = '#6b4622'; ctx.lineWidth = 2.5; ctx.beginPath(); ctx.moveTo(-12, -12); ctx.lineTo(12, 12); ctx.moveTo(12, -12); ctx.lineTo(-12, 12); ctx.stroke();
        break;
      case 4:
        ctx.fillStyle = 'rgba(0,0,0,.25)'; ctx.beginPath(); ctx.roundRect(-38, -16, 84, 44, 10); ctx.fill();
        ctx.fillStyle = OUT; for (const [wx, wy] of [[-26, -24], [16, -24], [-26, 18], [16, 18]]) ctx.fillRect(wx, wy, 14, 6);
        ctx.fillStyle = '#a54a32'; ctx.beginPath(); ctx.roundRect(-42, -22, 84, 44, 10); ctx.fill(); ctx.lineWidth = 3.5; ctx.stroke();
        ctx.fillStyle = '#2f3e46'; ctx.beginPath(); ctx.roundRect(-14, -17, 34, 34, 5); ctx.fill(); ctx.lineWidth = 2.5; ctx.stroke();
        ctx.fillStyle = '#7fa7b5'; ctx.fillRect(14, -14, 5, 28);
        ctx.fillStyle = '#c96a4f'; ctx.fillRect(-36, -17, 18, 5);
        break;
      case 5:
        ctx.fillStyle = 'rgba(0,0,0,.25)'; circle(4, 6, 13);
        ctx.fillStyle = '#b5332a'; circle(0, 0, 13); ctx.stroke();
        ctx.strokeStyle = '#7a1f19'; ctx.lineWidth = 2.5; ctx.beginPath(); ctx.arc(0, 0, 8, 0, TAU); ctx.stroke();
        ctx.fillStyle = '#e0665c'; circle(-4, -4, 3);
        break;
    }
    ctx.restore();
  }
  ctx.save();
  ctx.lineWidth = 22; ctx.lineCap = 'butt'; ctx.lineJoin = 'miter'; ctx.strokeStyle = '#ffc83d'; ctx.setLineDash([36, 36]);
  ctx.strokeRect(-11, -11, W + 22, H + 22);
  ctx.strokeStyle = '#111'; ctx.lineDashOffset = 36; ctx.strokeRect(-11, -11, W + 22, H + 22);
  ctx.restore();
}

// ---------- 메인 루프 ----------
let lastT = performance.now();
function frame(now) {
  requestAnimationFrame(frame);
  const dt = Math.min(0.05, (now - lastT) / 1000); lastT = now; curDt = dt;
  ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
  if (!snaps.length || offset === null) { ctx.fillStyle = '#141815'; ctx.fillRect(0, 0, VW, VH); return; }

  const rt = now - offset - DELAY;
  let a = snaps[0], b = snaps[0];
  for (let i = snaps.length - 1; i >= 0; i--) if (snaps[i].st <= rt) { a = snaps[i]; b = snaps[i + 1] || snaps[i]; break; }
  const al = b === a ? 0 : clamp((rt - a.st) / (b.st - a.st), 0, 1);
  while (pending.length && pending[0].st <= rt) {
    const q = pending.shift();
    if (q.f) onFx(q.f);
    else if (q.s) onShot(...q.s);
    else popups.push({ x: q.h[0] + rnd(-8, 8), y: q.h[1] - 10, v: q.h[2], t: 0 });
  }
  if (pending.length > 1500) pending.splice(0, pending.length - 1500);
  const mpos = mb => { const p = a.pm.get(mb[0]); return p ? [lerp(p[3], mb[3], al), lerp(p[4], mb[4], al)] : [mb[3], mb[4]]; };

  // 카메라
  const meP = b.p.find(p => p.i === myId);
  let tx = b.me.x, ty = b.me.y;
  if (meP && meP.m[0] && meP.m[0][8]) [tx, ty] = mpos(meP.m[0]);
  cam.x = tx; cam.y = ty;
  const base = clamp(Math.sqrt(VW * VH) / 1050, 0.55, 1.25);
  const zt = base * clamp(1.1 - b.me.l * 0.008, 0.62, 1.1);
  cam.z += (zt - cam.z) * Math.min(1, dt * 2);
  shake *= Math.pow(0.02, dt);
  const sx = (Math.random() - 0.5) * shake, sy = (Math.random() - 0.5) * shake;
  const z = cam.z;
  ctx.setTransform(DPR * z, 0, 0, DPR * z, DPR * (VW / 2 - cam.x * z + sx), DPR * (VH / 2 - cam.y * z + sy));
  const hw = VW / 2 / z, hh = VH / 2 / z;
  const x0 = cam.x - hw, x1 = cam.x + hw, y0 = cam.y - hh, y1 = cam.y + hh;

  drawGround(x0, y0, x1, y1);
  for (let i = decals.length - 1; i >= 0; i--) {
    const d = decals[i]; d.t += dt;
    if (d.t > 14) { decals.splice(i, 1); continue; }
    if (d.x < x0 - 60 || d.x > x1 + 60 || d.y < y0 - 60 || d.y > y1 + 60) continue;
    ctx.globalAlpha = Math.min(1, (14 - d.t) / 3) * 0.7; ctx.fillStyle = d.c;
    ctx.beginPath(); ctx.ellipse(d.x, d.y, d.r, d.r * 0.7, d.a, 0, TAU); ctx.fill();
    if (!d.scorch) { circle(d.x + d.r * 0.9, d.y - d.r * 0.3, d.r * 0.25); circle(d.x - d.r * 0.7, d.y + d.r * 0.6, d.r * 0.2); }
  }
  ctx.globalAlpha = 1;

  // 포위 섬멸 하이라이트
  for (let i = loops.length - 1; i >= 0; i--) {
    const L = loops[i]; L.t += dt;
    if (L.t > 0.8) { loops.splice(i, 1); continue; }
    ctx.fillStyle = `rgba(125,255,176,${0.45 * (1 - L.t / 0.8)})`;
    ctx.beginPath(); L.poly.forEach(([x, y], j) => j ? ctx.lineTo(x, y) : ctx.moveTo(x, y)); ctx.closePath(); ctx.fill();
  }
  // 합체 빛기둥
  for (let i = beams.length - 1; i >= 0; i--) {
    const b = beams[i]; b.t += dt;
    if (b.t > b.l) { beams.splice(i, 1); continue; }
    const k = b.t / b.l, al2 = k < 0.2 ? k / 0.2 : 1 - (k - 0.2) / 0.8;
    const g = ctx.createLinearGradient(0, b.y - 400, 0, b.y);
    g.addColorStop(0, `rgba(${b.c},0)`); g.addColorStop(1, `rgba(${b.c},${0.75 * al2})`);
    ctx.fillStyle = g; ctx.fillRect(b.x - b.w / 2, b.y - 400, b.w, 410);
    ctx.fillStyle = `rgba(${b.c},${0.5 * al2})`; ctx.beginPath(); ctx.ellipse(b.x, b.y + 4, b.w * 0.8, b.w * 0.4, 0, 0, TAU); ctx.fill();
  }

  // 갇힌 생존자
  const tnow = now / 1000;
  for (const k of b.k) {
    const [id, ti, star, x, y, blink] = k;
    const T = TYPES[ti]; if (!T) continue;
    if (x < x0 - 60 || x > x1 + 60 || y < y0 - 200 || y > y1 + 60) continue;
    if (blink && Math.sin(now / 70) > 0.3) continue;
    const bob = Math.sin(tnow * 4 + id) * 2, rc = RAR_C[T.rar];
    if (T.rar === 3) {
      const g = ctx.createLinearGradient(x, y - 180, x, y);
      g.addColorStop(0, 'rgba(255,200,61,0)'); g.addColorStop(1, 'rgba(255,200,61,.5)');
      ctx.fillStyle = g; ctx.fillRect(x - 18, y - 180, 36, 180);
    }
    shadow(x, y, 17);
    ctx.strokeStyle = rc; ctx.lineWidth = 3; ctx.setLineDash([7, 6]); ctx.lineDashOffset = -tnow * 20;
    ctx.beginPath(); ctx.ellipse(x, y + 4, 28 + Math.sin(tnow * 5 + id) * 2, 19, 0, 0, TAU); ctx.stroke(); ctx.setLineDash([]);
    ART.sprite(ctx, T.key, x, y + bob, -Math.PI / 2 + Math.sin(tnow * 1.3 + id) * 0.8, 62);
    if (star > 1) txt('★'.repeat(star), x, y + 34, 13, '#ffc83d', 4);
    ctx.fillStyle = rc; ctx.strokeStyle = OUT; ctx.lineWidth = 2.5;
    ctx.beginPath(); ctx.arc(x + 18, y - 26 + bob, 9, 0, TAU); ctx.fill(); ctx.stroke();
    txt('!', x + 18, y - 21.5 + bob, 13, OUT, 0.01);
    if (T.rar >= 1) txt(T.name, x, y + (star > 1 ? 50 : 40), 12, rc, 3.5);
  }

  // 좀비
  for (const zb of b.z) {
    const p = a.zm.get(zb[0]);
    const x = p ? lerp(p[2], zb[2], al) : zb[2], y = p ? lerp(p[3], zb[3], al) : zb[3];
    if (x < x0 - 60 || x > x1 + 60 || y < y0 - 60 || y > y1 + 60) continue;
    drawZombieC(zb, x, y);
  }

  // 플레이어 행렬
  for (const p of b.p) {
    const pos = p.m.map(mpos);
    ctx.strokeStyle = p.c; ctx.globalAlpha = p.v ? 0.12 : 0.25; ctx.lineWidth = 18; ctx.lineJoin = ctx.lineCap = 'round';
    ctx.beginPath(); pos.forEach(([x, y], j) => j ? ctx.lineTo(x, y) : ctx.moveTo(x, y)); ctx.stroke();
    ctx.globalAlpha = 1;
    for (let j = p.m.length - 1; j >= 0; j--) {
      const [x, y] = pos[j];
      if (x < x0 - 60 || x > x1 + 60 || y < y0 - 60 || y > y1 + 60) continue;
      drawMember(p.m[j], x, y, p.c, p.v);
    }
    const hd = p.m[0];
    if (hd && hd[8]) txt(p.n, pos[0][0], pos[0][1] - 44, 15, p.i === myId ? '#fff' : p.c, 4.5);
  }

  // 총알
  const bdt = clamp((rt - b.st) / 1000, -0.08, 0.08);
  ctx.globalCompositeOperation = 'lighter'; ctx.lineCap = 'round';
  const rockets = [];
  for (const bl of b.b) {
    const x = bl[0] + bl[2] * bdt, y = bl[1] + bl[3] * bdt, key = TYPES[bl[4]] && TYPES[bl[4]].key;
    if (x < x0 - 40 || x > x1 + 40 || y < y0 - 40 || y > y1 + 40) continue;
    if (key === 'flamer') { if (Math.random() < 0.5) P({ k: 'flame', x, y, vx: bl[2] * 0.2, vy: bl[3] * 0.2, l: 0.28, r: rnd(7, 12) }); continue; }
    if (key === 'rocket') { rockets.push([x, y, bl[2], bl[3]]); if (Math.random() < 0.6) P({ k: 'smoke', x, y, vx: rnd(-10, 10), vy: rnd(-10, 10), l: 0.5, r: 6 }); ctx.fillStyle = '#ffb347'; circle(x - bl[2] * 0.02, y - bl[3] * 0.02, 7); continue; }
    const tl = key === 'sniper' ? 0.05 : 0.028;
    const c = key === 'sniper' ? '184,240,255' : key === 'medic' ? '255,158,192' : '255,220,120';
    ctx.strokeStyle = `rgba(${c},.35)`; ctx.lineWidth = 8;
    ctx.beginPath(); ctx.moveTo(x - bl[2] * tl, y - bl[3] * tl); ctx.lineTo(x, y); ctx.stroke();
    ctx.strokeStyle = '#fff8d8'; ctx.lineWidth = key === 'minigun' ? 2.4 : 3; ctx.stroke();
  }
  ctx.globalCompositeOperation = 'source-over';
  for (const [x, y, vx, vy] of rockets) {
    ctx.save(); ctx.translate(x, y); ctx.rotate(Math.atan2(vy, vx));
    ctx.fillStyle = '#6a3fb5'; ctx.strokeStyle = OUT; ctx.lineWidth = 2.5; ctx.beginPath(); ctx.roundRect(-10, -4.5, 20, 9, 4.5); ctx.fill(); ctx.stroke();
    ctx.restore();
  }

  // 파티클
  for (let i = particles.length - 1; i >= 0; i--) {
    const q = particles[i]; q.t += dt;
    if (q.t > q.l) { particles.splice(i, 1); continue; }
    const k = q.t / q.l;
    q.x += q.vx * dt; q.y += q.vy * dt;
    if (q.k === 'casing' || q.k === 'goo') {
      q.vz -= 600 * dt; q.z += q.vz * dt;
      if (q.z < 0) { q.z = 0; q.vz *= -0.35; q.vx *= 0.6; q.vy *= 0.6; }
    } else { const f = Math.pow(0.05, dt); q.vx *= f; q.vy *= f; }
    if (q.k === 'casing') {
      q.rot += q.vr * dt;
      ctx.save(); ctx.translate(q.x, q.y - q.z); ctx.rotate(q.rot); ctx.fillStyle = '#e8b13a'; ctx.strokeStyle = OUT; ctx.lineWidth = 1.2; ctx.fillRect(-3, -1.5, 6, 3); ctx.strokeRect(-3, -1.5, 6, 3); ctx.restore();
    } else if (q.k === 'goo') {
      ctx.fillStyle = q.c; ctx.strokeStyle = OUT; ctx.lineWidth = 1.5; ctx.beginPath(); ctx.arc(q.x, q.y - q.z, q.r, 0, TAU); ctx.fill(); ctx.stroke();
    } else if (q.k === 'poof') {
      ctx.globalAlpha = 1 - k; ctx.fillStyle = q.c; ctx.strokeStyle = OUT; ctx.lineWidth = 2.5;
      ctx.beginPath(); ctx.arc(q.x, q.y, q.r * (0.6 + k * 0.8), 0, TAU); ctx.fill(); ctx.stroke(); ctx.globalAlpha = 1;
    } else if (q.k === 'smoke') {
      ctx.globalAlpha = (1 - k) * 0.55; ctx.fillStyle = '#5b5b5b'; circle(q.x, q.y, q.r * (0.6 + k)); ctx.globalAlpha = 1;
    } else {
      ctx.globalCompositeOperation = 'lighter';
      const c = q.k === 'spark' ? '255,230,140' : q.k === 'fire' ? '255,140,40' : '255,120,30';
      ctx.globalAlpha = 1 - k; ctx.fillStyle = `rgb(${c})`; circle(q.x, q.y, q.r * (q.k === 'flame' ? 0.6 + k : 1 - k * 0.5));
      ctx.globalAlpha = 1; ctx.globalCompositeOperation = 'source-over';
    }
  }
  if (particles.length > 1500) particles.splice(0, particles.length - 1500);

  // 총구 화염
  for (let i = flashes.length - 1; i >= 0; i--) {
    const f = flashes[i]; f.t += dt;
    if (f.t > 0.06) { flashes.splice(i, 1); continue; }
    ctx.globalCompositeOperation = 'lighter';
    const g = ctx.createRadialGradient(f.x, f.y, 0, f.x, f.y, 40); g.addColorStop(0, 'rgba(255,220,120,.55)'); g.addColorStop(1, 'rgba(255,160,40,0)');
    ctx.fillStyle = g; ctx.fillRect(f.x - 40, f.y - 40, 80, 80);
    ctx.globalCompositeOperation = 'source-over';
    ART.sprite(ctx, 'flash', f.x, f.y, f.a + Math.random(), f.big ? 30 : 20);
  }
  if (flashes.length > 200) flashes.splice(0, flashes.length - 200);

  // 링
  for (let i = rings.length - 1; i >= 0; i--) {
    const r = rings[i]; r.t += dt;
    if (r.t > r.l) { rings.splice(i, 1); continue; }
    const k = r.t / r.l;
    ctx.globalAlpha = 1 - k; ctx.strokeStyle = r.c; ctx.lineWidth = (r.w || 6) * (1 - k) + 1;
    ctx.beginPath(); ctx.ellipse(r.x, r.y, r.r * Math.sqrt(k), r.r * Math.sqrt(k) * 0.75, 0, 0, TAU); ctx.stroke();
  }
  ctx.globalAlpha = 1;

  // 데미지 숫자
  for (let i = popups.length - 1; i >= 0; i--) {
    const q = popups[i]; q.t += dt;
    if (q.t > 0.75) { popups.splice(i, 1); continue; }
    const s = q.t < 0.1 ? 1.7 - q.t * 7 : 1;
    ctx.globalAlpha = Math.min(1, (0.75 - q.t) * 4);
    txt(q.v, q.x, q.y - q.t * 50, Math.round((q.v >= 40 ? 24 : 16) * s), q.v >= 40 ? '#ffc83d' : '#fff', 4);
  }
  ctx.globalAlpha = 1;
  if (popups.length > 120) popups.splice(0, popups.length - 120);
  if (++frameNo % 120 === 0) for (const [id, a2] of anim) if (frameNo - a2.seen > 60) anim.delete(id);
  ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
  ctx.fillStyle = vignette; ctx.fillRect(0, 0, VW, VH);
  drawMini(x0, y0, x1, y1);
  sendInput(now);
}

function drawMini(x0, y0, x1, y1) {
  const S = mini.width;
  mctx.clearRect(0, 0, S, S);
  mctx.strokeStyle = 'rgba(255,255,255,.5)'; mctx.lineWidth = 2;
  mctx.strokeRect((x0 / W) * S, (y0 / H) * S, ((x1 - x0) / W) * S, ((y1 - y0) / H) * S);
  const topId = lb[0] && lb[0][0];
  for (const [id, x, y, len, c] of mm) {
    const px = x / 1000 * S, py = y / 1000 * S, r = 3 + Math.min(9, len / 4);
    mctx.fillStyle = id === myId ? '#fff' : c;
    mctx.beginPath(); mctx.arc(px, py, r, 0, TAU); mctx.fill();
    if (id === myId) { mctx.strokeStyle = '#ffc83d'; mctx.lineWidth = 3; mctx.stroke(); }
    if (id === topId) { mctx.fillStyle = '#ffc83d'; mctx.font = '20px sans-serif'; mctx.textAlign = 'center'; mctx.fillText('👑', px, py - r - 2); }
  }
}

// ---------- 입력 ----------
let sentA = null, sentB = null, sentT = 0;
function sendInput(now) {
  if (!ws || ws.readyState !== 1 || now - sentT < 50) return;
  let ang;
  const kx = (keys.has('d') || keys.has('arrowright') ? 1 : 0) - (keys.has('a') || keys.has('arrowleft') ? 1 : 0);
  const ky = (keys.has('s') || keys.has('arrowdown') ? 1 : 0) - (keys.has('w') || keys.has('arrowup') ? 1 : 0);
  if (kx || ky) ang = Math.atan2(ky, kx);
  else if (touchAng !== null) ang = touchAng;
  else ang = Math.atan2(mouse.y - VH / 2, mouse.x - VW / 2);
  const boost = mouse.down || keys.has(' ') || btnBoost;
  if (ang === sentA && boost === sentB && now - sentT < 300) return;
  ws.send(JSON.stringify({ t: 'in', a: Math.round(ang * 1000) / 1000, b: boost }));
  sentA = ang; sentB = boost; sentT = now;
}
cv.addEventListener('mousemove', e => { mouse.x = e.clientX; mouse.y = e.clientY; });
cv.addEventListener('mousedown', () => { mouse.down = true; });
addEventListener('mouseup', () => { mouse.down = false; });
addEventListener('keydown', e => { if (document.activeElement && document.activeElement.tagName === 'INPUT') return; keys.add(e.key.toLowerCase()); if (e.key === ' ') e.preventDefault(); });
addEventListener('keyup', e => keys.delete(e.key.toLowerCase()));
addEventListener('blur', () => { keys.clear(); mouse.down = false; });
const onTouch = e => {
  for (const t of e.touches) {
    if (t.target === $('boostBtn')) continue;
    touchAng = Math.atan2(t.clientY - VH / 2, t.clientX - VW / 2);
    break;
  }
  e.preventDefault();
};
cv.addEventListener('touchstart', onTouch, { passive: false });
cv.addEventListener('touchmove', onTouch, { passive: false });
const bb = $('boostBtn');
bb.addEventListener('touchstart', e => { btnBoost = true; e.preventDefault(); }, { passive: false });
bb.addEventListener('touchend', e => { btnBoost = false; e.preventDefault(); }, { passive: false });

// ---------- 시작 / 재시작 ----------
const nameIn = $('name');
try { nameIn.value = localStorage.getItem('ll_name') || ''; } catch {}
function start() {
  try { localStorage.setItem('ll_name', nameIn.value.trim()); } catch {}
  try { actx = actx || new (window.AudioContext || window.webkitAudioContext)(); actx.resume(); } catch {}
  $('start').hidden = true;
  connect(nameIn.value.trim());
}
$('play').addEventListener('click', start);
nameIn.addEventListener('keydown', e => { if (e.key === 'Enter') start(); });
$('again').addEventListener('click', () => {
  $('dead').hidden = true; deadShown = false;
  if (ws && ws.readyState === 1) ws.send(JSON.stringify({ t: 'respawn' }));
});
nameIn.focus();
requestAnimationFrame(frame);
}

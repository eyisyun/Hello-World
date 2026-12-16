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
const zAng = new Map();
const RAR_C = ['#cfcfcf', '#4aa8ff', '#b06bff', '#ffc83d'];
const RAR_N = ['일반', '희귀', '영웅', '전설'];
const ZC = [['#6f9a4a', '#3c5a26'], ['#a6cc5e', '#5b7a2a'], ['#4b6a34', '#26391a']];
const ZR = [16, 13, 26];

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
{
  let s = 7;
  const r = () => ((s = (s * 16807) % 2147483647) / 2147483647);
  for (let i = 0; i < 1100; i++) decor.push({ k: (r() * 6) | 0, x: r() * 4000, y: r() * 4000, a: r() * TAU, s: 0.6 + r() * 0.9 });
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
function burst(x, y, n, colors, sp = 160, size = 3, life = 0.6) {
  for (let i = 0; i < n; i++) {
    const a = Math.random() * TAU, v = rnd(0.3, 1) * sp;
    particles.push({ x, y, vx: Math.cos(a) * v, vy: Math.sin(a) * v, t: 0, l: life * rnd(0.6, 1.2), c: colors[i % colors.length], r: size * rnd(0.6, 1.4) });
  }
}
function near(x, y, r) { return (x - cam.x) ** 2 + (y - cam.y) ** 2 < r * r; }
function onFx(f) {
  const [k, x, y] = f;
  if (k === 0) {
    burst(x, y, 9, ['#7fbf4d', '#4a6b2a', '#8b1a1a'], 140, 3);
    decals.push({ x, y, r: rnd(10, 18) * (f[3] === 2 ? 1.8 : 1), a: Math.random() * TAU, c: 'rgba(60,90,30,.5)' });
  } else if (k === 1) {
    burst(x, y, 14, ['#ff3b3b', '#8b0000', '#ffd0b0'], 180, 3);
    decals.push({ x, y, r: rnd(12, 18), a: Math.random() * TAU, c: 'rgba(120,10,10,.55)' });
  } else if (k === 2) {
    rings.push({ x, y, t: 0, l: 0.4, r: 130, c: '#ffb347' });
    burst(x, y, 22, ['#ffdd55', '#ff7a1a', '#ff3d00', '#555'], 300, 4, 0.5);
    if (near(x, y, 600)) { shake = Math.max(shake, 7); sfx.boom(); }
  } else if (k === 3) {
    loops.push({ poly: f[3], t: 0 });
    rings.push({ x, y, t: 0, l: 0.6, r: 220, c: '#7dffb0' });
  } else if (k === 4) {
    rings.push({ x, y, t: 0, l: 0.5, r: 80, c: '#ffc83d' });
    burst(x, y, 18, ['#fff3b0', '#ffc83d'], 220, 3);
  } else if (k === 5) {
    rings.push({ x, y, t: 0, l: 0.7, r: 260, c: '#ffffff' });
    burst(x, y, 40, ['#ff4d4d', '#ffc83d', '#ffffff', '#8b0000'], 380, 4, 0.9);
    if (near(x, y, 900)) shake = Math.max(shake, 10);
  }
  if (decals.length > 260) decals.splice(0, decals.length - 260);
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

// ---------- 그리기 ----------
function circle(x, y, r) { ctx.beginPath(); ctx.arc(x, y, r, 0, TAU); ctx.fill(); }
function drawGun(key) {
  const g = (c, x, y, w, h) => { ctx.fillStyle = c; ctx.fillRect(x, y, w, h); };
  switch (key) {
    case 'pistol': case 'medic': g('#222', 6, -2, 11, 4); break;
    case 'rifle': g('#5a3b1c', 4, -2.5, 10, 5); g('#222', 12, -1.5, 14, 3); break;
    case 'shotgun': g('#111', 5, -3, 18, 6); g('#6b4a2a', 5, -3, 6, 6); break;
    case 'sniper': g('#1d2a1d', 4, -2, 30, 4); g('#000', 12, -4.5, 8, 3); break;
    case 'flamer': g('#c81e1e', -2, -5, 10, 10); g('#333', 8, -2.5, 14, 5); g('#ff9a1a', 21, -2, 3, 4); break;
    case 'minigun': g('#222', 4, -5, 22, 10); g('#555', 24, -4, 6, 2); g('#555', 24, -1, 6, 2); g('#555', 24, 2, 6, 2); break;
    case 'rocket': g('#4a2a7a', -6, -4.5, 34, 9); g('#c9a2ff', 26, -4.5, 3, 9); break;
  }
}
function drawChar(x, y, ti, star, ang, team, o) {
  const T = TYPES[ti];
  if (!T) return;
  ctx.save();
  ctx.translate(x, y);
  const s = o.leader ? 1.3 : 1;
  ctx.scale(s, s);
  if (o.ghost) ctx.globalAlpha = 0.35 + 0.25 * Math.sin(performance.now() / 80);
  ctx.fillStyle = 'rgba(0,0,0,.35)'; ctx.beginPath(); ctx.ellipse(2, 6, 13, 8, 0, 0, TAU); ctx.fill();
  if (T.rar === 3 && !o.pickup) {
    ctx.fillStyle = 'rgba(255,200,61,.22)'; circle(0, 0, 19 + Math.sin(performance.now() / 150) * 2);
  }
  ctx.save(); ctx.rotate(ang); drawGun(T.key); ctx.restore();
  ctx.fillStyle = T.color; circle(0, 0, 12);
  ctx.lineWidth = o.leader ? 3.5 : 3; ctx.strokeStyle = team; ctx.stroke();
  ctx.save(); ctx.rotate(ang);
  ctx.fillStyle = '#f0c8a0'; circle(9, 4.5, 3.2); circle(13, -1.5, 3.2);
  circle(0, 0, 6.8);
  ctx.fillStyle = T.hat; ctx.beginPath(); ctx.arc(-0.5, 0, 7.2, Math.PI * 0.42, Math.PI * 1.58); ctx.fill();
  if (T.key === 'medic') { ctx.fillStyle = '#fff'; ctx.fillRect(-5, -1, 4, 2); ctx.fillRect(-4, -2, 2, 4); }
  ctx.restore();
  if (o.leader) {
    ctx.fillStyle = '#ffc83d';
    ctx.beginPath(); ctx.moveTo(-6, -15); ctx.lineTo(-6, -20); ctx.lineTo(-3, -17); ctx.lineTo(0, -21); ctx.lineTo(3, -17); ctx.lineTo(6, -20); ctx.lineTo(6, -15); ctx.closePath(); ctx.fill();
  }
  if (o.hit) { ctx.fillStyle = 'rgba(255,255,255,.7)'; circle(0, 0, 12.5); }
  ctx.restore();
  if (star > 1) {
    ctx.font = '900 10px "Noto Sans KR",sans-serif'; ctx.textAlign = 'center';
    ctx.lineWidth = 3; ctx.strokeStyle = '#000'; ctx.strokeText('★'.repeat(star), x, y + 25 * s);
    ctx.fillStyle = '#ffc83d'; ctx.fillText('★'.repeat(star), x, y + 25 * s);
  }
  if (o.hp != null && o.hp < 100) {
    ctx.fillStyle = 'rgba(0,0,0,.6)'; ctx.fillRect(x - 13, y - 21 * s, 26, 4);
    ctx.fillStyle = o.hp > 50 ? '#5ee06e' : o.hp > 25 ? '#ffc83d' : '#ff4d4d';
    ctx.fillRect(x - 13, y - 21 * s, 26 * o.hp / 100, 4);
  }
}
function drawZombie(x, y, k, a) {
  const r = ZR[k], [c1, c2] = ZC[k];
  ctx.save(); ctx.translate(x, y);
  ctx.fillStyle = 'rgba(0,0,0,.3)'; ctx.beginPath(); ctx.ellipse(2, r * 0.45, r, r * 0.6, 0, 0, TAU); ctx.fill();
  ctx.rotate(a);
  const wob = Math.sin(performance.now() / 120 + x) * 2;
  ctx.fillStyle = c2;
  ctx.fillRect(r * 0.2, -r * 0.75 + wob, r * 1.0, r * 0.32);
  ctx.fillRect(r * 0.2, r * 0.43 - wob, r * 1.0, r * 0.32);
  ctx.fillStyle = c1; circle(0, 0, r);
  ctx.lineWidth = 2; ctx.strokeStyle = c2; ctx.stroke();
  ctx.fillStyle = c2; circle(-r * 0.1, 0, r * 0.55);
  ctx.fillStyle = '#ff2a2a'; circle(r * 0.35, -r * 0.22, r * 0.13 + 0.8); circle(r * 0.35, r * 0.22, r * 0.13 + 0.8);
  ctx.restore();
}
function drawGround(x0, y0, x1, y1) {
  ctx.fillStyle = '#0b0d0b'; ctx.fillRect(x0, y0, x1 - x0, y1 - y0);
  ctx.fillStyle = '#272c25'; ctx.fillRect(0, 0, W, H);
  ctx.strokeStyle = 'rgba(255,255,255,.04)'; ctx.lineWidth = 2;
  ctx.beginPath();
  for (let x = Math.max(0, Math.floor(x0 / 200) * 200); x <= Math.min(W, x1); x += 200) { ctx.moveTo(x, Math.max(0, y0)); ctx.lineTo(x, Math.min(H, y1)); }
  for (let y = Math.max(0, Math.floor(y0 / 200) * 200); y <= Math.min(H, y1); y += 200) { ctx.moveTo(Math.max(0, x0), y); ctx.lineTo(Math.min(W, x1), y); }
  ctx.stroke();
  for (const d of decor) {
    if (d.x < x0 - 80 || d.x > x1 + 80 || d.y < y0 - 80 || d.y > y1 + 80) continue;
    ctx.save(); ctx.translate(d.x, d.y); ctx.rotate(d.a); ctx.scale(d.s, d.s);
    switch (d.k) {
      case 0: ctx.strokeStyle = 'rgba(0,0,0,.35)'; ctx.lineWidth = 2; ctx.beginPath(); ctx.moveTo(-30, 0); ctx.lineTo(-8, 6); ctx.lineTo(6, -4); ctx.lineTo(30, 3); ctx.stroke(); break;
      case 1: ctx.fillStyle = 'rgba(0,0,0,.22)'; ctx.beginPath(); ctx.ellipse(0, 0, 40, 22, 0, 0, TAU); ctx.fill(); break;
      case 2: ctx.strokeStyle = 'rgba(110,150,70,.5)'; ctx.lineWidth = 2; ctx.beginPath(); for (let i = -2; i <= 2; i++) { ctx.moveTo(i * 4, 6); ctx.lineTo(i * 6, -8); } ctx.stroke(); break;
      case 3: ctx.fillStyle = 'rgba(120,85,45,.55)'; ctx.fillRect(-14, -14, 28, 28); ctx.strokeStyle = 'rgba(60,40,20,.6)'; ctx.lineWidth = 2; ctx.strokeRect(-14, -14, 28, 28); ctx.beginPath(); ctx.moveTo(-14, -14); ctx.lineTo(14, 14); ctx.moveTo(14, -14); ctx.lineTo(-14, 14); ctx.stroke(); break;
      case 4: ctx.fillStyle = 'rgba(110,50,35,.55)'; ctx.beginPath(); ctx.roundRect(-40, -20, 80, 40, 10); ctx.fill(); ctx.fillStyle = 'rgba(20,30,35,.6)'; ctx.fillRect(-12, -16, 22, 32); break;
      case 5: ctx.fillStyle = 'rgba(100,15,15,.3)'; circle(0, 0, 14); circle(14, 6, 6); circle(-10, 10, 5); break;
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
  const dt = Math.min(0.05, (now - lastT) / 1000); lastT = now;
  ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
  if (!snaps.length || offset === null) { ctx.fillStyle = '#141815'; ctx.fillRect(0, 0, VW, VH); return; }

  const rt = now - offset - DELAY;
  let a = snaps[0], b = snaps[0];
  for (let i = snaps.length - 1; i >= 0; i--) if (snaps[i].st <= rt) { a = snaps[i]; b = snaps[i + 1] || snaps[i]; break; }
  const al = b === a ? 0 : clamp((rt - a.st) / (b.st - a.st), 0, 1);
  while (pending.length && pending[0].st <= rt) {
    const q = pending.shift();
    if (q.f) onFx(q.f);
    else popups.push({ x: q.h[0] + rnd(-8, 8), y: q.h[1] - 10, v: q.h[2], t: 0 });
  }
  if (pending.length > 400) pending.splice(0, pending.length - 400);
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
  for (const d of decals) { ctx.fillStyle = d.c; ctx.beginPath(); ctx.ellipse(d.x, d.y, d.r, d.r * 0.7, d.a, 0, TAU); ctx.fill(); }

  // 포위 섬멸 하이라이트
  for (let i = loops.length - 1; i >= 0; i--) {
    const L = loops[i]; L.t += dt;
    if (L.t > 0.8) { loops.splice(i, 1); continue; }
    ctx.fillStyle = `rgba(125,255,176,${0.45 * (1 - L.t / 0.8)})`;
    ctx.beginPath(); L.poly.forEach(([x, y], j) => j ? ctx.lineTo(x, y) : ctx.moveTo(x, y)); ctx.closePath(); ctx.fill();
  }

  // 갇힌 생존자
  const tnow = now / 1000;
  for (const k of b.k) {
    const [id, ti, star, x, y, blink] = k;
    const T = TYPES[ti]; if (!T) continue;
    if (blink && Math.sin(now / 70) > 0.3) continue;
    const bob = Math.sin(tnow * 4 + id) * 2;
    if (T.rar === 3) {
      const g = ctx.createLinearGradient(x, y - 160, x, y);
      g.addColorStop(0, 'rgba(255,200,61,0)'); g.addColorStop(1, 'rgba(255,200,61,.45)');
      ctx.fillStyle = g; ctx.fillRect(x - 14, y - 160, 28, 160);
    }
    ctx.strokeStyle = RAR_C[T.rar]; ctx.lineWidth = 2.5; ctx.setLineDash([6, 5]); ctx.lineDashOffset = -tnow * 20;
    ctx.beginPath(); ctx.arc(x, y, 22 + Math.sin(tnow * 5 + id) * 2, 0, TAU); ctx.stroke(); ctx.setLineDash([]);
    drawChar(x, y + bob, ti, star, Math.sin(tnow + id) * 2, RAR_C[T.rar], { pickup: true });
    ctx.fillStyle = RAR_C[T.rar]; circle(x + 14, y - 22 + bob, 7);
    ctx.fillStyle = '#111'; ctx.font = '900 11px "Noto Sans KR",sans-serif'; ctx.textAlign = 'center'; ctx.fillText('!', x + 14, y - 18 + bob);
    if (T.rar >= 1) {
      ctx.font = '700 11px "Noto Sans KR",sans-serif'; ctx.lineWidth = 3; ctx.strokeStyle = '#000';
      ctx.strokeText(T.name, x, y + 36); ctx.fillStyle = RAR_C[T.rar]; ctx.fillText(T.name, x, y + 36);
    }
  }

  // 좀비
  for (const zb of b.z) {
    const p = a.zm.get(zb[0]);
    const x = p ? lerp(p[2], zb[2], al) : zb[2], y = p ? lerp(p[3], zb[3], al) : zb[3];
    if (p && (zb[2] !== p[2] || zb[3] !== p[3])) zAng.set(zb[0], Math.atan2(zb[3] - p[3], zb[2] - p[2]));
    if (x < x0 - 40 || x > x1 + 40 || y < y0 - 40 || y > y1 + 40) continue;
    drawZombie(x, y, zb[1], zAng.get(zb[0]) || 0);
  }
  if (zAng.size > 3000) zAng.clear();

  // 플레이어 행렬
  for (const p of b.p) {
    const pos = p.m.map(mpos);
    ctx.strokeStyle = p.c; ctx.globalAlpha = p.v ? 0.12 : 0.28; ctx.lineWidth = 18; ctx.lineJoin = ctx.lineCap = 'round';
    ctx.beginPath(); pos.forEach(([x, y], j) => j ? ctx.lineTo(x, y) : ctx.moveTo(x, y)); ctx.stroke();
    ctx.globalAlpha = 1;
    for (let j = p.m.length - 1; j >= 0; j--) {
      const mb = p.m[j], [x, y] = pos[j];
      if (x < x0 - 40 || x > x1 + 40 || y < y0 - 40 || y > y1 + 40) continue;
      drawChar(x, y, mb[1], mb[2], mb[6] / 100, p.c, { leader: mb[8], hit: mb[7], hp: mb[5], ghost: p.v });
    }
    const hd = p.m[0];
    if (hd && hd[8]) {
      const [x, y] = pos[0];
      ctx.font = '900 14px "Noto Sans KR",sans-serif'; ctx.textAlign = 'center';
      ctx.lineWidth = 4; ctx.strokeStyle = 'rgba(0,0,0,.8)'; ctx.strokeText(p.n, x, y - 34);
      ctx.fillStyle = p.i === myId ? '#fff' : p.c; ctx.fillText(p.n, x, y - 34);
    }
  }

  // 총알
  const bdt = clamp((rt - b.st) / 1000, -0.08, 0.08);
  ctx.globalCompositeOperation = 'lighter';
  for (const bl of b.b) {
    const x = bl[0] + bl[2] * bdt, y = bl[1] + bl[3] * bdt, key = TYPES[bl[4]] && TYPES[bl[4]].key;
    if (key === 'flamer') { ctx.fillStyle = 'rgba(255,120,20,.45)'; circle(x, y, rnd(6, 11)); ctx.fillStyle = 'rgba(255,230,120,.5)'; circle(x, y, 4); continue; }
    if (key === 'rocket') { ctx.fillStyle = '#e0c2ff'; circle(x, y, 5); ctx.fillStyle = 'rgba(255,160,60,.6)'; circle(x - bl[2] * 0.02, y - bl[3] * 0.02, 6); continue; }
    const tl = key === 'sniper' ? 0.045 : 0.022;
    ctx.strokeStyle = key === 'sniper' ? '#b8f0ff' : key === 'medic' ? '#ff9ec0' : key === 'shotgun' ? '#ffd27a' : '#fff1a8';
    ctx.lineWidth = key === 'minigun' ? 2 : 2.6;
    ctx.beginPath(); ctx.moveTo(x - bl[2] * tl, y - bl[3] * tl); ctx.lineTo(x, y); ctx.stroke();
  }

  // 파티클 / 링
  for (let i = particles.length - 1; i >= 0; i--) {
    const q = particles[i]; q.t += dt;
    if (q.t > q.l) { particles.splice(i, 1); continue; }
    q.x += q.vx * dt; q.y += q.vy * dt; q.vx *= 0.9; q.vy *= 0.9;
    ctx.globalAlpha = 1 - q.t / q.l; ctx.fillStyle = q.c; circle(q.x, q.y, q.r);
  }
  ctx.globalAlpha = 1;
  for (let i = rings.length - 1; i >= 0; i--) {
    const r = rings[i]; r.t += dt;
    if (r.t > r.l) { rings.splice(i, 1); continue; }
    const k = r.t / r.l;
    ctx.globalAlpha = 1 - k; ctx.strokeStyle = r.c; ctx.lineWidth = 6 * (1 - k) + 1;
    ctx.beginPath(); ctx.arc(r.x, r.y, r.r * Math.sqrt(k), 0, TAU); ctx.stroke();
  }
  ctx.globalAlpha = 1;
  ctx.globalCompositeOperation = 'source-over';
  if (particles.length > 1500) particles.splice(0, particles.length - 1500);

  // 데미지 숫자
  ctx.textAlign = 'center';
  for (let i = popups.length - 1; i >= 0; i--) {
    const q = popups[i]; q.t += dt;
    if (q.t > 0.7) { popups.splice(i, 1); continue; }
    const big = q.v >= 40, sc = q.t < 0.08 ? 1.6 - q.t * 7 : 1;
    ctx.globalAlpha = 1 - q.t / 0.7;
    ctx.font = `900 ${Math.round((big ? 22 : 14) * sc)}px "Noto Sans KR",sans-serif`;
    ctx.lineWidth = 3; ctx.strokeStyle = '#000'; ctx.strokeText(q.v, q.x, q.y - q.t * 50);
    ctx.fillStyle = big ? '#ffc83d' : '#fff'; ctx.fillText(q.v, q.x, q.y - q.t * 50);
  }
  ctx.globalAlpha = 1;
  if (popups.length > 120) popups.splice(0, popups.length - 120);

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

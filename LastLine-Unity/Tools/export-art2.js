// Art pass 2: detailed top-down cartoon sprites (gradient shading, rim light, texture) and city props.
// Usage: node Tools/export-art2.js   (from LastLine-Unity; needs Playwright)
'use strict';
const fs = require('fs');
const path = require('path');
const { chromium } = require('playwright');
const OUT_DIR = path.join(__dirname, '..', 'Assets', 'Art', 'Sprites2');
const O = '#1c1614';
let gid = 0;
const id = p => `${p}${++gid}`;

// ---------- shared shading helpers ----------
const lin = (i, a, b, x1 = 0, y1 = 0, x2 = 1, y2 = 1) => `<linearGradient id="${i}" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}"><stop offset="0" stop-color="${a}"/><stop offset="1" stop-color="${b}"/></linearGradient>`;
const rad = (i, a, b, cx = .35, cy = .3) => `<radialGradient id="${i}" cx="${cx}" cy="${cy}" r=".85"><stop offset="0" stop-color="${a}"/><stop offset="1" stop-color="${b}"/></radialGradient>`;
function tone(hex, k) {
  const n = parseInt(hex.slice(1), 16); let r = n >> 16, g = (n >> 8) & 255, b = n & 255;
  const f = v => Math.max(0, Math.min(255, Math.round(k > 0 ? v + (255 - v) * k : v * (1 + k))));
  return '#' + [f(r), f(g), f(b)].map(v => v.toString(16).padStart(2, '0')).join('');
}
// later attributes win: lets helpers append overrides like `${S3} stroke-width="2"` and stay valid XML
const dedupe = str => str.replace(/<([a-zA-Z]+)((?:\s+[\w:-]+="[^"]*")*)\s*(\/?)>/g, (m, tag, attrs, close) => {
  const map = new Map();
  for (const a of attrs.matchAll(/([\w:-]+)="([^"]*)"/g)) { map.delete(a[1]); map.set(a[1], a[2]); }
  return `<${tag}${[...map].map(([k, v]) => ` ${k}="${v}"`).join('')}${close ? '/' : ''}>`;
});
const svg = (vb, defs, body) => dedupe(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="${vb}"><defs>${defs}</defs>${body}</svg>`);

// ---------- survivors (top-down, facing +x, 100x100) ----------
const LOOK = {
  pistol:  { j: '#8e9a6a', skin: '#f2c9a5', hair: '#4a3120', head: 'cap',    capc: '#c4452f', pack: 'satchel', gun: 'pistol' },
  rifle:   { j: '#8a6a44', skin: '#e8b88a', hair: '#2a1d14', head: 'beanie', capc: '#ff7a1a', pack: 'rucksack', gun: 'rifle' },
  shotgun: { j: '#2f5aa8', skin: '#f5d6b5', hair: '#1f1a22', head: 'police', capc: '#1b2a4a', pack: 'vest', gun: 'shotgun' },
  sniper:  { j: '#5a7a3e', skin: '#9a6644', hair: '#231a16', head: 'boonie', capc: '#4f6b35', pack: 'ghillie', gun: 'sniper' },
  flamer:  { j: '#d98a2b', skin: '#f1cfa8', hair: '#1c1a1f', head: 'fire',   capc: '#d42a20', pack: 'tank', gun: 'flamer' },
  medic:   { j: '#eef0f2', skin: '#f8d8c4', hair: '#b8552e', head: 'pony',   capc: '#e2264d', pack: 'medpack', gun: 'pistol' },
  minigun: { j: '#2f3b2c', skin: '#8a5a3c', hair: '#1d1614', head: 'helmet', capc: '#3a4a36', pack: 'ammo', gun: 'minigun' },
  rocket:  { j: '#3a3550', skin: '#c99068', hair: '#2a1f1a', head: 'helmet', capc: '#5b4a8a', pack: 'rockets', gun: 'rocket' },
};

function gunSVG(kind, G) {
  const metal = `url(#${G.metal})`, wood = `url(#${G.wood})`;
  const b = (x, y, w, h, f, r = 1.5) => `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}" fill="${f}" stroke="${O}" stroke-width="2.4"/>`;
  const shine = (x, y, w) => `<rect x="${x}" y="${y}" width="${w}" height="1.3" rx=".6" fill="#ffffff" opacity=".35"/>`;
  switch (kind) {
    case 'pistol': return b(60, 47, 20, 6, metal) + shine(62, 48, 14);
    case 'rifle': return b(52, 47.5, 36, 5, metal) + b(48, 46, 15, 8, wood) + b(66, 52, 4, 6, metal, 1) + shine(55, 48.4, 30) + b(70, 45, 9, 3, '#1a1a1a', 1);
    case 'shotgun': return b(52, 46.5, 34, 7, metal) + b(52, 46.5, 11, 7, wood) + b(70, 53, 12, 3.5, wood, 1) + shine(64, 47.5, 20);
    case 'sniper': return b(50, 47.5, 46, 5, '#2a3a26') + b(60, 41, 16, 5, '#121212', 2) + `<circle cx="76" cy="43.5" r="2.4" fill="#5ab0ff" stroke="${O}" stroke-width="1.4"/>` + b(46, 46, 14, 8, '#4f6b35') + shine(62, 48.4, 30);
    case 'flamer': return b(56, 44, 26, 12, metal, 3) + b(80, 46, 9, 8, '#ff9a1a', 1.5) + `<path d="M58 56 Q46 70 30 62" fill="none" stroke="${O}" stroke-width="6"/><path d="M58 56 Q46 70 30 62" fill="none" stroke="#555" stroke-width="3"/>` + shine(59, 45.5, 18);
    case 'minigun': return b(50, 40, 28, 20, metal, 5) + [43, 48, 53].map(y => b(76, y - 1.8, 18, 3.8, '#9a9a9a', 1)).join('') + b(92, 39.5, 4, 21, '#555', 1) + `<path d="M54 60 Q46 74 32 70" fill="none" stroke="#d9a520" stroke-width="4" stroke-dasharray="2.6 1.6"/>` + shine(53, 42, 20);
    case 'rocket': return b(26, 22, 66, 13, '#6a5a9a', 5) + b(84, 22, 10, 13, '#c9a2ff', 3) + `<rect x="34" y="25" width="24" height="3" rx="1.5" fill="#a08ad8"/>` + b(56, 35, 5, 8, '#333', 1);
  }
}

function packSVG(kind, c) {
  const s = `stroke="${O}" stroke-width="3"`;
  switch (kind) {
    case 'satchel': return `<rect x="22" y="55" width="16" height="16" rx="4" fill="#7a5a3a" ${s}/><path d="M28 30 L46 70" stroke="#5a3f28" stroke-width="3"/>`;
    case 'rucksack': return `<rect x="16" y="36" width="20" height="28" rx="7" fill="#556b3a" ${s}/><rect x="13" y="42" width="7" height="16" rx="3" fill="#465a30" stroke="${O}" stroke-width="2"/><rect x="21" y="40" width="10" height="5" rx="2" fill="#3e4f2a"/>`;
    case 'vest': return '';
    case 'ghillie': return [[20, 30], [16, 44], [18, 58], [26, 70], [26, 26], [32, 74]].map(([x, y]) => `<circle cx="${x}" cy="${y}" r="6" fill="#4f6b35" stroke="${O}" stroke-width="2.2"/>`).join('') + [[24, 36], [20, 52], [28, 64]].map(([x, y]) => `<path d="M${x} ${y} q-6 4 -10 0" stroke="#7da35a" stroke-width="2.5" fill="none"/>`).join('');
    case 'tank': return `<rect x="12" y="32" width="18" height="36" rx="8" fill="url(#tank)" ${s}/><rect x="15" y="36" width="5" height="26" rx="2.5" fill="#ff8f84" opacity=".8"/><rect x="12" y="46" width="18" height="4" fill="#f6f05a" stroke="${O}" stroke-width="1.6"/>`;
    case 'medpack': return `<rect x="16" y="37" width="20" height="26" rx="6" fill="#f4f4f4" ${s}/><rect x="23" y="42" width="6" height="16" fill="#e2264d"/><rect x="18" y="47" width="16" height="6" fill="#e2264d"/>`;
    case 'ammo': return `<rect x="15" y="34" width="22" height="32" rx="5" fill="#3a4a36" ${s}/><rect x="18" y="38" width="16" height="10" rx="2" fill="#2a3428"/><rect x="18" y="52" width="16" height="10" rx="2" fill="#2a3428"/>`;
    case 'rockets': return [36, 50, 64].map(y => `<rect x="10" y="${y - 5}" width="26" height="10" rx="5" fill="#6a5a9a" ${s}/><path d="M36 ${y - 4} L42 ${y} L36 ${y + 4}Z" fill="#c9a2ff" stroke="${O}" stroke-width="2"/>`).join('');
  }
}

function headSVG(kind, c, G) {
  const s = `stroke="${O}" stroke-width="3"`;
  const hair = `url(#${G.hair})`, cap = `url(#${G.cap})`;
  let back = '', top = '';
  switch (kind) {
    case 'cap': top = `<path d="M53 37 A13 13 0 0 0 53 63 A10 13 0 0 1 53 37Z" fill="${hair}"/><path d="M41 38 A13 13 0 0 1 56 37 Q50 50 56 63 A13 13 0 0 1 41 62 Q36 50 41 38Z" fill="${cap}" ${s}/><path d="M56 40 Q66 50 56 60" fill="none" ${s} stroke-width="5"/><path d="M56 40 Q66 50 56 60" fill="none" stroke="${tone(c.capc, -.25)}" stroke-width="2.4"/>`; break;
    case 'beanie': top = `<path d="M42 38 A13 13 0 0 1 58 39 Q52 50 58 61 A13 13 0 0 1 42 62 Q36 50 42 38Z" fill="${cap}" ${s}/>` + [41, 45, 49].map(x => `<path d="M${x} 39 Q${x - 4} 50 ${x} 61" stroke="${tone(c.capc, -.25)}" stroke-width="1.6" fill="none"/>`).join('') + `<circle cx="38" cy="50" r="4" fill="${tone(c.capc, .3)}" ${s} stroke-width="2"/>`; break;
    case 'police': top = `<circle cx="48" cy="50" r="14.5" fill="${cap}" ${s}/><path d="M58 39 Q68 50 58 61" fill="none" stroke="${O}" stroke-width="6"/><path d="M58 39 Q68 50 58 61" fill="none" stroke="#0e1626" stroke-width="3"/><path d="M49 46 l3 4 -3 4 -3 -4Z" fill="#ffd23f" stroke="${O}" stroke-width="1.2"/>`; break;
    case 'boonie': top = `<circle cx="48" cy="50" r="18" fill="${tone(c.capc, -.15)}" ${s}/><circle cx="48" cy="50" r="12" fill="${cap}" ${s} stroke-width="2.4"/><path d="M32 46 q4 -3 8 0 M60 58 q4 -3 8 0" stroke="#7da35a" stroke-width="2.4" fill="none"/>`; break;
    case 'fire': top = `<circle cx="47" cy="50" r="18.5" fill="${tone(c.capc, -.2)}" ${s}/><circle cx="48" cy="50" r="13.5" fill="${cap}" ${s} stroke-width="2.6"/><rect x="36" y="48" width="24" height="4" rx="2" fill="#ffd23f" stroke="${O}" stroke-width="1.6"/>`; break;
    case 'pony': back = `<path d="M38 46 Q24 44 20 52 Q26 56 38 54Z" fill="${hair}" ${s}/><circle cx="37" cy="50" r="3" fill="#29b6f6" stroke="${O}" stroke-width="1.6"/>`; top = `<path d="M42 38 A13 13 0 0 1 58 39 Q52 50 58 61 A13 13 0 0 1 42 62 Q36 50 42 38Z" fill="${hair}" ${s}/><path d="M44 40 Q49 50 44 60" stroke="${tone('#b8552e', .3)}" stroke-width="2" fill="none"/>`; break;
    case 'helmet': top = `<circle cx="48" cy="50" r="15.5" fill="${cap}" ${s}/><path d="M40 44 Q46 38 54 40" stroke="#ffffff" stroke-width="2.4" opacity=".35" fill="none" stroke-linecap="round"/><path d="M58 40 Q64 50 58 60" stroke="${O}" stroke-width="4" fill="none"/><rect x="36" y="47" width="8" height="6" rx="1.5" fill="#1a1a1a" stroke="${O}" stroke-width="1.4"/><circle cx="40" cy="50" r="1.4" fill="#7dff9a"/>`; break;
  }
  return back + `<circle cx="51" cy="50" r="13" fill="url(#${G.skin})" ${s}/><circle cx="63.5" cy="50" r="2.4" fill="${c.skin}" stroke="${O}" stroke-width="1.8"/>` + top;
}

function survivor(key) {
  const c = LOOK[key];
  const G = { body: id('b'), skin: id('s'), hair: id('h'), cap: id('c'), metal: id('m'), wood: id('w') };
  const defs = lin(G.body, tone(c.j, .28), tone(c.j, -.32), 0, 0, .7, 1) + rad(G.skin, tone(c.skin, .25), tone(c.skin, -.22)) +
    rad(G.hair, tone(c.hair, .3), tone(c.hair, -.3)) + rad(G.cap, tone(c.capc, .35), tone(c.capc, -.3)) +
    lin(G.metal, '#5a5d63', '#1f2024', 0, 0, 0, 1) + lin(G.wood, '#b07a42', '#6a4524', 0, 0, 0, 1) + lin('tank', '#ff5b4e', '#a81812', 0, 0, 1, 0);
  const s = `stroke="${O}" stroke-width="3.2"`;
  const arm = (d, w) => `<path d="${d}" fill="none" stroke="${O}" stroke-width="${w + 5}" stroke-linecap="round"/><path d="${d}" fill="none" stroke="url(#${G.body})" stroke-width="${w}" stroke-linecap="round"/>`;
  let body = packSVG(c.pack, c);
  body += arm('M44 30 Q60 32 64 46', 7) + arm('M44 70 Q58 66 62 54', 7);
  body += gunSVG(c.gun, G);
  body += `<circle cx="65" cy="47" r="4.4" fill="${c.skin}" stroke="${O}" stroke-width="2.4"/><circle cx="63" cy="54" r="4.4" fill="${c.skin}" stroke="${O}" stroke-width="2.4"/>`;
  body += `<ellipse cx="44" cy="50" rx="16" ry="23" fill="url(#${G.body})" ${s}/>`;
  body += `<path d="M36 31 Q30 50 36 69" stroke="#ffffff" stroke-width="2" opacity=".22" fill="none" stroke-linecap="round"/>`; // rim light
  // per-job torso details
  if (key === 'shotgun') body += `<path d="M34 34 L54 34 L56 66 L32 66Z" fill="#1d2b4a" stroke="${O}" stroke-width="2"/><rect x="37" y="46" width="14" height="8" rx="1" fill="#ffd23f" opacity=".9"/>`;
  if (key === 'minigun' || key === 'rocket') body += `<path d="M30 40 L58 40 M30 60 L58 60" stroke="${O}" stroke-width="2"/>` + [33, 41, 49].map(x => `<rect x="${x}" y="43" width="6" height="14" rx="1.5" fill="${tone(c.j, -.4)}" stroke="${O}" stroke-width="1.4"/>`).join('');
  if (key === 'flamer') body += `<path d="M30 42 L58 42 M30 58 L58 58" stroke="#f6f05a" stroke-width="3.4"/>`;
  if (key === 'medic') body += `<rect x="40" y="31" width="7" height="5" fill="#e2264d"/><rect x="40" y="64" width="7" height="5" fill="#e2264d"/>`;
  if (key === 'pistol' || key === 'rifle') body += `<path d="M32 36 L54 66" stroke="#5a3f28" stroke-width="3"/>`;
  body += headSVG(c.head, c, G);
  return svg('0 0 100 100', defs, body);
}

// ---------- zombies ----------
const ZOMBIES = [
  { name: 'zwalker',  skin: '#93c068', shirt: '#6b5f7a', rx: 15, ry: 21, hr: 12, extra: 'hoodie' },
  { name: 'zrunner',  skin: '#b5d97a', shirt: '#d8d2c0', rx: 12, ry: 17, hr: 10.5, extra: 'tank' },
  { name: 'zbrute',   skin: '#6f9a4e', shirt: '#4a3a2a', rx: 19, ry: 26, hr: 14, extra: 'brute' },
  { name: 'zcop',     skin: '#9cc46f', shirt: '#2f4a82', rx: 15, ry: 21, hr: 12, extra: 'cop' },
  { name: 'zworker',  skin: '#a5c779', shirt: '#e8c547', rx: 15, ry: 21, hr: 12, extra: 'vis' },
];
function zombie(z) {
  const G = { skin: id('zs'), shirt: id('zt') };
  const defs = rad(G.skin, tone(z.skin, .25), tone(z.skin, -.3)) + lin(G.shirt, tone(z.shirt, .2), tone(z.shirt, -.35), 0, 0, .7, 1);
  const s = `stroke="${O}" stroke-width="3.2"`;
  const arm = (d) => `<path d="${d}" fill="none" stroke="${O}" stroke-width="11" stroke-linecap="round"/><path d="${d}" fill="none" stroke="url(#${G.skin})" stroke-width="6.5" stroke-linecap="round"/>`;
  const cx = 44, cy = 50;
  let b = arm(`M42 ${cy - z.ry * .55} L80 ${cy - z.ry * .45}`) + arm(`M42 ${cy + z.ry * .55} L78 ${cy + z.ry * .5}`);
  b += `<path d="M80 ${cy - z.ry * .45} l4 -3 M80 ${cy - z.ry * .45} l5 1 M78 ${cy + z.ry * .5} l5 -1 M78 ${cy + z.ry * .5} l4 3" stroke="${O}" stroke-width="2.2" stroke-linecap="round"/>`;
  // torn shirt: jagged ellipse
  const pts = []; for (let i = 0; i < 22; i++) { const a = i / 22 * Math.PI * 2, j = i % 2 ? 1 : .9; pts.push(`${(cx + Math.cos(a) * z.rx * j).toFixed(1)} ${(cy + Math.sin(a) * z.ry * j).toFixed(1)}`); }
  b += `<path d="M${pts.join(' L')}Z" fill="url(#${G.shirt})" ${s} stroke-linejoin="round"/>`;
  if (z.extra === 'hoodie') b += `<path d="M${cx - z.rx + 4} ${cy - 8} Q${cx - z.rx - 4} ${cy} ${cx - z.rx + 4} ${cy + 8}" fill="${tone(z.shirt, -.25)}" stroke="${O}" stroke-width="2"/>`;
  if (z.extra === 'cop') b += `<rect x="${cx - 4}" y="${cy - 6}" width="8" height="5" fill="#ffd23f" stroke="${O}" stroke-width="1.2"/><path d="M${cx - 10} ${cy + 10} L${cx + 8} ${cy + 10}" stroke="#121a30" stroke-width="3"/>`;
  if (z.extra === 'vis') b += `<path d="M${cx - 12} ${cy - 12} L${cx + 8} ${cy - 12} M${cx - 12} ${cy + 12} L${cx + 8} ${cy + 12}" stroke="#d0d6d8" stroke-width="3.5"/>`;
  if (z.extra === 'brute') b += `<path d="M${cx - 6} ${cy - 18} L${cx - 2} ${cy + 18}" stroke="#7a2020" stroke-width="3.5"/>` + [-12, -4, 4, 12].map(o => `<path d="M${cx - 8} ${cy + o} l8 2" stroke="#f0e6d0" stroke-width="1.6"/>`).join('');
  b += `<circle cx="${cx - 6}" cy="${cy + 8}" r="3.2" fill="#6a1e1e" opacity=".8"/><circle cx="${cx + 4}" cy="${cy - 10}" r="2.2" fill="#6a1e1e" opacity=".8"/>`;
  const hx = 53;
  b += `<circle cx="${hx}" cy="${cy}" r="${z.hr}" fill="url(#${G.skin})" ${s}/>`;
  b += `<path d="M${hx - 6} ${cy - 6} q3 -3 6 0 q-3 2 -6 0Z M${hx - 8} ${cy + 5} q3 3 6 1" fill="#3c5a26" stroke="${O}" stroke-width="1.3"/>`;
  b += `<circle cx="${hx + z.hr * .5}" cy="${cy - z.hr * .38}" r="3" fill="#2a0f0f"/><circle cx="${hx + z.hr * .5}" cy="${cy + z.hr * .38}" r="3" fill="#2a0f0f"/>`;
  b += `<circle cx="${hx + z.hr * .55}" cy="${cy - z.hr * .38}" r="1.6" fill="#ff3b30"/><circle cx="${hx + z.hr * .55}" cy="${cy + z.hr * .38}" r="1.6" fill="#ff3b30"/>`;
  if (z.extra === 'cop') b += `<path d="M${hx - z.hr} ${cy - 8} A${z.hr} ${z.hr} 0 0 1 ${hx - z.hr} ${cy + 8} Z" fill="#1b2a4a" stroke="${O}" stroke-width="2"/>`;
  if (z.extra === 'vis') b += `<path d="M${hx - z.hr - 1} ${cy - 10} A${z.hr + 1} ${z.hr + 1} 0 0 1 ${hx + 2} ${cy - z.hr - 1}" fill="none" stroke="#ffb020" stroke-width="5"/>`;
  return svg('0 0 100 100', defs, b);
}

// ---------- props & environment ----------
const S3 = `stroke="${O}" stroke-width="3" stroke-linejoin="round"`;
function car(body, roof, opts = {}) {
  const g = id('car'), gl = id('gl');
  const defs = lin(g, tone(body, .3), tone(body, -.3), 0, 0, 0, 1) + lin(gl, '#9fd3e8', '#2f4f60', 0, 0, 1, 1);
  let b = `<rect x="6" y="8" width="108" height="52" rx="14" fill="url(#${g})" ${S3} stroke-width="3.5"/>`;
  b += `<rect x="12" y="12" width="96" height="5" rx="2.5" fill="#fff" opacity=".22"/>`;
  b += `<path d="M30 14 L44 18 L44 50 L30 54Z" fill="url(#${gl})" ${S3} stroke-width="2.2"/>`; // rear glass
  b += `<rect x="44" y="16" width="34" height="36" rx="5" fill="${roof}" ${S3} stroke-width="2.4"/>`;
  b += `<path d="M78 16 L94 12 L94 56 L78 52Z" fill="url(#${gl})" ${S3} stroke-width="2.2"/><path d="M82 18 L90 16" stroke="#fff" stroke-width="2" opacity=".6"/>`;
  b += `<rect x="108" y="13" width="5" height="10" rx="2" fill="#fff6c0" ${S3} stroke-width="1.6"/><rect x="108" y="45" width="5" height="10" rx="2" fill="#fff6c0" ${S3} stroke-width="1.6"/>`;
  b += `<rect x="6" y="14" width="4" height="9" rx="1.5" fill="#d42a20"/><rect x="6" y="45" width="4" height="9" rx="1.5" fill="#d42a20"/>`;
  b += `<rect x="24" y="4" width="8" height="5" rx="2" fill="${O}"/><rect x="24" y="59" width="8" height="5" rx="2" fill="${O}"/><rect x="88" y="4" width="8" height="5" rx="2" fill="${O}"/><rect x="88" y="59" width="8" height="5" rx="2" fill="${O}"/>`;
  if (opts.taxi) b += `<rect x="54" y="28" width="14" height="12" rx="2" fill="#ffd23f" ${S3} stroke-width="1.8"/>`;
  if (opts.police) b += `<rect x="56" y="18" width="8" height="32" rx="2" fill="#222" ${S3} stroke-width="1.8"/><rect x="57" y="20" width="6" height="12" fill="#ff3b3b"/><rect x="57" y="36" width="6" height="12" fill="#3b7bff"/>`;
  if (opts.burnt) b += `<path d="M20 20 Q50 40 100 24 Q80 50 30 50Z" fill="#000" opacity=".45"/><circle cx="60" cy="34" r="12" fill="#000" opacity=".35"/>`;
  if (opts.dent) b += `<path d="M96 30 l6 4 -6 4" stroke="${O}" stroke-width="2" fill="none"/><path d="M20 56 l10 -4 8 4" stroke="${O}" stroke-width="2" fill="none"/>`;
  return svg('0 0 120 68', defs, b);
}

const PROPS = {
  car_red: [car('#c0392b', '#8e2a20'), 300],
  car_blue: [car('#2f6fb0', '#22507f', { dent: true }), 300],
  car_white: [car('#e6e6e6', '#b8bcc4'), 300],
  car_taxi: [car('#f2c230', '#c99d16', { taxi: true }), 300],
  car_police: [car('#f4f4f4', '#1b2a4a', { police: true }), 300],
  car_burnt: [car('#4a3a34', '#2a201c', { burnt: true }), 300],
  van: [svg('0 0 140 70', lin('vg', '#f0f0f0', '#a8acb4', 0, 0, 0, 1), `<rect x="5" y="6" width="130" height="58" rx="10" fill="url(#vg)" ${S3} stroke-width="3.5"/><rect x="98" y="12" width="26" height="46" rx="5" fill="#2f4f60" ${S3} stroke-width="2.2"/><rect x="14" y="16" width="78" height="38" rx="4" fill="none" stroke="#9aa0a8" stroke-width="2"/><rect x="40" y="26" width="30" height="18" rx="3" fill="#e2264d" opacity=".85"/><path d="M50 30 h10 M55 26 v18" stroke="#fff" stroke-width="4"/>`), 340],
  sandbags: [svg('0 0 120 50', rad('sb', '#d8c08a', '#8f7748'), Array.from({ length: 9 }, (_, i) => { const x = 8 + i * 12, y = 26 - Math.sin(i / 8 * Math.PI) * 14; return `<ellipse cx="${x + 6}" cy="${y + 8}" rx="9" ry="7" fill="url(#sb)" ${S3} stroke-width="2.4"/><path d="M${x + 2} ${y + 8} h8" stroke="#7a6438" stroke-width="1.5"/>`; }).join('')), 260],
  barrier: [svg('0 0 100 30', lin('br', '#d9d6cf', '#8f8c86', 0, 0, 0, 1), `<rect x="4" y="5" width="92" height="20" rx="4" fill="url(#br)" ${S3}/><path d="M10 5 L22 25 M34 5 L46 25 M58 5 L70 25 M82 5 L94 25" stroke="#e2264d" stroke-width="5" opacity=".85"/>`), 220],
  fence: [svg('0 0 120 20', '', `<rect x="2" y="8" width="116" height="4" fill="#6a6f76" ${S3} stroke-width="2"/>` + [4, 34, 64, 94, 114].map(x => `<rect x="${x - 3}" y="3" width="6" height="14" rx="1.5" fill="#8a9098" ${S3} stroke-width="2"/>`).join('') + `<path d="M6 10 L118 10" stroke="#aab0b8" stroke-width="1" stroke-dasharray="3 3"/>`), 240],
  dumpster: [svg('0 0 80 50', lin('dg', '#3f7a4a', '#1f4a2a', 0, 0, 0, 1), `<rect x="4" y="5" width="72" height="40" rx="4" fill="url(#dg)" ${S3} stroke-width="3.2"/><path d="M40 5 V45" stroke="${O}" stroke-width="2.4"/><rect x="8" y="9" width="28" height="3" rx="1.5" fill="#fff" opacity=".2"/><rect x="44" y="9" width="28" height="3" rx="1.5" fill="#fff" opacity=".2"/><circle cx="20" cy="28" r="3" fill="#1a1a1a"/><circle cx="58" cy="28" r="3" fill="#1a1a1a"/>`), 170],
  trashbags: [svg('0 0 60 50', rad('tb', '#4a4f5a', '#15171c'), `<circle cx="22" cy="28" r="15" fill="url(#tb)" ${S3}/><circle cx="40" cy="22" r="13" fill="url(#tb)" ${S3}/><circle cx="38" cy="38" r="10" fill="url(#tb)" ${S3}/><path d="M18 20 q4 -4 8 0 M36 15 q4 -3 7 0" stroke="#8a90a0" stroke-width="2" fill="none"/>`), 120],
  tires: [svg('0 0 60 60', '', `<circle cx="22" cy="24" r="15" fill="#2a2a2e" ${S3}/><circle cx="22" cy="24" r="6" fill="#55575e" ${S3} stroke-width="2"/><circle cx="38" cy="38" r="15" fill="#2a2a2e" ${S3}/><circle cx="38" cy="38" r="6" fill="#55575e" ${S3} stroke-width="2"/>`), 110],
  cone: [svg('0 0 30 30', rad('cn', '#ffb070', '#d4550c'), `<rect x="3" y="3" width="24" height="24" rx="4" fill="#2a2a2a" ${S3} stroke-width="2"/><circle cx="15" cy="15" r="9" fill="url(#cn)" ${S3} stroke-width="2.2"/><circle cx="15" cy="15" r="5" fill="none" stroke="#fff" stroke-width="2.2"/>`), 64],
  hydrant: [svg('0 0 30 30', rad('hy', '#ff6b5e', '#a81812'), `<circle cx="15" cy="15" r="10" fill="url(#hy)" ${S3} stroke-width="2.4"/><rect x="2" y="12" width="26" height="6" rx="2" fill="#c81e1e" ${S3} stroke-width="1.8"/><circle cx="15" cy="15" r="4" fill="#ffd0c8" ${S3} stroke-width="1.6"/>`), 64],
  bench: [svg('0 0 80 30', lin('bn', '#b07a42', '#6a4524', 0, 0, 0, 1), `<rect x="4" y="6" width="72" height="18" rx="3" fill="url(#bn)" ${S3} stroke-width="2.6"/><path d="M4 12 H76 M4 18 H76" stroke="#5a3a1e" stroke-width="1.6"/><rect x="8" y="3" width="6" height="24" rx="1.5" fill="#3a3a3a" ${S3} stroke-width="1.8"/><rect x="66" y="3" width="6" height="24" rx="1.5" fill="#3a3a3a" ${S3} stroke-width="1.8"/>`), 160],
  lamp: [svg('0 0 60 30', '', `<rect x="6" y="12" width="40" height="6" rx="3" fill="#5a5f66" ${S3} stroke-width="2"/><circle cx="10" cy="15" r="7" fill="#3a3e44" ${S3} stroke-width="2.2"/><rect x="40" y="8" width="16" height="14" rx="4" fill="#3a3e44" ${S3} stroke-width="2.2"/><rect x="43" y="11" width="10" height="8" rx="2" fill="#fff3c0"/>`), 120],
  manhole: [svg('0 0 40 40', rad('mh', '#5a5f58', '#2c302a'), `<circle cx="20" cy="20" r="16" fill="url(#mh)" stroke="#262a24" stroke-width="3"/>` + [-8, -3, 2, 7].map(o => `<path d="M${8} ${20 + o} H32" stroke="#22261f" stroke-width="1.6"/>`).join('')), 72],
  crack: [svg('0 0 100 60', '', `<path d="M4 30 L22 26 L30 34 L46 22 L58 30 L70 18 L84 26 L96 20 M30 34 L34 48 M58 30 L62 44 L70 50" fill="none" stroke="#1d211b" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" opacity=".75"/>`), 200],
  skid: [svg('0 0 140 40', '', `<path d="M4 12 Q70 4 136 16 M4 28 Q70 20 136 32" fill="none" stroke="#14161a" stroke-width="6" stroke-linecap="round" opacity=".35"/>`), 280],
  oil: [svg('0 0 80 50', '', `<path d="M10 26 Q8 8 32 10 Q56 2 70 18 Q80 36 56 42 Q30 50 16 40 Q8 34 10 26Z" fill="#0d0f12" opacity=".55"/><path d="M30 18 Q42 14 52 20" stroke="#6a5a8a" stroke-width="2" opacity=".5" fill="none"/>`), 140],
  paper: [svg('0 0 30 30', '', `<path d="M6 8 L20 4 L24 18 L10 22Z" fill="#e8e2d0" stroke="#9a9484" stroke-width="1.4"/><path d="M10 10 L18 8 M11 14 L19 12" stroke="#a8a290" stroke-width="1.2"/>`), 40],
  rubble: [svg('0 0 70 50', lin('rb', '#9a968c', '#5a564e', 0, 0, 1, 1), [[14, 28, 10], [30, 20, 12], [46, 30, 9], [26, 36, 7], [56, 20, 7]].map(([x, y, r]) => `<path d="M${x - r} ${y} L${x - r * .4} ${y - r} L${x + r * .7} ${y - r * .6} L${x + r} ${y + r * .4} L${x} ${y + r}Z" fill="url(#rb)" ${S3} stroke-width="2.2"/>`).join('')), 130],
  ac: [svg('0 0 50 40', lin('acg', '#c8ccd2', '#7a8088', 0, 0, 1, 1), `<rect x="3" y="3" width="44" height="34" rx="3" fill="url(#acg)" ${S3} stroke-width="2.6"/><circle cx="25" cy="20" r="12" fill="#4a4f56" ${S3} stroke-width="2"/><path d="M25 8 V32 M13 20 H37 M17 12 L33 28 M33 12 L17 28" stroke="#2a2e33" stroke-width="2"/>`), 100],
  vent: [svg('0 0 30 30', lin('vt', '#b8bcc2', '#6a7078', 0, 0, 1, 1), `<rect x="3" y="3" width="24" height="24" rx="3" fill="url(#vt)" ${S3} stroke-width="2.4"/>` + [9, 14, 19].map(y => `<path d="M7 ${y} H23" stroke="#4a4f56" stroke-width="2"/>`).join('')), 60],
  skylight: [svg('0 0 60 40', lin('sk', '#bfe4f2', '#3f6f86', 0, 0, 1, 1), `<rect x="3" y="3" width="54" height="34" rx="2" fill="url(#sk)" ${S3} stroke-width="2.6"/><path d="M30 3 V37 M3 20 H57" stroke="${O}" stroke-width="2"/><path d="M8 8 L18 8" stroke="#fff" stroke-width="2" opacity=".7"/>`), 120],
  tank: [svg('0 0 60 60', rad('wt', '#c9b08a', '#7a5f3e'), `<circle cx="30" cy="30" r="25" fill="url(#wt)" ${S3} stroke-width="3.2"/><circle cx="30" cy="30" r="17" fill="none" stroke="#6a5030" stroke-width="2"/><circle cx="30" cy="30" r="5" fill="#5a4026" ${S3} stroke-width="2"/>`), 130],
  solar: [svg('0 0 80 50', lin('sp', '#3a5a9a', '#14203a', 0, 0, 1, 1), `<rect x="3" y="3" width="74" height="44" rx="2" fill="url(#sp)" ${S3} stroke-width="2.6"/>` + [21, 40, 59].map(x => `<path d="M${x} 3 V47" stroke="#8ab0e0" stroke-width="1.2" opacity=".6"/>`).join('') + `<path d="M3 25 H77" stroke="#8ab0e0" stroke-width="1.2" opacity=".6"/>`), 150],
  hatch: [svg('0 0 30 30', '', `<rect x="3" y="3" width="24" height="24" rx="2" fill="#7a6a5a" ${S3} stroke-width="2.4"/><rect x="8" y="8" width="14" height="14" rx="1" fill="#5a4a3a"/>`), 56],
  tent: [svg('0 0 100 80', lin('tt', '#7a8a55', '#4a5530', 0, 0, 1, 0), `<path d="M6 10 L94 10 L94 70 L6 70Z" fill="url(#tt)" ${S3} stroke-width="3.2"/><path d="M50 10 V70" stroke="#3a4424" stroke-width="3"/><path d="M6 10 L50 40 L94 10 M6 70 L50 40 L94 70" stroke="#5a6a3a" stroke-width="2" fill="none"/><circle cx="50" cy="40" r="10" fill="#fff" ${S3} stroke-width="2"/><rect x="47" y="33" width="6" height="14" fill="#e2264d"/><rect x="43" y="37" width="14" height="6" fill="#e2264d"/>`), 240],
  crates: [svg('0 0 70 60', lin('cr', '#c99560', '#7a5128', 0, 0, 1, 1), [[4, 6], [36, 6], [20, 30]].map(([x, y]) => `<rect x="${x}" y="${y}" width="30" height="26" rx="2" fill="url(#cr)" ${S3} stroke-width="2.6"/><path d="M${x + 3} ${y + 3} L${x + 27} ${y + 23} M${x + 27} ${y + 3} L${x + 3} ${y + 23}" stroke="#6a4520" stroke-width="2.2"/>`).join('')), 140],
  drum: [svg('0 0 40 40', rad('dr', '#ff6b5e', '#8a1810'), `<circle cx="20" cy="20" r="16" fill="url(#dr)" ${S3} stroke-width="3"/><circle cx="20" cy="20" r="10" fill="none" stroke="#6a1410" stroke-width="2.4"/><circle cx="26" cy="15" r="3" fill="#2b2b2b"/><path d="M10 12 Q16 6 24 8" stroke="#fff" stroke-width="2" opacity=".35" fill="none"/>`), 84],
  tree: [svg('0 0 140 140', rad('tr1', '#7bb04e', '#2a4a1c', .4, .35), [[70, 72, 58, '#2a4a1c'], [50, 52, 34, 'url(#tr1)'], [92, 58, 32, 'url(#tr1)'], [70, 96, 34, 'url(#tr1)'], [46, 88, 24, 'url(#tr1)'], [70, 64, 28, 'url(#tr1)']].map(([x, y, r, f]) => `<circle cx="${x}" cy="${y}" r="${r}" fill="${f}" ${S3} stroke-width="3.4"/>`).join('') + [[58, 50, 8], [84, 50, 6], [66, 84, 7], [44, 46, 5]].map(([x, y, r]) => `<circle cx="${x}" cy="${y}" r="${r}" fill="#a6d46e" opacity=".55"/>`).join('')), 300],
  bush: [svg('0 0 80 80', rad('bu', '#86b85a', '#2f4f22', .4, .35), [[40, 42, 32, '#2f4f22'], [28, 34, 18, 'url(#bu)'], [52, 30, 17, 'url(#bu)'], [52, 54, 18, 'url(#bu)'], [30, 54, 14, 'url(#bu)']].map(([x, y, r, f]) => `<circle cx="${x}" cy="${y}" r="${r}" fill="${f}" ${S3} stroke-width="3"/>`).join('') + `<circle cx="28" cy="30" r="5" fill="#b0dc7a" opacity=".5"/><circle cx="52" cy="26" r="4" fill="#b0dc7a" opacity=".5"/><circle cx="36" cy="50" r="3" fill="#ff8fa0"/><circle cx="56" cy="46" r="3" fill="#ffe36e"/>`), 170],
  flowers: [svg('0 0 40 40', '', [[10, 12, '#ff8fa0'], [24, 8, '#ffe36e'], [30, 24, '#fff'], [14, 28, '#c9a2ff'], [22, 20, '#ff8fa0']].map(([x, y, c]) => `<circle cx="${x}" cy="${y}" r="3.4" fill="${c}" stroke="#2a3a1c" stroke-width="1"/>`).join('')), 60],
  helipad: [svg('0 0 100 100', '', `<circle cx="50" cy="50" r="44" fill="#3a3f44" ${S3} stroke-width="3"/><circle cx="50" cy="50" r="36" fill="none" stroke="#e8c547" stroke-width="3"/><path d="M36 30 V70 M64 30 V70 M36 50 H64" stroke="#f2efe4" stroke-width="8"/>`), 200],
  // utility (white; tinted in Unity)
  rounded8: [svg('0 0 64 64', '', `<rect width="64" height="64" rx="8" fill="#fff"/>`), 64],
  frame: [svg('0 0 64 64', '', `<path fill-rule="evenodd" d="M0 8 A8 8 0 0 1 8 0 H56 A8 8 0 0 1 64 8 V56 A8 8 0 0 1 56 64 H8 A8 8 0 0 1 0 56Z M10 10 V54 H54 V10Z" fill="#fff"/>`), 64],
  softRect: [svg('0 0 64 64', `<filter id="bl"><feGaussianBlur stdDeviation="7"/></filter>`, `<rect x="14" y="14" width="36" height="36" rx="6" fill="#000" filter="url(#bl)"/>`), 64],
  cone_light: [svg('0 0 100 100', `<radialGradient id="cl" cx="0" cy=".5" r="1"><stop offset="0" stop-color="#fff" stop-opacity=".9"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient>`, `<path d="M0 50 L100 10 L100 90Z" fill="url(#cl)"/>`), 128],
};

// procedural textures drawn on canvas
const TEXTURES = {
  asphalt2: (g, S, r) => {
    g.fillStyle = '#33392f'; g.fillRect(0, 0, S, S);
    for (let i = 0; i < 40; i++) blob(g, S, r() * S, r() * S, 40 + r() * 110, r() < .5 ? 'rgba(0,0,0,.09)' : 'rgba(255,255,255,.035)');
    speck(g, S, r, 7000, 2, ['rgba(0,0,0,.18)', 'rgba(255,255,255,.07)', 'rgba(120,130,110,.10)']);
  },
  road: (g, S, r) => {
    g.fillStyle = '#2a2e2b'; g.fillRect(0, 0, S, S);
    for (let i = 0; i < 30; i++) blob(g, S, r() * S, r() * S, 30 + r() * 90, r() < .6 ? 'rgba(0,0,0,.12)' : 'rgba(255,255,255,.03)');
    speck(g, S, r, 9000, 2, ['rgba(0,0,0,.22)', 'rgba(255,255,255,.06)']);
    g.strokeStyle = 'rgba(10,10,10,.45)'; g.lineWidth = 2;   // tar seams
    for (let i = 0; i < 5; i++) { let x = r() * S, y = r() * S; g.beginPath(); g.moveTo(x, y); for (let k = 0; k < 6; k++) { x += (r() - .5) * 60; y += (r() - .5) * 60; g.lineTo(x, y); } g.stroke(); }
  },
  sidewalk: (g, S, r) => {
    g.fillStyle = '#8c8a80'; g.fillRect(0, 0, S, S);
    const t = S / 4;
    for (let y = 0; y < 4; y++) for (let x = 0; x < 4; x++) {
      const k = (r() - .5) * 18; g.fillStyle = `rgb(${150 + k},${147 + k},${136 + k})`; g.fillRect(x * t + 2, y * t + 2, t - 4, t - 4);
      g.fillStyle = 'rgba(255,255,255,.08)'; g.fillRect(x * t + 2, y * t + 2, t - 4, 3);
    }
    speck(g, S, r, 2500, 2, ['rgba(0,0,0,.12)', 'rgba(255,255,255,.08)']);
  },
  grass: (g, S, r) => {
    g.fillStyle = '#3f5a2c'; g.fillRect(0, 0, S, S);
    for (let i = 0; i < 30; i++) blob(g, S, r() * S, r() * S, 40 + r() * 100, r() < .5 ? 'rgba(20,40,10,.2)' : 'rgba(140,190,80,.1)');
    for (let i = 0; i < 5000; i++) { const x = r() * S, y = r() * S; g.strokeStyle = r() < .5 ? 'rgba(120,170,70,.45)' : 'rgba(30,55,20,.5)'; g.lineWidth = 1.5; g.beginPath(); g.moveTo(x, y); g.lineTo(x + (r() - .5) * 4, y - 3 - r() * 5); g.stroke(); }
  },
  concrete: (g, S, r) => {
    g.fillStyle = '#5c5f58'; g.fillRect(0, 0, S, S);
    for (let i = 0; i < 25; i++) blob(g, S, r() * S, r() * S, 50 + r() * 100, r() < .5 ? 'rgba(0,0,0,.08)' : 'rgba(255,255,255,.04)');
    speck(g, S, r, 5000, 2, ['rgba(0,0,0,.12)', 'rgba(255,255,255,.06)']);
    g.strokeStyle = 'rgba(0,0,0,.25)'; g.lineWidth = 2; g.strokeRect(1, 1, S - 2, S - 2);
  },
  gravel: (g, S, r) => {
    g.fillStyle = '#6b6a62'; g.fillRect(0, 0, S, S);
    speck(g, S, r, 14000, 3, ['rgba(0,0,0,.18)', 'rgba(255,255,255,.12)', 'rgba(90,80,70,.25)']);
  },
  facade: (g, S, r) => { // building south wall: windows, tileable horizontally (512 x 128)
    const H = 128;
    g.fillStyle = '#4a4540'; g.fillRect(0, 0, S, H);
    for (let i = 0; i < 1500; i++) { g.fillStyle = r() < .5 ? 'rgba(0,0,0,.12)' : 'rgba(255,255,255,.05)'; g.fillRect(r() * S, r() * H, 2, 2); }
    for (let x = 12; x < S; x += 64) {
      const lit = r() < .3;
      g.fillStyle = '#1c1f24'; g.fillRect(x, 26, 40, 60);
      g.fillStyle = lit ? 'rgba(255,214,140,.95)' : 'rgba(80,110,130,.6)'; g.fillRect(x + 3, 29, 34, 54);
      g.fillStyle = 'rgba(255,255,255,.18)'; g.fillRect(x + 3, 29, 34, 5);
      g.fillStyle = '#2a2622'; g.fillRect(x - 3, 86, 46, 5);
    }
    g.fillStyle = 'rgba(0,0,0,.4)'; g.fillRect(0, 108, S, 20);
    g.fillStyle = 'rgba(255,255,255,.1)'; g.fillRect(0, 0, S, 4);
  },
};
function blob(g, S, x, y, rad, col) {
  for (const ox of [-S, 0, S]) for (const oy of [-S, 0, S]) {
    const gr = g.createRadialGradient(x + ox, y + oy, 0, x + ox, y + oy, rad);
    gr.addColorStop(0, col); gr.addColorStop(1, 'rgba(0,0,0,0)'); g.fillStyle = gr; g.fillRect(x + ox - rad, y + oy - rad, rad * 2, rad * 2);
  }
}
function speck(g, S, r, n, z, cols) { for (let i = 0; i < n; i++) { g.fillStyle = cols[(r() * cols.length) | 0]; g.fillRect(r() * S, r() * S, z, z); } }

(async () => {
  fs.mkdirSync(OUT_DIR, { recursive: true });
  const jobs = [];
  for (const k of Object.keys(LOOK)) jobs.push({ name: 's_' + k, svg: survivor(k), w: 320, h: 320, white: true });
  for (const z of ZOMBIES) jobs.push({ name: z.name, svg: zombie(z), w: 320, h: 320, white: true });
  for (const [name, [s, px]] of Object.entries(PROPS)) {
    const vb = s.match(/viewBox="0 0 ([\d.]+) ([\d.]+)"/);
    const vw = +vb[1], vh = +vb[2];
    jobs.push({ name, svg: s, w: px, h: Math.round(px * vh / vw) });
  }
  const browser = await chromium.launch();
  const page = await browser.newPage();
  for (const j of jobs) {
    process.stdout.write(j.name + ' ');
    const [b64, w64] = await page.evaluate(async ({ svg, w, h, white }) => {
      const im = new Image(); im.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg); await im.decode();
      const c = document.createElement('canvas'); c.width = w; c.height = h;
      const g = c.getContext('2d'); g.drawImage(im, 0, 0, w, h);
      const a = c.toDataURL('image/png').split(',')[1];
      let b = null;
      if (white) { g.globalCompositeOperation = 'source-atop'; g.fillStyle = '#fff'; g.fillRect(0, 0, w, h); b = c.toDataURL('image/png').split(',')[1]; }
      return [a, b];
    }, j);
    fs.writeFileSync(path.join(OUT_DIR, j.name + '.png'), Buffer.from(b64, 'base64'));
    if (w64) fs.writeFileSync(path.join(OUT_DIR, j.name + '_white.png'), Buffer.from(w64, 'base64'));
  }
  for (const [name, fn] of Object.entries(TEXTURES)) {
    const src = `(${fn.toString()})`;
    const b64 = await page.evaluate(({ src, blobSrc, speckSrc, name }) => {
      const blob = eval(`(${blobSrc})`), speck = eval(`(${speckSrc})`); // eslint-disable-line no-eval
      const S = 512, c = document.createElement('canvas'); c.width = S; c.height = name === 'facade' ? 128 : S;
      let s = 1 + name.length * 97; const r = () => ((s = (s * 16807) % 2147483647) / 2147483647);
      const f = eval(src); f(c.getContext('2d'), S, r, blob, speck);
      return c.toDataURL('image/png').split(',')[1];
    }, { src: src.replace(/\bblob\(/g, 'blob(').replace(/\bspeck\(/g, 'speck('), blobSrc: blob.toString(), speckSrc: speck.toString(), name });
    fs.writeFileSync(path.join(OUT_DIR, 'tex_' + name + '.png'), Buffer.from(b64, 'base64'));
  }
  await browser.close();
  console.log('exported', jobs.length, 'sprites +', Object.keys(TEXTURES).length, 'textures');
})();

// Exports the game's cartoon vector art (SVG) to PNG sprites for Unity.
// Usage: node Tools/export-sprites.js  (run from the LastLine-Unity folder; needs Playwright)
'use strict';
const fs = require('fs');
const path = require('path');
const { chromium } = require('playwright');

const OUT_DIR = path.join(__dirname, '..', 'Assets', 'Art', 'Sprites');
const ART_JS = path.join(__dirname, '..', '..', 'public', 'art.js');
const O = '#1a1a1a';

const svg = (vb, body) => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${vb}">${body}</svg>`;

// Extra props and utility shapes (same outline weight and palette family as the characters).
const EXTRA = {
  bush: ['0 0 100 100', 200, `
    <circle cx="50" cy="52" r="40" fill="#3f5a2b" stroke="${O}" stroke-width="4"/>
    <circle cx="30" cy="40" r="22" fill="#4f6b35" stroke="${O}" stroke-width="3.5"/>
    <circle cx="66" cy="34" r="20" fill="#4f6b35" stroke="${O}" stroke-width="3.5"/>
    <circle cx="62" cy="66" r="22" fill="#4f6b35" stroke="${O}" stroke-width="3.5"/>
    <circle cx="38" cy="64" r="16" fill="#4f6b35" stroke="${O}" stroke-width="3.5"/>
    <circle cx="27" cy="34" r="8" fill="#6a8c4a"/><circle cx="62" cy="28" r="7" fill="#6a8c4a"/><circle cx="57" cy="60" r="8" fill="#6a8c4a"/>`],
  tree: ['0 0 120 120', 240, `
    <circle cx="60" cy="60" r="52" fill="#2f4a22" stroke="${O}" stroke-width="4"/>
    <circle cx="42" cy="44" r="30" fill="#45642f" stroke="${O}" stroke-width="3.5"/>
    <circle cx="80" cy="50" r="28" fill="#45642f" stroke="${O}" stroke-width="3.5"/>
    <circle cx="60" cy="80" r="30" fill="#45642f" stroke="${O}" stroke-width="3.5"/>
    <circle cx="58" cy="56" r="22" fill="#5a7d3c" stroke="${O}" stroke-width="3"/>
    <circle cx="50" cy="48" r="9" fill="#78a052"/><circle cx="34" cy="36" r="7" fill="#5f8540"/><circle cx="76" cy="42" r="7" fill="#5f8540"/>`],
  crate: ['0 0 40 40', 96, `
    <rect x="4" y="4" width="32" height="32" rx="3" fill="#a8743e" stroke="${O}" stroke-width="3"/>
    <rect x="9" y="9" width="22" height="22" fill="none" stroke="#7a5128" stroke-width="2.5"/>
    <path d="M9 9 L31 31 M31 9 L9 31" stroke="#7a5128" stroke-width="2.5"/>
    <rect x="6" y="6" width="28" height="4" fill="#c99560"/>`],
  barrel: ['0 0 40 40', 96, `
    <circle cx="20" cy="20" r="15" fill="#b5332a" stroke="${O}" stroke-width="3"/>
    <circle cx="20" cy="20" r="9.5" fill="none" stroke="#7f211b" stroke-width="2.5"/>
    <circle cx="15" cy="15" r="3.5" fill="#e0665c"/><circle cx="23" cy="22" r="2.2" fill="#2b2b2b"/>`],
  car: ['0 0 100 60', 240, `
    <rect x="6" y="6" width="88" height="48" rx="11" fill="#a54a32" stroke="${O}" stroke-width="4"/>
    <rect x="36" y="11" width="36" height="38" rx="6" fill="#2f3e46" stroke="${O}" stroke-width="3"/>
    <rect x="66" y="14" width="6" height="32" fill="#7fa7b5"/>
    <rect x="13" y="12" width="18" height="6" rx="2" fill="#c96a4f"/>
    <rect x="13" y="42" width="18" height="6" rx="2" fill="#c96a4f"/>
    <rect x="86" y="10" width="6" height="10" rx="2" fill="#ffe9a0" stroke="${O}" stroke-width="1.5"/>
    <rect x="86" y="40" width="6" height="10" rx="2" fill="#ffe9a0" stroke="${O}" stroke-width="1.5"/>`],
  rock: ['0 0 50 50', 120, `
    <path d="M8 30 L12 14 L26 7 L40 12 L45 28 L36 42 L18 43Z" fill="#6c7066" stroke="${O}" stroke-width="3.5" stroke-linejoin="round"/>
    <path d="M14 18 L26 11 L36 15 L28 22Z" fill="#8a8f83"/>`],
  puddle: ['0 0 100 60', 200, `
    <path d="M12 32 Q10 12 36 12 Q50 4 70 12 Q92 14 88 34 Q90 52 60 50 Q40 58 26 50 Q8 48 12 32Z" fill="#2a3a3c" opacity="0.85"/>
    <path d="M30 22 Q44 16 58 20" stroke="#5d7b80" stroke-width="3" fill="none" stroke-linecap="round"/>`],
  blood: ['0 0 60 60', 120, `
    <path d="M14 30 Q12 14 30 14 Q48 10 48 28 Q52 46 32 46 Q12 50 14 30Z" fill="#4a6b2a" opacity="0.8"/>
    <circle cx="50" cy="14" r="4" fill="#4a6b2a" opacity="0.8"/><circle cx="8" cy="46" r="3" fill="#4a6b2a" opacity="0.8"/>`],
  grass: ['0 0 40 40', 80, `
    <path d="M10 34 Q12 20 8 10 M18 34 Q19 18 20 6 M26 34 Q26 22 32 12" stroke="#5e7d3a" stroke-width="3.5" fill="none" stroke-linecap="round"/>`],
  star: ['0 0 40 40', 96, `
    <path d="M20 3 L25 14.5 L37.5 15.5 L28 24 L31 36.5 L20 30 L9 36.5 L12 24 L2.5 15.5 L15 14.5Z" fill="#ffd23f" stroke="${O}" stroke-width="3" stroke-linejoin="round"/>
    <path d="M20 9 L22.5 16 L17 16Z" fill="#fff3a0"/>`],
  crown: ['0 0 40 30', 96, `
    <path d="M4 24 L6 8 L14 16 L20 4 L26 16 L34 8 L36 24Z" fill="#ffc83d" stroke="${O}" stroke-width="3" stroke-linejoin="round"/>
    <circle cx="20" cy="17" r="2.6" fill="#e2264d"/>`],
  rocketShell: ['0 0 40 20', 96, `
    <rect x="6" y="5" width="26" height="10" rx="5" fill="#6a3fb5" stroke="${O}" stroke-width="2.5"/>
    <path d="M32 6 L38 10 L32 14Z" fill="#c9a2ff" stroke="${O}" stroke-width="2"/>`],
  casing: ['0 0 12 8', 24, `<rect x="1.5" y="1.5" width="9" height="5" rx="1" fill="#e8b13a" stroke="${O}" stroke-width="1.4"/>`],
  // utility white shapes (tinted in Unity)
  disc: ['0 0 64 64', 128, `<circle cx="32" cy="32" r="30" fill="#fff"/>`],
  ring: ['0 0 64 64', 128, `<circle cx="32" cy="32" r="27" fill="none" stroke="#fff" stroke-width="5"/>`],
  softDisc: ['0 0 64 64', 128, `<defs><radialGradient id="g"><stop offset="0" stop-color="#fff" stop-opacity="1"/><stop offset="0.45" stop-color="#fff" stop-opacity="0.6"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient></defs><circle cx="32" cy="32" r="32" fill="url(#g)"/>`],
  shadow: ['0 0 64 64', 128, `<defs><radialGradient id="g"><stop offset="0" stop-color="#000" stop-opacity="0.55"/><stop offset="0.7" stop-color="#000" stop-opacity="0.35"/><stop offset="1" stop-color="#000" stop-opacity="0"/></radialGradient></defs><circle cx="32" cy="32" r="32" fill="url(#g)"/>`],
  bullet: ['0 0 64 16', 128, `<rect x="2" y="3" width="60" height="10" rx="5" fill="#fff"/>`],
  rounded: ['0 0 64 64', 64, `<rect x="0" y="0" width="64" height="64" rx="16" fill="#fff"/>`],
  square: ['0 0 8 8', 16, `<rect width="8" height="8" fill="#fff"/>`],
  outlineDisc: ['0 0 64 64', 128, `<circle cx="32" cy="32" r="28" fill="#fff" stroke="${O}" stroke-width="4"/>`],
};

(async () => {
  fs.mkdirSync(OUT_DIR, { recursive: true });
  const browser = await chromium.launch();
  const page = await browser.newPage();
  await page.setContent('<html><body></body></html>');
  await page.addScriptTag({ content: fs.readFileSync(ART_JS, 'utf8') });
  await page.waitForFunction(() => Object.values(window.ART.imgs).every(i => i.complete && i.naturalWidth));

  const jobs = [];
  const chars = ['pistol', 'rifle', 'shotgun', 'sniper', 'flamer', 'medic', 'minigun', 'rocket'];
  for (const k of chars) jobs.push({ name: 'char_' + k, from: k, w: 256, h: 256 });
  for (const k of [0, 1, 2]) jobs.push({ name: 'zombie_' + k, from: 'z' + k, w: 256, h: 256 });
  jobs.push({ name: 'foot', from: 'foot', w: 96, h: 56 });
  jobs.push({ name: 'zfoot', from: 'zfoot', w: 96, h: 56 });
  jobs.push({ name: 'flash', from: 'flash', w: 128, h: 128 });
  for (const [name, [vb, px, body]] of Object.entries(EXTRA)) {
    const [, , vw, vh] = vb.split(' ').map(Number);
    jobs.push({ name, svg: svg(vb, body), w: px, h: Math.round(px * vh / vw) });
  }

  for (const j of jobs) {
    const b64 = await page.evaluate(async ({ from, svg, w, h }) => {
      const im = new Image();
      im.src = from ? window.ART.imgs[from].src : 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);
      await im.decode();
      const c = document.createElement('canvas'); c.width = w; c.height = h;
      c.getContext('2d').drawImage(im, 0, 0, w, h);
      return c.toDataURL('image/png').split(',')[1];
    }, j);
    fs.writeFileSync(path.join(OUT_DIR, j.name + '.png'), Buffer.from(b64, 'base64'));
    if (j.name.startsWith('char_') || j.name.startsWith('zombie_')) {
      // white silhouette used for the hit flash
      const w64 = await page.evaluate(async (src) => {
        const im = new Image(); im.src = 'data:image/png;base64,' + src; await im.decode();
        const c = document.createElement('canvas'); c.width = im.width; c.height = im.height;
        const g = c.getContext('2d'); g.drawImage(im, 0, 0);
        g.globalCompositeOperation = 'source-atop'; g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height);
        return c.toDataURL('image/png').split(',')[1];
      }, b64);
      fs.writeFileSync(path.join(OUT_DIR, j.name + '_white.png'), Buffer.from(w64, 'base64'));
    }
  }

  // Seamless asphalt ground tile.
  const tile = await page.evaluate(() => {
    const S = 512, c = document.createElement('canvas'); c.width = c.height = S;
    const g = c.getContext('2d');
    g.fillStyle = '#3d4439'; g.fillRect(0, 0, S, S);
    let s = 7; const r = () => ((s = (s * 16807) % 2147483647) / 2147483647);
    for (let i = 0; i < 26; i++) { // soft blotches, wrapped for seamless tiling
      const x = r() * S, y = r() * S, rad = 30 + r() * 70, dark = r() < 0.5;
      for (const ox of [-S, 0, S]) for (const oy of [-S, 0, S]) {
        const gr = g.createRadialGradient(x + ox, y + oy, 0, x + ox, y + oy, rad);
        gr.addColorStop(0, dark ? 'rgba(0,0,0,.10)' : 'rgba(255,255,255,.035)'); gr.addColorStop(1, 'rgba(0,0,0,0)');
        g.fillStyle = gr; g.fillRect(x + ox - rad, y + oy - rad, rad * 2, rad * 2);
      }
    }
    for (let i = 0; i < 3600; i++) { g.fillStyle = r() < 0.5 ? 'rgba(0,0,0,.12)' : 'rgba(255,255,255,.05)'; g.fillRect(r() * S, r() * S, 2, 2); }
    return c.toDataURL('image/png').split(',')[1];
  });
  fs.writeFileSync(path.join(OUT_DIR, 'ground.png'), Buffer.from(tile, 'base64'));
  await browser.close();
  console.log('exported', jobs.length + 1, 'sprites to', OUT_DIR);
})();

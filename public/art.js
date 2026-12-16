'use strict';
// 2D 카툰 벡터 아트: SVG 스프라이트 (모두 오른쪽을 바라보는 탑다운 시점, 80x80 기준)
window.ART = (() => {
  const OUT = '#1a1a1a';
  const LOOK = {
    pistol:  { j: '#9aa07a', d: '#6e7356', h: '#5a3b24', hi: '#8a6040', s: '#f2c79c' },
    rifle:   { j: '#8a6a44', d: '#634a2c', h: '#ff7a1a', hi: '#ffb070', s: '#e8b88a' },
    shotgun: { j: '#3a6fd0', d: '#28509b', h: '#1b2a4a', hi: '#3b5a92', s: '#e8b88a' },
    sniper:  { j: '#5a7a3e', d: '#3e5a2a', h: '#3c5a2a', hi: '#6f9a4e', s: '#d9a77a' },
    flamer:  { j: '#d98a2b', d: '#a8651a', h: '#d42a20', hi: '#ff6b5e', s: '#f2c79c' },
    medic:   { j: '#f4f4f4', d: '#c9ccd2', h: '#f4f4f4', hi: '#ffffff', s: '#f2c79c' },
    minigun: { j: '#2f3b2c', d: '#1e271c', h: '#3a4a36', hi: '#56684f', s: '#c99068' },
    rocket:  { j: '#2c2f3a', d: '#1b1d25', h: '#7b3fd1', hi: '#b48af5', s: '#c99068' },
  };
  // 총구 위치 (스프라이트 중심 기준, 80 단위)
  const TIP = { pistol: [29, 0], rifle: [36, 0], shotgun: [35, 0], sniper: [40, 0], flamer: [37, 0], medic: [29, 0], minigun: [39, 0], rocket: [35, -15] };

  const arm = (d, c, w) => `<path d="${d}" fill="none" stroke="${OUT}" stroke-width="${w + 5}" stroke-linecap="round"/><path d="${d}" fill="none" stroke="${c}" stroke-width="${w}" stroke-linecap="round"/>`;
  const box = (x, y, w, h, c, r = 2, sw = 2.5) => `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}" fill="${c}" stroke="${OUT}" stroke-width="${sw}"/>`;
  const visor = c => `<path d="M48 32 Q55 40 48 48" fill="none" stroke="${OUT}" stroke-width="6.5" stroke-linecap="round"/><path d="M48 32 Q55 40 48 48" fill="none" stroke="${c}" stroke-width="3" stroke-linecap="round"/>`;

  function charSVG(type) {
    const c = LOOK[type];
    let back = '', gun = '', hat = '', over = '', front = '';
    switch (type) {
      case 'pistol':
        gun = box(52, 37, 17, 6, '#2b2b2b');
        back = `<circle cx="38" cy="40" r="14" fill="${c.j}" stroke="${OUT}" stroke-width="3"/>`;
        break;
      case 'rifle':
        gun = box(46, 37.5, 31, 5, '#2b2b2b') + box(42, 36, 14, 8, '#8a5a2e');
        front = visor('#ff7a1a');
        break;
      case 'shotgun':
        gun = box(46, 36.5, 29, 7, '#2b2b2b') + box(46, 36.5, 10, 7, '#8a5a2e');
        over = `<circle cx="45" cy="29" r="3" fill="#ffd23f" stroke="${OUT}" stroke-width="1.5"/>`;
        front = visor('#0f1a30');
        break;
      case 'sniper':
        gun = box(44, 37.5, 37, 5, '#1d2a1d') + box(52, 32.5, 13, 4.5, '#111', 2, 2);
        back = [[22, 26], [20, 40], [22, 54], [30, 20], [30, 60]].map(([x, y]) => `<circle cx="${x}" cy="${y}" r="5.5" fill="#4f6b35" stroke="${OUT}" stroke-width="2.5"/>`).join('');
        break;
      case 'flamer':
        back = box(9, 28, 15, 24, '#c81e1e', 6, 3) + `<rect x="12" y="31" width="4" height="17" rx="2" fill="#ff7b6e"/>`;
        gun = box(48, 35, 24, 10, '#5a5a5a', 3) + box(70, 36.5, 7, 7, '#ff9a1a', 1.5, 2);
        over = `<path d="M30 22 L30 58" stroke="#f6f05a" stroke-width="5" clip-path="url(#bd)"/>`;
        hat = `<circle cx="38" cy="40" r="15.5" fill="${c.h}" stroke="${OUT}" stroke-width="3"/>`;
        break;
      case 'medic':
        gun = box(52, 37, 17, 6, '#2b2b2b');
        over = `<rect x="22" y="38" width="10" height="4" fill="#e2264d"/><rect x="25" y="35" width="4" height="10" fill="#e2264d"/>`;
        front = `<rect x="33" y="38.6" width="7" height="2.8" fill="#e2264d"/><rect x="35.1" y="36.5" width="2.8" height="7" fill="#e2264d"/>`;
        break;
      case 'minigun':
        gun = box(44, 32, 26, 16, '#3a3a3a', 4) + [34.5, 38.5, 42.5].map(y => box(68, y - 1.5, 12, 3.5, '#888', 1, 1.5)).join('');
        over = `<path d="M24 26 L46 56" stroke="#d9a520" stroke-width="4.5" stroke-dasharray="2.5 2" clip-path="url(#bd)"/>`;
        front = visor('#ffd23f');
        break;
      case 'rocket':
        over = `<path d="M27 27 L45 27 M27 53 L45 53" stroke="#454b5e" stroke-width="3" clip-path="url(#bd)"/>`;
        front = box(10, 19, 64, 12, '#6a3fb5', 4, 3) + box(66, 19, 9, 12, '#c9a2ff', 2, 2.5) + `<rect x="18" y="21.5" width="20" height="3" rx="1.5" fill="#9b72e0"/>`;
        break;
    }
    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 80" width="160" height="160">
<defs><clipPath id="bd"><ellipse cx="36" cy="40" rx="14" ry="19"/></clipPath></defs>
${back}${gun}
${arm('M36 23 Q50 25 54 37', c.j, 6)}${arm('M36 57 Q48 53 52 43', c.j, 6)}
<circle cx="55" cy="38" r="4" fill="${c.s}" stroke="${OUT}" stroke-width="2.5"/><circle cx="53" cy="44" r="4" fill="${c.s}" stroke="${OUT}" stroke-width="2.5"/>
<ellipse cx="36" cy="40" rx="14" ry="19" fill="${c.j}" stroke="${OUT}" stroke-width="3.5"/>
<path d="M36 21.5 A14 18.5 0 0 0 36 58.5 A8 18.5 0 0 1 36 21.5Z" fill="${c.d}"/>
${over}${hat}
<circle cx="40" cy="40" r="11" fill="${c.s}" stroke="${OUT}" stroke-width="3.5"/>
<path d="M44.5 30 A11 11 0 1 0 44.5 50 Q38 40 44.5 30Z" fill="${c.h}" stroke="${OUT}" stroke-width="3" stroke-linejoin="round"/>
<ellipse cx="35" cy="35" rx="4.5" ry="2.6" fill="${c.hi}"/>
<circle cx="51.5" cy="40" r="2.3" fill="${c.s}" stroke="${OUT}" stroke-width="1.8"/>
${front}
</svg>`;
  }

  // 좀비: 0 워커, 1 러너, 2 브루트
  function zombieSVG(k) {
    const sk = ['#93c068', '#b5d97a', '#6f9a4e'][k], sh = ['#6b5f7a', '#d8d2c0', '#4a3a2a'][k], shd = ['#4a4058', '#a9a290', '#2e241a'][k];
    const rx = [14, 12, 17][k], ry = [19, 16, 22][k], hr = [11, 10, 13][k];
    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 80" width="160" height="160">
${arm('M38 26 L66 29', sk, 7)}${arm('M38 54 L66 51', sk, 7)}
<ellipse cx="36" cy="40" rx="${rx}" ry="${ry}" fill="${sh}" stroke="${OUT}" stroke-width="3.5"/>
<path d="M36 ${40 - ry + 0.5} A${rx} ${ry - 0.5} 0 0 0 36 ${40 + ry - 0.5} A9 ${ry - 1} 0 0 1 36 ${40 - ry + 0.5}Z" fill="${shd}"/>
<path d="M${36 - rx + 3} 30 L31 34 L${36 - rx + 4} 38 M27 48 L32 50" stroke="${OUT}" stroke-width="2" fill="none"/>
${k === 2 ? `<path d="M30 22 L34 58" stroke="#7a2020" stroke-width="3" opacity=".7"/>` : ''}
<circle cx="41" cy="40" r="${hr}" fill="${sk}" stroke="${OUT}" stroke-width="3.5"/>
<path d="M33 34 Q36 30 40 33 Q37 36 33 34Z M32 44 Q35 48 38 46" fill="#3c5a26" stroke="${OUT}" stroke-width="1.5"/>
<circle cx="47" cy="35.5" r="3.4" fill="#2a0f0f"/><circle cx="47" cy="44.5" r="3.4" fill="#2a0f0f"/>
<circle cx="48" cy="35.5" r="1.7" fill="#ff3b30"/><circle cx="48" cy="44.5" r="1.7" fill="#ff3b30"/>
</svg>`;
  }
  const footSVG = c => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 14" width="48" height="28"><ellipse cx="12" cy="7" rx="9.5" ry="5.2" fill="${c}" stroke="${OUT}" stroke-width="2.5"/></svg>`;
  const flashSVG = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40" width="80" height="80"><path d="M20 2 L24 15 L38 20 L24 25 L20 38 L16 25 L2 20 L16 15Z" fill="#fff3a0"/><circle cx="20" cy="20" r="6" fill="#fff"/></svg>`;

  const imgs = {}, whites = {};
  function load(key, svg) {
    const im = new Image();
    im.onload = () => {
      const c = document.createElement('canvas'); c.width = im.width; c.height = im.height;
      const g = c.getContext('2d'); g.drawImage(im, 0, 0);
      g.globalCompositeOperation = 'source-atop'; g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height);
      whites[key] = c;
    };
    im.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);
    imgs[key] = im;
  }
  for (const k of Object.keys(LOOK)) load(k, charSVG(k));
  for (const k of [0, 1, 2]) load('z' + k, zombieSVG(k));
  load('foot', footSVG('#2b2b30')); load('zfoot', footSVG('#3c4a30')); load('flash', flashSVG);

  function sprite(ctx, key, x, y, ang, size, sx = 1, sy = 1, flash = 0, alpha = 1) {
    const im = imgs[key];
    if (!im || !im.complete || !im.naturalWidth) return;
    ctx.save(); ctx.translate(x, y); ctx.rotate(ang); ctx.scale(sx, sy);
    if (alpha < 1) ctx.globalAlpha = alpha;
    ctx.drawImage(im, -size / 2, -size / 2, size, size);
    if (flash > 0 && whites[key]) { ctx.globalAlpha = Math.min(0.9, flash) * alpha; ctx.drawImage(whites[key], -size / 2, -size / 2, size, size); }
    ctx.restore();
  }
  function feet(ctx, x, y, face, phase, key, spread, size = 1) {
    const im = imgs[key];
    if (!im || !im.complete || !im.naturalWidth) return;
    const s = Math.sin(phase) * 7 * size;
    const c = Math.cos(face), n = Math.sin(face);
    for (const side of [-1, 1]) {
      const off = side * s;
      ctx.save();
      ctx.translate(x + c * off - n * side * spread, y + n * off + c * side * spread);
      ctx.rotate(face);
      ctx.drawImage(im, -8 * size, -4.5 * size, 16 * size, 9 * size);
      ctx.restore();
    }
  }
  function tip(type, size, ang) {
    const [tx, ty] = TIP[type] || [30, 0], k = size / 80;
    const c = Math.cos(ang), s = Math.sin(ang);
    return [(tx * c - ty * s) * k, (tx * s + ty * c) * k];
  }

  // 바닥 타일 (아스팔트 질감)
  function groundTile() {
    const c = document.createElement('canvas'); c.width = c.height = 256;
    const g = c.getContext('2d');
    g.fillStyle = '#3d4439'; g.fillRect(0, 0, 256, 256);
    let s = 3;
    const r = () => ((s = (s * 16807) % 2147483647) / 2147483647);
    for (let i = 0; i < 900; i++) { g.fillStyle = r() < 0.5 ? 'rgba(0,0,0,.10)' : 'rgba(255,255,255,.045)'; g.fillRect(r() * 256, r() * 256, 2, 2); }
    return c;
  }
  return { imgs, sprite, feet, tip, groundTile, LOOK, OUT };
})();

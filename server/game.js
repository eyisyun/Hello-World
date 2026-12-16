'use strict';
// 라스트 라인 — 서버 권한 게임 로직 (모든 판정은 서버에서)

const W = 4000, H = 4000;
const TICK = 30, DT = 1 / TICK;
const SP = 26;          // 행렬 간격
const MR = 13;          // 캐릭터 반지름
const SEND_EVERY = 2;   // 15Hz 스냅샷
const VIEW = 1500;      // 전송 반경

// 무기 캐릭터 정의 (rar: 0 일반, 1 희귀, 2 영웅, 3 전설)
const TYPES = {
  pistol:  { name: '시민',     rar: 0, dmg: 9,  rate: 2.2, range: 380, spd: 950,  n: 1, spread: 0.05, color: '#e9e2cf', hat: '#7a5a3a' },
  rifle:   { name: '사냥꾼',   rar: 0, dmg: 14, rate: 1.4, range: 450, spd: 1100, n: 1, spread: 0.03, color: '#a8875a', hat: '#4e3b22' },
  shotgun: { name: '경찰',     rar: 1, dmg: 7,  rate: 1.0, range: 290, spd: 850,  n: 5, spread: 0.32, color: '#3b7dd8', hat: '#1b2f57' },
  sniper:  { name: '저격수',   rar: 1, dmg: 55, rate: 0.55, range: 680, spd: 1700, n: 1, spread: 0,    color: '#5aa36b', hat: '#2c5233' },
  flamer:  { name: '소방관',   rar: 2, dmg: 4,  rate: 11,  range: 220, spd: 520,  n: 1, spread: 0.25, color: '#ff7a1a', hat: '#c81e1e', pierce: true },
  medic:   { name: '의무병',   rar: 2, dmg: 8,  rate: 1.6, range: 360, spd: 950,  n: 1, spread: 0.05, color: '#f4f4f4', hat: '#e2264d', heal: 7 },
  minigun: { name: '특수부대', rar: 3, dmg: 7,  rate: 14,  range: 460, spd: 1150, n: 1, spread: 0.12, color: '#2f3b2c', hat: '#ffd23f' },
  rocket:  { name: '로켓병',   rar: 3, dmg: 70, rate: 0.7, range: 620, spd: 720,  n: 1, spread: 0,    color: '#7b3fd1', hat: '#c9a2ff', splash: 120 },
};
const TYPE_KEYS = Object.keys(TYPES);
const TYPE_IDX = Object.fromEntries(TYPE_KEYS.map((k, i) => [k, i]));
const BY_RAR = [0, 1, 2, 3].map(r => TYPE_KEYS.filter(k => TYPES[k].rar === r));
const RAR_W = [62, 27, 9, 2];
const RAR_HP = [60, 80, 100, 130];
const RAR_PTS = [5, 15, 40, 120];
const STAR_DMG = [0, 1, 1.9, 3.4];
const STAR_HP = [0, 1, 1.7, 2.6];

const ZKINDS = [
  { hp: 34,  r: 16, spd: 70,  dmg: 14, pts: 1 },  // 워커
  { hp: 20,  r: 13, spd: 135, dmg: 10, pts: 2 },  // 러너
  { hp: 220, r: 26, spd: 52,  dmg: 35, pts: 8 },  // 브루트
];

const COLORS = ['#ff4d4d', '#ffb020', '#3ddc84', '#29b6f6', '#ff5fd2', '#b388ff', '#00e5c7', '#ff8a65', '#c6ff00', '#ffffff'];
const BOT_NAMES = ['좀비헌터', '야간근무', 'Ghost', '라면왕', 'Rex', '방탄조끼', 'Kai', '마지막희망', 'Nova', '탈출각', 'Mika', '불사조', 'Zed', '생존왕', 'Juno', '철벽'];

let nextId = 1;
const nid = () => nextId++;
const rand = (a, b) => a + Math.random() * (b - a);
const pick = a => a[(Math.random() * a.length) | 0];
const clamp = (v, a, b) => (v < a ? a : v > b ? b : v);
const d2 = (ax, ay, bx, by) => (ax - bx) ** 2 + (ay - by) ** 2;
const angDiff = (a, b) => { let d = a - b; while (d > Math.PI) d -= 2 * Math.PI; while (d < -Math.PI) d += 2 * Math.PI; return d; };

function rollType() {
  let r = Math.random() * 100;
  for (let i = 0; i < 4; i++) { if (r < RAR_W[i]) return pick(BY_RAR[i]); r -= RAR_W[i]; }
  return 'pistol';
}

function segDist2(px, py, ax, ay, bx, by) {
  const dx = bx - ax, dy = by - ay, l = dx * dx + dy * dy;
  let t = l ? ((px - ax) * dx + (py - ay) * dy) / l : 0;
  t = clamp(t, 0, 1);
  return d2(px, py, ax + dx * t, ay + dy * t);
}

function inPoly(x, y, poly) {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const a = poly[i], b = poly[j];
    if ((a.y > y) !== (b.y > y) && x < ((b.x - a.x) * (y - a.y)) / (b.y - a.y) + a.x) inside = !inside;
  }
  return inside;
}

class Grid {
  constructor(cs) { this.cs = cs; this.m = new Map(); }
  clear() { this.m.clear(); }
  add(o, x, y) {
    const k = Math.floor(x / this.cs) * 10007 + Math.floor(y / this.cs);
    let a = this.m.get(k); if (!a) { a = []; this.m.set(k, a); } a.push(o);
  }
  query(x, y, r, fn) {
    const cs = this.cs;
    const x0 = Math.floor((x - r) / cs), x1 = Math.floor((x + r) / cs);
    const y0 = Math.floor((y - r) / cs), y1 = Math.floor((y + r) / cs);
    for (let cx = x0; cx <= x1; cx++) for (let cy = y0; cy <= y1; cy++) {
      const a = this.m.get(cx * 10007 + cy);
      if (a) for (const o of a) if (fn(o) === false) return;
    }
  }
}

function makeMember(type, star, x, y, leader) {
  const hp = (leader ? 240 : RAR_HP[TYPES[type].rar]) * STAR_HP[star];
  return { id: nid(), type, star, x, y, hp, max: hp, cd: Math.random() * 0.4, ang: 0, hitT: 0, leader: !!leader };
}

class Game {
  constructor() {
    this.players = new Map();
    this.zombies = [];
    this.bullets = [];
    this.pickups = [];
    this.fx = [];
    this.feed = [];
    this.tick = 0;
    this.mGrid = new Grid(100);
    this.zGrid = new Grid(100);
    for (let i = 0; i < 70; i++) this.spawnPickup();
    this.balanceBots();
  }

  meta() {
    return { W, H, types: TYPE_KEYS.map(k => ({ key: k, ...TYPES[k] })) };
  }

  // ---------- 플레이어 ----------
  addPlayer(name, bot, ws) {
    const used = new Set([...this.players.values()].map(p => p.color));
    const color = COLORS.find(c => !used.has(c)) || pick(COLORS);
    const p = {
      id: nid(), name, bot, ws, color, alive: false, members: [], ang: 0, tgt: 0, boost: false,
      energy: 1, score: 0, kills: 0, best: 0, inv: 0, loopCd: 0, respawn: 0, events: [], hits: [],
      camX: W / 2, camY: H / 2, ai: { t: 0, tx: W / 2, ty: H / 2, boost: false, skill: rand(0.55, 0.97), careless: false },
    };
    this.players.set(p.id, p);
    this.spawn(p);
    return p;
  }

  addHuman(name, ws) {
    const p = this.addPlayer(name || '생존자' + ((Math.random() * 900 + 100) | 0), false, ws);
    this.balanceBots();
    return p;
  }

  removePlayer(p) {
    if (p.alive) this.killPlayer(p, null, true);
    this.players.delete(p.id);
    this.balanceBots();
  }

  balanceBots() {
    const all = [...this.players.values()];
    const humans = all.filter(p => !p.bot).length;
    const want = Math.max(4, 13 - humans);
    const bots = all.filter(p => p.bot);
    for (let i = bots.length; i < want; i++) {
      const names = new Set(all.map(p => p.name));
      const nm = BOT_NAMES.find(n => !names.has(n)) || 'Bot' + nid();
      all.push(this.addPlayer(nm, true, null));
    }
    for (let i = want; i < bots.length; i++) {
      const b = bots[i];
      if (b.alive) this.killPlayer(b, null, true);
      this.players.delete(b.id);
    }
  }

  spawn(p) {
    let bx = W / 2, by = H / 2, bs = -1;
    for (let i = 0; i < 24; i++) {
      const x = rand(300, W - 300), y = rand(300, H - 300);
      let md = 1e12;
      for (const o of this.players.values()) if (o.alive && o !== p) md = Math.min(md, d2(x, y, o.members[0].x, o.members[0].y));
      if (md > bs) { bs = md; bx = x; by = y; }
    }
    p.ang = p.tgt = rand(-Math.PI, Math.PI);
    const bx2 = -Math.cos(p.ang) * SP, by2 = -Math.sin(p.ang) * SP;
    p.members = [makeMember('pistol', 1, bx, by, true), makeMember('pistol', 1, bx + bx2, by + by2), makeMember(pick(BY_RAR[0]), 1, bx + bx2 * 2, by + by2 * 2)];
    p.alive = true; p.inv = 3; p.energy = 1; p.score = 0; p.kills = 0; p.best = 3; p.loopCd = 0;
    p.camX = bx; p.camY = by;
  }

  killPlayer(p, killer, silent) {
    if (!p.alive) return;
    p.alive = false;
    p.respawn = 3;
    const h = p.members[0];
    p.camX = h.x; p.camY = h.y;
    for (const m of p.members) {
      this.dropPickup(m.leader ? 'pistol' : m.type, m.star, m.x + rand(-12, 12), m.y + rand(-12, 12));
    }
    this.fx.push([5, h.x | 0, h.y | 0]);
    if (killer && killer !== p) {
      killer.kills++;
      killer.score += 50 + Math.floor(p.score * 0.25);
      killer.events.push({ t: 'kill', name: p.name });
    }
    if (!silent) this.feed.push({ k: killer ? killer.name : '좀비', v: p.name, kc: killer ? killer.color : '#7fbf4d', vc: p.color });
    p.events.push({ t: 'dead', by: killer ? killer.name : '좀비 떼', score: p.score, kills: p.kills, best: p.best });
    p.members = [];
  }

  addMember(p, type, star) {
    const t = p.members[p.members.length - 1];
    const prev = p.members[p.members.length - 2] || p.members[0];
    let dx = t.x - prev.x, dy = t.y - prev.y; const l = Math.hypot(dx, dy) || 1;
    if (p.members.length === 1) { dx = -Math.cos(p.ang); dy = -Math.sin(p.ang); } else { dx /= l; dy /= l; }
    p.members.push(makeMember(type, star, t.x + dx * SP, t.y + dy * SP));
    this.mergeCheck(p);
    p.best = Math.max(p.best, p.members.length);
  }

  // 같은 직업·같은 별 3명 → 한 단계 위 1명
  mergeCheck(p) {
    for (;;) {
      const groups = new Map();
      let found = null;
      for (let i = 1; i < p.members.length; i++) {
        const m = p.members[i];
        if (m.star >= 3) continue;
        const k = m.type + m.star;
        const g = groups.get(k) || []; g.push(i); groups.set(k, g);
        if (g.length === 3) { found = g; break; }
      }
      if (!found) return;
      const first = p.members[found[0]];
      const nm = makeMember(first.type, first.star + 1, first.x, first.y);
      p.members[found[0]] = nm;
      p.members.splice(found[2], 1);
      p.members.splice(found[1], 1);
      p.score += RAR_PTS[TYPES[nm.type].rar] * nm.star * 2;
      p.events.push({ t: 'merge', type: nm.type, star: nm.star });
      this.fx.push([4, nm.x | 0, nm.y | 0]);
    }
  }

  // ---------- 월드 오브젝트 ----------
  spawnPickup() {
    const type = rollType();
    const pk = { id: nid(), type, star: 1, x: rand(80, W - 80), y: rand(80, H - 80), life: 1e9 };
    this.pickups.push(pk);
    if (TYPES[type].rar === 3) this.feed.push({ sys: `전설 생존자 ${TYPES[type].name} 출현!` });
  }

  dropPickup(type, star, x, y) {
    this.pickups.push({ id: nid(), type, star, x: clamp(x, 30, W - 30), y: clamp(y, 30, H - 30), life: 30 });
  }

  spawnZombie() {
    for (let tries = 0; tries < 10; tries++) {
      const x = rand(40, W - 40), y = rand(40, H - 40);
      let ok = true;
      for (const p of this.players.values()) if (p.alive && d2(x, y, p.members[0].x, p.members[0].y) < 650 * 650) { ok = false; break; }
      if (!ok) continue;
      const r = Math.random(), k = r < 0.7 ? 0 : r < 0.9 ? 1 : 2;
      const K = ZKINDS[k];
      this.zombies.push({ id: nid(), z: true, k, x, y, hp: K.hp, r: K.r, spd: K.spd, dmg: K.dmg, pts: K.pts, tx: x, ty: y, rt: 0, tgt: null });
      return;
    }
  }

  // ---------- 전투 ----------
  damage(t, dmg, owner) {
    if (t.dead) return;
    t.hp -= dmg;
    if (owner && owner.hits.length < 60) owner.hits.push([t.x | 0, t.y | 0, Math.round(dmg)]);
    if (t.z) {
      if (t.hp <= 0) {
        t.dead = true;
        this.fx.push([0, t.x | 0, t.y | 0, t.k]);
        if (owner) owner.score += t.pts;
        if (Math.random() < (t.k === 2 ? 0.45 : 0.05)) this.dropPickup(rollType(), 1, t.x, t.y);
      }
    } else {
      t.hitT = 0.12;
      if (t.hp <= 0) { t.dead = true; t.killer = owner; }
    }
  }

  explode(x, y, r, dmg, owner) {
    this.fx.push([2, x | 0, y | 0]);
    this.zGrid.query(x, y, r + 30, z => { if (d2(x, y, z.x, z.y) < (r + z.r) ** 2) this.damage(z, dmg, owner); });
    this.mGrid.query(x, y, r + MR, m => {
      if (m.owner !== owner && m.owner.inv <= 0 && d2(x, y, m.x, m.y) < (r + MR) ** 2) this.damage(m, dmg * 0.6, owner);
    });
  }

  findTarget(m, p, range) {
    let best = null, bd = range * range;
    this.zGrid.query(m.x, m.y, range, z => { const d = d2(m.x, m.y, z.x, z.y); if (d < bd && !z.dead) { bd = d; best = z; } });
    this.mGrid.query(m.x, m.y, range, o => {
      if (o.owner === p || o.owner.inv > 0) return;
      const d = d2(m.x, m.y, o.x, o.y) * 0.85; // 적 플레이어 약간 우선
      if (d < bd) { bd = d; best = o; }
    });
    return best;
  }

  // ---------- 봇 ----------
  botThink(p, dt) {
    const h = p.members[0], ai = p.ai;
    ai.t -= dt;
    if (ai.t <= 0) {
      ai.t = rand(0.2, 0.4);
      ai.careless = Math.random() > ai.skill;
      let best = null, bs = 0;
      for (const pk of this.pickups) {
        const d = Math.sqrt(d2(h.x, h.y, pk.x, pk.y));
        if (d > 1000) continue;
        const s = ((1 + TYPES[pk.type].rar * 2.5) * pk.star) / (d + 60);
        if (s > bs) { bs = s; best = pk; }
      }
      if (best) { ai.tx = best.x; ai.ty = best.y; ai.boost = TYPES[best.type].rar >= 2 && p.energy > 0.4; }
      else {
        if (d2(h.x, h.y, ai.tx, ai.ty) < 150 * 150) { ai.tx = rand(300, W - 300); ai.ty = rand(300, H - 300); }
        ai.boost = false;
      }
    }
    let tgt = Math.atan2(ai.ty - h.y, ai.tx - h.x);
    if (!ai.careless) {
      const look = 95 + (p.boost ? 70 : 0);
      const danger = a => {
        const px = h.x + Math.cos(a) * look, py = h.y + Math.sin(a) * look;
        if (px < 70 || py < 70 || px > W - 70 || py > H - 70) return true;
        let hit = false;
        this.mGrid.query(px, py, 46, o => { if (o.owner !== p && o.owner.inv <= 0 && d2(px, py, o.x, o.y) < 46 * 46) { hit = true; return false; } });
        return hit;
      };
      if (danger(p.ang) || danger(tgt)) {
        for (const off of [0.7, -0.7, 1.3, -1.3, 2, -2, 2.7, -2.7]) {
          if (!danger(p.ang + off)) { tgt = p.ang + off; break; }
        }
      }
    }
    p.tgt = tgt;
    p.boost = ai.boost;
  }

  // ---------- 메인 루프 ----------
  update() {
    const dt = DT;
    this.tick++;
    const players = [...this.players.values()];

    for (const p of players) {
      if (!p.alive) { if (p.bot) { p.respawn -= dt; if (p.respawn <= 0) this.spawn(p); } continue; }
      if (p.bot) this.botThink(p, dt);
    }

    // 이동
    for (const p of players) {
      if (!p.alive) continue;
      const boosting = p.boost && p.energy > 0.03;
      p.energy = boosting ? p.energy - dt * 0.42 : Math.min(1, p.energy + dt * 0.16);
      const turn = (boosting ? 3.0 : 4.4) * dt;
      p.ang += clamp(angDiff(p.tgt, p.ang), -turn, turn);
      const spd = boosting ? 370 : 200;
      const h = p.members[0];
      h.x = clamp(h.x + Math.cos(p.ang) * spd * dt, 20, W - 20);
      h.y = clamp(h.y + Math.sin(p.ang) * spd * dt, 20, H - 20);
      for (let i = 1; i < p.members.length; i++) {
        const a = p.members[i - 1], m = p.members[i];
        const dx = a.x - m.x, dy = a.y - m.y, d = Math.hypot(dx, dy) || 1;
        const ex = d - SP;
        if (ex > 0) {
          const mv = ex > 40 ? Math.min(ex, 600 * dt + ex * 0.2) : ex;
          m.x += (dx / d) * mv; m.y += (dy / d) * mv;
        }
      }
      p.inv -= dt; p.loopCd -= dt;
      for (const m of p.members) { m.hitT -= dt; m.dead = false; }
      // 의무병 치유
      let heal = 0;
      for (const m of p.members) if (m.type === 'medic' && !m.leader) heal += TYPES.medic.heal * m.star;
      if (heal) for (const m of p.members) m.hp = Math.min(m.max, m.hp + heal * dt);
    }

    // 공간 격자
    this.mGrid.clear(); this.zGrid.clear();
    for (const p of players) if (p.alive) p.members.forEach((m, i) => { m.owner = p; m.idx = i; this.mGrid.add(m, m.x, m.y); });
    for (const z of this.zombies) this.zGrid.add(z, z.x, z.y);

    // 좀비
    for (const z of this.zombies) {
      z.rt -= dt;
      if (z.rt <= 0) {
        z.rt = rand(0.4, 0.8);
        let best = null, bd = 620 * 620;
        for (const p of players) {
          if (!p.alive || p.inv > 0) continue;
          for (let i = 0; i < p.members.length; i += 3) {
            const m = p.members[i], d = d2(z.x, z.y, m.x, m.y);
            if (d < bd) { bd = d; best = m; }
          }
        }
        z.tgt = best;
        if (!best && (Math.random() < 0.3 || d2(z.x, z.y, z.tx, z.ty) < 900)) { z.tx = clamp(z.x + rand(-300, 300), 40, W - 40); z.ty = clamp(z.y + rand(-300, 300), 40, H - 40); }
      }
      let tx = z.tx, ty = z.ty, sp = z.spd * 0.45;
      if (z.tgt && !z.tgt.dead && z.tgt.owner && z.tgt.owner.alive) { tx = z.tgt.x; ty = z.tgt.y; sp = z.spd; }
      const dx = tx - z.x, dy = ty - z.y, d = Math.hypot(dx, dy);
      if (d > 1) { z.x += (dx / d) * sp * dt; z.y += (dy / d) * sp * dt; }
      this.mGrid.query(z.x, z.y, z.r + MR, m => {
        if (m.owner.inv <= 0 && d2(z.x, z.y, m.x, m.y) < (z.r + MR) ** 2) this.damage(m, z.dmg * dt, null);
      });
    }

    // 사격
    for (const p of players) {
      if (!p.alive) continue;
      for (const m of p.members) {
        m.cd -= dt;
        if (m.cd > 0) continue;
        const T = TYPES[m.type];
        const tg = this.findTarget(m, p, T.range);
        if (!tg) { m.cd = 0; continue; }
        m.cd += 1 / T.rate;
        if (m.cd < 0) m.cd = 0;
        m.fired = this.tick;
        const lead = Math.sqrt(d2(m.x, m.y, tg.x, tg.y)) / T.spd;
        const ox = tg.z ? 0 : (tg.x - (tg.px ?? tg.x)) / dt * lead * 0.5;
        const oy = tg.z ? 0 : (tg.y - (tg.py ?? tg.y)) / dt * lead * 0.5;
        m.ang = Math.atan2(tg.y + oy - m.y, tg.x + ox - m.x);
        for (let k = 0; k < T.n; k++) {
          const a = m.ang + (Math.random() - 0.5) * 2 * T.spread;
          this.bullets.push({
            x: m.x + Math.cos(a) * 14, y: m.y + Math.sin(a) * 14, vx: Math.cos(a) * T.spd, vy: Math.sin(a) * T.spd,
            dmg: T.dmg * STAR_DMG[m.star] * (m.leader ? 1.2 : 1), o: p, life: (T.range / T.spd) * 1.15,
            ti: TYPE_IDX[m.type], splash: T.splash ? T.splash * (0.8 + m.star * 0.2) : 0, hs: T.pierce ? new Set() : null,
          });
        }
      }
    }
    for (const p of players) if (p.alive) for (const m of p.members) { m.px = m.x; m.py = m.y; }

    // 총알
    for (const b of this.bullets) {
      const x0 = b.x, y0 = b.y;
      b.x += b.vx * dt; b.y += b.vy * dt; b.life -= dt;
      const mx = (x0 + b.x) / 2, my = (y0 + b.y) / 2, rr = Math.hypot(b.vx, b.vy) * dt / 2 + 30;
      let hit = null;
      this.zGrid.query(mx, my, rr, z => {
        if (z.dead || (b.hs && b.hs.has(z.id))) return;
        if (segDist2(z.x, z.y, x0, y0, b.x, b.y) < (z.r + 3) ** 2) { hit = z; return false; }
      });
      if (!hit) this.mGrid.query(mx, my, rr, m => {
        if (m.owner === b.o || m.owner.inv > 0 || m.dead || (b.hs && b.hs.has(m.id))) return;
        if (segDist2(m.x, m.y, x0, y0, b.x, b.y) < (MR + 3) ** 2) { hit = m; return false; }
      });
      if (hit) {
        if (b.splash) { this.explode(hit.x, hit.y, b.splash, b.dmg, b.o); b.dead = true; }
        else { this.damage(hit, b.dmg, b.o); if (b.hs) b.hs.add(hit.id); else b.dead = true; }
      } else if (b.life <= 0) {
        if (b.splash) this.explode(b.x, b.y, b.splash * 0.7, b.dmg * 0.7, b.o);
        b.dead = true;
      }
    }
    this.bullets = this.bullets.filter(b => !b.dead);
    this.zombies = this.zombies.filter(z => !z.dead);

    // 머리 충돌 (slither 규칙)
    const dying = new Map();
    for (const p of players) {
      if (!p.alive || p.inv > 0) continue;
      const h = p.members[0];
      this.mGrid.query(h.x, h.y, 30, o => {
        if (o.owner === p || o.owner.inv > 0 || !o.owner.alive) return;
        if (d2(h.x, h.y, o.x, o.y) > 24 * 24) return;
        if (o.idx === 0) {
          const a = p.members.length, b = o.owner.members.length;
          if (a <= b) dying.set(p, o.owner);
          if (b <= a) dying.set(o.owner, p);
        } else dying.set(p, o.owner);
        return false;
      });
    }

    // 포위 섬멸: 머리가 자기 몸에 닿아 고리가 생기면 안쪽을 전부 처치
    for (const p of players) {
      if (!p.alive || p.loopCd > 0 || p.members.length < 9 || dying.has(p)) continue;
      const h = p.members[0];
      for (let k = 7; k < p.members.length; k++) {
        if (d2(h.x, h.y, p.members[k].x, p.members[k].y) > 32 * 32) continue;
        const poly = p.members.slice(0, k + 1);
        let n = 0;
        for (const z of this.zombies) if (inPoly(z.x, z.y, poly)) { this.damage(z, 1e6, p); n++; }
        for (const o of players) {
          if (o === p || !o.alive || o.inv > 0) continue;
          const oh = o.members[0];
          if (inPoly(oh.x, oh.y, poly)) { dying.set(o, p); n += 5; }
        }
        this.pickups = this.pickups.filter(pk => { if (inPoly(pk.x, pk.y, poly)) { this.addMember(p, pk.type, pk.star); n++; return false; } return true; });
        if (n > 0) {
          p.loopCd = 2;
          p.score += n * 3;
          p.events.push({ t: 'loop', n });
          this.fx.push([3, h.x | 0, h.y | 0, poly.map(m => [m.x | 0, m.y | 0])]);
        }
        break;
      }
    }
    this.zombies = this.zombies.filter(z => !z.dead);

    // 캐릭터 사망 처리: 앞에서 죽으면 뒤쪽은 끊겨서 맵에 흩어짐
    for (const p of players) {
      if (!p.alive) continue;
      if (p.members[0].dead) { dying.set(p, p.members[0].killer || null); continue; }
      const i = p.members.findIndex(m => m.dead);
      if (i > 0) {
        const cut = p.members.splice(i);
        this.fx.push([1, cut[0].x | 0, cut[0].y | 0]);
        for (let j = 1; j < cut.length; j++) this.dropPickup(cut[j].type, cut[j].star, cut[j].x, cut[j].y);
        if (cut.length > 1) p.events.push({ t: 'cut', n: cut.length - 1 });
      }
    }
    for (const [p, k] of dying) this.killPlayer(p, k);

    // 구출
    for (const p of players) {
      if (!p.alive) continue;
      const h = p.members[0];
      for (const pk of this.pickups) {
        if (pk.taken || d2(h.x, h.y, pk.x, pk.y) > 30 * 30) continue;
        pk.taken = true;
        this.addMember(p, pk.type, pk.star);
        p.score += RAR_PTS[TYPES[pk.type].rar] * pk.star;
        p.events.push({ t: 'rescue', type: pk.type, star: pk.star });
        if (TYPES[pk.type].rar === 3) this.feed.push({ sys: `${p.name} 님이 전설 ${TYPES[pk.type].name} 구출!` });
      }
    }
    for (const pk of this.pickups) pk.life -= dt;
    this.pickups = this.pickups.filter(pk => !pk.taken && pk.life > 0);

    // 보충
    const alive = players.filter(p => p.alive).length;
    const zWant = 150 + alive * 8;
    for (let i = 0; i < 4 && this.zombies.length < zWant; i++) this.spawnZombie();
    if (this.pickups.filter(pk => pk.life > 1e8).length < 70 && Math.random() < 0.3) this.spawnPickup();

    if (this.tick % SEND_EVERY === 0) this.broadcast(players);
  }

  // ---------- 네트워크 ----------
  broadcast(players) {
    const full = this.tick % 15 === 0;
    let lb = null, mm = null;
    if (full) {
      lb = players.filter(p => p.alive).sort((a, b) => b.score - a.score).slice(0, 10).map(p => [p.id, p.name, p.score, p.color]);
      mm = players.filter(p => p.alive).map(p => [p.id, Math.round(p.members[0].x / W * 1000), Math.round(p.members[0].y / H * 1000), p.members.length, p.color]);
    }
    const feed = this.feed; this.feed = [];
    const fx = this.fx; this.fx = [];
    for (const me of players) {
      if (me.bot || !me.ws || me.ws.readyState !== 1) { me.events = []; me.hits = []; continue; }
      if (me.ws.bufferedAmount > 512 * 1024) continue;
      if (me.alive) { me.camX = me.members[0].x; me.camY = me.members[0].y; }
      const cx = me.camX, cy = me.camY, R2 = VIEW * VIEW;
      const near = (x, y) => d2(x, y, cx, cy) < R2;
      const ps = [];
      for (const p of players) {
        if (!p.alive) continue;
        const ms = [];
        for (const m of p.members) if (near(m.x, m.y)) ms.push([m.id, TYPE_IDX[m.type], m.star, m.x | 0, m.y | 0, Math.round(m.hp / m.max * 100), Math.round(m.ang * 100), m.hitT > 0 ? 1 : 0, m.leader ? 1 : 0, this.tick - (m.fired || -99) < SEND_EVERY ? 1 : 0]);
        if (ms.length) ps.push({ i: p.id, n: p.name, c: p.color, v: p.inv > 0 ? 1 : 0, l: p.members.length, m: ms });
      }
      const msg = {
        t: 's', tk: this.tick,
        me: { a: me.alive ? 1 : 0, e: Math.round(me.energy * 100), s: me.score, k: me.kills, l: me.members.length, x: cx | 0, y: cy | 0 },
        p: ps,
        z: this.zombies.filter(z => near(z.x, z.y)).map(z => [z.id, z.k, z.x | 0, z.y | 0]),
        b: this.bullets.filter(b => near(b.x, b.y)).map(b => [b.x | 0, b.y | 0, b.vx | 0, b.vy | 0, b.ti]),
        k: this.pickups.filter(pk => near(pk.x, pk.y)).map(pk => [pk.id, TYPE_IDX[pk.type], pk.star, pk.x | 0, pk.y | 0, pk.life < 6 ? 1 : 0]),
        fx: fx.filter(f => near(f[1], f[2])),
      };
      if (me.events.length) msg.ev = me.events;
      if (me.hits.length) msg.h = me.hits;
      if (feed.length) msg.f = feed;
      if (lb) { msg.lb = lb; msg.mm = mm; }
      me.events = []; me.hits = [];
      me.ws.send(JSON.stringify(msg));
    }
  }
}

module.exports = { Game, TICK, W, H, TYPES };

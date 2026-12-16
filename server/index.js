'use strict';
const http = require('http');
const fs = require('fs');
const path = require('path');
const { WebSocketServer } = require('ws');
const { Game, TICK } = require('./game');

const PORT = process.env.PORT || 3000;
const PUB = path.join(__dirname, '..', 'public');
const MIME = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8', '.png': 'image/png', '.svg': 'image/svg+xml', '.ico': 'image/x-icon' };

const server = http.createServer((req, res) => {
  let u;
  try { u = decodeURIComponent(req.url.split('?')[0]); } catch { res.writeHead(400); return res.end(); }
  if (u === '/') u = '/index.html';
  if (u === '/health') { res.writeHead(200); return res.end('ok'); }
  const f = path.normalize(path.join(PUB, u));
  if (!f.startsWith(PUB + path.sep)) { res.writeHead(403); return res.end(); }
  fs.readFile(f, (e, d) => {
    if (e) { res.writeHead(404); return res.end('not found'); }
    res.writeHead(200, { 'Content-Type': MIME[path.extname(f)] || 'application/octet-stream', 'Cache-Control': 'no-cache' });
    res.end(d);
  });
});

const game = new Game();
const wss = new WebSocketServer({ server, path: '/ws', maxPayload: 4096 });

wss.on('connection', ws => {
  let p = null;
  ws.on('message', raw => {
    let msg;
    try { msg = JSON.parse(raw); } catch { return; }
    if (!msg || typeof msg !== 'object') return;
    if (msg.t === 'join' && !p) {
      const name = String(msg.name || '').replace(/[<>]/g, '').trim().slice(0, 12);
      p = game.addHuman(name, ws);
      ws.send(JSON.stringify({ t: 'init', id: p.id, ...game.meta() }));
    } else if (!p) {
      return;
    } else if (msg.t === 'in') {
      if (typeof msg.a === 'number' && Number.isFinite(msg.a)) p.tgt = msg.a;
      p.boost = !!msg.b;
    } else if (msg.t === 'respawn' && !p.alive) {
      game.spawn(p);
    }
  });
  ws.on('close', () => { if (p) game.removePlayer(p); p = null; });
  ws.on('error', () => {});
});

setInterval(() => {
  try { game.update(); } catch (e) { console.error(e); }
}, 1000 / TICK);

server.listen(PORT, () => console.log(`라스트 라인 서버: http://localhost:${PORT}`));

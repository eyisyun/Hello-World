// 퇴근 박살: Firebase 백엔드 어댑터
// 게임(game/index.html)이 쓰는 서버 API(db / room / user)를 Firebase로 똑같이 제공합니다.
//   db   → Cloud Firestore   (랭킹, 도전장, 동료 목록)
//   room → Realtime Database (접속자, 실시간 대전 초대, 대전방)
//   user → Firebase 익명 로그인 (기기별 계정)
// 빌드: app/scripts/copy-web.mjs 가 esbuild로 www/fb/fb.js 에 묶습니다.
import { initializeApp } from 'firebase/app';
import {
  initializeAuth, indexedDBLocalPersistence, browserLocalPersistence,
  signInAnonymously, connectAuthEmulator, deleteUser,
} from 'firebase/auth';
import {
  initializeFirestore, connectFirestoreEmulator, doc, getDoc, setDoc, deleteDoc,
  collection, query, where, orderBy, limit, onSnapshot, getDocs,
} from 'firebase/firestore';
import {
  getDatabase, connectDatabaseEmulator, ref, set, remove, push, onValue, onChildAdded,
  onDisconnect, serverTimestamp, query as rq, orderByChild, startAt,
} from 'firebase/database';

const TOPICS = new Set(['inv', 'acc', 'dec', 'bomb', 'emo']);
const withTimeout = (p, ms, what) => Promise.race([p, new Promise((_, no) => setTimeout(() => no(new Error(what + ' timeout')), ms))]);
const clean = v => (v === undefined ? null : JSON.parse(JSON.stringify(v)));
const rid = () => Math.random().toString(36).slice(2, 10) + Date.now().toString(36).slice(-4);
const safeKey = s => String(s).replace(/[.#$\[\]\/]/g, '_').slice(0, 80) || '_';

async function start(cfg) {
  if (!cfg || !cfg.firebase) throw new Error('no firebase config');
  const app = initializeApp(cfg.firebase);
  // initializeAuth(팝업 리졸버 없이): iOS WKWebView에서 getAuth()가 멈추는 문제를 피함
  const auth = initializeAuth(app, { persistence: [indexedDBLocalPersistence, browserLocalPersistence] });
  const fs = initializeFirestore(app, { ignoreUndefinedProperties: true });
  const rtdb = getDatabase(app);
  if (cfg.emulator) {
    const h = cfg.emulator.host || '127.0.0.1';
    connectAuthEmulator(auth, `http://${h}:${cfg.emulator.auth || 9099}`, { disableWarnings: true });
    connectFirestoreEmulator(fs, h, cfg.emulator.firestore || 8080);
    connectDatabaseEmulator(rtdb, h, cfg.emulator.database || 9000);
  }
  await withTimeout(auth.authStateReady(), 15000, 'auth');
  if (!auth.currentUser) await withTimeout(signInAnonymously(auth), 15000, 'sign-in');
  const uid = auth.currentUser.uid;

  // 서버 시간 보정값 (메시지를 '입장 이후 것만' 받기 위해)
  let offset = 0;
  onValue(ref(rtdb, '.info/serverTimeOffset'), s => { offset = s.val() || 0; });
  const now = () => Date.now() + offset;
  const tabPeer = 'p' + rid();

  /* ---------- db (Firestore) ---------- */
  const snapOf = s => ({ id: s.id, exists: s.exists(), data: () => s.data() });
  const qsOf = s => ({
    docs: s.docs.map(d => ({ id: d.id, exists: true, data: () => d.data() })),
    size: s.size, empty: s.empty, metadata: { fromCache: s.metadata.fromCache },
  });
  const docApi = path => {
    const r = doc(fs, path);
    return {
      id: r.id, path,
      get: async () => snapOf(await getDoc(r)),
      set: v => setDoc(r, v),
      delete: () => deleteDoc(r),
      onSnapshot: (cb, err) => onSnapshot(r, s => cb(snapOf(s)), err),
    };
  };
  const q = (path, cons) => ({
    path,
    where: (f, o, v) => q(path, [...cons, where(f, o, v)]),
    orderBy: (f, d) => q(path, [...cons, orderBy(f, d || 'asc')]),
    limit: n => q(path, [...cons, limit(n)]),
    get: async () => qsOf(await getDocs(query(collection(fs, path), ...cons))),
    onSnapshot: (cb, err) => onSnapshot(query(collection(fs, path), ...cons), s => cb(qsOf(s)), e => { if (err) err(e); }),
    doc: id => docApi(path + '/' + id),
  });
  const db = { doc: docApi, collection: p => q(p, []) };

  /* ---------- room (Realtime Database) ---------- */
  function makeRoom(name) {
    const base = 'rooms/' + safeKey(name);
    const me = tabPeer; // 로비와 대전방에서 같은 접속 ID (Claude room과 같은 동작)
    const pref = ref(rtdb, base + '/peers/' + me);
    const pdc = onDisconnect(pref);
    pdc.remove();
    const joinedAt = now();
    let peers = [], peersOn = false, msgsOn = false, closed = false;
    const peerCbs = [], topicCbs = {}, unsubs = [], mine = new Set();
    const listPeers = v => Object.entries(v || {}).map(([peer, p]) => ({
      peer, by: p.by, kind: p.kind || 'viewer', presence: p.p || {},
      isMe: p.by === uid, sameTab: peer === me,
    }));
    const watchPeers = () => {
      if (peersOn) return; peersOn = true;
      unsubs.push(onValue(ref(rtdb, base + '/peers'), s => {
        peers = listPeers(s.val());
        for (const cb of peerCbs.slice()) { try { cb({ peers }); } catch (e) { console.error(e); } }
      }));
    };
    const watchMsgs = () => {
      if (msgsOn) return; msgsOn = true;
      const mq = rq(ref(rtdb, base + '/msgs'), orderByChild('t'), startAt(joinedAt - 2000));
      unsubs.push(onChildAdded(mq, s => {
        const m = s.val();
        if (!m || m.peer === me || closed) return;
        const cbs = topicCbs[m.topic];
        if (!cbs) return;
        const ev = { peer: m.peer, by: m.by, data: m.data || {}, isMe: m.by === uid, sameTab: false, t: m.t };
        for (const cb of cbs.slice()) { try { cb(ev); } catch (e) { console.error(e); } }
      }));
    };
    return {
      self: me,
      presence(obj) {
        if (closed) return Promise.resolve();
        return set(pref, { by: uid, kind: 'viewer', p: clean(obj) || {}, t: serverTimestamp() }).catch(e => console.warn('presence', e));
      },
      onPeers(cb) { peerCbs.push(cb); watchPeers(); if (peers.length) setTimeout(() => cb({ peers }), 0); return () => { const i = peerCbs.indexOf(cb); if (i >= 0) peerCbs.splice(i, 1); }; },
      peers() { return peers; },
      on(topic, cb) { (topicCbs[topic] = topicCbs[topic] || []).push(cb); watchMsgs(); return () => { const a = topicCbs[topic]; const i = a ? a.indexOf(cb) : -1; if (i >= 0) a.splice(i, 1); }; },
      emit(topic, data) {
        if (closed || !TOPICS.has(topic)) return Promise.resolve();
        const r = push(ref(rtdb, base + '/msgs'));
        mine.add(r);
        onDisconnect(r).remove();
        setTimeout(() => { mine.delete(r); remove(r).catch(() => {}); }, 30000);
        return set(r, { by: uid, peer: me, topic, data: clean(data) || {}, t: serverTimestamp() }).catch(e => console.warn('emit', e));
      },
      async leave() {
        if (closed) return; closed = true;
        unsubs.forEach(u => { try { u(); } catch (e) {} });
        peerCbs.length = 0;
        for (const k in topicCbs) delete topicCbs[k];
        try { await pdc.cancel(); } catch (e) {}
        await remove(pref).catch(() => {});
        for (const r of mine) remove(r).catch(() => {});
        mine.clear();
      },
    };
  }
  let lobby = null;
  const roomApi = () => {
    if (!lobby) { lobby = makeRoom('lobby'); lobby.join = name => makeRoom('m_' + name); }
    return lobby;
  };

  /* ---------- user ---------- */
  const user = { id: async () => uid, can: async () => true, kind: 'firebase' };

  // 계정·데이터 삭제 (스토어 요구사항): 랭킹, 도전장, 동료 목록을 지우고 익명 계정도 없앤다
  async function deleteAccount() {
    const fav = 'data/users/' + uid + '/lists/fav';
    const qs = await getDocs(collection(fs, fav)).catch(() => null);
    if (qs) for (const d of qs.docs) await deleteDoc(doc(fs, fav + '/' + d.id)).catch(() => {});
    for (const p of ['rank/', 'duel/']) await deleteDoc(doc(fs, p + uid)).catch(() => {});
    await deleteUser(auth.currentUser);
  }

  return {
    kind: 'firebase', uid, deleteAccount,
    async use(name) {
      if (name === 'db') return db;
      if (name === 'user') return user;
      if (name === 'room') return roomApi();
      throw Object.assign(new Error('unavailable: ' + name), { code: 'unavailable' });
    },
  };
}

window.TGFB = { start };

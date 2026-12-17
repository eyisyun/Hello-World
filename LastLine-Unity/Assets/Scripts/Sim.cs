using System.Collections.Generic;
using UnityEngine;
using static LastLine.GameData;

namespace LastLine
{
    public sealed class Member
    {
        public int Id, Type, Star, Idx;
        public Vector2 Pos, Prev;
        public float Hp, Max, Cd, Ang, HitT, FiredT = 9f;
        public bool Leader, Dead;
        public Player Owner, Killer;
    }

    public sealed class Player
    {
        public int Id, Team;
        public string Name;
        public bool Bot, Alive;
        public readonly List<Member> Members = new List<Member>();
        public float Ang, Tgt, Energy = 1f, Inv, LoopCd, Respawn;
        public bool Boost;
        public int Score, Kills, Best;
        public Vector2 DeathPos;
        // bot brain
        public float AiT, AiSkill;
        public Vector2 AiTarget;
        public bool AiBoost, AiCareless;
        public Member Head => Members.Count > 0 ? Members[0] : null;
    }

    public sealed class Zombie
    {
        public int Id, Kind, Pts;
        public Vector2 Pos, Wander;
        public float Hp, Max, R, Speed, Dmg, Rt, HitT;
        public bool Dead;
        public Member Target;
    }

    public sealed class Bullet
    {
        public Vector2 Pos, Vel;
        public float Dmg, Life, Splash;
        public int Type;
        public Player Owner;
        public HashSet<int> Hits;
        public bool Dead;
    }

    public sealed class Pickup
    {
        public int Id, Type, Star;
        public Vector2 Pos;
        public float Life;
        public bool Taken;
        public bool Permanent => Life > 1e8f;
    }

    public enum Ev { Shot, ZombieDie, MemberHit, Explode, Merge, Rescue, Loop, Cut, PlayerDie, Kill, Legend }

    public struct SimEvent
    {
        public Ev Kind;
        public Vector2 Pos;
        public float Ang, F;
        public int A, B;
        public Player P, Q;
        public Member M;
        public List<Vector2> Poly;
    }

    sealed class Grid<T> where T : class
    {
        readonly float cs;
        readonly Dictionary<long, List<T>> cells = new Dictionary<long, List<T>>();
        readonly Stack<List<T>> spare = new Stack<List<T>>();
        public Grid(float cellSize) { cs = cellSize; }
        static long Key(int x, int y) => (long)x * 100003L + y;

        public void Clear()
        {
            foreach (var l in cells.Values) { l.Clear(); spare.Push(l); }
            cells.Clear();
        }

        public void Add(T o, Vector2 p)
        {
            long k = Key(Mathf.FloorToInt(p.x / cs), Mathf.FloorToInt(p.y / cs));
            if (!cells.TryGetValue(k, out var l)) { l = spare.Count > 0 ? spare.Pop() : new List<T>(); cells[k] = l; }
            l.Add(o);
        }

        // Visit every object in cells overlapping the circle; return false from fn to stop.
        public void Query(Vector2 p, float r, System.Func<T, bool> fn)
        {
            int x0 = Mathf.FloorToInt((p.x - r) / cs), x1 = Mathf.FloorToInt((p.x + r) / cs);
            int y0 = Mathf.FloorToInt((p.y - r) / cs), y1 = Mathf.FloorToInt((p.y + r) / cs);
            for (int cx = x0; cx <= x1; cx++)
                for (int cy = y0; cy <= y1; cy++)
                    if (cells.TryGetValue(Key(cx, cy), out var l))
                        for (int i = 0; i < l.Count; i++)
                            if (!fn(l[i])) return;
        }
    }

    // The game rules, ported from the web server. Pure simulation: no rendering, no Unity objects.
    public sealed class Sim
    {
        public readonly List<Player> Players = new List<Player>();
        public readonly List<Zombie> Zombies = new List<Zombie>();
        public readonly List<Bullet> Bullets = new List<Bullet>();
        public readonly List<Pickup> Pickups = new List<Pickup>();
        public readonly List<SimEvent> Events = new List<SimEvent>();
        public readonly List<string> Feed = new List<string>();
        public Player Human;
        public float Time;
        public int ZombieBase = 150;

        readonly Grid<Member> mGrid = new Grid<Member>(100);
        readonly Grid<Zombie> zGrid = new Grid<Zombie>(100);
        readonly Dictionary<Player, Player> dying = new Dictionary<Player, Player>();
        readonly Stack<Bullet> bulletPool = new Stack<Bullet>();
        int nextId = 1;
        readonly System.Random rng;

        public Sim(int seed, string humanName, int bots)
        {
            rng = new System.Random(seed);
            for (int i = 0; i < 70; i++) SpawnPickup(false);
            Human = AddPlayer(humanName, false, 0);
            for (int i = 0; i < bots; i++) AddPlayer(BotNames[i % BotNames.Length], true, i + 1);
            for (int i = 0; i < 120; i++) SpawnZombie();
        }

        // ---------- helpers ----------
        float Rand(float a, float b) => a + (float)rng.NextDouble() * (b - a);
        float R01() => (float)rng.NextDouble();
        static float D2(Vector2 a, Vector2 b) => (a - b).sqrMagnitude;
        static float AngDiff(float a, float b)
        {
            float d = a - b;
            while (d > Mathf.PI) d -= 2 * Mathf.PI;
            while (d < -Mathf.PI) d += 2 * Mathf.PI;
            return d;
        }

        int RollType()
        {
            float r = R01() * 100f;
            for (int i = 0; i < 4; i++)
            {
                if (r < RarWeight[i]) return PickOfRarity(i);
                r -= RarWeight[i];
            }
            return Pistol;
        }

        int PickOfRarity(int rar)
        {
            int n = 0;
            foreach (var t in Jobs) if (t.Rar == rar) n++;
            int k = rng.Next(n);
            for (int i = 0; i < Jobs.Length; i++) if (Jobs[i].Rar == rar && k-- == 0) return i;
            return Pistol;
        }

        static float SegDist2(Vector2 p, Vector2 a, Vector2 b)
        {
            Vector2 d = b - a;
            float l = d.sqrMagnitude;
            float t = l > 0 ? Mathf.Clamp01(Vector2.Dot(p - a, d) / l) : 0;
            return D2(p, a + d * t);
        }

        static bool InPoly(Vector2 p, List<Vector2> poly)
        {
            bool inside = false;
            for (int i = 0, j = poly.Count - 1; i < poly.Count; j = i++)
            {
                Vector2 a = poly[i], b = poly[j];
                if ((a.y > p.y) != (b.y > p.y) && p.x < (b.x - a.x) * (p.y - a.y) / (b.y - a.y) + a.x) inside = !inside;
            }
            return inside;
        }

        void Emit(SimEvent e) => Events.Add(e);

        Member MakeMember(int type, int star, Vector2 pos, bool leader)
        {
            float hp = (leader ? 240f : RarHp[Jobs[type].Rar]) * StarHp[star];
            return new Member { Id = nextId++, Type = type, Star = star, Pos = pos, Prev = pos, Hp = hp, Max = hp, Cd = R01() * 0.4f, Leader = leader };
        }

        // ---------- players ----------
        Player AddPlayer(string name, bool bot, int team)
        {
            var p = new Player { Id = nextId++, Name = name, Bot = bot, Team = team, AiSkill = Rand(0.55f, 0.97f) };
            Players.Add(p);
            Spawn(p);
            return p;
        }

        public void Spawn(Player p)
        {
            Vector2 best = new Vector2(W / 2, H / 2);
            float bs = -1;
            for (int i = 0; i < 24; i++)
            {
                var c = new Vector2(Rand(300, W - 300), Rand(300, H - 300));
                float md = 1e12f;
                foreach (var o in Players) if (o.Alive && o != p) md = Mathf.Min(md, D2(c, o.Head.Pos));
                if (md > bs) { bs = md; best = c; }
            }
            p.Ang = p.Tgt = Rand(-Mathf.PI, Mathf.PI);
            var back = new Vector2(-Mathf.Cos(p.Ang), -Mathf.Sin(p.Ang)) * SP;
            p.Members.Clear();
            p.Members.Add(MakeMember(Pistol, 1, best, true));
            p.Members.Add(MakeMember(Pistol, 1, best + back, false));
            p.Members.Add(MakeMember(PickOfRarity(0), 1, best + back * 2, false));
            foreach (var m in p.Members) m.Owner = p;
            p.Alive = true; p.Inv = 3; p.Energy = 1; p.Score = 0; p.Kills = 0; p.Best = 3; p.LoopCd = 0;
            p.AiTarget = best;
        }

        void KillPlayer(Player p, Player killer)
        {
            if (!p.Alive) return;
            p.Alive = false;
            p.Respawn = 3;
            var h = p.Head;
            p.DeathPos = h.Pos;
            foreach (var m in p.Members)
                DropPickup(m.Leader ? Pistol : m.Type, m.Star, m.Pos + new Vector2(Rand(-12, 12), Rand(-12, 12)));
            if (killer != null && killer != p)
            {
                killer.Kills++;
                killer.Score += 50 + Mathf.FloorToInt(p.Score * 0.25f);
                Emit(new SimEvent { Kind = Ev.Kill, P = killer, Q = p, Pos = h.Pos });
            }
            Feed.Add(killer != null ? $"<color={Palette.Html(Palette.Teams[killer.Team])}>{killer.Name}</color> → <color={Palette.Html(Palette.Teams[p.Team])}>{p.Name}</color>"
                                    : $"<color={Palette.Html(Palette.Goo)}>좀비 떼</color> → <color={Palette.Html(Palette.Teams[p.Team])}>{p.Name}</color>");
            Emit(new SimEvent { Kind = Ev.PlayerDie, P = p, Q = killer, Pos = h.Pos, A = p.Members.Count });
            p.Members.Clear();
        }

        void AddMember(Player p, int type, int star)
        {
            var t = p.Members[p.Members.Count - 1];
            var prev = p.Members.Count >= 2 ? p.Members[p.Members.Count - 2] : p.Members[0];
            Vector2 d = t.Pos - prev.Pos;
            if (p.Members.Count == 1 || d.sqrMagnitude < 0.01f) d = new Vector2(-Mathf.Cos(p.Ang), -Mathf.Sin(p.Ang));
            else d.Normalize();
            var m = MakeMember(type, star, t.Pos + d * SP, false);
            m.Owner = p;
            p.Members.Add(m);
            MergeCheck(p);
            p.Best = Mathf.Max(p.Best, p.Members.Count);
        }

        // three of the same job and star merge into one of the next star
        readonly Dictionary<int, List<int>> groups = new Dictionary<int, List<int>>();
        void MergeCheck(Player p)
        {
            for (;;)
            {
                foreach (var g in groups.Values) g.Clear();
                List<int> found = null;
                for (int i = 1; i < p.Members.Count; i++)
                {
                    var m = p.Members[i];
                    if (m.Star >= 3) continue;
                    int k = m.Type * 10 + m.Star;
                    if (!groups.TryGetValue(k, out var g)) groups[k] = g = new List<int>();
                    g.Add(i);
                    if (g.Count == 3) { found = g; break; }
                }
                if (found == null) return;
                var first = p.Members[found[0]];
                var nm = MakeMember(first.Type, first.Star + 1, first.Pos, false);
                nm.Owner = p;
                p.Members[found[0]] = nm;
                p.Members.RemoveAt(found[2]);
                p.Members.RemoveAt(found[1]);
                p.Score += RarPts[Jobs[nm.Type].Rar] * nm.Star * 2;
                Emit(new SimEvent { Kind = Ev.Merge, P = p, Pos = nm.Pos, A = nm.Type, B = nm.Star, M = nm });
            }
        }

        // ---------- world objects ----------
        void SpawnPickup(bool announce)
        {
            int type = RollType();
            Pickups.Add(new Pickup { Id = nextId++, Type = type, Star = 1, Pos = new Vector2(Rand(80, W - 80), Rand(80, H - 80)), Life = 1e9f });
            if (announce && Jobs[type].Rar == 3)
            {
                Feed.Add($"<color={Palette.Html(Palette.Rarity[3])}>전설 생존자 {Jobs[type].Name} 출현!</color>");
                Emit(new SimEvent { Kind = Ev.Legend, A = type });
            }
        }

        void DropPickup(int type, int star, Vector2 pos)
        {
            pos.x = Mathf.Clamp(pos.x, 30, W - 30);
            pos.y = Mathf.Clamp(pos.y, 30, H - 30);
            Pickups.Add(new Pickup { Id = nextId++, Type = type, Star = star, Pos = pos, Life = 30 });
        }

        void SpawnZombie()
        {
            for (int tries = 0; tries < 10; tries++)
            {
                var c = new Vector2(Rand(40, W - 40), Rand(40, H - 40));
                bool ok = true;
                foreach (var p in Players) if (p.Alive && D2(c, p.Head.Pos) < 650f * 650f) { ok = false; break; }
                if (!ok) continue;
                float r = R01();
                int k = r < 0.7f ? 0 : r < 0.9f ? 1 : 2;
                var K = Zombies_[k];
                Zombies.Add(new Zombie { Id = nextId++, Kind = k, Pos = c, Wander = c, Hp = K.Hp, Max = K.Hp, R = K.R, Speed = K.Speed, Dmg = K.Dmg, Pts = K.Pts });
                return;
            }
        }
        static ZombieKind[] Zombies_ => GameData.Zombies;

        // ---------- combat ----------
        void DamageZombie(Zombie z, float dmg, Player owner)
        {
            if (z.Dead) return;
            z.Hp -= dmg;
            z.HitT = 0.1f;
            if (z.Hp <= 0)
            {
                z.Dead = true;
                if (owner != null) owner.Score += z.Pts;
                Emit(new SimEvent { Kind = Ev.ZombieDie, Pos = z.Pos, A = z.Kind, P = owner });
                if (R01() < (z.Kind == 2 ? 0.45f : 0.05f)) DropPickup(RollType(), 1, z.Pos);
            }
        }

        void DamageMember(Member m, float dmg, Player owner)
        {
            if (m.Dead) return;
            m.Hp -= dmg;
            m.HitT = 0.12f;
            if (owner != null) Emit(new SimEvent { Kind = Ev.MemberHit, Pos = m.Pos, M = m, F = dmg });
            if (m.Hp <= 0) { m.Dead = true; m.Killer = owner; }
        }

        void Explode(Vector2 pos, float r, float dmg, Player owner)
        {
            Emit(new SimEvent { Kind = Ev.Explode, Pos = pos, F = r, P = owner });
            zGrid.Query(pos, r + 30, z => { if (D2(pos, z.Pos) < (r + z.R) * (r + z.R)) DamageZombie(z, dmg, owner); return true; });
            mGrid.Query(pos, r + MR, m =>
            {
                if (m.Owner != owner && m.Owner.Inv <= 0 && D2(pos, m.Pos) < (r + MR) * (r + MR)) DamageMember(m, dmg * 0.6f, owner);
                return true;
            });
        }

        object FindTarget(Member m, Player p, float range)
        {
            object best = null;
            float bd = range * range;
            zGrid.Query(m.Pos, range, z => { float d = D2(m.Pos, z.Pos); if (d < bd && !z.Dead) { bd = d; best = z; } return true; });
            mGrid.Query(m.Pos, range, o =>
            {
                if (o.Owner == p || o.Owner.Inv > 0) return true;
                float d = D2(m.Pos, o.Pos) * 0.85f; // enemy players slightly preferred
                if (d < bd) { bd = d; best = o; }
                return true;
            });
            return best;
        }

        // ---------- bots ----------
        void BotThink(Player p, float dt)
        {
            var h = p.Head;
            p.AiT -= dt;
            if (p.AiT <= 0)
            {
                p.AiT = Rand(0.2f, 0.4f);
                p.AiCareless = R01() > p.AiSkill;
                Pickup best = null;
                float bs = 0;
                foreach (var pk in Pickups)
                {
                    float d = Vector2.Distance(h.Pos, pk.Pos);
                    if (d > 1000) continue;
                    float s = (1 + Jobs[pk.Type].Rar * 2.5f) * pk.Star / (d + 60);
                    if (s > bs) { bs = s; best = pk; }
                }
                if (best != null) { p.AiTarget = best.Pos; p.AiBoost = Jobs[best.Type].Rar >= 2 && p.Energy > 0.4f; }
                else
                {
                    if (D2(h.Pos, p.AiTarget) < 150 * 150) p.AiTarget = new Vector2(Rand(300, W - 300), Rand(300, H - 300));
                    p.AiBoost = false;
                }
            }
            float tgt = Mathf.Atan2(p.AiTarget.y - h.Pos.y, p.AiTarget.x - h.Pos.x);
            if (!p.AiCareless)
            {
                float look = 95 + (p.Boost ? 70 : 0);
                bool Danger(float a)
                {
                    var q = h.Pos + new Vector2(Mathf.Cos(a), Mathf.Sin(a)) * look;
                    if (q.x < 70 || q.y < 70 || q.x > W - 70 || q.y > H - 70) return true;
                    bool hit = false;
                    mGrid.Query(q, 46, o => { if (o.Owner != p && o.Owner.Inv <= 0 && D2(q, o.Pos) < 46 * 46) { hit = true; return false; } return true; });
                    return hit;
                }
                if (Danger(p.Ang) || Danger(tgt))
                {
                    foreach (float off in new[] { 0.7f, -0.7f, 1.3f, -1.3f, 2f, -2f, 2.7f, -2.7f })
                        if (!Danger(p.Ang + off)) { tgt = p.Ang + off; break; }
                }
            }
            p.Tgt = tgt;
            p.Boost = p.AiBoost;
        }

        // ---------- main step ----------
        public void Step(float dt)
        {
            Time += dt;

            foreach (var p in Players)
            {
                if (!p.Alive)
                {
                    if (p.Bot) { p.Respawn -= dt; if (p.Respawn <= 0) Spawn(p); }
                    continue;
                }
                if (p.Bot) BotThink(p, dt);
            }

            // movement
            foreach (var p in Players)
            {
                if (!p.Alive) continue;
                bool boosting = p.Boost && p.Energy > 0.03f;
                p.Energy = boosting ? p.Energy - dt * 0.42f : Mathf.Min(1, p.Energy + dt * 0.16f);
                float turn = (boosting ? 3.0f : 4.4f) * dt;
                p.Ang += Mathf.Clamp(AngDiff(p.Tgt, p.Ang), -turn, turn);
                float spd = boosting ? 370 : 200;
                var h = p.Head;
                h.Prev = h.Pos;
                h.Pos.x = Mathf.Clamp(h.Pos.x + Mathf.Cos(p.Ang) * spd * dt, 20, W - 20);
                h.Pos.y = Mathf.Clamp(h.Pos.y + Mathf.Sin(p.Ang) * spd * dt, 20, H - 20);
                for (int i = 1; i < p.Members.Count; i++)
                {
                    Member a = p.Members[i - 1], m = p.Members[i];
                    m.Prev = m.Pos;
                    Vector2 d = a.Pos - m.Pos;
                    float dist = d.magnitude;
                    if (dist < 0.001f) continue;
                    float ex = dist - SP;
                    if (ex > 0)
                    {
                        float mv = ex > 40 ? Mathf.Min(ex, 600 * dt + ex * 0.2f) : ex;
                        m.Pos += d / dist * mv;
                    }
                }
                p.Inv -= dt; p.LoopCd -= dt;
                float heal = 0;
                foreach (var m in p.Members) { m.HitT -= dt; m.FiredT += dt; m.Dead = false; if (m.Type == Medic && !m.Leader) heal += Jobs[Medic].Heal * m.Star; }
                if (heal > 0) foreach (var m in p.Members) m.Hp = Mathf.Min(m.Max, m.Hp + heal * dt);
            }

            // spatial grids
            mGrid.Clear(); zGrid.Clear();
            foreach (var p in Players)
            {
                if (!p.Alive) continue;
                for (int i = 0; i < p.Members.Count; i++) { var m = p.Members[i]; m.Owner = p; m.Idx = i; mGrid.Add(m, m.Pos); }
            }
            foreach (var z in Zombies) zGrid.Add(z, z.Pos);

            // zombies
            foreach (var z in Zombies)
            {
                z.Rt -= dt; z.HitT -= dt;
                if (z.Rt <= 0)
                {
                    z.Rt = Rand(0.4f, 0.8f);
                    Member best = null;
                    float bd = 620 * 620;
                    foreach (var p in Players)
                    {
                        if (!p.Alive || p.Inv > 0) continue;
                        for (int i = 0; i < p.Members.Count; i += 3)
                        {
                            float d = D2(z.Pos, p.Members[i].Pos);
                            if (d < bd) { bd = d; best = p.Members[i]; }
                        }
                    }
                    z.Target = best;
                    if (best == null && (R01() < 0.3f || D2(z.Pos, z.Wander) < 900))
                        z.Wander = new Vector2(Mathf.Clamp(z.Pos.x + Rand(-300, 300), 40, W - 40), Mathf.Clamp(z.Pos.y + Rand(-300, 300), 40, H - 40));
                }
                Vector2 t = z.Wander;
                float sp = z.Speed * 0.45f;
                if (z.Target != null && !z.Target.Dead && z.Target.Owner != null && z.Target.Owner.Alive && z.Target.Owner.Members.Contains(z.Target)) { t = z.Target.Pos; sp = z.Speed; }
                Vector2 dz = t - z.Pos;
                float dl = dz.magnitude;
                if (dl > 1) z.Pos += dz / dl * sp * dt;
                var zz = z;
                mGrid.Query(z.Pos, z.R + MR, m =>
                {
                    if (m.Owner.Inv <= 0 && D2(zz.Pos, m.Pos) < (zz.R + MR) * (zz.R + MR)) { m.Hp -= zz.Dmg * dt; m.HitT = 0.12f; if (m.Hp <= 0) { m.Dead = true; m.Killer = null; } }
                    return true;
                });
            }

            // shooting
            foreach (var p in Players)
            {
                if (!p.Alive) continue;
                foreach (var m in p.Members)
                {
                    m.Cd -= dt;
                    if (m.Cd > 0) continue;
                    var T = Jobs[m.Type];
                    var tg = FindTarget(m, p, T.Range);
                    if (tg == null) { m.Cd = 0; continue; }
                    m.Cd += 1f / T.Rate;
                    if (m.Cd < 0) m.Cd = 0;
                    m.FiredT = 0;
                    Vector2 tp;
                    if (tg is Zombie z) tp = z.Pos;
                    else
                    {
                        var o = (Member)tg;
                        float lead = Vector2.Distance(m.Pos, o.Pos) / T.Speed;
                        tp = o.Pos + (o.Pos - o.Prev) / Mathf.Max(dt, 1e-4f) * lead * 0.5f;
                    }
                    m.Ang = Mathf.Atan2(tp.y - m.Pos.y, tp.x - m.Pos.x);
                    for (int k = 0; k < T.Count; k++)
                    {
                        float a = m.Ang + (R01() - 0.5f) * 2 * T.Spread;
                        var dir = new Vector2(Mathf.Cos(a), Mathf.Sin(a));
                        var b = bulletPool.Count > 0 ? bulletPool.Pop() : new Bullet();
                        b.Pos = m.Pos + dir * 14; b.Vel = dir * T.Speed;
                        b.Dmg = T.Dmg * StarDmg[m.Star] * (m.Leader ? 1.2f : 1f);
                        b.Owner = p; b.Life = T.Range / T.Speed * 1.15f; b.Type = m.Type;
                        b.Splash = T.Splash > 0 ? T.Splash * (0.8f + m.Star * 0.2f) : 0;
                        b.Dead = false;
                        if (T.Pierce) { if (b.Hits == null) b.Hits = new HashSet<int>(); else b.Hits.Clear(); }
                        else b.Hits = null;
                        Bullets.Add(b);
                    }
                    Emit(new SimEvent { Kind = Ev.Shot, M = m, P = p, Pos = m.Pos, Ang = m.Ang, A = m.Type });
                }
            }

            // bullets
            foreach (var b in Bullets)
            {
                Vector2 p0 = b.Pos;
                b.Pos += b.Vel * dt;
                b.Life -= dt;
                Vector2 mid = (p0 + b.Pos) * 0.5f;
                float rr = b.Vel.magnitude * dt * 0.5f + 30;
                Zombie hz = null; Member hm = null;
                var bb = b;
                zGrid.Query(mid, rr, z =>
                {
                    if (z.Dead || (bb.Hits != null && bb.Hits.Contains(z.Id))) return true;
                    if (SegDist2(z.Pos, p0, bb.Pos) < (z.R + 3) * (z.R + 3)) { hz = z; return false; }
                    return true;
                });
                if (hz == null)
                    mGrid.Query(mid, rr, m =>
                    {
                        if (m.Owner == bb.Owner || m.Owner.Inv > 0 || m.Dead || (bb.Hits != null && bb.Hits.Contains(m.Id))) return true;
                        if (SegDist2(m.Pos, p0, bb.Pos) < (MR + 3) * (MR + 3)) { hm = m; return false; }
                        return true;
                    });
                if (hz != null || hm != null)
                {
                    Vector2 hp = hz != null ? hz.Pos : hm.Pos;
                    if (b.Splash > 0) { Explode(hp, b.Splash, b.Dmg, b.Owner); b.Dead = true; }
                    else
                    {
                        if (hz != null) DamageZombie(hz, b.Dmg, b.Owner); else DamageMember(hm, b.Dmg, b.Owner);
                        if (b.Hits != null) b.Hits.Add(hz != null ? hz.Id : hm.Id); else b.Dead = true;
                    }
                }
                else if (b.Life <= 0)
                {
                    if (b.Splash > 0) Explode(b.Pos, b.Splash * 0.7f, b.Dmg * 0.7f, b.Owner);
                    b.Dead = true;
                }
            }
            for (int i = Bullets.Count - 1; i >= 0; i--) if (Bullets[i].Dead) { bulletPool.Push(Bullets[i]); Bullets.RemoveAt(i); }
            Zombies.RemoveAll(z => z.Dead);

            // head collisions (slither rule)
            dying.Clear();
            foreach (var p in Players)
            {
                if (!p.Alive || p.Inv > 0) continue;
                var h = p.Head;
                var pp = p;
                mGrid.Query(h.Pos, 30, o =>
                {
                    if (o.Owner == pp || o.Owner.Inv > 0 || !o.Owner.Alive) return true;
                    if (D2(h.Pos, o.Pos) > 24 * 24) return true;
                    if (o.Idx == 0)
                    {
                        int a = pp.Members.Count, c = o.Owner.Members.Count;
                        if (a <= c) dying[pp] = o.Owner;
                        if (c <= a) dying[o.Owner] = pp;
                    }
                    else dying[pp] = o.Owner;
                    return false;
                });
            }

            // encircle: the head touching its own line closes a loop and wipes out everything inside
            foreach (var p in Players)
            {
                if (!p.Alive || p.LoopCd > 0 || p.Members.Count < 9 || dying.ContainsKey(p)) continue;
                var h = p.Head;
                for (int k = 7; k < p.Members.Count; k++)
                {
                    if (D2(h.Pos, p.Members[k].Pos) > 32 * 32) continue;
                    var poly = new List<Vector2>(k + 1);
                    for (int i = 0; i <= k; i++) poly.Add(p.Members[i].Pos);
                    int n = 0;
                    foreach (var z in Zombies) if (!z.Dead && InPoly(z.Pos, poly)) { DamageZombie(z, 1e6f, p); n++; }
                    foreach (var o in Players)
                    {
                        if (o == p || !o.Alive || o.Inv > 0) continue;
                        if (InPoly(o.Head.Pos, poly)) { dying[o] = p; n += 5; }
                    }
                    for (int i = Pickups.Count - 1; i >= 0; i--)
                    {
                        var pk = Pickups[i];
                        if (!InPoly(pk.Pos, poly)) continue;
                        Pickups.RemoveAt(i);
                        AddMember(p, pk.Type, pk.Star);
                        n++;
                    }
                    if (n > 0)
                    {
                        p.LoopCd = 2;
                        p.Score += n * 3;
                        Emit(new SimEvent { Kind = Ev.Loop, P = p, Pos = h.Pos, A = n, Poly = poly });
                    }
                    break;
                }
            }
            Zombies.RemoveAll(z => z.Dead);

            // member deaths: losing someone mid-line cuts off everyone behind them
            foreach (var p in Players)
            {
                if (!p.Alive) continue;
                if (p.Head.Dead) { dying[p] = p.Head.Killer; continue; }
                int i = p.Members.FindIndex(m => m.Dead);
                if (i > 0)
                {
                    var cutPos = p.Members[i].Pos;
                    int cut = p.Members.Count - i - 1;
                    for (int j = i + 1; j < p.Members.Count; j++) DropPickup(p.Members[j].Type, p.Members[j].Star, p.Members[j].Pos);
                    p.Members.RemoveRange(i, p.Members.Count - i);
                    Emit(new SimEvent { Kind = Ev.Cut, P = p, Pos = cutPos, A = cut });
                }
            }
            foreach (var kv in dying) KillPlayer(kv.Key, kv.Value);

            // rescue
            foreach (var p in Players)
            {
                if (!p.Alive) continue;
                var h = p.Head;
                foreach (var pk in Pickups)
                {
                    if (pk.Taken || D2(h.Pos, pk.Pos) > 30 * 30) continue;
                    pk.Taken = true;
                    AddMember(p, pk.Type, pk.Star);
                    int pts = RarPts[Jobs[pk.Type].Rar] * pk.Star;
                    p.Score += pts;
                    Emit(new SimEvent { Kind = Ev.Rescue, P = p, Pos = pk.Pos, A = pk.Type, B = pk.Star, F = pts });
                    if (Jobs[pk.Type].Rar == 3)
                        Feed.Add($"<color={Palette.Html(Palette.Teams[p.Team])}>{p.Name}</color> 님이 <color={Palette.Html(Palette.Rarity[3])}>전설 {Jobs[pk.Type].Name}</color> 구출!");
                }
            }
            foreach (var pk in Pickups) pk.Life -= dt;
            Pickups.RemoveAll(pk => pk.Taken || pk.Life <= 0);

            // refill
            int alive = 0;
            foreach (var p in Players) if (p.Alive) alive++;
            int zWant = ZombieBase + alive * 8;
            for (int i = 0; i < 4 && Zombies.Count < zWant; i++) SpawnZombie();
            int perm = 0;
            foreach (var pk in Pickups) if (pk.Permanent) perm++;
            if (perm < 70 && R01() < 0.3f) SpawnPickup(true);
        }

        public int RankOf(Player me)
        {
            int r = 1;
            foreach (var p in Players) if (p != me && p.Alive && p.Score > me.Score) r++;
            return r;
        }
    }
}

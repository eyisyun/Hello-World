using System.Collections.Generic;
using TMPro;
using Unity.Cinemachine;
using UnityEngine;
using UnityEngine.Rendering.Universal;
using static LastLine.GameData;

namespace LastLine
{
    // Draws the simulation: pooled sprite views for every member, zombie, pickup and bullet,
    // plus the static town (ground, roads, props) and the camera target.
    public class WorldView : MonoBehaviour
    {
        public Transform camTarget;
        public CinemachineCamera vcam;
        [Header("Camera")]
        public float baseOrtho = 7.2f;
        public float orthoPerMember = 0.07f;
        public float maxOrtho = 13.5f;

        // sorting orders
        const int S_GROUND = -100, S_ROAD = -95, S_DECAL = -90, S_PROP = -60, S_SHADOW = -40, S_PICK = -20,
                  S_RING = -15, S_FEET = -5, S_ZOMBIE = 0, S_MEMBER = 10, S_BULLET = 20, S_TALL = 40, S_LABEL = 60;

        ArtBank A => ArtBank.I;
        Sim sim;
        Transform root;
        float titlePan;

        static Vector3 W2U(Vector2 px, float z = 0) => new Vector3(px.x / PxPerUnit, px.y / PxPerUnit, z);

        // ---------- view classes ----------
        class Walker
        {
            public GameObject go;
            public SpriteRenderer shadow, ring, glow, footL, footR, body, flash, muzzle, hpBack, hpFill;
            public SpriteRenderer[] stars;
            public Light2D light;
            public Vector3 last;
            public float face, phase, recoil, seen, muzzleT, popT, popScale = 1f, size;
            public int kind = -1, star = -1;
        }

        class PickView
        {
            public GameObject go;
            public SpriteRenderer glow, ring, body, shadow;
            public SpriteRenderer[] stars;
            public float seed, seen;
        }

        class BulletView { public GameObject go; public SpriteRenderer sr, glow; public int type = -1; public float seen; }

        class Label { public GameObject go; public TextMeshPro text; public SpriteRenderer crown; public float seen; }

        readonly Dictionary<int, Walker> members = new Dictionary<int, Walker>();
        readonly Dictionary<int, Walker> zombies = new Dictionary<int, Walker>();
        readonly Dictionary<int, PickView> picks = new Dictionary<int, PickView>();
        readonly Dictionary<Bullet, BulletView> bullets = new Dictionary<Bullet, BulletView>();
        readonly Dictionary<Player, Label> labels = new Dictionary<Player, Label>();
        readonly Stack<Walker> freeMembers = new Stack<Walker>(), freeZombies = new Stack<Walker>();
        readonly Stack<PickView> freePicks = new Stack<PickView>();
        readonly Stack<BulletView> freeBullets = new Stack<BulletView>();
        readonly List<int> drop = new List<int>();
        readonly List<Bullet> dropB = new List<Bullet>();
        float frame;
        Player topPlayer;

        void Start()
        {
            sim = GameLoop.I.Sim;
            root = new GameObject("World").transform;
            BuildTown();
            BuildAmbience();
        }

        SpriteRenderer MakeSR(string name, Transform parent, Sprite s, int order, Color c)
        {
            var go = new GameObject(name);
            go.transform.SetParent(parent, false);
            var sr = go.AddComponent<SpriteRenderer>();
            sr.sprite = s;
            sr.sortingOrder = order;
            sr.color = c;
            if (A.spriteMaterial) sr.sharedMaterial = A.spriteMaterial;
            return sr;
        }

        static void SizePx(SpriteRenderer sr, float wPx, float hPx = -1)
        {
            var b = sr.sprite.bounds.size;
            float sx = wPx / PxPerUnit / b.x;
            float sy = hPx > 0 ? hPx / PxPerUnit / b.y : sx;
            sr.transform.localScale = new Vector3(sx, sy, 1);
        }

        // ---------- static world ----------
        void BuildTown()
        {
            var town = new GameObject("Town").transform;
            town.SetParent(root, false);
            var rnd = new System.Random(1234);
            float R(float a, float b) => a + (float)rnd.NextDouble() * (b - a);

            // void beyond the map, then the tiled asphalt
            // beyond the map: the same asphalt, sunk into darkness
            var outside = MakeSR("Outside", town, A.ground, S_GROUND - 5, Palette.Void * 1.6f);
            outside.drawMode = SpriteDrawMode.Tiled;
            outside.size = new Vector2((W + 4000) / PxPerUnit, (H + 4000) / PxPerUnit);
            outside.transform.localPosition = W2U(new Vector2(W / 2, H / 2));

            var g = MakeSR("Ground", town, A.ground, S_GROUND, Color.white);
            g.drawMode = SpriteDrawMode.Tiled;
            g.size = new Vector2(W / PxPerUnit, H / PxPerUnit);
            g.transform.localPosition = W2U(new Vector2(W / 2, H / 2));
            g.transform.localScale = Vector3.one;
            // tiled draw mode uses sprite units; one ground tile covers 6.4 units

            // roads with kerbs and dashed centre lines
            foreach (float ry in RoadsH) Road(town, new Vector2(W / 2, ry), new Vector2(W, 220), true);
            foreach (float rx in RoadsV) Road(town, new Vector2(rx, H / 2), new Vector2(220, H), false);
            // crossings
            foreach (float ry in RoadsH)
                foreach (float rx in RoadsV)
                {
                    var c = MakeSR("Crossing", town, A.square, S_ROAD + 2, Palette.Road);
                    c.transform.localPosition = W2U(new Vector2(rx, ry));
                    SizePx(c, 220, 220);
                    for (int k = -2; k <= 2; k++) // zebra stripes on each approach
                    {
                        foreach (var off in new[] { new Vector2(0, 140), new Vector2(0, -140) })
                        {
                            var z = MakeSR("Zebra", town, A.square, S_ROAD + 3, Palette.Text.WithA(0.55f));
                            z.transform.localPosition = W2U(new Vector2(rx + k * 40, ry) + off);
                            SizePx(z, 22, 50);
                        }
                        foreach (var off in new[] { new Vector2(140, 0), new Vector2(-140, 0) })
                        {
                            var z = MakeSR("Zebra", town, A.square, S_ROAD + 3, Palette.Text.WithA(0.55f));
                            z.transform.localPosition = W2U(new Vector2(rx, ry + k * 40) + off);
                            SizePx(z, 50, 22);
                        }
                    }
                }

            // map border: red hazard band
            float bw = 16;
            foreach (var (pos, size) in new[]
            {
                (new Vector2(W / 2, -bw / 2), new Vector2(W + bw * 2, bw)), (new Vector2(W / 2, H + bw / 2), new Vector2(W + bw * 2, bw)),
                (new Vector2(-bw / 2, H / 2), new Vector2(bw, H)), (new Vector2(W + bw / 2, H / 2), new Vector2(bw, H)),
            })
            {
                var b = MakeSR("Border", town, A.square, S_ROAD + 5, Palette.Border * 0.85f);
                b.transform.localPosition = W2U(pos);
                SizePx(b, size.x, size.y);
            }

            // props: flat decals first, then solid props, then tall canopies
            bool OnRoad(Vector2 p)
            {
                foreach (float ry in RoadsH) if (Mathf.Abs(p.y - ry) < 150) return true;
                foreach (float rx in RoadsV) if (Mathf.Abs(p.x - rx) < 150) return true;
                return false;
            }
            for (int i = 0; i < 700; i++)
            {
                var p = new Vector2(R(60, W - 60), R(60, H - 60));
                float roll = R(0, 1);
                if (roll < 0.30f) Prop(town, A.grass, p, R(26, 44), R(0, 360), S_DECAL, Color.white);
                else if (roll < 0.36f) Prop(town, A.puddle, p, R(70, 130), R(0, 360), S_DECAL, Color.white.WithA(0.85f));
                else if (roll < 0.47f) Prop(town, A.blood, p, R(40, 70), R(0, 360), S_DECAL, Color.white.WithA(0.7f));
                else if (OnRoad(p))
                {
                    if (roll < 0.62f) Prop(town, A.car, p, R(96, 110), (rnd.Next(2) == 0 ? 0 : 90) + R(-25, 25), S_PROP, Color.white, true);
                    else Prop(town, A.barrel, p, R(28, 34), R(0, 360), S_PROP, Color.white, true);
                }
                else if (roll < 0.62f) Prop(town, A.crate, p, R(30, 40), R(-20, 20), S_PROP, Color.white, true);
                else if (roll < 0.70f) Prop(town, A.barrel, p, R(28, 34), R(0, 360), S_PROP, Color.white, true);
                else if (roll < 0.80f) Prop(town, A.rock, p, R(30, 52), R(0, 360), S_PROP, Color.white, true);
                else if (roll < 0.92f) Prop(town, A.bush, p, R(60, 90), R(0, 360), S_PROP + 2, Color.white, true);
                else Prop(town, A.tree, p, R(120, 170), R(0, 360), S_PROP + 3, Color.white, true);
            }
        }

        void Road(Transform parent, Vector2 center, Vector2 size, bool horizontal)
        {
            var r = MakeSR("Road", parent, A.square, S_ROAD, Palette.Road);
            r.transform.localPosition = W2U(center);
            SizePx(r, size.x, size.y);
            for (int s = -1; s <= 1; s += 2)
            {
                var k = MakeSR("Kerb", parent, A.square, S_ROAD + 1, Palette.RoadEdge);
                k.transform.localPosition = W2U(center + (horizontal ? new Vector2(0, s * 111) : new Vector2(s * 111, 0)));
                SizePx(k, horizontal ? size.x : 6, horizontal ? 6 : size.y);
            }
            float len = horizontal ? size.x : size.y;
            for (float t = 20; t < len; t += 90)
            {
                var d = MakeSR("Dash", parent, A.square, S_ROAD + 1, Palette.RoadLine);
                Vector2 p = horizontal ? new Vector2(t, center.y) : new Vector2(center.x, t);
                d.transform.localPosition = W2U(p);
                SizePx(d, horizontal ? 50 : 8, horizontal ? 8 : 50);
            }
        }

        void Prop(Transform parent, Sprite s, Vector2 p, float sizePx, float rot, int order, Color c, bool shadow = false)
        {
            if (shadow)
            {
                var sh = MakeSR("PropShadow", parent, A.shadow, order - 1, Color.white.WithA(0.8f));
                sh.transform.localPosition = W2U(p + new Vector2(sizePx * 0.08f, -sizePx * 0.12f));
                SizePx(sh, sizePx * 1.15f, sizePx * 0.85f);
            }
            var sr = MakeSR(s.name, parent, s, order, c);
            sr.transform.localPosition = W2U(p);
            sr.transform.localRotation = Quaternion.Euler(0, 0, rot);
            SizePx(sr, sizePx);
        }

        // drifting dust motes over the play space: makes the town feel inhabited
        void BuildAmbience()
        {
            var go = new GameObject("Motes");
            go.transform.SetParent(camTarget, false);
            var ps = go.AddComponent<ParticleSystem>();
            var main = ps.main;
            main.loop = true;
            main.startLifetime = 9f;
            main.startSpeed = 0.15f;
            main.startSize = new ParticleSystem.MinMaxCurve(0.06f, 0.16f);
            main.startColor = new ParticleSystem.MinMaxGradient(Palette.AmbientLight.WithA(0.18f), Palette.Muzzle.WithA(0.3f));
            main.maxParticles = 120;
            main.simulationSpace = ParticleSystemSimulationSpace.World;
            var em = ps.emission; em.rateOverTime = 10f;
            var sh = ps.shape; sh.shapeType = ParticleSystemShapeType.Box; sh.scale = new Vector3(40, 24, 1);
            var vel = ps.velocityOverLifetime; vel.enabled = true; vel.space = ParticleSystemSimulationSpace.World;
            vel.x = new ParticleSystem.MinMaxCurve(0.1f, 0.35f); vel.y = new ParticleSystem.MinMaxCurve(-0.1f, 0.1f); vel.z = new ParticleSystem.MinMaxCurve(0f, 0f);
            var col = ps.colorOverLifetime; col.enabled = true;
            var gr = new Gradient();
            gr.SetKeys(new[] { new GradientColorKey(Color.white, 0), new GradientColorKey(Color.white, 1) },
                       new[] { new GradientAlphaKey(0, 0), new GradientAlphaKey(1, 0.3f), new GradientAlphaKey(1, 0.7f), new GradientAlphaKey(0, 1) });
            col.color = gr;
            var r = go.GetComponent<ParticleSystemRenderer>();
            r.sharedMaterial = A.particleMaterial;
            r.sortingOrder = S_TALL + 5;
            ps.Play();
        }

        // ---------- pooled views ----------
        Walker NewWalker(bool zombie)
        {
            var w = new Walker { go = new GameObject(zombie ? "Zombie" : "Member") };
            var t = w.go.transform;
            t.SetParent(root, false);
            w.shadow = MakeSR("Shadow", t, A.shadow, S_SHADOW, Color.white);
            if (!zombie)
            {
                w.glow = MakeSR("Glow", t, A.softDisc, S_RING - 1, Palette.Rarity[3].WithA(0.35f));
                w.ring = MakeSR("TeamRing", t, A.ring, S_RING, Color.white);
            }
            w.footL = MakeSR("FootL", t, zombie ? A.zfoot : A.foot, zombie ? S_ZOMBIE - 1 : S_FEET, Color.white);
            w.footR = MakeSR("FootR", t, zombie ? A.zfoot : A.foot, zombie ? S_ZOMBIE - 1 : S_FEET, Color.white);
            w.body = MakeSR("Body", t, null, zombie ? S_ZOMBIE : S_MEMBER, Color.white);
            w.flash = MakeSR("Flash", w.body.transform, null, (zombie ? S_ZOMBIE : S_MEMBER) + 1, Color.white.WithA(0));
            if (!zombie)
            {
                w.muzzle = MakeSR("Muzzle", t, A.flash, S_BULLET + 1, Palette.Muzzle.Hdr(2.2f));
                w.muzzle.enabled = false;
                w.light = w.muzzle.gameObject.AddComponent<Light2D>();
                w.light.lightType = Light2D.LightType.Point;
                w.light.color = Palette.Muzzle;
                w.light.intensity = 0f;
                w.light.pointLightOuterRadius = 2.2f;
                w.light.pointLightInnerRadius = 0.2f;
                w.light.enabled = false;
                w.hpBack = MakeSR("HpBack", t, A.square, S_LABEL - 2, Palette.Outline);
                w.hpFill = MakeSR("HpFill", t, A.square, S_LABEL - 1, Palette.Good);
                w.stars = new SpriteRenderer[3];
                for (int i = 0; i < 3; i++) { w.stars[i] = MakeSR("Star", t, A.star, S_LABEL, Color.white); SizePx(w.stars[i], 13); }
            }
            return w;
        }

        PickView NewPick()
        {
            var v = new PickView { go = new GameObject("Survivor") };
            var t = v.go.transform;
            t.SetParent(root, false);
            v.glow = MakeSR("Glow", t, A.softDisc, S_PICK - 2, Color.white);
            v.ring = MakeSR("Ring", t, A.ring, S_PICK - 1, Color.white);
            v.shadow = MakeSR("Shadow", t, A.shadow, S_PICK - 1, Color.white.WithA(0.7f));
            v.body = MakeSR("Body", t, null, S_PICK, Color.white);
            v.stars = new SpriteRenderer[3];
            for (int i = 0; i < 3; i++) { v.stars[i] = MakeSR("Star", t, A.star, S_PICK + 1, Color.white); SizePx(v.stars[i], 13); }
            return v;
        }

        BulletView NewBullet()
        {
            var v = new BulletView { go = new GameObject("Bullet") };
            v.go.transform.SetParent(root, false);
            v.glow = MakeSR("Glow", v.go.transform, A.softDisc, S_BULLET - 1, Color.white);
            v.sr = MakeSR("Shell", v.go.transform, A.bullet, S_BULLET, Color.white);
            return v;
        }

        Label NewLabel(Player p)
        {
            var l = new Label { go = new GameObject("Label " + p.Name) };
            l.go.transform.SetParent(root, false);
            l.text = l.go.AddComponent<TextMeshPro>();
            l.text.font = A.fontBlack;
            l.text.fontSize = 3.2f;
            l.text.alignment = TextAlignmentOptions.Center;
            l.text.outlineWidth = 0.28f;
            l.text.outlineColor = Palette.Outline;
            l.text.color = Palette.Teams[p.Team];
            l.text.text = p.Name;
            l.text.rectTransform.sizeDelta = new Vector2(8, 1);
            l.text.sortingOrder = S_LABEL + 2;
            l.crown = MakeSR("Crown", l.go.transform, A.crown, S_LABEL + 3, Color.white);
            l.crown.transform.localPosition = new Vector3(0, 0.55f, 0);
            SizePx(l.crown, 24);
            return l;
        }

        // ---------- per frame ----------
        void LateUpdate()
        {
            if (sim == null) return;
            frame = Time.time;
            float dt = Time.deltaTime;
            var cam = Camera.main;
            float half = (vcam ? vcam.Lens.OrthographicSize : 9f) * PxPerUnit;
            float aspect = cam ? cam.aspect : 16f / 9f;
            Vector2 camPx = camTarget.position * PxPerUnit;
            Rect view = new Rect(camPx.x - half * aspect - 160, camPx.y - half - 160, half * aspect * 2 + 320, half * 2 + 320);

            UpdateCamera(dt);

            topPlayer = null;
            foreach (var p in sim.Players) if (p.Alive && (topPlayer == null || p.Score > topPlayer.Score)) topPlayer = p;

            // members
            foreach (var p in sim.Players)
            {
                if (!p.Alive) continue;
                Color team = Palette.Teams[p.Team];
                bool ghost = p.Inv > 0;
                foreach (var m in p.Members)
                {
                    if (!view.Contains(m.Pos)) continue;
                    if (!members.TryGetValue(m.Id, out var w))
                    {
                        w = freeMembers.Count > 0 ? freeMembers.Pop() : NewWalker(false);
                        w.go.SetActive(true);
                        w.last = W2U(m.Pos);
                        w.phase = Random.value * 6.28f;
                        w.kind = -1; w.star = -1; w.popT = 0;
                        members[m.Id] = w;
                    }
                    DrawMember(w, m, team, ghost, dt);
                }
                UpdateLabel(p, view);
            }
            Sweep(members, freeMembers);
            SweepLabels();

            // zombies
            foreach (var z in sim.Zombies)
            {
                if (!view.Contains(z.Pos)) continue;
                if (!zombies.TryGetValue(z.Id, out var w))
                {
                    w = freeZombies.Count > 0 ? freeZombies.Pop() : NewWalker(true);
                    w.go.SetActive(true);
                    w.last = W2U(z.Pos);
                    w.phase = Random.value * 6.28f;
                    w.kind = -1;
                    zombies[z.Id] = w;
                }
                DrawZombie(w, z, dt);
            }
            Sweep(zombies, freeZombies);

            // pickups
            foreach (var pk in sim.Pickups)
            {
                if (!view.Contains(pk.Pos)) continue;
                if (!picks.TryGetValue(pk.Id, out var v))
                {
                    v = freePicks.Count > 0 ? freePicks.Pop() : NewPick();
                    v.go.SetActive(true);
                    v.seed = Random.value * 10f;
                    picks[pk.Id] = v;
                }
                DrawPick(v, pk);
            }
            drop.Clear();
            foreach (var kv in picks) if (kv.Value.seen != frame) drop.Add(kv.Key);
            foreach (int id in drop) { picks[id].go.SetActive(false); freePicks.Push(picks[id]); picks.Remove(id); }

            // bullets
            foreach (var b in sim.Bullets)
            {
                if (!view.Contains(b.Pos)) continue;
                if (!bullets.TryGetValue(b, out var v))
                {
                    v = freeBullets.Count > 0 ? freeBullets.Pop() : NewBullet();
                    v.go.SetActive(true);
                    v.type = -1;
                    bullets[b] = v;
                }
                DrawBullet(v, b);
            }
            dropB.Clear();
            foreach (var kv in bullets) if (kv.Value.seen != frame || kv.Key.Dead) dropB.Add(kv.Key);
            foreach (var b in dropB) { bullets[b].go.SetActive(false); freeBullets.Push(bullets[b]); bullets.Remove(b); }
        }

        void Sweep(Dictionary<int, Walker> map, Stack<Walker> free)
        {
            drop.Clear();
            foreach (var kv in map) if (kv.Value.seen != frame) drop.Add(kv.Key);
            foreach (int id in drop) { map[id].go.SetActive(false); free.Push(map[id]); map.Remove(id); }
        }

        void Animate(Walker w, Vector3 pos, float dt)
        {
            Vector3 d = pos - w.last;
            float dist = d.magnitude;
            if (dist > 0.005f && dist < 2f)
            {
                w.face = Mathf.Atan2(d.y, d.x);
                w.phase += dist * PxPerUnit * 0.09f;
            }
            w.last = pos;
            w.seen = frame;
        }

        void Feet(Walker w, float sizePx)
        {
            float k = sizePx / 64f;
            float s = Mathf.Sin(w.phase) * 7 * k / PxPerUnit;
            float spread = sizePx * 0.125f / PxPerUnit;
            Vector2 fwd = new Vector2(Mathf.Cos(w.face), Mathf.Sin(w.face));
            Vector2 side = new Vector2(-fwd.y, fwd.x);
            var rot = Quaternion.Euler(0, 0, w.face * Mathf.Rad2Deg);
            w.footL.transform.localPosition = fwd * s + side * spread;
            w.footR.transform.localPosition = -fwd * s - side * spread;
            w.footL.transform.localRotation = w.footR.transform.localRotation = rot;
            SizePx(w.footL, 16 * k, 9 * k);
            SizePx(w.footR, 16 * k, 9 * k);
        }

        void DrawMember(Walker w, Member m, Color team, bool ghost, float dt)
        {
            var T = Jobs[m.Type];
            Vector3 pos = W2U(m.Pos);
            w.go.transform.position = pos;
            Animate(w, pos, dt);
            float size = m.Leader ? 78 : 64;

            if (w.kind != m.Type || w.star != m.Star)
            {
                if (w.kind >= 0) w.popT = 0.25f; // merged: pop
                w.kind = m.Type; w.star = m.Star;
                w.body.sprite = A.chars[m.Type];
                w.flash.sprite = A.charsWhite[m.Type];
            }

            // squash & stretch walk, recoil along the aim, merge pop
            if (m.FiredT < 0.02f) { w.recoil = 1f; w.muzzleT = 0.06f; }
            w.recoil *= Mathf.Pow(0.0005f, dt);
            float sq = Mathf.Sin(w.phase * 2) * 0.06f;
            float pop = 1f;
            if (w.popT > 0) { w.popT -= dt; float t = 1f - w.popT / 0.25f; pop = 1f + 0.35f * Mathf.Sin(t * Mathf.PI); }
            Vector2 aim = new Vector2(Mathf.Cos(m.Ang), Mathf.Sin(m.Ang));
            w.body.transform.localPosition = -aim * w.recoil * 5f / PxPerUnit;
            w.body.transform.localRotation = Quaternion.Euler(0, 0, m.Ang * Mathf.Rad2Deg);
            SizePx(w.body, size);
            w.body.transform.localScale = new Vector3(w.body.transform.localScale.x * (1 + sq) * pop, w.body.transform.localScale.y * (1 - sq) * pop, 1);
            w.flash.transform.localScale = Vector3.one;
            float flashA = m.HitT > 0 ? 0.85f : 0f;
            w.flash.color = Color.white.WithA(flashA);

            float alpha = ghost ? 0.45f + 0.25f * Mathf.Sin(Time.time * 12.5f) : 1f;
            w.body.color = Color.white.WithA(alpha);

            w.shadow.transform.localPosition = new Vector3(3f, -6f, 0) / PxPerUnit;
            SizePx(w.shadow, size * 0.62f, size * 0.4f);

            w.ring.color = team.WithA(alpha * (m.Leader ? 1f : 0.8f));
            w.ring.transform.localPosition = new Vector3(0, -4f / PxPerUnit, 0);
            SizePx(w.ring, size * 0.78f, size * 0.52f);

            bool legend = T.Rar == 3;
            w.glow.enabled = legend || m.Leader;
            if (w.glow.enabled)
            {
                float pulse = 0.25f + 0.1f * Mathf.Sin(Time.time * 6.6f);
                w.glow.color = (legend ? Palette.Rarity[3] : team).WithA(pulse);
                SizePx(w.glow, size * 1.15f, size * 0.85f);
            }

            Feet(w, size);

            // muzzle flash + a brief point light so shots light up the street
            w.muzzleT -= dt;
            bool showMuzzle = w.muzzleT > 0 && m.Type != Flamer;
            w.muzzle.enabled = showMuzzle;
            w.light.enabled = showMuzzle && (m.Leader || T.Rar >= 1);
            if (showMuzzle)
            {
                Vector2 tip = MuzzleTip(m.Type, size, m.Ang);
                w.muzzle.transform.localPosition = (Vector3)(tip / PxPerUnit) + w.body.transform.localPosition;
                w.muzzle.transform.localRotation = Quaternion.Euler(0, 0, Random.value * 360);
                SizePx(w.muzzle, m.Type == Sniper || m.Type == Rocket ? 34 : 22);
                w.light.intensity = m.Type == Sniper || m.Type == Rocket ? 1.4f : 0.8f;
            }

            // star rank under the body
            for (int i = 0; i < 3; i++)
            {
                bool on = m.Star > 1 && i < m.Star;
                w.stars[i].enabled = on;
                if (on) w.stars[i].transform.localPosition = new Vector3((i - (m.Star - 1) * 0.5f) * 12f, -size * 0.52f, 0) / PxPerUnit;
            }

            // hp bar only when hurt
            float hp = Mathf.Clamp01(m.Hp / m.Max);
            bool showHp = hp < 0.999f;
            w.hpBack.enabled = w.hpFill.enabled = showHp;
            if (showHp)
            {
                float y = size * 0.46f / PxPerUnit;
                w.hpBack.transform.localPosition = new Vector3(0, y, 0);
                SizePx(w.hpBack, 33, 7);
                w.hpFill.transform.localPosition = new Vector3(-(1 - hp) * 15f / PxPerUnit, y, 0);
                SizePx(w.hpFill, Mathf.Max(0.5f, 30 * hp), 4);
                w.hpFill.color = hp > 0.5f ? Palette.Good : hp > 0.25f ? Palette.Accent : Palette.Danger;
            }
        }

        static readonly Vector2[] Tips = { new(29, 0), new(36, 0), new(35, 0), new(40, 0), new(37, 0), new(29, 0), new(39, 0), new(35, 15) };
        public static Vector2 MuzzleTip(int type, float sizePx, float ang)
        {
            Vector2 t = Tips[type] * (sizePx / 80f);
            float c = Mathf.Cos(ang), s = Mathf.Sin(ang);
            return new Vector2(t.x * c - t.y * s, t.x * s + t.y * c);
        }

        static readonly float[] ZSize = { 66, 56, 104 };
        void DrawZombie(Walker w, Zombie z, float dt)
        {
            Vector3 pos = W2U(z.Pos);
            w.go.transform.position = pos;
            Animate(w, pos, dt);
            float size = ZSize[z.Kind];
            if (w.kind != z.Kind)
            {
                w.kind = z.Kind;
                w.body.sprite = A.zombies[z.Kind];
                w.flash.sprite = A.zombiesWhite[z.Kind];
            }
            float sq = Mathf.Sin(w.phase * 2) * 0.05f;
            w.body.transform.localPosition = Vector3.zero;
            w.body.transform.localRotation = Quaternion.Euler(0, 0, (w.face + Mathf.Sin(w.phase) * 0.12f) * Mathf.Rad2Deg);
            SizePx(w.body, size);
            w.body.transform.localScale = new Vector3(w.body.transform.localScale.x * (1 + sq), w.body.transform.localScale.y * (1 - sq), 1);
            w.flash.color = Color.white.WithA(z.HitT > 0 ? 0.8f : 0f);
            w.shadow.transform.localPosition = new Vector3(3f, -6f, 0) / PxPerUnit;
            SizePx(w.shadow, size * 0.6f, size * 0.38f);
            Feet(w, size);
        }

        void DrawPick(PickView v, Pickup pk)
        {
            var T = Jobs[pk.Type];
            Color rc = Palette.Rarity[T.Rar];
            float t = Time.time;
            v.seen = frame;
            v.go.transform.position = W2U(pk.Pos);
            float bob = Mathf.Sin(t * 3f + v.seed) * 3f;
            v.body.sprite = A.chars[pk.Type];
            v.body.transform.localPosition = new Vector3(0, bob, 0) / PxPerUnit;
            v.body.transform.localRotation = Quaternion.Euler(0, 0, (-90f + Mathf.Sin(t * 1.3f + v.seed) * 46f));
            SizePx(v.body, 62);
            bool blink = !pk.Permanent && pk.Life < 6 && Mathf.Sin(t * 18f) > 0;
            v.body.color = Color.white.WithA(blink ? 0.35f : 1f);

            float pulse = 0.5f + 0.5f * Mathf.Sin(t * 4f + v.seed);
            v.glow.color = rc.WithA(new[] { 0.10f, 0.26f, 0.34f, 0.55f }[T.Rar] + 0.1f * pulse);
            SizePx(v.glow, (T.Rar == 3 ? 120 : 86) + 10 * pulse);
            v.glow.transform.localPosition = Vector3.zero;
            v.ring.color = (T.Rar >= 2 ? rc.Hdr(1.6f) : rc).WithA(0.85f);
            float rs = 54 + 6 * pulse;
            SizePx(v.ring, rs, rs * 0.7f);
            v.ring.transform.localPosition = new Vector3(0, -6f / PxPerUnit, 0);
            v.shadow.transform.localPosition = new Vector3(2, -8, 0) / PxPerUnit;
            SizePx(v.shadow, 38 - bob, 22);
            for (int i = 0; i < 3; i++)
            {
                bool on = pk.Star > 1 && i < pk.Star;
                v.stars[i].enabled = on;
                if (on) v.stars[i].transform.localPosition = new Vector3((i - (pk.Star - 1) * 0.5f) * 12f, -36f, 0) / PxPerUnit;
            }
        }

        void DrawBullet(BulletView v, Bullet b)
        {
            v.seen = frame;
            v.go.transform.position = W2U(b.Pos);
            float ang = Mathf.Atan2(b.Vel.y, b.Vel.x) * Mathf.Rad2Deg;
            v.go.transform.rotation = Quaternion.Euler(0, 0, ang);
            if (v.type == b.Type) return;
            v.type = b.Type;
            switch (b.Type)
            {
                case Flamer:
                    v.sr.sprite = A.softDisc; v.sr.color = Palette.Fire.Hdr(1.8f); SizePx(v.sr, 26);
                    v.glow.color = Palette.Fire.WithA(0.35f); SizePx(v.glow, 46);
                    break;
                case Rocket:
                    v.sr.sprite = A.rocketShell; v.sr.color = Color.white; SizePx(v.sr, 26);
                    v.glow.color = Palette.Fire.WithA(0.5f); SizePx(v.glow, 36);
                    break;
                case Sniper:
                    v.sr.sprite = A.bullet; v.sr.color = Palette.Text.Hdr(2.4f); SizePx(v.sr, 46, 5);
                    v.glow.color = Palette.Boost.WithA(0.3f); SizePx(v.glow, 40, 14);
                    break;
                case Minigun:
                    v.sr.sprite = A.bullet; v.sr.color = Palette.Spark.Hdr(1.8f); SizePx(v.sr, 22, 4);
                    v.glow.color = Palette.Spark.WithA(0.2f); SizePx(v.glow, 26, 10);
                    break;
                default:
                    v.sr.sprite = A.bullet; v.sr.color = Palette.Tracer.Hdr(1.6f); SizePx(v.sr, 20, 5);
                    v.glow.color = Palette.Tracer.WithA(0.2f); SizePx(v.glow, 26, 12);
                    break;
            }
        }

        void UpdateLabel(Player p, Rect view)
        {
            var h = p.Head;
            if (h == null || !view.Contains(h.Pos)) return;
            if (!labels.TryGetValue(p, out var l)) { l = NewLabel(p); labels[p] = l; }
            l.go.SetActive(true);
            l.seen = frame;
            l.go.transform.position = W2U(h.Pos + new Vector2(0, 58));
            l.text.text = p == sim.Human ? $"{p.Name}" : p.Name;
            l.crown.enabled = p == topPlayer;
        }

        void SweepLabels()
        {
            foreach (var kv in labels) if (kv.Value.seen != frame) kv.Value.go.SetActive(false);
        }

        void UpdateCamera(float dt)
        {
            var gl = GameLoop.I;
            Vector2 target;
            float ortho = baseOrtho;
            var me = sim.Human;
            if (gl.State == RunState.Ready)
            {
                // title: slow pan across the live town
                titlePan += Time.unscaledDeltaTime * 0.5f * PxPerUnit;
                target = new Vector2(W * 0.5f + Mathf.Sin(titlePan / 900f) * 900f, H * 0.5f + Mathf.Cos(titlePan / 1300f) * 500f);
                ortho = baseOrtho + 1.5f;
            }
            else if (me.Alive)
            {
                // look a little ahead of the leader
                target = me.Head.Pos + new Vector2(Mathf.Cos(me.Ang), Mathf.Sin(me.Ang)) * 60f;
                ortho = Mathf.Min(maxOrtho, baseOrtho + me.Members.Count * orthoPerMember);
            }
            else target = me.DeathPos;

            camTarget.position = W2U(target);
            if (vcam)
            {
                var lens = vcam.Lens;
                lens.OrthographicSize = Mathf.Lerp(lens.OrthographicSize, ortho, 1f - Mathf.Exp(-2.5f * Time.unscaledDeltaTime));
                vcam.Lens = lens;
            }
        }
    }
}

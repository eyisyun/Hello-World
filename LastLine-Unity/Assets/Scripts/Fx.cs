using System.Collections.Generic;
using TMPro;
using Unity.Cinemachine;
using UnityEngine;
using static LastLine.GameData;

namespace LastLine
{
    // Turns simulation events into feedback: particles, floating text, shake, hit-stop, sound.
    // Every effect is pooled (ParticleSystem.Emit on a few shared systems, recycled text objects).
    public class Fx : MonoBehaviour
    {
        [Header("Tunables")]
        public float shakeKill = 0.6f;
        public float shakeLoop = 1.0f;
        public float shakeExplode = 0.35f;
        public float hitStopKill = 0.06f;
        public float popupRise = 0.8f;
        public float popupTime = 0.7f;

        public CinemachineImpulseSource impulse;

        ArtBank A => ArtBank.I;
        Sim sim;
        ParticleSystem puff, goo, sparks, stars, casings, fire, smoke, confetti;
        readonly List<(TextMeshPro t, float age, float life, Vector3 from, float scale)> popups = new();
        readonly Stack<TextMeshPro> freeText = new Stack<TextMeshPro>();
        readonly List<(LineRenderer lr, float age)> loops = new();
        readonly Stack<LineRenderer> freeLines = new Stack<LineRenderer>();
        Rect view;

        public event System.Action<SimEvent> HumanEvent; // HUD listens for the player's own moments

        void Start()
        {
            sim = GameLoop.I.Sim;
            puff = MakeSystem("Puff", A.particleMaterial, 35, false);
            goo = MakeSystem("Goo", A.particleDiscMaterial, 34, true);
            sparks = MakeSystem("Sparks", A.particleMaterial, 36, false);
            stars = MakeSystem("Stars", A.particleStarMaterial, 37, true);
            casings = MakeSystem("Casings", A.particleCasingMaterial, 15, false);
            fire = MakeSystem("Fire", A.particleMaterial, 33, false);
            smoke = MakeSystem("Smoke", A.particleMaterial, 32, false);
            confetti = MakeSystem("Confetti", A.particleDiscMaterial, 38, true);
        }

        ParticleSystem MakeSystem(string name, Material mat, int order, bool gravity)
        {
            var go = new GameObject(name);
            go.transform.SetParent(transform, false);
            var ps = go.AddComponent<ParticleSystem>();
            ps.Stop(true, ParticleSystemStopBehavior.StopEmittingAndClear);
            var main = ps.main;
            main.playOnAwake = false;
            main.loop = false;
            main.maxParticles = 3000;
            main.simulationSpace = ParticleSystemSimulationSpace.World;
            main.gravityModifier = gravity ? 0f : 0f;
            var em = ps.emission; em.enabled = false;
            var sh = ps.shape; sh.enabled = false;
            var sol = ps.sizeOverLifetime; sol.enabled = true;
            sol.size = new ParticleSystem.MinMaxCurve(1f, AnimationCurve.EaseInOut(0, 1, 1, 0));
            var col = ps.colorOverLifetime; col.enabled = true;
            var g = new Gradient();
            g.SetKeys(new[] { new GradientColorKey(Color.white, 0), new GradientColorKey(Color.white, 1) },
                      new[] { new GradientAlphaKey(1, 0), new GradientAlphaKey(1, 0.6f), new GradientAlphaKey(0, 1) });
            col.color = g;
            var lv = ps.limitVelocityOverLifetime; lv.enabled = true; lv.dampen = gravity ? 0.08f : 0.12f; lv.limit = 0f;
            var r = go.GetComponent<ParticleSystemRenderer>();
            r.sharedMaterial = mat;
            r.sortingOrder = order;
            ps.Play();
            return ps;
        }

        static void Emit(ParticleSystem ps, Vector3 pos, int n, Color c, float speedMin, float speedMax, float sizeMin, float sizeMax, float life, float spinMax = 0f, float dirAng = float.NaN, float cone = Mathf.PI)
        {
            var ep = new ParticleSystem.EmitParams();
            for (int i = 0; i < n; i++)
            {
                float a = float.IsNaN(dirAng) ? Random.value * Mathf.PI * 2 : dirAng + (Random.value - 0.5f) * 2f * cone;
                float s = Random.Range(speedMin, speedMax);
                ep.position = pos;
                ep.velocity = new Vector3(Mathf.Cos(a) * s, Mathf.Sin(a) * s, 0);
                ep.startColor = c;
                ep.startSize = Random.Range(sizeMin, sizeMax);
                ep.startLifetime = life * Random.Range(0.7f, 1.2f);
                ep.rotation = Random.value * 360f;
                ep.angularVelocity = Random.Range(-spinMax, spinMax);
                ps.Emit(ep, 1);
            }
        }

        static Vector3 U(Vector2 px) => new Vector3(px.x / PxPerUnit, px.y / PxPerUnit, 0);

        void LateUpdate()
        {
            if (sim == null) return;
            var cam = Camera.main;
            if (cam)
            {
                float h = cam.orthographicSize * PxPerUnit + 200, w = h * cam.aspect + 200;
                Vector2 c = cam.transform.position * PxPerUnit;
                view = new Rect(c.x - w, c.y - h, w * 2, h * 2);
            }

            foreach (var e in sim.Events) Handle(e);
            sim.Events.Clear();
            TickPopups();
            TickLoops();
        }

        bool Near(Vector2 p) => view.Contains(p);
        bool Mine(Player p) => p != null && p == sim.Human;

        void Handle(SimEvent e)
        {
            switch (e.Kind)
            {
                case Ev.Shot:
                {
                    if (!Near(e.Pos)) return;
                    var m = e.M;
                    float size = m.Leader ? 78 : 64;
                    Vector3 tip = U(e.Pos + WorldView.MuzzleTip(e.A, size, e.Ang));
                    if (e.A == Flamer)
                    {
                        Emit(fire, tip, 3, Palette.Fire.Hdr(1.6f), 4f, 9f, 0.25f, 0.5f, 0.35f, 0, e.Ang, 0.25f);
                        Emit(smoke, tip, 1, Palette.Smoke.WithA(0.4f), 1f, 3f, 0.3f, 0.6f, 0.6f, 0, e.Ang, 0.4f);
                    }
                    else
                    {
                        Emit(sparks, tip, e.A == Shotgun ? 6 : 2, Palette.Muzzle.Hdr(2f), 3f, 7f, 0.06f, 0.14f, 0.12f, 0, e.Ang, 0.5f);
                        // brass flies out to the side
                        Emit(casings, U(e.Pos), 1, Color.white, 2f, 3.5f, 0.18f, 0.22f, 0.5f, 720f, e.Ang + Mathf.PI / 2, 0.4f);
                        if (e.A == Rocket || e.A == Sniper) Emit(smoke, tip, 4, Palette.Smoke.WithA(0.5f), 0.5f, 2f, 0.3f, 0.6f, 0.7f);
                    }
                    Sfx.I?.Shot(e.A, Mine(e.P) ? 1f : 0.45f);
                    break;
                }
                case Ev.ZombieDie:
                {
                    if (!Near(e.Pos)) return;
                    Vector3 p = U(e.Pos);
                    float k = e.A == 2 ? 1.8f : 1f;
                    Emit(goo, p, (int)(10 * k), Palette.Goo, 2f, 6f * k, 0.12f, 0.28f * k, 0.45f);
                    Emit(goo, p, (int)(5 * k), Palette.GooDark, 1f, 3f, 0.2f, 0.35f * k, 0.6f);
                    Emit(puff, p, 6, Palette.Smoke.WithA(0.55f), 0.5f, 2f, 0.4f, 0.8f * k, 0.5f);
                    Sfx.I?.Play(Sfx.I.splat, Mine(e.P) ? 0.7f : 0.3f, 0.15f);
                    if (Mine(e.P) && e.A == 2) Popup(e.Pos, "+8", Palette.Accent, 1f);
                    break;
                }
                case Ev.MemberHit:
                    if (!Near(e.Pos)) return;
                    Emit(sparks, U(e.Pos), 3, Palette.Spark.Hdr(1.5f), 2f, 5f, 0.06f, 0.12f, 0.15f);
                    if (e.M != null && Mine(e.M.Owner)) Sfx.I?.Play(Sfx.I.hurt, 0.5f, 0.1f);
                    break;
                case Ev.Explode:
                {
                    if (!Near(e.Pos)) return;
                    Vector3 p = U(e.Pos);
                    float r = e.F / PxPerUnit;
                    Emit(fire, p, 26, Palette.Fire.Hdr(2.2f), 2f, 9f * r, 0.4f, 1.1f, 0.4f);
                    Emit(sparks, p, 18, Palette.Spark.Hdr(2.5f), 6f, 14f, 0.08f, 0.16f, 0.35f);
                    Emit(smoke, p, 14, Palette.Smoke.WithA(0.6f), 0.5f, 3f, 0.8f, 1.6f, 1.1f);
                    Emit(puff, p, 1, Palette.Muzzle.Hdr(2f).WithA(0.6f), 0f, 0f, r * 2.2f, r * 2.4f, 0.18f);
                    Shake(shakeExplode * (Mine(e.P) ? 1f : 0.5f));
                    Sfx.I?.Play(Sfx.I.boom, Mine(e.P) ? 0.9f : 0.5f, 0.1f);
                    break;
                }
                case Ev.Merge:
                {
                    if (!Near(e.Pos)) return;
                    Vector3 p = U(e.Pos);
                    Color rc = Palette.Rarity[Jobs[e.A].Rar];
                    Emit(stars, p, 14, Color.white, 2f, 6f, 0.25f, 0.45f, 0.7f, 360f);
                    Emit(sparks, p, 16, rc.Hdr(2f), 3f, 8f, 0.08f, 0.16f, 0.4f);
                    Emit(puff, p, 1, rc.Hdr(1.5f).WithA(0.5f), 0, 0, 2.6f, 2.8f, 0.3f);
                    if (Mine(e.P))
                    {
                        Popup(e.Pos + new Vector2(0, 40), $"{new string('★', e.B)} {Jobs[e.A].Name} 합체!", Palette.Accent, 1.35f);
                        Sfx.I?.Play(Sfx.I.merge, 0.9f, 0f);
                        HumanEvent?.Invoke(e);
                    }
                    break;
                }
                case Ev.Rescue:
                {
                    if (!Near(e.Pos)) return;
                    Color rc = Palette.Rarity[Jobs[e.A].Rar];
                    Emit(sparks, U(e.Pos), 10, rc.Hdr(1.8f), 2f, 5f, 0.08f, 0.14f, 0.4f);
                    Emit(puff, U(e.Pos), 1, rc.WithA(0.45f), 0, 0, 1.6f, 1.8f, 0.25f);
                    if (Mine(e.P))
                    {
                        Popup(e.Pos, $"+{e.F:0}", rc, Jobs[e.A].Rar >= 2 ? 1.3f : 1f);
                        Sfx.I?.Play(Sfx.I.blip, 0.8f, 0.08f, 1f + Jobs[e.A].Rar * 0.12f);
                        if (Jobs[e.A].Rar == 3) { Emit(confetti, U(e.Pos), 40, Palette.Rarity[3], 4f, 9f, 0.12f, 0.22f, 1.2f, 540f, Mathf.PI / 2, 0.6f); Sfx.I?.Play(Sfx.I.sting, 0.8f, 0f); }
                        HumanEvent?.Invoke(e);
                    }
                    break;
                }
                case Ev.Loop:
                {
                    if (e.Poly == null) return;
                    DrawLoop(e.Poly, Palette.Teams[e.P.Team]);
                    if (Mine(e.P))
                    {
                        Popup(e.Pos + new Vector2(0, 60), $"포위 섬멸 ×{e.A}", Palette.Accent, 1.7f);
                        Shake(shakeLoop);
                        GameLoop.I.HitStop(0.08f);
                        Sfx.I?.Play(Sfx.I.sting, 1f, 0f);
                        HumanEvent?.Invoke(e);
                    }
                    break;
                }
                case Ev.Cut:
                    if (!Near(e.Pos)) return;
                    Emit(sparks, U(e.Pos), 14, Palette.Danger.Hdr(1.6f), 3f, 7f, 0.08f, 0.16f, 0.35f);
                    if (Mine(e.P)) { Popup(e.Pos, $"줄 끊김 -{e.A}", Palette.Danger, 1.2f); Shake(0.4f); Sfx.I?.Play(Sfx.I.hurt, 0.9f, 0f, 0.7f); HumanEvent?.Invoke(e); }
                    break;
                case Ev.PlayerDie:
                {
                    if (Near(e.Pos))
                    {
                        Vector3 p = U(e.Pos);
                        Emit(puff, p, 16, Palette.Smoke.WithA(0.6f), 1f, 4f, 0.6f, 1.2f, 0.8f);
                        Emit(sparks, p, 24, Palette.Teams[e.P.Team].Hdr(1.8f), 4f, 10f, 0.08f, 0.18f, 0.5f);
                        Sfx.I?.Play(Sfx.I.boom, 0.6f, 0.1f, 0.8f);
                    }
                    if (Mine(e.P)) { Shake(1.2f); Sfx.I?.Play(Sfx.I.death, 1f, 0f); HumanEvent?.Invoke(e); }
                    break;
                }
                case Ev.Kill:
                    if (Mine(e.P))
                    {
                        Popup(e.Pos + new Vector2(0, 50), $"{e.Q.Name} 처치!", Palette.Danger, 1.6f);
                        Shake(shakeKill);
                        GameLoop.I.HitStop(hitStopKill);
                        Emit(confetti, U(e.Pos), 34, Palette.Teams[e.Q.Team], 4f, 9f, 0.12f, 0.2f, 1.1f, 540f, Mathf.PI / 2, 0.7f);
                        Sfx.I?.Play(Sfx.I.sting, 1f, 0f);
                        HumanEvent?.Invoke(e);
                    }
                    break;
                case Ev.Legend:
                    Sfx.I?.Play(Sfx.I.legend, 0.6f, 0f);
                    break;
            }
        }

        public void Shake(float force)
        {
            if (impulse) impulse.GenerateImpulseWithForce(force);
        }

        // ---------- floating text ----------
        void Popup(Vector2 px, string s, Color c, float scale)
        {
            var t = freeText.Count > 0 ? freeText.Pop() : NewText();
            t.gameObject.SetActive(true);
            t.text = s;
            t.color = c;
            var from = U(px + new Vector2(0, 30));
            t.transform.position = from;
            popups.Add((t, 0f, popupTime * (scale > 1.2f ? 1.6f : 1f), from, scale));
        }

        TextMeshPro NewText()
        {
            var go = new GameObject("Popup");
            go.transform.SetParent(transform, false);
            var t = go.AddComponent<TextMeshPro>();
            t.font = A.fontBlack;
            t.fontSize = 4.2f;
            t.alignment = TextAlignmentOptions.Center;
            t.outlineWidth = 0.3f;
            t.outlineColor = Palette.Outline;
            t.sortingOrder = 80;
            t.rectTransform.sizeDelta = new Vector2(12, 2);
            t.textWrappingMode = TextWrappingModes.NoWrap;
            return t;
        }

        void TickPopups()
        {
            for (int i = popups.Count - 1; i >= 0; i--)
            {
                var (t, age, life, from, scale) = popups[i];
                age += Time.unscaledDeltaTime;
                float k = age / life;
                if (k >= 1f) { t.gameObject.SetActive(false); freeText.Push(t); popups.RemoveAt(i); continue; }
                float s = scale * (k < 0.25f ? Ease.OutBack(k / 0.25f) : 1f);
                t.transform.localScale = Vector3.one * Mathf.Max(0.01f, s);
                t.transform.position = from + Vector3.up * popupRise * Ease.OutCubic(k);
                var c = t.color; c.a = k < 0.6f ? 1f : 1f - (k - 0.6f) / 0.4f; t.color = c;
                popups[i] = (t, age, life, from, scale);
            }
        }

        // ---------- encircle outline ----------
        void DrawLoop(List<Vector2> poly, Color team)
        {
            var lr = freeLines.Count > 0 ? freeLines.Pop() : NewLine();
            lr.gameObject.SetActive(true);
            lr.positionCount = poly.Count;
            for (int i = 0; i < poly.Count; i++) lr.SetPosition(i, U(poly[i]));
            lr.startColor = lr.endColor = team.Hdr(2.5f);
            loops.Add((lr, 0f));
            Vector2 c = Vector2.zero;
            foreach (var p in poly) c += p;
            c /= poly.Count;
            Emit(confetti, U(c), 30, team, 2f, 7f, 0.12f, 0.2f, 1f, 540f);
        }

        LineRenderer NewLine()
        {
            var go = new GameObject("LoopLine");
            go.transform.SetParent(transform, false);
            var lr = go.AddComponent<LineRenderer>();
            lr.loop = true;
            lr.useWorldSpace = true;
            lr.sharedMaterial = A.lineMaterial;
            lr.numCornerVertices = 4;
            lr.numCapVertices = 4;
            lr.sortingOrder = 70;
            return lr;
        }

        void TickLoops()
        {
            for (int i = loops.Count - 1; i >= 0; i--)
            {
                var (lr, age) = loops[i];
                age += Time.unscaledDeltaTime;
                float k = age / 0.7f;
                if (k >= 1f) { lr.gameObject.SetActive(false); freeLines.Push(lr); loops.RemoveAt(i); continue; }
                lr.widthMultiplier = Mathf.Lerp(0.45f, 0.05f, Ease.OutCubic(k));
                var c = lr.startColor; c.a = 1f - k; lr.startColor = lr.endColor = c;
                loops[i] = (lr, age);
            }
        }
    }
}

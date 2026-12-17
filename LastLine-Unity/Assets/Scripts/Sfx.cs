using System.Collections.Generic;
using UnityEngine;

namespace LastLine
{
    // Synthesized placeholder audio (no asset files) and a static gain layer the settings sliders bind to.
    // Headless floor: an AudioMixer is the first upgrade once someone opens the Editor UI.
    public class Sfx : MonoBehaviour
    {
        public static Sfx I { get; private set; }

        public static float Music { get => PlayerPrefs.GetFloat("MusicVol", 0.7f); set { PlayerPrefs.SetFloat("MusicVol", value); I?.ApplyMusic(); } }
        public static float SFX { get => PlayerPrefs.GetFloat("SFXVol", 0.8f); set => PlayerPrefs.SetFloat("SFXVol", value); }

        public AudioClip[] shots;
        public AudioClip splat, hurt, boom, blip, merge, sting, death, click, legend, bed, pulse;

        const int Rate = 44100;
        readonly List<AudioSource> voices = new List<AudioSource>();
        readonly Dictionary<AudioClip, float> lastPlay = new Dictionary<AudioClip, float>();
        AudioSource bedSrc, pulseSrc;
        int next;
        System.Random rng = new System.Random(5);

        void Awake()
        {
            I = this;
            Build();
            for (int i = 0; i < 28; i++)
            {
                var s = gameObject.AddComponent<AudioSource>();
                s.playOnAwake = false;
                s.spatialBlend = 0f;
                voices.Add(s);
            }
            bedSrc = gameObject.AddComponent<AudioSource>();
            bedSrc.clip = bed; bedSrc.loop = true; bedSrc.volume = 0;
            pulseSrc = gameObject.AddComponent<AudioSource>();
            pulseSrc.clip = pulse; pulseSrc.loop = true; pulseSrc.volume = 0;
        }

        void Start()
        {
            bedSrc.Play();
            pulseSrc.Play();
            ApplyMusic();
            GameLoop.I.StateChanged += _ => ApplyMusic();
        }

        void OnDestroy() { if (I == this) I = null; }

        void ApplyMusic()
        {
            if (!bedSrc) return;
            var st = GameLoop.I ? GameLoop.I.State : RunState.Ready;
            float duck = st == RunState.Paused ? 0.5f : 1f; // -6 dB while paused
            bedSrc.volume = 0.5f * Music * duck;
            pulseSrc.volume = (st == RunState.Running ? 0.32f : 0.12f) * Music * duck;
        }

        public void Shot(int type, float vol) => Play(shots[type], vol * (type == GameData.Minigun || type == GameData.Flamer ? 0.45f : 0.6f), 0.08f, 1f, 0.03f);

        public void Play(AudioClip c, float vol, float pitchVar, float pitch = 1f, float minGap = 0.025f)
        {
            if (!c || SFX <= 0f) return;
            float now = Time.unscaledTime;
            if (lastPlay.TryGetValue(c, out float t) && now - t < minGap) return;
            lastPlay[c] = now;
            var s = voices[next];
            next = (next + 1) % voices.Count;
            s.clip = c;
            s.volume = vol * SFX;
            s.pitch = pitch * (1f + ((float)rng.NextDouble() - 0.5f) * 2f * pitchVar);
            s.Play();
        }

        // ---------- synthesis ----------
        delegate float Wave(float t, float k);

        AudioClip Make(string name, float seconds, Wave f, float fade = 0.005f)
        {
            int n = Mathf.Max(1, (int)(seconds * Rate));
            var data = new float[n];
            int fs = (int)(fade * Rate);
            for (int i = 0; i < n; i++)
            {
                float t = i / (float)Rate;
                float v = f(t, i / (float)n);
                if (i < fs) v *= i / (float)fs;
                if (i > n - fs) v *= (n - i) / (float)fs;
                data[i] = Mathf.Clamp(v, -1f, 1f);
            }
            var clip = AudioClip.Create(name, n, 1, Rate, false);
            clip.SetData(data, 0);
            return clip;
        }

        float Noise() => (float)rng.NextDouble() * 2f - 1f;
        static float Sin(float hz, float t) => Mathf.Sin(2 * Mathf.PI * hz * t);

        void Build()
        {
            // a one-pole low-pass keeps noise from sounding like static
            float lp = 0;
            Wave Gunshot(float body, float decay, float noiseLp, float gain) => (t, k) =>
            {
                lp += (Noise() - lp) * noiseLp;
                float env = Mathf.Exp(-t * decay);
                return (lp * 0.9f + Sin(body * (1f - k * 0.6f), t) * 0.6f) * env * gain;
            };
            shots = new AudioClip[8];
            shots[GameData.Pistol] = Make("pistol", 0.16f, Gunshot(180, 32, 0.5f, 0.9f));
            shots[GameData.Rifle] = Make("rifle", 0.22f, Gunshot(140, 24, 0.55f, 1f));
            shots[GameData.Shotgun] = Make("shotgun", 0.34f, Gunshot(90, 14, 0.35f, 1.1f));
            shots[GameData.Sniper] = Make("sniper", 0.5f, (t, k) => { lp += (Noise() - lp) * 0.7f; return (lp + Sin(110 * (1 - k * 0.7f), t) * 0.7f) * Mathf.Exp(-t * 9) * 1.1f; });
            shots[GameData.Flamer] = Make("flamer", 0.14f, (t, k) => { lp += (Noise() - lp) * 0.12f; return lp * 1.6f * Mathf.Sin(k * Mathf.PI); });
            shots[GameData.Medic] = Make("medic", 0.16f, Gunshot(220, 34, 0.5f, 0.8f));
            shots[GameData.Minigun] = Make("minigun", 0.07f, Gunshot(200, 55, 0.6f, 0.8f));
            shots[GameData.Rocket] = Make("rocket", 0.55f, (t, k) => { lp += (Noise() - lp) * 0.2f; return (lp * 1.2f + Sin(70 + k * 160, t) * 0.4f) * Mathf.Sin(k * Mathf.PI) * 0.9f; });

            splat = Make("splat", 0.2f, (t, k) => { lp += (Noise() - lp) * 0.25f; return (lp + Sin(120 - k * 70, t) * 0.5f) * Mathf.Exp(-t * 20); });
            hurt = Make("hurt", 0.12f, (t, k) => (Sin(300 - k * 160, t) > 0 ? 0.35f : -0.35f) * Mathf.Exp(-t * 25));
            boom = Make("boom", 0.9f, (t, k) => { lp += (Noise() - lp) * 0.08f; return (lp * 2.2f + Sin(55 - k * 25, t) * 0.8f) * Mathf.Exp(-t * 4.5f); });
            blip = Make("blip", 0.12f, (t, k) => Sin(Mathf.Lerp(880, 1320, Mathf.Min(1, t / 0.09f)), t) * Mathf.Exp(-t * 18) * 0.7f);
            Wave Arp(float[] hz, float step, float decay, bool square) => (t, k) =>
            {
                float v = 0;
                for (int i = 0; i < hz.Length; i++)
                {
                    float tt = t - i * step;
                    if (tt < 0) continue;
                    float s = Sin(hz[i], tt) + 0.3f * Sin(hz[i] * 2, tt);
                    if (square) s = Mathf.Sign(s) * 0.6f + s * 0.4f;
                    v += s * Mathf.Exp(-tt * decay) * 0.35f;
                }
                return v;
            };
            merge = Make("merge", 0.55f, Arp(new[] { 523f, 659f, 784f, 1047f }, 0.07f, 8f, false));
            sting = Make("sting", 0.7f, Arp(new[] { 523f, 659f, 784f }, 0.11f, 5f, true));
            legend = Make("legend", 1.0f, Arp(new[] { 784f, 988f, 1175f, 1568f }, 0.12f, 4f, false));
            death = Make("death", 1.1f, Arp(new[] { 392f, 330f, 262f, 196f }, 0.16f, 3.5f, true));
            click = Make("click", 0.03f, (t, k) => { lp += (Noise() - lp) * 0.5f; return lp * (1 - k); });

            // ambient bed: brown noise wind with a slow swell (seamless 8 s loop)
            float brown = 0;
            bed = Make("bed", 8f, (t, k) =>
            {
                brown = Mathf.Clamp(brown + Noise() * 0.02f, -1, 1) * 0.998f;
                float swell = 0.6f + 0.4f * Mathf.Sin(k * Mathf.PI * 2);
                return brown * 0.8f * swell + Sin(55, t) * 0.06f;
            }, 0.05f);
            // tension pulse: low heartbeat drum, 100 bpm, 4 s loop
            pulse = Make("pulse", 4.8f, (t, k) =>
            {
                float beat = t % 0.6f, beat2 = (t + 0.3f) % 0.6f;
                float kick = Sin(52 + 60 * Mathf.Exp(-beat * 30), beat) * Mathf.Exp(-beat * 9);
                float tick = Sin(70, beat2) * Mathf.Exp(-beat2 * 14) * 0.35f;
                return (kick + tick) * 0.8f;
            }, 0.01f);
        }
    }
}

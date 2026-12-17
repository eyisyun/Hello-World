using System.Collections;
using System.Collections.Generic;
using System.Text;
using TMPro;
using UnityEngine;
using UnityEngine.UI;
using static LastLine.GameData;

namespace LastLine
{
    // HUD + shell screens, built in code on uGUI/TextMeshPro and styled from the palette.
    public class Hud : MonoBehaviour
    {
        public Sprite rounded; // 9-sliced rounded panel

        ArtBank A => ArtBank.I;
        GameLoop gl;
        Fx fx;
        Canvas canvas;
        RectTransform rootRt;

        CanvasGroup hud, title, pause, ended, fade;
        TextMeshProUGUI score, length, kills, rank, timer, goal, lb, feed, banner, prompt, endTitle, endStats;
        Image timerFill, boostFill, flashOverlay;
        RawImage minimap;
        Texture2D mapTex;
        Color32[] mapPix;
        float shownScore, mapT, bannerT;
        readonly List<(string s, float t)> feedLines = new();

        void Start()
        {
            gl = GameLoop.I;
            fx = FindAnyObjectByType<Fx>();
            if (fx) fx.HumanEvent += OnHumanEvent;
            Build();
            gl.StateChanged += OnState;
            OnState(gl.State);
            StartCoroutine(FadeFrom(1f));
        }

        // ---------- construction helpers ----------
        RectTransform Rect(string name, Transform parent, Vector2 anchor, Vector2 pivot, Vector2 pos, Vector2 size)
        {
            var go = new GameObject(name, typeof(RectTransform));
            var rt = (RectTransform)go.transform;
            rt.SetParent(parent, false);
            rt.anchorMin = rt.anchorMax = anchor;
            rt.pivot = pivot;
            rt.anchoredPosition = pos;
            rt.sizeDelta = size;
            return rt;
        }

        static void Stretch(RectTransform rt) { rt.anchorMin = Vector2.zero; rt.anchorMax = Vector2.one; rt.offsetMin = rt.offsetMax = Vector2.zero; }

        Image Panel(RectTransform rt, Color c, bool outline = true)
        {
            var img = rt.gameObject.AddComponent<Image>();
            img.sprite = rounded;
            img.type = Image.Type.Sliced;
            img.color = c;
            if (outline)
            {
                var o = rt.gameObject.AddComponent<Outline>();
                o.effectColor = Palette.PanelEdge;
                o.effectDistance = new Vector2(2, -2);
            }
            return img;
        }

        TextMeshProUGUI Text(RectTransform rt, string s, float size, Color c, TextAlignmentOptions align, TMP_FontAsset font = null, float outline = 0.18f)
        {
            var t = rt.gameObject.AddComponent<TextMeshProUGUI>();
            t.font = font ? font : A.fontBold;
            t.text = s;
            t.fontSize = size;
            t.color = c;
            t.alignment = align;
            t.textWrappingMode = TextWrappingModes.NoWrap;
            t.overflowMode = TextOverflowModes.Overflow;
            t.raycastTarget = false;
            if (outline > 0)
            {
                t.fontMaterial.EnableKeyword("OUTLINE_ON");
                t.outlineWidth = outline;
                t.outlineColor = Palette.Outline;
            }
            return t;
        }

        Image Bar(RectTransform parent, Vector2 pos, Vector2 size, Color fill, out Image back)
        {
            var bg = Rect("Bar", parent, new Vector2(0.5f, 0.5f), new Vector2(0.5f, 0.5f), pos, size);
            back = Panel(bg, Palette.Outline.WithA(0.85f), false);
            var f = Rect("Fill", bg, Vector2.zero, new Vector2(0, 0.5f), Vector2.zero, Vector2.zero);
            f.anchorMin = new Vector2(0, 0); f.anchorMax = new Vector2(1, 1);
            f.offsetMin = new Vector2(3, 3); f.offsetMax = new Vector2(-3, -3);
            var img = f.gameObject.AddComponent<Image>();
            img.sprite = rounded; // Filled needs a sprite or it silently does nothing
            img.type = Image.Type.Filled;
            img.fillMethod = Image.FillMethod.Horizontal;
            img.color = fill;
            return img;
        }

        Button MakeButton(Transform parent, string label, Vector2 pos, Color c, System.Action onClick)
        {
            var rt = Rect("Btn " + label, parent, new Vector2(0.5f, 0.5f), new Vector2(0.5f, 0.5f), pos, new Vector2(300, 64));
            var img = Panel(rt, c);
            var b = rt.gameObject.AddComponent<Button>();
            b.targetGraphic = img;
            var cb = b.colors;
            cb.normalColor = Color.white; cb.highlightedColor = new Color(1.15f, 1.15f, 1.15f); cb.pressedColor = new Color(0.8f, 0.8f, 0.8f); cb.selectedColor = Color.white;
            cb.fadeDuration = 0.08f;
            b.colors = cb;
            b.onClick.AddListener(() => { Sfx.I?.Play(Sfx.I.click, 0.8f, 0.05f); onClick(); });
            var tr = Rect("Label", rt, new Vector2(0.5f, 0.5f), new Vector2(0.5f, 0.5f), Vector2.zero, new Vector2(300, 64));
            Text(tr, label, 30, Palette.Text, TextAlignmentOptions.Center, A.fontBlack, 0.2f);
            return b;
        }

        Slider MakeSlider(Transform parent, string label, Vector2 pos, float value, System.Action<float> set)
        {
            var row = Rect("Slider " + label, parent, new Vector2(0.5f, 0.5f), new Vector2(0.5f, 0.5f), pos, new Vector2(420, 44));
            var lr = Rect("Label", row, new Vector2(0, 0.5f), new Vector2(0, 0.5f), Vector2.zero, new Vector2(120, 44));
            Text(lr, label, 24, Palette.TextDim, TextAlignmentOptions.Left);
            var sr = Rect("Track", row, new Vector2(1, 0.5f), new Vector2(1, 0.5f), Vector2.zero, new Vector2(290, 18));
            Panel(sr, Palette.Outline, false);
            var fillArea = Rect("FillArea", sr, Vector2.zero, Vector2.zero, Vector2.zero, Vector2.zero); Stretch(fillArea);
            var fill = Rect("Fill", fillArea, Vector2.zero, Vector2.zero, Vector2.zero, Vector2.zero); Stretch(fill);
            var fi = fill.gameObject.AddComponent<Image>(); fi.sprite = rounded; fi.type = Image.Type.Sliced; fi.color = Palette.Accent;
            var handleArea = Rect("HandleArea", sr, Vector2.zero, Vector2.zero, Vector2.zero, Vector2.zero); Stretch(handleArea);
            var handle = Rect("Handle", handleArea, Vector2.zero, new Vector2(0.5f, 0.5f), Vector2.zero, new Vector2(34, 34));
            var hi = handle.gameObject.AddComponent<Image>(); hi.sprite = A.outlineDisc; hi.color = Palette.Text;
            var s = sr.gameObject.AddComponent<Slider>();
            s.fillRect = fill; s.handleRect = handle; s.targetGraphic = hi;
            s.minValue = 0; s.maxValue = 1; s.value = value;
            s.onValueChanged.AddListener(v => set(v));
            return s;
        }

        CanvasGroup Group(string name)
        {
            var rt = Rect(name, rootRt, Vector2.zero, new Vector2(0.5f, 0.5f), Vector2.zero, Vector2.zero);
            Stretch(rt);
            return rt.gameObject.AddComponent<CanvasGroup>();
        }

        // ---------- build ----------
        void Build()
        {
            var cgo = new GameObject("HUD Canvas", typeof(RectTransform));
            cgo.transform.SetParent(transform, false);
            canvas = cgo.AddComponent<Canvas>();
            canvas.renderMode = RenderMode.ScreenSpaceOverlay;
            canvas.sortingOrder = 10;
            var scaler = cgo.AddComponent<CanvasScaler>();
            scaler.uiScaleMode = CanvasScaler.ScaleMode.ScaleWithScreenSize;
            scaler.referenceResolution = new Vector2(1920, 1080);
            scaler.matchWidthOrHeight = 0.5f;
            cgo.AddComponent<GraphicRaycaster>();
            rootRt = (RectTransform)cgo.transform;

            // hit/milestone flash overlay
            var fo = Rect("Flash", rootRt, Vector2.zero, Vector2.zero, Vector2.zero, Vector2.zero); Stretch(fo);
            flashOverlay = fo.gameObject.AddComponent<Image>(); flashOverlay.color = Palette.Accent.WithA(0); flashOverlay.raycastTarget = false;

            BuildHud();
            BuildTitle();
            BuildPause();
            BuildEnded();

            var f = Group("Fade");
            var fi = f.gameObject.AddComponent<Image>(); fi.color = Palette.Void; fi.raycastTarget = false;
            fade = f; fade.blocksRaycasts = false;
        }

        void BuildHud()
        {
            hud = Group("HUD");
            hud.blocksRaycasts = false;
            var t = hud.transform;

            // stats panel, top-left
            var sp = Rect("Stats", t, new Vector2(0, 1), new Vector2(0, 1), new Vector2(28, -28), new Vector2(330, 178));
            Panel(sp, Palette.Panel.WithA(0.82f));
            score = Text(Rect("Score", sp, new Vector2(0, 1), new Vector2(0, 1), new Vector2(22, -12), new Vector2(290, 60)), "0", 52, Palette.Accent, TextAlignmentOptions.Left, A.fontBlack, 0.22f);
            Text(Rect("ScoreLbl", sp, new Vector2(1, 1), new Vector2(1, 1), new Vector2(-20, -28), new Vector2(100, 30)), "점수", 22, Palette.TextDim, TextAlignmentOptions.Right, null, 0);
            length = Text(Rect("Len", sp, new Vector2(0, 1), new Vector2(0, 1), new Vector2(22, -78), new Vector2(290, 34)), "", 28, Palette.Text, TextAlignmentOptions.Left);
            kills = Text(Rect("Kills", sp, new Vector2(0, 1), new Vector2(0, 1), new Vector2(22, -112), new Vector2(290, 34)), "", 28, Palette.Text, TextAlignmentOptions.Left);
            rank = Text(Rect("Rank", sp, new Vector2(1, 1), new Vector2(1, 1), new Vector2(-20, -100), new Vector2(140, 60)), "", 40, Palette.Text, TextAlignmentOptions.Right, A.fontBlack);

            // goal + timer, top-centre
            var gp = Rect("Goal", t, new Vector2(0.5f, 1), new Vector2(0.5f, 1), new Vector2(0, -24), new Vector2(460, 104));
            Panel(gp, Palette.Panel.WithA(0.82f));
            goal = Text(Rect("GoalTxt", gp, new Vector2(0.5f, 1), new Vector2(0.5f, 1), new Vector2(0, -8), new Vector2(440, 30)), "목표: 끝까지 살아남기", 22, Palette.TextDim, TextAlignmentOptions.Center, null, 0);
            timer = Text(Rect("Timer", gp, new Vector2(0.5f, 1), new Vector2(0.5f, 1), new Vector2(0, -36), new Vector2(440, 46)), "3:00", 42, Palette.Text, TextAlignmentOptions.Center, A.fontBlack);
            timerFill = Bar(gp, new Vector2(0, -38), new Vector2(400, 14), Palette.Accent, out _);

            // leaderboard, top-right
            var lp = Rect("Board", t, new Vector2(1, 1), new Vector2(1, 1), new Vector2(-28, -28), new Vector2(320, 330));
            Panel(lp, Palette.Panel.WithA(0.82f));
            Text(Rect("BoardTitle", lp, new Vector2(0.5f, 1), new Vector2(0.5f, 1), new Vector2(0, -10), new Vector2(300, 34)), "순위", 26, Palette.Accent, TextAlignmentOptions.Center, A.fontBlack);
            lb = Text(Rect("BoardTxt", lp, new Vector2(0.5f, 1), new Vector2(0.5f, 1), new Vector2(0, -48), new Vector2(280, 270)), "", 23, Palette.Text, TextAlignmentOptions.TopLeft, null, 0.1f);
            lb.lineSpacing = 8;

            // feed, bottom-left
            feed = Text(Rect("Feed", t, new Vector2(0, 0), new Vector2(0, 0), new Vector2(32, 36), new Vector2(620, 200)), "", 22, Palette.Text, TextAlignmentOptions.BottomLeft, null, 0.22f);

            // boost meter, bottom-centre
            var bp = Rect("Boost", t, new Vector2(0.5f, 0), new Vector2(0.5f, 0), new Vector2(0, 34), new Vector2(420, 56));
            Panel(bp, Palette.Panel.WithA(0.82f));
            Text(Rect("BoostLbl", bp, new Vector2(0, 0.5f), new Vector2(0, 0.5f), new Vector2(18, 0), new Vector2(90, 40)), "질주", 24, Palette.Boost, TextAlignmentOptions.Left, A.fontBlack);
            boostFill = Bar(bp, new Vector2(36, 0), new Vector2(300, 18), Palette.Boost, out _);

            // minimap, bottom-right
            var mp = Rect("Minimap", t, new Vector2(1, 0), new Vector2(1, 0), new Vector2(-28, 28), new Vector2(232, 232));
            Panel(mp, Palette.Panel.WithA(0.85f));
            var mi = Rect("Map", mp, new Vector2(0.5f, 0.5f), new Vector2(0.5f, 0.5f), Vector2.zero, new Vector2(212, 212));
            minimap = mi.gameObject.AddComponent<RawImage>();
            mapTex = new Texture2D(106, 106, TextureFormat.RGBA32, false) { filterMode = FilterMode.Point, wrapMode = TextureWrapMode.Clamp };
            mapPix = new Color32[106 * 106];
            minimap.texture = mapTex;
            minimap.raycastTarget = false;

            // centre banner for big moments
            banner = Text(Rect("Banner", t, new Vector2(0.5f, 0.5f), new Vector2(0.5f, 0.5f), new Vector2(0, 220), new Vector2(1200, 110)), "", 74, Palette.Accent, TextAlignmentOptions.Center, A.fontBlack, 0.25f);
            banner.transform.localScale = Vector3.zero;
        }

        void BuildTitle()
        {
            title = Group("Title");
            var t = title.transform;
            var scrim = Rect("Scrim", t, Vector2.zero, Vector2.zero, Vector2.zero, Vector2.zero); Stretch(scrim);
            var si = scrim.gameObject.AddComponent<Image>(); si.color = Palette.Void.WithA(0.55f); si.raycastTarget = false;

            var name = Text(Rect("Name", t, new Vector2(0.5f, 0.6f), new Vector2(0.5f, 0.5f), Vector2.zero, new Vector2(1400, 200)), "라스트 라인", 176, Palette.Accent, TextAlignmentOptions.Center, A.fontBlack, 0.24f);
            var sh = name.gameObject.AddComponent<Shadow>(); sh.effectColor = Palette.Shadow.WithA(0.9f); sh.effectDistance = new Vector2(8, -10);
            Text(Rect("Tag", t, new Vector2(0.5f, 0.6f), new Vector2(0.5f, 0.5f), new Vector2(0, -120), new Vector2(1400, 60)), "생존자를 구해 줄을 늘려라 · 셋이 모이면 합체 · 머리로 감싸서 섬멸", 32, Palette.Text, TextAlignmentOptions.Center, A.fontBold, 0.2f);

            prompt = Text(Rect("Prompt", t, new Vector2(0.5f, 0.25f), new Vector2(0.5f, 0.5f), Vector2.zero, new Vector2(1000, 60)), "<cspace=0.2em>아무 키나 눌러 시작</cspace>", 34, Palette.Text, TextAlignmentOptions.Center, A.fontBlack, 0.2f);
            Text(Rect("Controls", t, new Vector2(0.5f, 0.25f), new Vector2(0.5f, 0.5f), new Vector2(0, -70), new Vector2(1400, 40)),
                 "마우스 또는 WASD로 이동 · 클릭 / 스페이스로 질주 · ESC 일시정지", 24, Palette.TextDim, TextAlignmentOptions.Center, null, 0.15f);
        }

        void BuildPause()
        {
            pause = Group("Pause");
            var t = pause.transform;
            var scrim = Rect("Scrim", t, Vector2.zero, Vector2.zero, Vector2.zero, Vector2.zero); Stretch(scrim);
            scrim.gameObject.AddComponent<Image>().color = Palette.Void.WithA(0.7f);
            var p = Rect("Panel", t, new Vector2(0.5f, 0.5f), new Vector2(0.5f, 0.5f), Vector2.zero, new Vector2(560, 560));
            Panel(p, Palette.Panel.WithA(0.96f));
            Text(Rect("Title", p, new Vector2(0.5f, 1), new Vector2(0.5f, 1), new Vector2(0, -30), new Vector2(500, 80)), "일시정지", 64, Palette.Accent, TextAlignmentOptions.Center, A.fontBlack);
            MakeButton(p, "계속하기", new Vector2(0, 110), Palette.Good * 0.75f, () => gl.TogglePause());
            MakeButton(p, "다시 시작", new Vector2(0, 30), Palette.PanelEdge, () => StartCoroutine(FadeThen(gl.Restart)));
            MakeButton(p, "게임 종료", new Vector2(0, -50), Palette.Danger * 0.7f, () => gl.Quit());
            MakeSlider(p, "음악", new Vector2(0, -140), Sfx.Music, v => Sfx.Music = v);
            MakeSlider(p, "효과음", new Vector2(0, -196), Sfx.SFX, v => Sfx.SFX = v);
        }

        void BuildEnded()
        {
            ended = Group("Ended");
            var t = ended.transform;
            var scrim = Rect("Scrim", t, Vector2.zero, Vector2.zero, Vector2.zero, Vector2.zero); Stretch(scrim);
            scrim.gameObject.AddComponent<Image>().color = Palette.Void.WithA(0.72f);
            endTitle = Text(Rect("Title", t, new Vector2(0.5f, 0.66f), new Vector2(0.5f, 0.5f), Vector2.zero, new Vector2(1400, 180)), "", 140, Palette.Accent, TextAlignmentOptions.Center, A.fontBlack, 0.24f);
            var p = Rect("Stats", t, new Vector2(0.5f, 0.45f), new Vector2(0.5f, 0.5f), Vector2.zero, new Vector2(620, 200));
            Panel(p, Palette.Panel.WithA(0.92f));
            endStats = Text(Rect("Txt", p, new Vector2(0.5f, 0.5f), new Vector2(0.5f, 0.5f), Vector2.zero, new Vector2(580, 180)), "", 32, Palette.Text, TextAlignmentOptions.Center, null, 0.12f);
            endStats.lineSpacing = 12;
            MakeButton(t, "다시 하기  (R)", new Vector2(-170, -280), Palette.Good * 0.75f, () => StartCoroutine(FadeThen(gl.Restart)));
            MakeButton(t, "게임 종료", new Vector2(170, -280), Palette.Danger * 0.7f, () => gl.Quit());
        }

        // ---------- state ----------
        void OnState(RunState s)
        {
            Show(title, s == RunState.Ready);
            Show(hud, s == RunState.Running || s == RunState.Paused);
            Show(pause, s == RunState.Paused);
            Show(ended, s == RunState.Won || s == RunState.Lost);
            if (s == RunState.Won || s == RunState.Lost)
            {
                var me = gl.Sim.Human;
                bool won = s == RunState.Won;
                int r = gl.Sim.RankOf(me);
                endTitle.text = won ? (r == 1 ? "최후의 1인!" : "생존 성공!") : "전멸";
                endTitle.color = won ? Palette.Accent : Palette.Danger;
                endStats.text = $"점수 <color={Palette.Html(Palette.Accent)}>{me.Score:N0}</color>    순위 <b>{r}위</b>\n" +
                                $"최대 길이 {me.Best}명    처치 {me.Kills}    생존 {Mathf.FloorToInt(gl.RunTime / 60)}:{Mathf.FloorToInt(gl.RunTime % 60):00}";
                StartCoroutine(Milestone(won ? Palette.Accent : Palette.Danger));
            }
        }

        void Show(CanvasGroup g, bool on)
        {
            g.interactable = on;
            g.blocksRaycasts = on && g != hud;
            StartCoroutine(Ease.Tween(0.3f, k => g.alpha = on ? Mathf.Max(g.alpha, k) : Mathf.Min(g.alpha, 1 - k), Ease.OutCubic));
        }

        IEnumerator Milestone(Color c)
        {
            flashOverlay.color = c.WithA(0.6f);
            StartCoroutine(Ease.Tween(0.1f, k => flashOverlay.color = c.WithA(0.6f * (1 - k)), Ease.OutCubic));
            endTitle.transform.localScale = Vector3.zero;
            yield return new WaitForSecondsRealtime(0.05f);
            yield return Ease.Tween(0.35f, k => endTitle.transform.localScale = Vector3.one * k, Ease.OutBack);
        }

        IEnumerator FadeFrom(float a)
        {
            fade.alpha = a;
            yield return Ease.Tween(0.4f, k => fade.alpha = a * (1 - k), Ease.OutCubic);
        }

        IEnumerator FadeThen(System.Action then)
        {
            yield return Ease.Tween(0.3f, k => fade.alpha = k, Ease.OutCubic);
            then();
        }

        void OnHumanEvent(SimEvent e)
        {
            switch (e.Kind)
            {
                case Ev.Kill: Banner($"{e.Q.Name} 처치!", Palette.Danger); break;
                case Ev.Loop: Banner($"포위 섬멸 ×{e.A}", Palette.Accent); break;
                case Ev.Merge when e.B == 3: Banner($"★★★ {Jobs[e.A].Name}", Palette.Rarity[Jobs[e.A].Rar]); break;
                case Ev.Rescue when Jobs[e.A].Rar == 3: Banner($"전설 {Jobs[e.A].Name} 합류!", Palette.Rarity[3]); break;
            }
        }

        void Banner(string s, Color c)
        {
            banner.text = s;
            banner.color = c;
            bannerT = 1.5f;
            flashOverlay.color = c.WithA(0.25f);
            StartCoroutine(Ease.Tween(0.1f, k => flashOverlay.color = c.WithA(0.25f * (1 - k)), Ease.OutCubic));
            StartCoroutine(Ease.Tween(0.35f, k => banner.transform.localScale = Vector3.one * k, Ease.OutBack));
        }

        // ---------- per frame ----------
        void Update()
        {
            if (gl == null) return;
            float t = Time.unscaledTime;
            prompt.alpha = 0.75f + 0.25f * Mathf.Sin(t * Mathf.PI * 2 / 1.6f);

            if (bannerT > 0)
            {
                bannerT -= Time.unscaledDeltaTime;
                if (bannerT <= 0) StartCoroutine(Ease.Tween(0.2f, k => banner.transform.localScale = Vector3.one * (1 - k), Ease.OutCubic));
            }

            var sim = gl.Sim;
            var me = sim.Human;
            foreach (var s in sim.Feed) feedLines.Add((s, t));
            sim.Feed.Clear();
            while (feedLines.Count > 6) feedLines.RemoveAt(0);
            var sb = new StringBuilder();
            foreach (var (s, ft) in feedLines)
            {
                float age = t - ft;
                if (age > 7f) continue;
                int a = (int)(255 * Mathf.Clamp01(7f - age));
                sb.Append($"<alpha=#{a:X2}>").Append(s).Append('\n');
            }
            feed.text = sb.ToString();

            if (gl.State != RunState.Running && gl.State != RunState.Paused) return;

            // numbers count up, never snap
            shownScore = Mathf.MoveTowards(shownScore, me.Score, Mathf.Max(30f, Mathf.Abs(me.Score - shownScore) * 8f) * Time.unscaledDeltaTime);
            score.text = Mathf.RoundToInt(shownScore).ToString("N0");
            length.text = $"줄 길이  <color={Palette.Html(Palette.Teams[0])}>{me.Members.Count}명</color>";
            kills.text = $"처치  <color={Palette.Html(Palette.Danger)}>{me.Kills}</color>";
            rank.text = $"{sim.RankOf(me)}<size=60%>위</size>";

            float left = gl.TimeLeft;
            timer.text = $"{Mathf.FloorToInt(left / 60)}:{Mathf.FloorToInt(left % 60):00}";
            timer.color = left < 20f && Mathf.Sin(t * 10) > 0 ? Palette.Danger : Palette.Text;
            timerFill.fillAmount = Mathf.Lerp(timerFill.fillAmount, left / gl.roundSeconds, 0.2f);
            boostFill.fillAmount = Mathf.Lerp(boostFill.fillAmount, me.Energy, 1f - Mathf.Exp(-12f * Time.unscaledDeltaTime));

            // leaderboard
            var alive = new List<Player>();
            foreach (var p in sim.Players) if (p.Alive) alive.Add(p);
            alive.Sort((a, b) => b.Score.CompareTo(a.Score));
            sb.Clear();
            for (int i = 0; i < Mathf.Min(8, alive.Count); i++)
            {
                var p = alive[i];
                string nm = p.Name.Length > 7 ? p.Name.Substring(0, 7) : p.Name;
                string row = $"<color={Palette.Html(Palette.TextDim)}>{i + 1}.</color> <color={Palette.Html(Palette.Teams[p.Team])}>{nm}</color><pos=78%>{p.Score:N0}";
                sb.Append(p == me ? $"<b>{row}</b>" : row).Append('\n');
            }
            lb.text = sb.ToString();

            mapT -= Time.unscaledDeltaTime;
            if (mapT <= 0) { mapT = 0.2f; DrawMap(); }
        }

        void DrawMap()
        {
            var sim = gl.Sim;
            const int S = 106;
            Color32 bg = Palette.Ground * 0.8f, road = Palette.RoadEdge;
            for (int y = 0; y < S; y++)
                for (int x = 0; x < S; x++)
                {
                    bool r = false;
                    foreach (float ry in RoadsH) if (Mathf.Abs(y * W / S - ry) < 110) r = true;
                    foreach (float rx in RoadsV) if (Mathf.Abs(x * H / S - rx) < 110) r = true;
                    mapPix[y * S + x] = r ? road : bg;
                }
            foreach (var pk in sim.Pickups)
            {
                if (Jobs[pk.Type].Rar < 2) continue;
                Plot(pk.Pos, Palette.Rarity[Jobs[pk.Type].Rar], 0);
            }
            foreach (var p in sim.Players)
            {
                if (!p.Alive) continue;
                for (int i = 0; i < p.Members.Count; i += 2) Plot(p.Members[i].Pos, Palette.Teams[p.Team], p == sim.Human ? 1 : 0);
            }
            if (sim.Human.Alive) Plot(sim.Human.Head.Pos, Color.white, 2);
            mapTex.SetPixels32(mapPix);
            mapTex.Apply(false);
        }

        void Plot(Vector2 pos, Color c, int r)
        {
            const int S = 106;
            int cx = Mathf.Clamp((int)(pos.x / W * S), 0, S - 1), cy = Mathf.Clamp((int)(pos.y / H * S), 0, S - 1);
            for (int y = cy - r; y <= cy + r; y++)
                for (int x = cx - r; x <= cx + r; x++)
                    if (x >= 0 && y >= 0 && x < S && y < S) mapPix[y * S + x] = c;
        }
    }
}

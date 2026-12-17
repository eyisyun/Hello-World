// Scene builder for Last Line. Run inside the Editor:
//   unity command script run --file AgentScripts/Build.cs --entry LastLineBuild.All
using System.IO;
using System.Linq;
using LastLine;
using TMPro;
using Unity.Cinemachine;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.InputSystem.UI;
using UnityEngine.EventSystems;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;

public static class LastLineBuild
{
    const string Sprites = "Assets/Art/Sprites";
    const string Fonts = "Assets/Art/Fonts";
    const string Mats = "Assets/Art/Materials";
    const string ScenePath = "Assets/Scenes/Main.unity";

    public static string All()
    {
        var log = new System.Text.StringBuilder();
        ImportSprites(log);
        EnsureTmpEssentials(log);
        var fonts = MakeFonts(log);
        var mats = MakeMaterials(log);
        var profile = MakeVolumeProfile(log);
        Settings(log);
        BuildScene(fonts, mats, profile, log);
        return log.ToString();
    }

    // ---------- sprites ----------
    static void ImportSprites(System.Text.StringBuilder log)
    {
        int n = 0;
        foreach (var path in Directory.GetFiles(Sprites, "*.png"))
        {
            var p = path.Replace('\\', '/');
            var ti = (TextureImporter)AssetImporter.GetAtPath(p);
            if (ti == null) continue;
            string name = Path.GetFileNameWithoutExtension(p);
            ti.textureType = TextureImporterType.Sprite;
            ti.spriteImportMode = SpriteImportMode.Single;
            ti.mipmapEnabled = false;
            ti.alphaIsTransparency = true;
            ti.filterMode = FilterMode.Bilinear;
            ti.textureCompression = TextureImporterCompression.Uncompressed;
            var s = new TextureImporterSettings();
            ti.ReadTextureSettings(s);
            s.spriteMeshType = SpriteMeshType.FullRect;
            s.spritePixelsPerUnit = 256;
            s.spriteBorder = Vector4.zero;
            s.wrapMode = TextureWrapMode.Clamp;
            if (name == "ground") { s.spritePixelsPerUnit = 64; s.wrapMode = TextureWrapMode.Repeat; }
            if (name == "rounded") { s.spritePixelsPerUnit = 64; s.spriteBorder = new Vector4(20, 20, 20, 20); }
            ti.SetTextureSettings(s);
            ti.SaveAndReimport();
            n++;
        }
        log.AppendLine($"sprites imported: {n}");
    }

    static Sprite S(string name) => AssetDatabase.LoadAssetAtPath<Sprite>($"{Sprites}/{name}.png") ?? throw new System.Exception("missing sprite " + name);

    // ---------- text ----------
    static void EnsureTmpEssentials(System.Text.StringBuilder log)
    {
        if (TMP_Settings.instance == null || TMP_Settings.defaultFontAsset == null)
        {
            TMP_PackageResourceImporter.ImportResources(true, false, false);
            AssetDatabase.Refresh();
            log.AppendLine("TMP essentials imported");
        }
        else log.AppendLine("TMP essentials present");
    }

    static TMP_FontAsset[] MakeFonts(System.Text.StringBuilder log)
    {
        var names = new[] { "Pretendard-ExtraBold", "Pretendard-Black", "Pretendard-SemiBold" };
        var result = new TMP_FontAsset[names.Length];
        for (int i = 0; i < names.Length; i++)
        {
            string assetPath = $"{Fonts}/{names[i]} SDF.asset";
            var fa = AssetDatabase.LoadAssetAtPath<TMP_FontAsset>(assetPath);
            if (fa == null)
            {
                var font = AssetDatabase.LoadAssetAtPath<Font>($"{Fonts}/{names[i]}.ttf");
                fa = TMP_FontAsset.CreateFontAsset(font, 72, 8, UnityEngine.TextCore.LowLevel.GlyphRenderMode.SDFAA, 2048, 2048, AtlasPopulationMode.Dynamic, true);
                fa.name = names[i] + " SDF";
                AssetDatabase.CreateAsset(fa, assetPath);
                foreach (var tex in fa.atlasTextures) { tex.name = fa.name + " Atlas"; AssetDatabase.AddObjectToAsset(tex, fa); }
                fa.material.name = fa.name + " Material";
                AssetDatabase.AddObjectToAsset(fa.material, fa);
                AssetDatabase.SaveAssets();
            }
            result[i] = fa;
        }
        // Korean everywhere: make the bold face TMP's default so nothing falls back to the Latin-only stock font
        TMP_Settings.defaultFontAsset = result[0];
        EditorUtility.SetDirty(TMP_Settings.instance);
        log.AppendLine("font assets: " + string.Join(", ", result.Select(f => f.name)));
        return result;
    }

    // ---------- materials ----------
    static Material[] MakeMaterials(System.Text.StringBuilder log)
    {
        Directory.CreateDirectory(Mats);
        var spritesDefault = Shader.Find("Sprites/Default") ?? throw new System.Exception("Sprites/Default shader not found");
        Material Mat(string name, Sprite tex)
        {
            string p = $"{Mats}/{name}.mat";
            var m = AssetDatabase.LoadAssetAtPath<Material>(p);
            if (m == null) { m = new Material(spritesDefault); AssetDatabase.CreateAsset(m, p); }
            m.shader = spritesDefault;
            m.mainTexture = tex.texture;
            EditorUtility.SetDirty(m);
            return m;
        }
        var arr = new[] { Mat("Particle", S("softDisc")), Mat("ParticleDisc", S("disc")), Mat("ParticleStar", S("star")), Mat("ParticleCasing", S("casing")), Mat("Line", S("square")) };
        AssetDatabase.SaveAssets();
        log.AppendLine("materials: " + arr.Length);
        return arr;
    }

    // ---------- post ----------
    static VolumeProfile MakeVolumeProfile(System.Text.StringBuilder log)
    {
        const string p = "Assets/Settings/LastLineVolume.asset";
        var prof = AssetDatabase.LoadAssetAtPath<VolumeProfile>(p);
        if (prof == null) { prof = ScriptableObject.CreateInstance<VolumeProfile>(); AssetDatabase.CreateAsset(prof, p); }
        T Get<T>() where T : VolumeComponent
        {
            if (!prof.TryGet<T>(out var c)) { c = prof.Add<T>(true); AssetDatabase.AddObjectToAsset(c, prof); }
            c.active = true;
            return c;
        }
        var bloom = Get<Bloom>();
        bloom.intensity.Override(0.8f); bloom.threshold.Override(0.95f); bloom.scatter.Override(0.65f);
        var tone = Get<Tonemapping>();
        tone.mode.Override(TonemappingMode.Neutral); // Neutral keeps the cartoon palette's hues; ACES shifts them
        var vig = Get<Vignette>();
        vig.intensity.Override(0.25f); vig.smoothness.Override(0.45f); vig.color.Override(Palette.Shadow);
        var ca = Get<ColorAdjustments>();
        ca.contrast.Override(8f); ca.saturation.Override(10f); ca.postExposure.Override(0.05f);
        EditorUtility.SetDirty(prof);
        AssetDatabase.SaveAssets();
        log.AppendLine("volume profile: bloom/neutral tonemap/vignette/color");
        return prof;
    }

    static void Settings(System.Text.StringBuilder log)
    {
        PlayerSettings.productName = "Last Line";
        PlayerSettings.companyName = "LastLine";
        PlayerSettings.runInBackground = true;
        PlayerSettings.defaultScreenWidth = 1920;
        PlayerSettings.defaultScreenHeight = 1080;
        PlayerSettings.fullScreenMode = FullScreenMode.FullScreenWindow;
        var names = QualitySettings.names;
        QualitySettings.SetQualityLevel(names.Length - 1, true);
        var urp = GraphicsSettings.currentRenderPipeline as UniversalRenderPipelineAsset;
        if (urp) { urp.supportsHDR = true; EditorUtility.SetDirty(urp); }
        log.AppendLine($"quality: {names[names.Length - 1]} (of {string.Join("/", names)}), HDR {urp?.supportsHDR}");
    }

    // ---------- scene ----------
    static void BuildScene(TMP_FontAsset[] fonts, Material[] mats, VolumeProfile profile, System.Text.StringBuilder log)
    {
        var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);

        // camera
        var camGo = new GameObject("Main Camera") { tag = "MainCamera" };
        var cam = camGo.AddComponent<Camera>();
        cam.orthographic = true;
        cam.orthographicSize = 9;
        cam.clearFlags = CameraClearFlags.SolidColor;
        cam.backgroundColor = Palette.Void;
        cam.transform.position = new Vector3(50, 50, -10);
        var acd = camGo.AddComponent<UniversalAdditionalCameraData>();
        acd.renderPostProcessing = true;
        camGo.AddComponent<AudioListener>();
        camGo.AddComponent<CinemachineBrain>();

        var target = new GameObject("CamTarget");
        target.transform.position = new Vector3(50, 50, 0);

        var vcamGo = new GameObject("Gameplay Camera");
        var vcam = vcamGo.AddComponent<CinemachineCamera>();
        vcam.Follow = target.transform;
        var lens = vcam.Lens; lens.OrthographicSize = 9; lens.NearClipPlane = -1; lens.FarClipPlane = 100; vcam.Lens = lens;
        var comp = vcamGo.AddComponent<CinemachinePositionComposer>();
        comp.CameraDistance = 10;
        comp.Damping = new Vector3(0.35f, 0.35f, 0);
        var comps = comp.Composition;
        comps.DeadZone.Enabled = true; comps.DeadZone.Size = new Vector2(0.06f, 0.06f);
        comp.Composition = comps;
        vcamGo.AddComponent<CinemachineImpulseListener>();

        // light & post
        var lightGo = new GameObject("Global Light 2D");
        var l2 = lightGo.AddComponent<Light2D>();
        l2.lightType = Light2D.LightType.Global;
        l2.color = Palette.AmbientLight;
        l2.intensity = 1.0f;

        var volGo = new GameObject("Global Volume");
        var vol = volGo.AddComponent<Volume>();
        vol.isGlobal = true;
        vol.sharedProfile = profile;

        // game root
        var root = new GameObject("Game");
        var art = root.AddComponent<ArtBank>();
        string[] keys = { "pistol", "rifle", "shotgun", "sniper", "flamer", "medic", "minigun", "rocket" };
        art.chars = keys.Select(k => S("char_" + k)).ToArray();
        art.charsWhite = keys.Select(k => S("char_" + k + "_white")).ToArray();
        art.zombies = new[] { S("zombie_0"), S("zombie_1"), S("zombie_2") };
        art.zombiesWhite = new[] { S("zombie_0_white"), S("zombie_1_white"), S("zombie_2_white") };
        art.foot = S("foot"); art.zfoot = S("zfoot"); art.flash = S("flash"); art.ground = S("ground");
        art.bush = S("bush"); art.tree = S("tree"); art.crate = S("crate"); art.barrel = S("barrel"); art.car = S("car");
        art.rock = S("rock"); art.puddle = S("puddle"); art.blood = S("blood"); art.grass = S("grass");
        art.star = S("star"); art.crown = S("crown"); art.rocketShell = S("rocketShell"); art.casing = S("casing");
        art.disc = S("disc"); art.ring = S("ring"); art.softDisc = S("softDisc"); art.shadow = S("shadow");
        art.bullet = S("bullet"); art.square = S("square"); art.outlineDisc = S("outlineDisc");
        var rp = GraphicsSettings.currentRenderPipeline;
        art.spriteMaterial = rp != null ? rp.default2DMaterial : null;
        art.particleMaterial = mats[0]; art.particleDiscMaterial = mats[1]; art.particleStarMaterial = mats[2];
        art.particleCasingMaterial = mats[3]; art.lineMaterial = mats[4];
        art.fontBold = fonts[0]; art.fontBlack = fonts[1]; art.fontSemi = fonts[2];

        root.AddComponent<GameLoop>();
        root.AddComponent<Sfx>();
        var wv = root.AddComponent<WorldView>();
        wv.camTarget = target.transform;
        wv.vcam = vcam;
        var fx = root.AddComponent<Fx>();
        var imp = root.AddComponent<CinemachineImpulseSource>();
        imp.DefaultVelocity = new Vector3(0.25f, 0.25f, 0);
        imp.ImpulseDefinition.ImpulseDuration = 0.18f;
        imp.ImpulseDefinition.ImpulseShape = CinemachineImpulseDefinition.ImpulseShapes.Bump;
        fx.impulse = imp;
        var hud = root.AddComponent<Hud>();
        hud.rounded = S("rounded");

        var es = new GameObject("EventSystem");
        es.AddComponent<EventSystem>();
        es.AddComponent<InputSystemUIInputModule>();

        Directory.CreateDirectory("Assets/Scenes");
        EditorSceneManager.SaveScene(scene, ScenePath);
        EditorBuildSettings.scenes = new[] { new EditorBuildSettingsScene(ScenePath, true) };
        log.AppendLine("scene saved: " + ScenePath + " (in build settings)");
    }
}

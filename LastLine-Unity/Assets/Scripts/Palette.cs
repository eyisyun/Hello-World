using UnityEngine;

namespace LastLine
{
    // Art bible — the single colour source for the whole game.
    // Style: thick-outlined 2D cartoon vector, top-down, toy-like proportions; every character readable by silhouette.
    // Palette: worn asphalt greens and browns for the world, saturated team and rarity accents for everything the player acts on.
    // Mood: overcast dusk over an abandoned town; muzzle flashes and pickups are the only things that glow.
    public static class Palette
    {
        static Color Hex(string h) { ColorUtility.TryParseHtmlString(h, out var c); return c; }

        // world
        public static readonly Color Void = Hex("#141815");        // outside the map / camera clear
        public static readonly Color Ground = Hex("#3d4439");      // asphalt
        public static readonly Color Road = Hex("#323830");
        public static readonly Color RoadEdge = Hex("#4c5447");
        public static readonly Color RoadLine = Hex("#e8c547");
        public static readonly Color Border = Hex("#e2264d");
        public static readonly Color Outline = Hex("#1a1a1a");
        public static readonly Color Shadow = Hex("#0b0f0c");
        public static readonly Color AmbientLight = Hex("#fff4e0"); // warm dusk key

        // UI
        public static readonly Color Panel = Hex("#151a16");
        public static readonly Color PanelEdge = Hex("#2c352c");
        public static readonly Color Text = Hex("#f2efe4");
        public static readonly Color TextDim = Hex("#9ea596");
        public static readonly Color Accent = Hex("#ffc83d");      // gold: score, crown, titles
        public static readonly Color Danger = Hex("#ff4d4d");
        public static readonly Color Good = Hex("#3ddc84");
        public static readonly Color Boost = Hex("#29b6f6");

        // effects
        public static readonly Color Muzzle = Hex("#fff3a0");
        public static readonly Color Tracer = Hex("#ffe27a");
        public static readonly Color Fire = Hex("#ff8a1a");
        public static readonly Color Smoke = Hex("#5b5b5b");
        public static readonly Color Goo = Hex("#7fbf4d");
        public static readonly Color GooDark = Hex("#4a6b2a");
        public static readonly Color Spark = Hex("#ffd23f");
        public static readonly Color Heal = Hex("#7dff9a");

        // rarity (common, rare, epic, legendary)
        public static readonly Color[] Rarity = { Hex("#d8d2c0"), Hex("#4aa3ff"), Hex("#c070ff"), Hex("#ffc83d") };

        // team colours (index 0 is always the human player)
        public static readonly Color[] Teams =
        {
            Hex("#00e5c7"), Hex("#ff4d4d"), Hex("#ffb020"), Hex("#3ddc84"), Hex("#29b6f6"), Hex("#ff5fd2"),
            Hex("#b388ff"), Hex("#ff8a65"), Hex("#c6ff00"), Hex("#f2efe4"), Hex("#4aa3ff"), Hex("#ffd23f"), Hex("#e2264d"),
        };

        public static Color WithA(this Color c, float a) { c.a = a; return c; }
        public static Color Hdr(this Color c, float k) => new Color(c.r * k, c.g * k, c.b * k, c.a);
        public static string Html(Color c) => "#" + ColorUtility.ToHtmlStringRGB(c);
    }
}

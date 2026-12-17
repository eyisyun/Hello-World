using System.Collections.Generic;
using UnityEngine;
using static LastLine.GameData;

namespace LastLine
{
    public enum BlockKind { Buildings, Park, Parking, Checkpoint, Plaza }

    public struct Block { public Rect R; public BlockKind Kind; }

    public struct Building { public Rect R; public Color Roof; public int Seed; }

    public struct Placed { public string Sprite; public Vector2 Pos; public float Size, Rot; public int Layer; public bool Solid; }

    // Deterministic town layout shared by the simulation (solid buildings) and the view (everything drawn).
    public sealed class CityMap
    {
        public const float RoadHalf = 110f, Walk = 50f;
        public readonly List<Block> Blocks = new List<Block>();
        public readonly List<Building> Buildings = new List<Building>();
        public readonly List<Rect> Solids = new List<Rect>();
        public readonly List<Placed> Props = new List<Placed>();
        public readonly List<Vector2> Lamps = new List<Vector2>();
        public readonly List<Vector2> Fires = new List<Vector2>();

        static readonly Color[] RoofColors =
        {
            new Color(0.42f, 0.40f, 0.38f), new Color(0.48f, 0.36f, 0.30f), new Color(0.36f, 0.40f, 0.44f),
            new Color(0.54f, 0.48f, 0.38f), new Color(0.40f, 0.44f, 0.36f),
        };

        public CityMap(int seed)
        {
            var rnd = new System.Random(seed);
            float R(float a, float b) => a + (float)rnd.NextDouble() * (b - a);

            float edge = RoadHalf + Walk;
            var xs = new List<(float, float)>();
            var ys = new List<(float, float)>();
            float prev = 0;
            foreach (float rx in RoadsV) { xs.Add((prev, rx - edge)); prev = rx + edge; }
            xs.Add((prev, W));
            prev = 0;
            foreach (float ry in RoadsH) { ys.Add((prev, ry - edge)); prev = ry + edge; }
            ys.Add((prev, H));

            for (int j = 0; j < ys.Count; j++)
                for (int i = 0; i < xs.Count; i++)
                {
                    var rect = Rect.MinMaxRect(xs[i].Item1, ys[j].Item1, xs[i].Item2, ys[j].Item2);
                    BlockKind k = BlockKind.Buildings;
                    if (i == 1 && j == 1) k = BlockKind.Checkpoint;
                    else if (i == 0 && j == 1) k = BlockKind.Park;
                    else if (i == 2 && j == 1) k = BlockKind.Parking;
                    else if (i == 1 && j == 2) k = BlockKind.Plaza;
                    else if (i == 1 && j == 0) k = BlockKind.Park;
                    Blocks.Add(new Block { R = rect, Kind = k });
                }

            foreach (var b in Blocks) Fill(b, rnd, R);

            // street furniture along the roads
            foreach (float ry in RoadsH)
                for (float x = 200; x < W; x += 420)
                {
                    if (NearCross(x, true)) continue;
                    float side = ((int)(x / 420) % 2 == 0) ? 1 : -1;
                    Lamps.Add(new Vector2(x, ry + side * (RoadHalf + 22)));
                }
            foreach (float rx in RoadsV)
                for (float y = 200; y < H; y += 420)
                {
                    if (NearCross(y, false)) continue;
                    float side = ((int)(y / 420) % 2 == 0) ? 1 : -1;
                    Lamps.Add(new Vector2(rx + side * (RoadHalf + 22), y));
                }

            // traffic: parked cars along the kerb, wrecks in the lanes, one burning
            string[] cars = { "car_red", "car_blue", "car_white", "car_taxi", "car_police", "van", "car_burnt" };
            foreach (float ry in RoadsH)
                for (float x = 120; x < W; x += R(260, 520))
                {
                    if (NearCross(x, true)) continue;
                    bool lane = rnd.NextDouble() < 0.35;
                    float y = lane ? ry + R(-40, 40) : ry + (rnd.NextDouble() < 0.5 ? 1 : -1) * 72;
                    string s = cars[rnd.Next(cars.Length)];
                    AddCar(s, new Vector2(x, y), (lane ? R(-35, 35) : R(-4, 4)) + (rnd.NextDouble() < 0.5 ? 0 : 180));
                }
            foreach (float rx in RoadsV)
                for (float y = 120; y < H; y += R(260, 520))
                {
                    if (NearCross(y, false)) continue;
                    bool lane = rnd.NextDouble() < 0.35;
                    float x = lane ? rx + R(-40, 40) : rx + (rnd.NextDouble() < 0.5 ? 1 : -1) * 72;
                    string s = cars[rnd.Next(cars.Length)];
                    AddCar(s, new Vector2(x, y), 90 + (lane ? R(-35, 35) : R(-4, 4)) + (rnd.NextDouble() < 0.5 ? 0 : 180));
                }

            // road decals
            for (int i = 0; i < 160; i++)
            {
                bool hRoad = rnd.Next(2) == 0;
                Vector2 p = hRoad ? new Vector2(R(0, W), RoadsH[rnd.Next(RoadsH.Length)] + R(-95, 95))
                                  : new Vector2(RoadsV[rnd.Next(RoadsV.Length)] + R(-95, 95), R(0, H));
                float roll = (float)rnd.NextDouble();
                string s = roll < 0.3f ? "crack" : roll < 0.45f ? "skid" : roll < 0.6f ? "oil" : roll < 0.72f ? "manhole" : roll < 0.9f ? "paper" : "rubble";
                float size = s == "crack" ? R(120, 200) : s == "skid" ? R(200, 300) : s == "oil" ? R(70, 120) : s == "manhole" ? 44 : s == "paper" ? R(18, 26) : R(50, 80);
                float rot = s == "skid" ? (hRoad ? R(-15, 15) : 90 + R(-15, 15)) : R(0, 360);
                Props.Add(new Placed { Sprite = s, Pos = p, Size = size, Rot = rot, Layer = 0 });
            }
        }

        static bool NearCross(float v, bool alongH)
        {
            var cross = alongH ? RoadsV : RoadsH;
            foreach (float c in cross) if (Mathf.Abs(v - c) < 260) return true;
            return false;
        }

        void AddCar(string s, Vector2 p, float rot)
        {
            float size = s == "van" ? 128 : 112;
            Props.Add(new Placed { Sprite = s, Pos = p, Size = size, Rot = rot, Layer = 2 });
            if (s == "car_burnt" && Fires.Count < 6) Fires.Add(p);
        }

        void Prop(string s, Vector2 p, float size, float rot, int layer = 1) =>
            Props.Add(new Placed { Sprite = s, Pos = p, Size = size, Rot = rot, Layer = layer });

        void Fill(Block b, System.Random rnd, System.Func<float, float, float> R)
        {
            var r = b.R;
            Vector2 c = r.center;
            switch (b.Kind)
            {
                case BlockKind.Buildings:
                {
                    // two or three buildings with walkable alleys between them
                    int n = r.width > 1000 && r.height > 1000 ? 3 : 2;
                    for (int i = 0; i < n; i++)
                    {
                        for (int tries = 0; tries < 30; tries++)
                        {
                            float w = R(260, 460), h = R(240, 400);
                            float x = R(r.xMin + 110, r.xMax - 110 - w), y = R(r.yMin + 110, r.yMax - 110 - h);
                            var br = new Rect(x, y, w, h);
                            bool ok = r.width > w + 220 && r.height > h + 220;
                            foreach (var o in Buildings) if (Expand(o.R, 180).Overlaps(br)) ok = false;
                            if (!ok) continue;
                            Buildings.Add(new Building { R = br, Roof = RoofColors[rnd.Next(RoofColors.Length)], Seed = rnd.Next() });
                            Solids.Add(br);
                            // back-alley clutter beside it
                            var side = new Vector2(br.xMax + 40, br.yMin + R(20, h - 20));
                            if (r.Contains(side)) Prop(rnd.Next(2) == 0 ? "dumpster" : "trashbags", side, rnd.Next(2) == 0 ? 80 : 56, R(-10, 10) + 90);
                            break;
                        }
                    }
                    for (int i = 0; i < 6; i++)
                    {
                        var p = new Vector2(R(r.xMin + 40, r.xMax - 40), R(r.yMin + 40, r.yMax - 40));
                        if (InSolid(p, 50)) continue;
                        string s = new[] { "drum", "crates", "tires", "trashbags", "cone", "rubble" }[rnd.Next(6)];
                        Prop(s, p, s == "crates" ? 70 : s == "rubble" ? 64 : s == "tires" ? 52 : 40, R(0, 360));
                    }
                    break;
                }
                case BlockKind.Park:
                {
                    for (int i = 0; i < 26; i++)
                    {
                        var p = new Vector2(R(r.xMin + 60, r.xMax - 60), R(r.yMin + 60, r.yMax - 60));
                        float roll = (float)rnd.NextDouble();
                        if (roll < 0.35f) Prop("tree", p, R(130, 180), R(0, 360), 3);
                        else if (roll < 0.65f) Prop("bush", p, R(70, 95), R(0, 360), 1);
                        else if (roll < 0.85f) Prop("flowers", p, R(26, 36), R(0, 360), 0);
                        else Prop("bench", p, 76, rnd.Next(2) * 90, 1);
                    }
                    break;
                }
                case BlockKind.Parking:
                {
                    for (float y = r.yMin + 120; y < r.yMax - 100; y += 240)
                        for (float x = r.xMin + 80; x < r.xMax - 60; x += 70)
                        {
                            Prop("stall", new Vector2(x, y), 4, 0, 0);
                            if (rnd.NextDouble() < 0.45)
                                Prop(new[] { "car_red", "car_blue", "car_white", "car_taxi", "car_burnt" }[rnd.Next(5)], new Vector2(x + 35, y), 106, 90 + (rnd.Next(2) * 180) + R(-6, 6), 2);
                        }
                    break;
                }
                case BlockKind.Checkpoint:
                {
                    Prop("helipad", c + new Vector2(260, 220), 200, 0, 0);
                    Prop("tent", c + new Vector2(-260, 230), 190, 0, 2);
                    Prop("tent", c + new Vector2(-260, -230), 190, 180, 2);
                    Prop("van", c + new Vector2(260, -230), 130, 0, 2);
                    for (int k = 0; k < 4; k++)
                    {
                        float a = k * 90 + 45;
                        var p = c + (Vector2)(Quaternion.Euler(0, 0, a) * Vector3.right) * 520;
                        Prop("sandbags", p, 170, a + 90, 1);
                    }
                    for (int k = 0; k < 8; k++) Prop("crates", c + new Vector2(R(-420, 420), R(-420, 420)), 70, R(0, 90));
                    Prop("barrier", c + new Vector2(0, 560), 150, 0, 1);
                    Prop("barrier", c + new Vector2(0, -560), 150, 0, 1);
                    Prop("barrier", c + new Vector2(620, 0), 150, 90, 1);
                    Prop("barrier", c + new Vector2(-620, 0), 150, 90, 1);
                    Lamps.Add(c + new Vector2(-120, 0));
                    Lamps.Add(c + new Vector2(120, 0));
                    break;
                }
                case BlockKind.Plaza:
                {
                    for (int i = 0; i < 10; i++)
                    {
                        var p = new Vector2(R(r.xMin + 80, r.xMax - 80), R(r.yMin + 80, r.yMax - 80));
                        string s = new[] { "bench", "bush", "flowers", "hydrant", "rubble" }[rnd.Next(5)];
                        Prop(s, p, s == "bench" ? 76 : s == "bush" ? 80 : s == "hydrant" ? 34 : s == "rubble" ? 60 : 30, rnd.Next(4) * 90, s == "bush" ? 1 : 0);
                    }
                    var fc = c;
                    Prop("fountain", fc, 220, 0, 1);
                    Solids.Add(new Rect(fc.x - 90, fc.y - 90, 180, 180));
                    break;
                }
            }
        }

        static Rect Expand(Rect r, float m) => new Rect(r.x - m, r.y - m, r.width + m * 2, r.height + m * 2);

        public bool InSolid(Vector2 p, float margin = 0)
        {
            foreach (var s in Solids)
                if (p.x > s.xMin - margin && p.x < s.xMax + margin && p.y > s.yMin - margin && p.y < s.yMax + margin) return true;
            return false;
        }

        // Push a circle out of any solid it overlaps (nearest edge). Returns true if it moved.
        public bool PushOut(ref Vector2 p, float rad)
        {
            bool moved = false;
            foreach (var s in Solids)
            {
                float l = s.xMin - rad, rr = s.xMax + rad, b = s.yMin - rad, t = s.yMax + rad;
                if (p.x <= l || p.x >= rr || p.y <= b || p.y >= t) continue;
                float dl = p.x - l, dr = rr - p.x, db = p.y - b, dt = t - p.y;
                float m = Mathf.Min(Mathf.Min(dl, dr), Mathf.Min(db, dt));
                if (m == dl) p.x = l; else if (m == dr) p.x = rr; else if (m == db) p.y = b; else p.y = t;
                moved = true;
            }
            return moved;
        }
    }
}

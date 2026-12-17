namespace LastLine
{
    public sealed class TypeDef
    {
        public string Key, Name;
        public int Rar;
        public float Dmg, Rate, Range, Speed, Spread, Heal, Splash;
        public int Count;
        public bool Pierce;
    }

    public struct ZombieKind
    {
        public float Hp, R, Speed, Dmg; public int Pts;
    }

    // Numbers carried over from the web prototype (units are "px": 1 Unity unit = 40 px).
    public static class GameData
    {
        public const float W = 4000f, H = 4000f;
        public const float SP = 26f;   // gap between line members
        public const float MR = 13f;   // member radius
        public const float PxPerUnit = 40f;

        public static readonly TypeDef[] Jobs =
        {
            new TypeDef { Key = "pistol",  Name = "시민",     Rar = 0, Dmg = 9,  Rate = 2.2f, Range = 380, Speed = 950,  Count = 1, Spread = 0.05f },
            new TypeDef { Key = "rifle",   Name = "사냥꾼",   Rar = 0, Dmg = 14, Rate = 1.4f, Range = 450, Speed = 1100, Count = 1, Spread = 0.03f },
            new TypeDef { Key = "shotgun", Name = "경찰",     Rar = 1, Dmg = 7,  Rate = 1.0f, Range = 290, Speed = 850,  Count = 5, Spread = 0.32f },
            new TypeDef { Key = "sniper",  Name = "저격수",   Rar = 1, Dmg = 55, Rate = 0.55f, Range = 680, Speed = 1700, Count = 1, Spread = 0f },
            new TypeDef { Key = "flamer",  Name = "소방관",   Rar = 2, Dmg = 4,  Rate = 11f, Range = 220, Speed = 520,  Count = 1, Spread = 0.25f, Pierce = true },
            new TypeDef { Key = "medic",   Name = "의무병",   Rar = 2, Dmg = 8,  Rate = 1.6f, Range = 360, Speed = 950,  Count = 1, Spread = 0.05f, Heal = 7 },
            new TypeDef { Key = "minigun", Name = "특수부대", Rar = 3, Dmg = 7,  Rate = 14f, Range = 460, Speed = 1150, Count = 1, Spread = 0.12f },
            new TypeDef { Key = "rocket",  Name = "로켓병",   Rar = 3, Dmg = 70, Rate = 0.7f, Range = 620, Speed = 720,  Count = 1, Spread = 0f, Splash = 120 },
        };
        public const int Pistol = 0, Rifle = 1, Shotgun = 2, Sniper = 3, Flamer = 4, Medic = 5, Minigun = 6, Rocket = 7;

        public static readonly int[] RarWeight = { 62, 27, 9, 2 };
        public static readonly float[] RarHp = { 60, 80, 100, 130 };
        public static readonly int[] RarPts = { 5, 15, 40, 120 };
        public static readonly float[] StarDmg = { 0, 1, 1.9f, 3.4f };
        public static readonly float[] StarHp = { 0, 1, 1.7f, 2.6f };
        public static readonly string[] RarName = { "일반", "희귀", "영웅", "전설" };

        public static readonly ZombieKind[] Zombies =
        {
            new ZombieKind { Hp = 34,  R = 16, Speed = 70,  Dmg = 14, Pts = 1 }, // walker
            new ZombieKind { Hp = 20,  R = 13, Speed = 135, Dmg = 10, Pts = 2 }, // runner
            new ZombieKind { Hp = 220, R = 26, Speed = 52,  Dmg = 35, Pts = 8 }, // brute
        };

        public static readonly string[] BotNames =
        {
            "좀비헌터", "야간근무", "Ghost", "라면왕", "Rex", "방탄조끼", "Kai", "마지막희망", "Nova", "탈출각", "Mika", "불사조", "Zed", "생존왕", "Juno", "철벽",
        };

        public static readonly float[] RoadsH = { 1000, 2600 }, RoadsV = { 1400, 3000 };
    }
}

using TMPro;
using UnityEngine;

namespace LastLine
{
    // Asset references, filled in by the scene builder so everything ships in the player build.
    public class ArtBank : MonoBehaviour
    {
        public static ArtBank I { get; private set; }

        public Sprite[] chars = new Sprite[8];
        public Sprite[] charsWhite = new Sprite[8];
        public Sprite[] zombies = new Sprite[3];
        public Sprite[] zombiesWhite = new Sprite[3];
        public Sprite foot, zfoot, flash, ground;
        public Sprite bush, tree, crate, barrel, car, rock, puddle, blood, grass;
        public Sprite star, crown, rocketShell, casing;
        public Sprite disc, ring, softDisc, shadow, bullet, square, outlineDisc;

        public Material spriteMaterial;    // URP 2D lit sprite material
        public Material particleMaterial;  // Sprites/Default, soft disc
        public Material particleDiscMaterial;
        public Material particleStarMaterial;
        public Material particleCasingMaterial;
        public Material lineMaterial;

        public TMP_FontAsset fontBold, fontBlack, fontSemi;

        void Awake() { I = this; }
        void OnDestroy() { if (I == this) I = null; }
    }
}

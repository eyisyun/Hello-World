using System;
using UnityEngine;
using UnityEngine.InputSystem;
using UnityEngine.SceneManagement;

namespace LastLine
{
    public enum RunState { Ready, Running, Paused, Won, Lost }

    // The single owner of run state. Views, HUD, audio and effects subscribe to it.
    public class GameLoop : MonoBehaviour
    {
        public static GameLoop I { get; private set; }

        [Header("Goal & pressure")]
        [Tooltip("Seconds the player must survive to win the round.")]
        public float roundSeconds = 180f;
        public int bots = 12;
        public string playerName = "나";

        public RunState State { get; private set; } = RunState.Ready;
        public event Action<RunState> StateChanged;

        public Sim Sim { get; private set; }
        public float TimeLeft => Mathf.Max(0f, roundSeconds - (Sim != null && State != RunState.Ready ? runTime : 0f));
        public float RunTime => runTime;
        public bool PlayerAlive => Sim != null && Sim.Human.Alive;

        float runTime;
        float hitStopUntil;

        void Awake()
        {
            I = this;
            Time.timeScale = 1f; // statics and time scale survive a scene reload; reset them explicitly
            Sim = new Sim(Environment.TickCount, playerName, bots);
            // The title screen plays over a live match: keep the human hidden until the run starts.
            Sim.Human.Alive = false;
            Sim.Human.Members.Clear();
            Sim.Human.Respawn = 1e9f;
        }

        void OnDestroy() { if (I == this) I = null; }

        public void StartRun()
        {
            if (State != RunState.Ready) return;
            RespawnHuman();
            runTime = 0f;
            Set(RunState.Running);
        }

        void RespawnHuman()
        {
            var h = Sim.Human;
            h.Respawn = 0f;
            Sim.Spawn(h); // the sim only auto-respawns bots
        }

        public void Win() { if (State == RunState.Running) Set(RunState.Won); }
        public void Lose() { if (State == RunState.Running) Set(RunState.Lost); }

        public void TogglePause()
        {
            if (State == RunState.Running) { Time.timeScale = 0f; Set(RunState.Paused); }
            else if (State == RunState.Paused) { Time.timeScale = 1f; Set(RunState.Running); }
        }

        public void Restart()
        {
            Time.timeScale = 1f;
            SceneManager.LoadScene(SceneManager.GetActiveScene().buildIndex);
        }

        public void Quit()
        {
#if UNITY_EDITOR
            UnityEditor.EditorApplication.isPlaying = false;
#else
            Application.Quit();
#endif
        }

        // Short freeze on big impacts; one owner so effects never fight over timeScale.
        public void HitStop(float seconds)
        {
            if (State != RunState.Running) return;
            hitStopUntil = Mathf.Max(hitStopUntil, Time.unscaledTime + seconds);
            Time.timeScale = 0.05f;
        }

        void Set(RunState s) { State = s; StateChanged?.Invoke(s); }

        void Update()
        {
            if (hitStopUntil > 0 && Time.unscaledTime >= hitStopUntil)
            {
                hitStopUntil = 0;
                if (State == RunState.Running) Time.timeScale = 1f;
            }

            ReadInput();

            if (State == RunState.Paused) return;
            float dt = Mathf.Min(Time.deltaTime, 1f / 20f);
            if (dt <= 0f) return;
            Sim.Step(dt);

            if (State == RunState.Running)
            {
                runTime += dt;
                if (!Sim.Human.Alive) Lose();
                else if (runTime >= roundSeconds) Win();
            }
        }

        void ReadInput()
        {
            var kb = Keyboard.current;
            var mouse = Mouse.current;

            if (State == RunState.Ready)
            {
                bool any = (kb != null && kb.anyKey.wasPressedThisFrame && !kb.escapeKey.wasPressedThisFrame)
                           || (mouse != null && mouse.leftButton.wasPressedThisFrame);
                if (any) StartRun();
                return;
            }

            if (kb != null && kb.escapeKey.wasPressedThisFrame && (State == RunState.Running || State == RunState.Paused)) TogglePause();

            if ((State == RunState.Won || State == RunState.Lost) && kb != null && (kb.rKey.wasPressedThisFrame || kb.enterKey.wasPressedThisFrame))
                Restart();

            if (State != RunState.Running || !Sim.Human.Alive) return;

            var h = Sim.Human;
            Vector2 dir = Vector2.zero;
            if (kb != null)
            {
                if (kb.wKey.isPressed || kb.upArrowKey.isPressed) dir.y += 1;
                if (kb.sKey.isPressed || kb.downArrowKey.isPressed) dir.y -= 1;
                if (kb.dKey.isPressed || kb.rightArrowKey.isPressed) dir.x += 1;
                if (kb.aKey.isPressed || kb.leftArrowKey.isPressed) dir.x -= 1;
            }
            if (dir.sqrMagnitude > 0.01f) h.Tgt = Mathf.Atan2(dir.y, dir.x);
            else if (mouse != null && Camera.main != null)
            {
                Vector3 mw = Camera.main.ScreenToWorldPoint(mouse.position.ReadValue());
                Vector2 headWorld = h.Head.Pos / GameData.PxPerUnit;
                Vector2 d = (Vector2)mw - headWorld;
                if (d.sqrMagnitude > 0.04f) h.Tgt = Mathf.Atan2(d.y, d.x);
            }
            h.Boost = (mouse != null && mouse.leftButton.isPressed) || (kb != null && (kb.spaceKey.isPressed || kb.leftShiftKey.isPressed));
        }
    }
}

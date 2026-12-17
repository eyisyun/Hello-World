// Play-mode loop check: unity command script run --file AgentScripts/Verify.cs --entry LastLineVerify.Loop --timeout 120
using System.Text;
using System.Threading.Tasks;
using LastLine;
using UnityEngine;

public static class LastLineVerify
{
    static async Task Frames(int n) { int f = Time.frameCount + n; while (Time.frameCount < f) await Task.Yield(); }

    public static async Task<string> Loop()
    {
        var sb = new StringBuilder();
        var gl = GameLoop.I;
        sb.AppendLine($"1 start state={gl.State}");
        gl.StartRun();
        sb.AppendLine($"  after StartRun state={gl.State} alive={gl.Sim.Human.Alive} len={gl.Sim.Human.Members.Count}");
        float t0 = gl.TimeLeft;
        await Frames(90);
        sb.AppendLine($"2 timer {t0:0.0} -> {gl.TimeLeft:0.0}, score={gl.Sim.Human.Score}, bullets={gl.Sim.Bullets.Count}, zombies={gl.Sim.Zombies.Count}");
        // force the win: shrink the round to the time already played
        gl.roundSeconds = gl.RunTime + 0.01f;
        await Frames(5);
        sb.AppendLine($"4 forced win state={gl.State}");
        var ended = GameObject.Find("Ended")?.GetComponent<CanvasGroup>();
        await Frames(30);
        sb.AppendLine($"  end screen alpha={ended?.alpha:0.00} interactable={ended?.interactable}");
        return sb.ToString();
    }

    public static async Task<string> AfterRestart()
    {
        var gl = GameLoop.I;
        var sb = new StringBuilder();
        sb.AppendLine($"5 after reload state={gl.State} score={gl.Sim.Human.Score} timeScale={Time.timeScale}");
        gl.StartRun();
        await Frames(30);
        sb.AppendLine($"  second run state={gl.State} timeLeft={gl.TimeLeft:0.0}");
        // force the lose: the leader dies
        var h = gl.Sim.Human;
        typeof(Sim).GetMethod("KillPlayer", System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Instance).Invoke(gl.Sim, new object[] { h, null });
        await Frames(5);
        sb.AppendLine($"6 forced lose state={gl.State}");
        return sb.ToString();
    }
}

using UnityEditor;
using UnityEngine;
public static class GameViewSize
{
    public static string Set()
    {
        var t = System.Type.GetType("UnityEditor.GameView,UnityEditor");
        var w = EditorWindow.GetWindow(t);
        w.position = new Rect(0, 0, 1600, 940);
        // choose a fixed 1920x1080 size if present, else free aspect follows the window
        return w.position.ToString();
    }
}

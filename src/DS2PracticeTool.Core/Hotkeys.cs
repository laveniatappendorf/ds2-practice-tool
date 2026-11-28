namespace DS2PracticeTool.Core;

/// <summary>A key with modifiers, written "Ctrl+Shift+NumPad5".</summary>
public readonly record struct KeyChord(int Vk, bool Ctrl, bool Shift, bool Alt)
{
    static readonly Dictionary<string, int> Named = BuildNames();

    static Dictionary<string, int> BuildNames()
    {
        var d = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase)
        {
            ["Backspace"] = 0x08, ["Tab"] = 0x09, ["Enter"] = 0x0D, ["Pause"] = 0x13, ["CapsLock"] = 0x14, ["Escape"] = 0x1B,
            ["Space"] = 0x20, ["PageUp"] = 0x21, ["PageDown"] = 0x22, ["End"] = 0x23, ["Home"] = 0x24, ["Left"] = 0x25,
            ["Up"] = 0x26, ["Right"] = 0x27, ["Down"] = 0x28, ["Insert"] = 0x2D, ["Delete"] = 0x2E,
            ["Multiply"] = 0x6A, ["Add"] = 0x6B, ["Subtract"] = 0x6D, ["Decimal"] = 0x6E, ["Divide"] = 0x6F,
            ["Oem1"] = 0xBA, ["OemPlus"] = 0xBB, ["OemComma"] = 0xBC, ["OemMinus"] = 0xBD, ["OemPeriod"] = 0xBE,
            ["Oem2"] = 0xBF, ["Oem3"] = 0xC0, ["Oem4"] = 0xDB, ["Oem5"] = 0xDC, ["Oem6"] = 0xDD, ["Oem7"] = 0xDE,
            ["MouseX1"] = 0x05, ["MouseX2"] = 0x06,
        };
        for (int i = 0; i < 10; i++) { d[$"NumPad{i}"] = 0x60 + i; d[$"D{i}"] = 0x30 + i; }
        for (int i = 1; i <= 24; i++) d[$"F{i}"] = 0x70 + i - 1;
        for (char c = 'A'; c <= 'Z'; c++) d[c.ToString()] = c;
        return d;
    }

    public static string NameOf(int vk) => Named.FirstOrDefault(kv => kv.Value == vk).Key ?? $"VK{vk:X2}";

    public static bool TryParse(string? text, out KeyChord k)
    {
        k = default;
        if (string.IsNullOrWhiteSpace(text)) return false;
        bool ctrl = false, shift = false, alt = false; int vk = 0;
        foreach (var raw in text.Split('+', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
        {
            if (raw.Equals("Ctrl", StringComparison.OrdinalIgnoreCase)) ctrl = true;
            else if (raw.Equals("Shift", StringComparison.OrdinalIgnoreCase)) shift = true;
            else if (raw.Equals("Alt", StringComparison.OrdinalIgnoreCase)) alt = true;
            else if (Named.TryGetValue(raw, out var v)) vk = v;
            else if (raw.StartsWith("VK", StringComparison.OrdinalIgnoreCase) && int.TryParse(raw[2..], System.Globalization.NumberStyles.HexNumber, null, out v)) vk = v;
            else return false;
        }
        if (vk == 0) return false;
        k = new KeyChord(vk, ctrl, shift, alt);
        return true;
    }

    public override string ToString() =>
        (Ctrl ? "Ctrl+" : "") + (Shift ? "Shift+" : "") + (Alt ? "Alt+" : "") + NameOf(Vk);
}

/// <summary>Polls the keyboard (GetAsyncKeyState) every 15 ms and runs an action on each key press. Keys are not taken
/// away from the game. With HotkeysOnlyWhenFocused, only while the game or this tool is the window in front.</summary>
public sealed class HotkeyPoller : IDisposable
{
    readonly Engine _engine;
    readonly Thread _thread;
    volatile bool _running = true;
    /// <summary>while set (the hotkey editor is waiting for a key) nothing runs.</summary>
    public volatile bool Paused;

    public HotkeyPoller(Engine engine)
    {
        _engine = engine;
        _thread = new Thread(Loop) { IsBackground = true, Name = "DS2PT hotkeys" };
        _thread.Start();
    }

    static bool Down(int vk) => (Native.GetAsyncKeyState(vk) & 0x8000) != 0;

    bool Focused()
    {
        var w = Native.GetForegroundWindow();
        if (w == IntPtr.Zero) return false;
        Native.GetWindowThreadProcessId(w, out var pid);
        return pid == Environment.ProcessId || (pid != 0 && pid == _engine.GamePid);
    }

    void Loop()
    {
        var wasDown = new Dictionary<ActionId, bool>();
        int focusCheck = 0; bool focused = false;
        while (_running)
        {
            try
            {
                if (focusCheck-- <= 0) { focused = !_engine.Settings.HotkeysOnlyWhenFocused || Focused(); focusCheck = 6; }
                var map = _engine.Settings.Hotkeys;           // replaced as a whole by the editor, never changed in place
                bool viewKeys = _engine.Settings.ViewKeysFromWindow;   // else the DLL reads them itself: don't act twice
                foreach (var (action, text) in map)
                {
                    if (!KeyChord.TryParse(text, out var k)) continue;
                    if (!viewKeys && ActionNames.IsView(action)) continue;
                    bool down = Down(k.Vk) && Down(0x11) == k.Ctrl && Down(0x10) == k.Shift && Down(0x12) == k.Alt;
                    wasDown.TryGetValue(action, out var was);
                    if (down && !was && focused && !Paused)
                    {
                        WriteLog.Event($"hotkey {text}: {ActionNames.Of(action)}");   // which key did what (11 Nov: not clear from the logs)
                        _engine.Do(action);
                    }
                    wasDown[action] = down;
                }
            }
            catch (Exception e) { WriteLog.Event($"hotkeys: {e.Message}"); }
            Thread.Sleep(15);
        }
    }

    public void Dispose() { _running = false; _thread.Join(500); }
}

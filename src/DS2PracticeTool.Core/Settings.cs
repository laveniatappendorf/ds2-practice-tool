using System.Text.Json;
using System.Text.Json.Serialization;

namespace DS2PracticeTool.Core;

/// <summary>Every action a hotkey or button can run.</summary>
public enum ActionId
{
    PlayerFullHp, PlayerOneHp, PlayerRedTearstone, PlayerDie, PlayerNoDeath,
    SavePos1, LoadPos1, SavePos2, LoadPos2, SavePos3, LoadPos3,
    NudgeForward, NudgeBack, NudgeLeft, NudgeRight, NudgeUp, NudgeDown, UndoMove,
    TargetKill, TargetOneHp, TargetFullHp, TargetFreezeHp, TargetNoDeath,
    EnemiesNoDeath, RepeatTargetAttack, RepeatAllAttacks,
    ForceSelectedAttack, ForceNextAttack, ForcePrevAttack, AttackNow,
    HideCharacters, NoGravity, NoCollision, DisableAi,
    // the in-game view DLL (sent through its link; the DLL's own keys are the same while no window is connected)
    ViewNextMode, ViewOtherLayer, ViewNextPass, ViewPause, ViewFrame, ViewSlow, ViewDump, ViewLines,
}

public static class ActionNames
{
    public static string Of(ActionId a) => a switch
    {
        ActionId.PlayerFullHp => "Player: full HP",
        ActionId.PlayerOneHp => "Player: 1 HP",
        ActionId.PlayerRedTearstone => "Player: Red Tearstone range (HP to 29 % of max)",
        ActionId.PlayerDie => "Player: die",
        ActionId.PlayerNoDeath => "Player: can't die (toggle)",
        ActionId.SavePos1 => "Save position 1", ActionId.LoadPos1 => "Restore position 1",
        ActionId.SavePos2 => "Save position 2", ActionId.LoadPos2 => "Restore position 2",
        ActionId.SavePos3 => "Save position 3", ActionId.LoadPos3 => "Restore position 3",
        ActionId.NudgeForward => "Nudge forward", ActionId.NudgeBack => "Nudge back",
        ActionId.NudgeLeft => "Nudge left", ActionId.NudgeRight => "Nudge right",
        ActionId.NudgeUp => "Nudge up", ActionId.NudgeDown => "Nudge down",
        ActionId.UndoMove => "Undo the last move (nudge, restore, go to spot)",
        ActionId.TargetKill => "Target: kill",
        ActionId.TargetOneHp => "Target: 1 HP",
        ActionId.TargetFullHp => "Target: full HP",
        ActionId.TargetFreezeHp => "Target: freeze HP (toggle)",
        ActionId.TargetNoDeath => "Target: can't die (toggle)",
        ActionId.EnemiesNoDeath => "All enemies: can't die (toggle)",
        ActionId.RepeatTargetAttack => "Target: repeat its last attack (toggle)",
        ActionId.RepeatAllAttacks => "All enemies: repeat their last attack (toggle)",
        ActionId.ForceSelectedAttack => "Target: always use the picked attack (toggle)",
        ActionId.ForceNextAttack => "Target: force the next attack in the list",
        ActionId.ForcePrevAttack => "Target: force the previous attack in the list",
        ActionId.AttackNow => "Target: attack now with the picked one (experimental)",
        ActionId.HideCharacters => "Hide character models, shapes only (toggle)",
        ActionId.NoGravity => "Player: no gravity (toggle)",
        ActionId.NoCollision => "Player: no collision, walk through walls (toggle)",
        ActionId.DisableAi => "All enemies: AI off (toggle)",
        ActionId.ViewNextMode => "View: off -> hitboxes -> + my hurtbox -> + everyone's",
        ActionId.ViewOtherLayer => "View: contact / drawn layer",
        ActionId.ViewNextPass => "View: next draw pass (diagnostic)",
        ActionId.ViewPause => "Time: pause / resume",
        ActionId.ViewFrame => "Time: one game frame on",
        ActionId.ViewSlow => "Time: slow motion 50 / 25 / 12 % / full",
        ActionId.ViewDump => "View: write this frame's shapes to the log",
        ActionId.ViewLines => "View: lines thin / medium / thick",
        _ => a.ToString(),
    };

    public static bool IsView(ActionId a) => a >= ActionId.ViewNextMode;
}

public sealed class SavedPose
{
    public float[] Pos { get; set; } = new float[3];
    public float[] Face { get; set; } = [0, 0, 0, 1];
    public uint Map { get; set; }
    public string Saved { get; set; } = "";
    /// <summary>saved with the position (0 / null = not saved, from before 11 Nov).</summary>
    public int Hp { get; set; }
    public float? Stamina { get; set; }
    public float[]? Camera { get; set; }
    /// <summary>the follow camera's pitch and heading in radians (Game.FollowCamera; from 13 Nov). Restored instead of
    /// Camera (the position), which is only used for positions saved before this.</summary>
    public float[]? CameraAngles { get; set; }
}

public sealed class Settings
{
    /// <summary>action -> key ("NumPad5", "Ctrl+Shift+F2"); an action with no entry has no hotkey.</summary>
    public Dictionary<ActionId, string> Hotkeys { get; set; } = DefaultHotkeys();
    /// <summary>hotkeys act only while the game (or this tool) is the window in front.</summary>
    public bool HotkeysOnlyWhenFocused { get; set; } = true;
    /// <summary>while linked to the view DLL, this window reads the view keys (so they can be rebound) and the DLL's
    /// own keys are off; when the window closes or stops, the DLL's keys come back by themselves.</summary>
    public bool ViewKeysFromWindow { get; set; } = true;
    public float NudgeStep { get; set; } = 1.0f;
    public float NudgeVertical { get; set; } = 1.0f;
    /// <summary>a sideways nudge puts you this much higher, so a floor that rises under the new spot doesn't swallow
    /// you; you drop the rest (11 Nov: nudges at floor height plus a downward kick sank the author through the floor).</summary>
    public float NudgeLift { get; set; } = 0.2f;
    /// <summary>after any move, a drop of more than 5 m within 5 s counts as falling through the map: you are put back
    /// where you stood before the move.</summary>
    public bool CatchFalls { get; set; } = true;
    public bool AlwaysOnTop { get; set; }
    /// <summary>"Red Tearstone range" sets HP to this percentage of max HP (1 to 30). The tearstone rings work at 30 % HP
    /// and below; 29 leaves room for rounding.</summary>
    public int TearstonePercent { get; set; } = 29;
    /// <summary>restoring a saved position also restores the HP and stamina saved with it (DS2S-META's "Restore state").</summary>
    public bool RestoreState { get; set; }
    /// <summary>restoring a saved position also puts the camera back (experimental: the camera chain is unconfirmed).</summary>
    public bool RestoreCamera { get; set; }
    /// <summary>flip if "forward" moves you backwards (the facing convention is not confirmed live yet).</summary>
    public bool FlipForward { get; set; }
    /// <summary>flip if "left" and "right" are swapped.</summary>
    public bool FlipRight { get; set; }
    /// <summary>the in-game view (view DLL 0.12 on) shows the target's last attack as text: "Move 13 - your name".</summary>
    public bool MoveLabel { get; set; }
    /// <summary>where: 0 above the target, 1 at the top of the screen.</summary>
    public int MoveLabelPlace { get; set; }
    /// <summary>0 white with a black edge (picked from the mock-ups, 28 Nov 2026), 1 white thick, 2 white thin.</summary>
    public int MoveLabelStyle { get; set; }
    /// <summary>capital height in thousandths of the screen's height: 19 = 27 pixels at 1440, 20 at 1080.</summary>
    public int MoveLabelSize { get; set; } = 19;
    /// <summary>moves you have not named show the clip sheet's draft name (never reviewed); off = just "Move 13".</summary>
    public bool MoveLabelDrafts { get; set; }
    /// <summary>attack ids the repeat hook never replaces (the AI's side steps 30 / 31 in the Pursuer's script).</summary>
    public List<int> RepeatExcluded { get; set; } = [30, 31];
    public Dictionary<string, SavedPose> Slots { get; set; } = new();
    public Dictionary<string, SavedPose> Named { get; set; } = new();

    /// <summary>F keys only, since not every keyboard has a numpad, Pause or Page Up / Down (11 Nov: a Mac keyboard).
    /// The view keys are the DLL's own; the rest use Ctrl so they stay clear of the Boss Arena trainer's F4 to F9 and
    /// of Steam's F12. Everything else is unbound and can be set in Hotkeys...</summary>
    public static Dictionary<ActionId, string> DefaultHotkeys() => new()
    {
        [ActionId.ViewNextMode] = "F11", [ActionId.ViewOtherLayer] = "Shift+F11", [ActionId.ViewNextPass] = "Ctrl+F11",
        [ActionId.ViewPause] = "F1", [ActionId.ViewFrame] = "F2", [ActionId.ViewSlow] = "F3", [ActionId.ViewDump] = "F10",
        [ActionId.SavePos1] = "Ctrl+F5", [ActionId.LoadPos1] = "Ctrl+F6", [ActionId.UndoMove] = "Ctrl+F4",
        [ActionId.PlayerNoDeath] = "Ctrl+F7",
        [ActionId.TargetKill] = "Ctrl+F8",
        [ActionId.RepeatTargetAttack] = "Ctrl+F9",
        // the move picker: step through a boss's moves without putting the controller down (recording clips)
        [ActionId.ForceSelectedAttack] = "Ctrl+F1", [ActionId.ForceNextAttack] = "Ctrl+F2",
        [ActionId.ForcePrevAttack] = "Ctrl+F3",
    };

    /// <summary>actions added after the first settings files were written: they get their default key when the file
    /// has no entry for them and nothing else uses that key.</summary>
    static readonly ActionId[] NewSinceFirstRelease =
        [ActionId.UndoMove, ActionId.ForceSelectedAttack, ActionId.ForceNextAttack, ActionId.ForcePrevAttack];

    static readonly object SaveGate = new();
    static readonly JsonSerializerOptions Opts = new()
    {
        WriteIndented = true,
        Converters = { new JsonStringEnumConverter() },
    };

    public static string DefaultPath => Path.Combine(AppContext.BaseDirectory, "settings.json");

    public static Settings Load(string? path = null)
    {
        path ??= DefaultPath;
        try
        {
            if (File.Exists(path)) return Upgrade(JsonSerializer.Deserialize<Settings>(File.ReadAllText(path), Opts) ?? new Settings());
        }
        catch (Exception e) { WriteLog.Event($"settings: could not read {path}: {e.Message}; using defaults"); }
        return new Settings();
    }

    /// <summary>a settings file from before an action existed gets that action's default key; an action that is
    /// present with "" stays unbound (the editor writes every action).</summary>
    public static Settings Upgrade(Settings s)
    {
        foreach (var (a, k) in DefaultHotkeys())
            if ((ActionNames.IsView(a) || NewSinceFirstRelease.Contains(a)) && !s.Hotkeys.ContainsKey(a) && !s.Hotkeys.ContainsValue(k)) s.Hotkeys[a] = k;
        return s;
    }

    public void Save(string? path = null)
    {
        path ??= DefaultPath;
        lock (SaveGate)
            try { File.WriteAllText(path, JsonSerializer.Serialize(this, Opts)); }
        catch (Exception e) { WriteLog.Event($"settings: could not write {path}: {e.Message}"); }
    }
}

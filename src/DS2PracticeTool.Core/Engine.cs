using System.Collections.Concurrent;
using System.Diagnostics;
using System.Text;
using System.Text.Json;

namespace DS2PracticeTool.Core;

public enum GameState { NoGame, WrongVersion, Loading, InGame }

public record TargetView(ChrInfo Info, string Source, string Name, int LastAttack, IReadOnlyList<int> History,
                         bool NoDeath, bool Frozen, int FrozenAt, bool Repeating, float Distance,
                         IReadOnlyList<MoveInfo> Moves, int PickedId);

public record Snapshot(GameState State, string Status, bool Writable, string OfflineText, ChrInfo? Player, float[]? Pos,
                       float Yaw, uint Map, TargetView? Target, int Characters, bool PlayerNoDeath, bool EnemiesNoDeath,
                       bool RepeatTarget, int RepeatId, string RepeatWho, bool RepeatAll, int RepeatAllCount,
                       bool HookIn, uint RepeatHits, int RepeatAsked, IReadOnlyList<string> Messages, IReadOnlyList<string> NamedSpots, ViewInfo? View = null, bool HideCharacters = false,
                       bool NoGravity = false, bool NoCollision = false, bool AiOff = false,
                       bool RepeatForced = false, string RepeatMove = "", string LabelText = "")
{
    public static readonly Snapshot Empty = new(GameState.NoGame, "looking for DarkSoulsII.exe ...", false, "", null, null,
        0, 0, null, 0, false, false, false, 0, "", false, 0, false, 0, -1, [], []);
}

/// <summary>Runs everything on one thread: attaches to the game, re-checks the offline rule, keeps the toggles
/// applied across loads, and publishes a Snapshot for the window. Buttons and hotkeys post work with Do / Post.</summary>
public sealed class Engine : IDisposable
{
    public Settings Settings { get; }
    public Dictionary<int, string> Names { get; } = new();
    /// <summary>the move picker's data: every attack each enemy can be asked for, with its name.</summary>
    public MoveCatalog MoveList { get; }
    public Snapshot Snapshot { get; private set; } = Snapshot.Empty;
    public int GamePid => _pm?.Pid ?? 0;
    /// <summary>the in-game view DLL: loading it, its link, its commands (driven from this engine's thread).</summary>
    public ViewController View { get; }

    readonly ConcurrentQueue<Action> _queue = new();
    readonly Thread _thread;
    volatile bool _running = true;

    IGameProcess? _pm;
    readonly Func<IGameProcess?> _open;
    readonly Func<int, OfflineGate.Result> _gateCheck;
    Game? _g;
    RepeatHook? _hook;
    GameState _state = GameState.NoGame;
    string _status = "looking for DarkSoulsII.exe ...";
    OfflineGate.Result? _gate;
    readonly Stopwatch _clock = Stopwatch.StartNew();
    double _lastAttachTry = -10, _lastGate = -10, _lastScan = -10, _lastEnforce = -10;

    // per game session / per load
    ulong _pc;
    List<ulong> _chars = new();
    readonly Dictionary<ulong, int> _hp = new();
    readonly Dictionary<ulong, ulong> _ai = new();
    readonly Dictionary<ulong, List<int>> _history = new();
    readonly Dictionary<ulong, (int A50, int A54)> _seenFields = new();   // each AI's two attack fields, as last seen
    readonly Dictionary<ulong, int> _lastAttack = new();                   // the last attack each character was seen to start
    ulong _lastHit, _lastLock; double _lastHitT = -1, _lastLockT = -1;
    ulong _target; string _targetSource = "";

    // toggles and what they changed
    bool _playerNoDeath; int? _playerOldMin; ulong _playerNoDeathPc;
    bool _enemiesNoDeath;
    bool _hideChars;
    // switches from DS2S-META: on / off, and what each byte held before this tool set it
    bool _noGravity, _noCollision, _aiOff;
    readonly Dictionary<ulong, byte> _switchOld = new();
    readonly HashSet<ulong> _targetNoDeath = new();
    readonly Dictionary<ulong, int> _frozenAt = new();
    readonly HashSet<ulong> _killed = new();
    readonly Dictionary<ulong, int> _origMin = new();
    bool _repeatTarget; ulong _repeatChr, _repeatAi; int _repeatId;
    /// <summary>the repeated attack was picked from the move list, not latched from one the enemy did.</summary>
    bool _repeatForced;
    /// <summary>the move picked in the window, and the enemy it belongs to (the pick is dropped when the target
    /// becomes a different kind of enemy).</summary>
    int _pickId = -1, _pickEnemy = -1;
    bool _repeatAll; readonly Dictionary<ulong, (ulong Ai, int Id)> _repeatAllTable = new();
    double _confirmPosT = -10; string _confirmPos = "";
    // moves: where the player stood before each one (undo), and the fall catch after the last one
    readonly List<SavedPose> _moves = new();
    (float[] Before, float[] Face, float TargetY, double T)? _fallGuard;

    readonly List<string> _messages = new();

    /// <param name="moves">the move picker's data; the offline tests pass one built from their own folder.</param>
    public Engine(Settings settings, Func<IGameProcess?>? open = null, Func<int, OfflineGate.Result>? gateCheck = null,
                  MoveCatalog? moves = null)
    {
        Settings = settings;
        _open = open ?? (() => ProcessMemory.TryOpen());
        _gateCheck = gateCheck ?? OfflineGate.Check;
        View = new ViewController(Say, () => Settings.ViewKeysFromWindow);
        LoadNames();
        MoveList = moves ?? new MoveCatalog();
        _thread = new Thread(Loop) { IsBackground = true, Name = "DS2PT engine" };
        _thread.Start();
    }

    double Now => _clock.Elapsed.TotalSeconds;

    public void Do(ActionId a) => Post(() => Run(a));
    public void Post(Action a) => _queue.Enqueue(a);

    bool VersionOk => _pm != null && _g != null && _pm.ModuleSize == Game.ImageSize103;
    /// <summary>load the view DLL into the game (checks the version and the offline rule again first).</summary>
    public void LoadView() => Post(() => View.BeginLoad(_pm?.Pid ?? 0, VersionOk, _gateCheck));
    /// <summary>one command to the view DLL (the view panel's buttons).</summary>
    public void ViewSend(ViewCommand c, uint a = 0, uint b = 0, uint d = 0) => Post(() => View.Send(c, a, b, d, _pm?.Writable == true, Now));

    void Loop()
    {
        while (_running)
        {
            try
            {
                while (_queue.TryDequeue(out var act))
                {
                    try { act(); }
                    catch (MemoryException e) { Say(e.Message); }
                }
                Tick();
            }
            catch (MemoryException e) { Say($"error: {e.Message}"); }
            catch (Exception e) { Say($"error: {e.GetType().Name}: {e.Message}"); WriteLog.Event(e.ToString()); }
            Thread.Sleep(50);
        }
    }

    // ---- attach / detach / offline rule ----------------------------------------------------------------------------
    void Tick()
    {
        View.Tick(_pm?.Pid ?? 0, VersionOk, _pm?.Writable == true, Now);
        if (_pm == null)
        {
            if (Now - _lastAttachTry > 1) { _lastAttachTry = Now; TryAttach(); }
            Publish(); return;
        }
        if (!_pm.Alive) { Detach("the game closed"); Publish(); return; }
        if (_g == null) { Publish(); return; }
        if (Now - _lastGate > 3) { _lastGate = Now; CheckGate(); }

        ulong pc = _g.PlayerCtrl;
        if (pc == 0)
        {
            if (_state == GameState.InGame) NewLoad();
            _state = GameState.Loading; _status = "title screen or loading";
            View.SetLabel(LabelRequest.Hidden, _pm.Writable, Now);
            Publish(); return;
        }
        if (pc != _pc) { NewLoad(); _pc = pc; }
        _state = GameState.InGame; _status = "in game";

        if (Now - _lastScan > 1) { _lastScan = Now; Rescan(); }
        TrackCharacters();
        ResolveTarget();
        UpdateLabel();
        CheckFall();
        if (Now - _lastEnforce > 0.5) { _lastEnforce = Now; Enforce(); }
        Publish();
    }

    void TryAttach()
    {
        var pm = _open();
        if (pm == null)
        {
            _state = GameState.NoGame;
            _status = ProcessMemory.LastOpenProblem.Length == 0 ? "looking for DarkSoulsII.exe ..."
                : $"found DarkSoulsII.exe but can't open it ({ProcessMemory.LastOpenProblem}); is it running as administrator?";
            return;
        }
        _pm = pm;
        if (pm.ModuleSize != Game.ImageSize103)
        {
            _state = GameState.WrongVersion;
            _status = $"DarkSoulsII.exe image size {pm.ModuleSize:X} is not 1.0.3.0 (1D76000): nothing will be touched";
            WriteLog.Event($"attach pid {pm.Pid}: wrong version, size {pm.ModuleSize:X}");
            return;
        }
        try
        {
            _g = new Game(pm, pm.ModuleBase);
            _hook = new RepeatHook(_g, pm);
            _state = GameState.Loading; _status = "attached";
            WriteLog.Event($"attach pid {pm.Pid}: base {pm.ModuleBase:X}, GameManagerImp static {_g.GmStatic:X} (rva {_g.GmStatic - pm.ModuleBase:X}), {pm.ExePath}");
            Say($"attached to the game (pid {pm.Pid})");
            _lastGate = -10;
        }
        catch (MemoryException e)
        {
            _g = null; _state = GameState.WrongVersion; _status = $"not recognised: {e.Message}";
            WriteLog.Event($"attach pid {pm.Pid}: {e.Message}");
        }
    }

    void Detach(string why)
    {
        WriteLog.Event($"detach: {why}");
        Say(why);
        _pm?.Dispose(); _pm = null; _g = null; _hook = null; _gate = null;
        _state = GameState.NoGame; _status = "looking for DarkSoulsII.exe ...";
        NewLoad();
        _pc = 0; _playerOldMin = null; _playerNoDeathPc = 0;
        _repeatTarget = false; _repeatForced = false; _repeatAll = false; _repeatAllTable.Clear();
        _hideChars = false;
        _noGravity = _noCollision = _aiOff = false; _switchOld.Clear();
    }

    void CheckGate()
    {
        if (_pm == null) return;
        var r = _gateCheck(_pm.Pid);
        bool was = _pm.Writable;
        _gate = r;
        if (r.Ok && !was)
        {
            try { _pm.EnableWrites(); Say("offline: changes allowed"); WriteLog.Event("offline check passed: writes on"); }
            catch (MemoryException e) { Say(e.Message); }
        }
        else if (!r.Ok && was)
        {
            Say($"not offline ({r.Describe()}): undoing every change and stopping");
            ReleaseAll();
            _pm.DisableWrites();
            WriteLog.Event($"offline check failed: {r.Describe()}; writes off");
        }
    }

    /// <summary>undo everything this tool changed in the game (toggles off), while writes are still allowed.</summary>
    public void ReleaseAll()
    {
        bool hid = _hideChars;
        bool noGravity = _noGravity, noCollision = _noCollision, aiOff = _aiOff;
        _hideChars = false;
        _noGravity = _noCollision = _aiOff = false;
        _playerNoDeath = false; _enemiesNoDeath = false;
        _targetNoDeath.Clear(); _frozenAt.Clear();
        _repeatTarget = false; _repeatForced = false; _repeatAll = false; _repeatAllTable.Clear();
        if (_pm == null || _g == null || !_pm.Writable) return;
        try
        {
            if (_playerOldMin is int old && _playerNoDeathPc != 0 && _g.PlayerCtrl == _playerNoDeathPc)
                W(_playerNoDeathPc + Game.MinHpOff, MemoryExt.I32Bytes(old), $"player min HP back to {old}");
            _playerOldMin = null;
            foreach (var c in _origMin.Keys.ToList()) ApplyMin(c);
            _hook?.Uninstall();
            if (hid) ShowChars();
            // the switches that are on, by their current address (a load may have dropped what was remembered)
            if (aiOff) HoldByte(_g.DisableAiAddr, false, 1, "enemy AI off");
            if (noGravity && _pc != 0) HoldByte(_g.NoGravityAddr(_pc), false, 1, "no gravity");
            if (noCollision && _pc != 0) HoldByte(_g.PhantomIdAddr(_pc), false, Game.NoCollisionPhantomId, "no collision (phantom id)");
            foreach (var a in _switchOld.Keys.ToList()) HoldByte(a, false, 0, "switch off");
        }
        catch (MemoryException e) { Say($"undo: {e.Message}"); }
    }

    /// <summary>a new area / reload / title: every character object is gone, so per-object state is dropped (toggles stay).</summary>
    void NewLoad()
    {
        _chars = new(); _hp.Clear(); _ai.Clear(); _history.Clear(); _seenFields.Clear(); _lastAttack.Clear(); _moves.Clear(); _fallGuard = null; _switchOld.Clear();
        _origMin.Clear(); _targetNoDeath.Clear(); _frozenAt.Clear(); _killed.Clear();
        _lastHit = _lastLock = _target = 0; _targetSource = "";
        _repeatAllTable.Clear();
        if (_repeatTarget) { _repeatTarget = false; _repeatForced = false; Say("repeat attack: off (the area reloaded)"); }
        try { _hook?.SetTable([], 0); } catch (MemoryException) { }
        _lastScan = -10;
    }

    // ---- characters, target, attack history --------------------------------------------------------------------------
    void Rescan()
    {
        if (_g == null) return;
        var found = _g.Characters(_pc);           // the game's own list (no memory search: the table's 10 Nov hang suspect)
        var set = found.ToHashSet();
        foreach (var gone in _chars.Where(c => !set.Contains(c)).ToList())
        {
            _hp.Remove(gone); _ai.Remove(gone); _history.Remove(gone); _seenFields.Remove(gone); _lastAttack.Remove(gone);
            _origMin.Remove(gone); _targetNoDeath.Remove(gone); _frozenAt.Remove(gone); _killed.Remove(gone);
            _repeatAllTable.Remove(gone);
        }
        _chars = found;
        foreach (var c in _ai.Where(kv => kv.Value == 0).Select(kv => kv.Key).ToList()) _ai.Remove(c);   // try again
        if (_enemiesNoDeath) foreach (var c in _chars) ApplyMin(c);
        if (_repeatAll) RefreshRepeatAll();
    }

    void TrackCharacters()
    {
        if (_g == null) return;
        foreach (var c in _chars)
        {
            int hp;
            try { hp = _g.M.I32(c + Game.HpOff); } catch (MemoryException) { continue; }
            if (_hp.TryGetValue(c, out var before) && hp < before) { _lastHit = c; _lastHitT = Now; }
            _hp[c] = hp;
            if (!_ai.TryGetValue(c, out var ai)) { ai = _g.ChrAi(c); _ai[c] = ai; }
            if (ai == 0) continue;
            if (_g.AttackFields(ai) is not (int a50, int a54)) continue;
            // first look: the values there may be from long ago, so the history starts at the next change (as the table)
            if (!_seenFields.TryGetValue(c, out var prev)) { _seenFields[c] = (a50, a54); continue; }
            if (prev == (a50, a54)) continue;
            _seenFields[c] = (a50, a54);
            if (a50 != prev.A50 && a50 >= 0) PushAttack(c, a50);
            if (a54 != prev.A54 && a54 is >= 0 and <= 6) PushAttack(c, 50 + a54);
        }
    }

    void PushAttack(ulong c, int id)
    {
        _lastAttack[c] = id;
        if (!_history.TryGetValue(c, out var h)) _history[c] = h = new();
        h.Add(id);
        if (h.Count > 12) h.RemoveAt(0);
    }

    void ResolveTarget()
    {
        if (_g == null) return;
        var (lockOn, route) = _g.LockOnTarget(_pc);
        if (lockOn != 0) { _lastLock = lockOn; _lastLockT = Now; _target = lockOn; _targetSource = route; return; }
        // not locked on: the most recent of the last lock-on target and the last character that lost HP
        ulong best = 0; string src = "";
        if (_lastLock != 0 && _g.IsChr(_lastLock)) { best = _lastLock; src = "last lock-on"; }
        if (_lastHit != 0 && _g.IsChr(_lastHit) && (best == 0 || _lastHitT > _lastLockT)) { best = _lastHit; src = "last hit"; }
        _target = best; _targetSource = src;
    }

    /// <summary>the on-screen label (view DLL 0.12): the target's last attack as "Move 13 - your name", above it or
    /// at the top of the screen. It changes when the target's attack fields change (a new attack seen); the same
    /// attack twice in a row keeps the same text, so the label shows the target's last pick until the next one.</summary>
    void UpdateLabel()
    {
        var s = Settings;
        ulong t = _target;
        string text = "";
        if (s.MoveLabel && t != 0 && _lastAttack.TryGetValue(t, out var id))
            text = MoveList.ScreenLabel(TargetEnemyId(), id, s.MoveLabelDrafts);
        var want = text.Length == 0 ? LabelRequest.Hidden
            : new LabelRequest(true, text, t, (uint)Math.Clamp(s.MoveLabelSize, 6, 80), (uint)Math.Clamp(s.MoveLabelStyle, 0, 2),
                               (uint)Math.Clamp(s.MoveLabelPlace, 0, 1));
        View.SetLabel(want, _pm?.Writable == true, Now);
        _labelText = want.Show ? text : "";
    }
    string _labelText = "";

    int? LatchableAttack(ulong chr)
    {
        var ex = Settings.RepeatExcluded;
        if (_history.TryGetValue(chr, out var h))
            for (int i = h.Count - 1; i >= 0; i--) if (!ex.Contains(h[i])) return h[i];
        // seen before we watched: it may be from a while ago, but it is one of this enemy's attacks
        if (_seenFields.TryGetValue(chr, out var cur) && cur.A50 >= 0 && !ex.Contains(cur.A50)) return cur.A50;
        return null;
    }

    // ---- writes -------------------------------------------------------------------------------------------------------
    void W(ulong addr, byte[] data, string label)
    {
        if (_pm == null || !_pm.Writable)
            throw new MemoryException(_gate == null ? "not attached yet" : $"no changes while not offline ({_gate.Describe()})");
        var old = _pm.Read(addr, data.Length);
        if (old.AsSpan().SequenceEqual(data)) return;
        _pm.Write(addr, data);
        WriteLog.Write(label, addr, old, data);
    }

    int? Desired(ulong c)
    {
        if (_killed.Contains(c)) return null;
        if (_frozenAt.TryGetValue(c, out var f)) return f;
        if (_targetNoDeath.Contains(c) || _enemiesNoDeath) return 1;
        return null;
    }

    /// <summary>sets a character's minimum HP to what the toggles want (1 = can't die, the frozen value), or back to
    /// the value it had before this tool touched it. Characters already dead (HP 0) are left alone.</summary>
    void ApplyMin(ulong c)
    {
        if (_g == null || !_g.IsChr(c)) { _origMin.Remove(c); return; }
        int cur = _g.M.I32(c + Game.MinHpOff), hp = _g.M.I32(c + Game.HpOff);
        int? want = Desired(c);
        if (want is int w)
        {
            if (hp <= 0 || cur == w) return;
            _origMin.TryAdd(c, cur);
            W(c + Game.MinHpOff, MemoryExt.I32Bytes(w), $"min HP {cur} -> {w} (EnemyParam {_g.M.I32(c + Game.ParamIdOff)})");
        }
        else if (_origMin.Remove(c, out var orig) && cur != orig)
            W(c + Game.MinHpOff, MemoryExt.I32Bytes(orig), $"min HP back {cur} -> {orig} (EnemyParam {_g.M.I32(c + Game.ParamIdOff)})");
    }

    void Enforce()
    {
        if (_g == null || _pm == null || !_pm.Writable) return;
        if (_hideChars && _g.DrawSwitches is var y && y != 0 && _g.M.U8(y + Game.DrawCharactersOff) != 0)
            W(y + Game.DrawCharactersOff, [0], "draw characters: off (models hidden)");
        if (_noGravity) HoldByte(_g.NoGravityAddr(_pc), true, 1, "no gravity");
        if (_noCollision) HoldByte(_g.PhantomIdAddr(_pc), true, Game.NoCollisionPhantomId, "no collision (phantom id)");
        if (_aiOff) HoldByte(_g.DisableAiAddr, true, 1, "enemy AI off");
        if (_playerNoDeath)
        {
            int cur = _g.M.I32(_pc + Game.MinHpOff);
            if (_playerNoDeathPc != _pc) { _playerNoDeathPc = _pc; _playerOldMin = cur; }   // 1 already (the arena trainer): left at 1 when off
            if (cur != 1) W(_pc + Game.MinHpOff, MemoryExt.I32Bytes(1), $"player min HP {cur} -> 1 (can't die)");
        }
        foreach (var c in _targetNoDeath.Concat(_frozenAt.Keys).Distinct().ToList()) ApplyMin(c);
    }

    // ---- actions ------------------------------------------------------------------------------------------------------
    void Run(ActionId a)
    {
        if (ActionNames.IsView(a)) { View.Act(a, _pm?.Writable == true, Now); return; }
        if (_g == null || _pc == 0 || _state != GameState.InGame) { Say($"{ActionNames.Of(a)}: not in game"); return; }
        switch (a)
        {
            case ActionId.PlayerFullHp:
                W(_pc + Game.HpOff, MemoryExt.I32Bytes(_g.M.I32(_pc + Game.CapHpOff)), "player full HP"); break;
            case ActionId.PlayerOneHp:
                W(_pc + Game.HpOff, MemoryExt.I32Bytes(1), "player 1 HP"); break;
            case ActionId.PlayerRedTearstone: PlayerTearstoneHp(); break;
            case ActionId.PlayerDie:
                if (_playerNoDeath) TogglePlayerNoDeath();
                if (_g.M.I32(_pc + Game.MinHpOff) > 0) W(_pc + Game.MinHpOff, MemoryExt.I32Bytes(-99999), "player min HP -> -99999 (die)");
                W(_pc + Game.HpOff, MemoryExt.I32Bytes(0), "player die"); break;
            case ActionId.PlayerNoDeath: TogglePlayerNoDeath(); break;
            case ActionId.SavePos1: SavePose("1", true); break;
            case ActionId.SavePos2: SavePose("2", true); break;
            case ActionId.SavePos3: SavePose("3", true); break;
            case ActionId.LoadPos1: LoadPose("1", true); break;
            case ActionId.LoadPos2: LoadPose("2", true); break;
            case ActionId.LoadPos3: LoadPose("3", true); break;
            case ActionId.NudgeForward: Nudge(1, 0, 0); break;
            case ActionId.NudgeBack: Nudge(-1, 0, 0); break;
            case ActionId.NudgeLeft: Nudge(0, -1, 0); break;
            case ActionId.NudgeRight: Nudge(0, 1, 0); break;
            case ActionId.NudgeUp: Nudge(0, 0, 1); break;
            case ActionId.NudgeDown: Nudge(0, 0, -1); break;
            case ActionId.UndoMove: UndoMove(); break;
            case ActionId.TargetKill: TargetKill(); break;
            case ActionId.TargetOneHp: TargetHp(1); break;
            case ActionId.TargetFullHp: TargetHp(int.MaxValue); break;
            case ActionId.TargetFreezeHp: TargetFreeze(); break;
            case ActionId.TargetNoDeath: TargetNoDeath(); break;
            case ActionId.EnemiesNoDeath: ToggleEnemiesNoDeath(); break;
            case ActionId.RepeatTargetAttack: ToggleRepeatTarget(); break;
            case ActionId.RepeatAllAttacks: ToggleRepeatAll(); break;
            case ActionId.ForceSelectedAttack: ToggleForceSelected(); break;
            case ActionId.ForceNextAttack: StepForced(1); break;
            case ActionId.ForcePrevAttack: StepForced(-1); break;
            case ActionId.AttackNow: AttackNow(); break;
            case ActionId.HideCharacters: ToggleHideChars(); break;
            case ActionId.NoGravity: ToggleSwitch(ref _noGravity, () => _g.NoGravityAddr(_pc), 1, "no gravity"); break;
            case ActionId.NoCollision: ToggleSwitch(ref _noCollision, () => _g.PhantomIdAddr(_pc), Game.NoCollisionPhantomId, "no collision"); break;
            case ActionId.DisableAi: ToggleSwitch(ref _aiOff, () => _g.DisableAiAddr, 1, "enemy AI off"); break;
        }
    }

    void TogglePlayerNoDeath()
    {
        if (_g == null) return;
        if (!_playerNoDeath)
        {
            if (_pm == null || !_pm.Writable) { Say("can't die: no changes while not offline"); return; }
            _playerNoDeath = true; _playerNoDeathPc = 0; Enforce(); Say("player can't die: on");
        }
        else
        {
            _playerNoDeath = false;
            if (_playerOldMin is int old && _playerNoDeathPc == _pc)
                W(_pc + Game.MinHpOff, MemoryExt.I32Bytes(old), $"player min HP back to {old}");
            _playerOldMin = null; _playerNoDeathPc = 0;
            Say("player can't die: off");
        }
    }

    /// <summary>HP to Settings.TearstonePercent (29) % of max HP, inside the tearstone rings' range. Both rings test the
    /// wearer's HP percentage against a threshold byte of 30, passing at 30 or below (DS2 Scholar PC findings
    /// tearstone-rings.md: the Blue's gate at 0x1401378ff, code; the PC function that gives the percentage sits in the
    /// protected region). On PS3 Scholar, which is unprotected, the Red's gate in FUN_008b3a38 calls FUN_004db58c on
    /// [chr+0x1B8], which returns X+0xFC / X+0x108 x a constant, X = [[chr+0x1B8]]. +0xFC is the PS3 character's HP, so
    /// X is very likely the character itself (not checked), and the divisor its fourth HP field. On PC that would be the
    /// cap (+0x174) if the order is the same, also not checked. The cap read both 2394 and 2274 within a minute in one
    /// live log (Boss Arena B57, 16 Nov, hollow character; cause unknown). So this takes the lowest of max (+0x170) and
    /// cap (+0x174) over a few frames: 29 % of that is in range whichever field the game divides by.</summary>
    void PlayerTearstoneHp()
    {
        if (_g == null) return;
        int pct = Math.Clamp(Settings.TearstonePercent, 1, 30), low = int.MaxValue, max = 0, cap = 0;
        for (int k = 0; k < 4; k++)
        {
            if (k > 0) Thread.Sleep(15);   // about one frame at 60 fps between reads
            max = _g.M.I32(_pc + Game.MaxHpOff); cap = _g.M.I32(_pc + Game.CapHpOff);
            if (max > 0) low = Math.Min(low, max);
            if (cap > 0) low = Math.Min(low, cap);
        }
        if (low == int.MaxValue) { Say($"Red Tearstone range: max HP not readable (max {max}, cap {cap})"); return; }
        int hp = Math.Max(1, (int)((long)low * pct / 100));
        W(_pc + Game.HpOff, MemoryExt.I32Bytes(hp), $"player HP {hp} = {pct} % of {low} (Red Tearstone range; max {max}, cap {cap})");
        Say($"player HP {hp} = {pct} % of {low}: Red Tearstone range");
    }

    /// <summary>the game's own "draw characters" switch (Game.DrawSwitches + 0x1FDC): 0 = character models not drawn,
    /// so only the view DLL's shapes show. Re-applied every half second while on (a load may set it back).</summary>
    void ToggleHideChars()
    {
        if (_g == null) return;
        if (_hideChars) { _hideChars = false; ShowChars(); Say("character models shown again"); return; }
        if (_pm == null || !_pm.Writable) { Say("hide characters: no changes while not offline"); return; }
        ulong y = _g.DrawSwitches;
        if (y == 0) { Say("hide characters: the game's draw switches were not found"); return; }
        byte now = _g.M.U8(y + Game.DrawCharactersOff);
        if (now > 1) { Say($"hide characters: the switch holds {now}, not 0 or 1: left alone"); return; }
        _hideChars = true;
        Enforce();
        Say("character models hidden (the view's shapes still draw)");
    }

    /// <summary>keep a byte at a value while a switch is on, remembering what was there first; or put it back.</summary>
    /// <summary>a switch byte: on = set it to `value` (remembering what was there), off = put that back. `normal` = the
    /// game's own value (0 for no gravity, no collision and AI off): used when nothing is remembered, e.g. after a load
    /// (13 Nov live: AI off is a global byte that survives loads; the remembered 0 was dropped at a load, so closing the
    /// window left AI off, and the next session took the leftover 1 as the original).</summary>
    void HoldByte(ulong addr, bool on, byte value, string what, byte normal = 0)
    {
        if (addr == 0 || _g == null) return;
        byte cur = _g.M.U8(addr);
        if (on)
        {
            if (cur == value)
            {
                if (_switchOld.TryAdd(addr, normal) && normal != value)
                    WriteLog.Event($"{what}: already {value} (from a load or an earlier session); {normal} goes back when switched off");
                return;
            }
            _switchOld.TryAdd(addr, cur);
            W(addr, [value], $"{what}: {cur} -> {value}");
        }
        else if (_switchOld.Remove(addr, out var old))
        {
            if (cur != old) W(addr, [old], $"{what}: back to {old}");
        }
        else if (cur == value && value != normal) W(addr, [normal], $"{what}: back to {normal} (the game's normal value)");
    }

    /// <summary>no gravity, no collision, enemy AI off (DS2S-META's chains): kept on every half second while on.</summary>
    void ToggleSwitch(ref bool flag, Func<ulong> addr, byte value, string what)
    {
        if (_g == null) return;
        if (!flag && (_pm == null || !_pm.Writable)) { Say($"{what}: no changes while not offline"); return; }
        ulong a = addr();
        if (a == 0) { Say($"{what}: not found (title screen or loading?)"); return; }
        flag = !flag;
        HoldByte(a, flag, value, what);
        Say($"{what}: {(flag ? "on" : "off")}");
    }

    void ShowChars()
    {
        ulong y = _g?.DrawSwitches ?? 0;
        if (y != 0 && _g!.M.U8(y + Game.DrawCharactersOff) == 0) W(y + Game.DrawCharactersOff, [1], "draw characters: on (models shown)");
    }

    void ToggleEnemiesNoDeath()
    {
        if (!_enemiesNoDeath && (_pm == null || !_pm.Writable)) { Say("enemies can't die: no changes while not offline"); return; }
        _enemiesNoDeath = !_enemiesNoDeath;
        foreach (var c in _chars.Concat(_origMin.Keys).Distinct().ToList()) ApplyMin(c);
        Say($"all enemies can't die: {(_enemiesNoDeath ? "on" : "off")} ({_chars.Count} characters loaded)");
    }

    bool NeedTarget(string what)
    {
        if (_target != 0 && _g != null && _g.IsChr(_target)) return true;
        Say($"{what}: no target (lock on, or hit an enemy first)"); return false;
    }

    void TargetKill()
    {
        if (!NeedTarget("kill") || _g == null) return;
        ulong t = _target;
        _targetNoDeath.Remove(t); _frozenAt.Remove(t); _killed.Add(t);
        ApplyMin(t);
        if (_g.M.I32(t + Game.MinHpOff) > 0) W(t + Game.MinHpOff, MemoryExt.I32Bytes(0), "target min HP -> 0 (kill)");
        W(t + Game.HpOff, MemoryExt.I32Bytes(0), $"kill target (EnemyParam {_g.M.I32(t + Game.ParamIdOff)})");
        Say($"killed {NameOf(t)}");
    }

    void TargetHp(int hp)
    {
        if (!NeedTarget("set HP") || _g == null) return;
        ulong t = _target;
        if (hp == int.MaxValue) hp = Math.Max(_g.M.I32(t + Game.MaxHpOff), _g.M.I32(t + Game.CapHpOff));
        if (_frozenAt.ContainsKey(t)) { _frozenAt.Remove(t); ApplyMin(t); }
        W(t + Game.HpOff, MemoryExt.I32Bytes(hp), $"target HP -> {hp}");
        Say($"{NameOf(t)}: HP {hp}");
    }

    void TargetFreeze()
    {
        if (!NeedTarget("freeze HP") || _g == null) return;
        ulong t = _target;
        if (_frozenAt.Remove(t)) { ApplyMin(t); Say($"{NameOf(t)}: HP unfrozen"); return; }
        int hp = _g.M.I32(t + Game.HpOff);
        if (hp <= 0) { Say("freeze HP: the target is dead"); return; }
        _killed.Remove(t); _frozenAt[t] = hp; ApplyMin(t);
        Say($"{NameOf(t)}: HP frozen at {hp} (it can't drop below that)");
    }

    void TargetNoDeath()
    {
        if (!NeedTarget("can't die") || _g == null) return;
        ulong t = _target;
        if (_targetNoDeath.Remove(t)) { ApplyMin(t); Say($"{NameOf(t)}: can die again"); return; }
        _killed.Remove(t); _targetNoDeath.Add(t); ApplyMin(t);
        Say($"{NameOf(t)}: can't die");
    }

    void ToggleRepeatTarget()
    {
        if (_g == null || _hook == null) return;
        // while a picked move is being forced, this switches over to latching rather than needing two presses
        if (_repeatTarget && !_repeatForced) { _repeatTarget = false; WriteRepeatTable(); Say("repeat attack: off"); return; }
        if (!NeedTarget("repeat attack")) return;
        ulong t = _target, ai = _ai.TryGetValue(t, out var x) && x != 0 ? x : _g.ChrAi(t);
        if (ai == 0) { Say($"repeat attack: {NameOf(t)} has no ChrAi (not an AI enemy?)"); return; }
        var id = LatchableAttack(t);
        if (id == null) { Say($"repeat attack: no attack seen from {NameOf(t)} yet (wait for one, then press again)"); return; }
        _hook.Install();
        _repeatTarget = true; _repeatForced = false; _repeatChr = t; _repeatAi = ai; _repeatId = id.Value;
        WriteRepeatTable();
        Say($"repeat attack: {NameOf(t)} now always uses attack {_repeatId}");
    }

    // ---- the move picker: choose the attack instead of waiting for it --------------------------------------------------
    /// <summary>the attack ids the picker offers for the target: what moves.json knows about this enemy, plus any
    /// attack we have actually seen it start that the file does not list.</summary>
    IReadOnlyList<MoveInfo> MovesFor(ulong chr)
    {
        if (_g == null || chr == 0) return [];
        int eid; try { eid = _g.M.I32(chr + Game.ParamIdOff); } catch (MemoryException) { return []; }
        var known = MoveList.For(eid);
        var seen = new SortedSet<int>();
        if (_history.TryGetValue(chr, out var h)) foreach (var id in h) if (id is >= 0 and < 64) seen.Add(id);
        if (_lastAttack.TryGetValue(chr, out var la) && la is >= 0 and < 64) seen.Add(la);
        foreach (var m in known) seen.Remove(m.Id);
        if (seen.Count == 0) return known;
        // an id the enemy really used but the data file misses: offer it anyway, marked as seen in play
        return known.Concat(seen.Select(id => new MoveInfo(id, "", "", "", "", true, true, false, 0)))
                    .OrderBy(m => m.Id).ToList();
    }

    int TargetEnemyId() => EnemyIdOf(_target);
    int RepeatEnemyId() => EnemyIdOf(_repeatChr);

    int EnemyIdOf(ulong chr)
    {
        if (_g == null || chr == 0) return -1;
        try { return _g.M.I32(chr + Game.ParamIdOff); } catch (MemoryException) { return -1; }
    }

    /// <summary>the picked move, kept per kind of enemy: locking on to a different kind starts the pick again.</summary>
    int PickedId()
    {
        int eid = TargetEnemyId();
        if (eid != _pickEnemy) { _pickEnemy = eid; _pickId = -1; }
        if (_pickId < 0)
        {
            var moves = MovesFor(_target);
            _pickId = moves.FirstOrDefault(m => m.Used)?.Id ?? moves.FirstOrDefault()?.Id ?? -1;
        }
        return _pickId;
    }

    /// <summary>the window's picker changed. While an attack is being forced, the new one takes over at once.</summary>
    public void PickMove(int id) => Post(() =>
    {
        _pickEnemy = TargetEnemyId(); _pickId = id;
        if (_repeatTarget && _repeatForced) ForceSelected(say: true);
    });

    /// <summary>force the picked attack (or switch forcing off again).</summary>
    void ToggleForceSelected()
    {
        if (_g == null || _hook == null) return;
        if (_repeatTarget && _repeatForced)
        {
            _repeatTarget = false; _repeatForced = false; WriteRepeatTable();
            Say("forced attack: off (the enemy picks its own again)");
            return;
        }
        ForceSelected(say: true);
    }

    /// <summary>step to the next / previous attack in the target's list and force that one.</summary>
    void StepForced(int by)
    {
        if (_g == null || _hook == null) return;
        if (!NeedTarget("force an attack")) return;
        var moves = MovesFor(_target);
        if (moves.Count == 0) { Say($"force an attack: no move list for {NameOf(_target)} (moves.json)"); return; }
        int at = Math.Max(0, moves.ToList().FindIndex(m => m.Id == PickedId()));
        int next = ((at + by) % moves.Count + moves.Count) % moves.Count;
        _pickEnemy = TargetEnemyId(); _pickId = moves[next].Id;
        ForceSelected(say: true);
    }

    void ForceSelected(bool say)
    {
        if (_g == null || _hook == null) return;
        if (!NeedTarget("force an attack")) return;
        ulong t = _target, ai = _ai.TryGetValue(t, out var x) && x != 0 ? x : _g.ChrAi(t);
        if (ai == 0) { Say($"force an attack: {NameOf(t)} has no ChrAi (not an AI enemy?)"); return; }
        int id = PickedId();
        if (id < 0) { Say($"force an attack: no attack to pick for {NameOf(t)} (moves.json has no row for it)"); return; }
        _hook.Install();
        _repeatTarget = true; _repeatForced = true; _repeatChr = t; _repeatAi = ai; _repeatId = id;
        WriteRepeatTable();
        if (say)
        {
            var m = MovesFor(t).FirstOrDefault(v => v.Id == id);
            string warn = m is { Routed: false, Group.Length: > 0 } ? "  (the animation network has no route for it: it may not play)"
                        : m is { Used: false } ? "  (the AI never asks for this one)" : "";
            Say($"{NameOf(t)}: every attack is now {(m?.Label ?? $"attack {id}")}{warn}");
        }
    }

    /// <summary>EXPERIMENTAL, not tested live: ask the target to attack straight away, instead of waiting for its AI
    /// to decide. Writes the request the AI command 1:5204 writes (the id at ChrAi + 0x35C, then the "attack
    /// requested" bit at + 0x350); the ChrAi update consumes it on its next tick.</summary>
    void AttackNow()
    {
        if (_g == null) return;
        if (!NeedTarget("attack now")) return;
        ulong t = _target, ai = _ai.TryGetValue(t, out var x) && x != 0 ? x : _g.ChrAi(t);
        if (ai == 0) { Say($"attack now: {NameOf(t)} has no ChrAi (not an AI enemy?)"); return; }
        int id = PickedId();
        if (id < 0) { Say($"attack now: pick an attack first"); return; }
        try
        {
            uint flag = _g.M.U32(ai + Game.AiAttackFlagOff);
            W(ai + Game.AiAttackIdOff, MemoryExt.I32Bytes(id), $"attack now: id {id}");
            W(ai + Game.AiAttackFlagOff, MemoryExt.U32Bytes(flag | 1), "attack now: request bit");
            Say($"attack now: asked {NameOf(t)} for {MoveList.Label(TargetEnemyId(), id)} (experimental)");
        }
        catch (MemoryException e) { Say($"attack now: {e.Message}"); }
    }

    /// <summary>names the picked attack and saves move-names.json (the window's rename box).</summary>
    public void RenameMove(int attackId, string name) => Post(() =>
    {
        int eid = TargetEnemyId();
        if (eid < 0) { Say("name a move: no target"); return; }
        if (!MoveList.Rename(eid, attackId, name, out var problem))
        {
            Say($"name a move: could not save {MoveCatalog.NamesFile} ({problem})");
            return;
        }
        Say(name.Trim().Length == 0
            ? $"attack {attackId}: name taken off"
            : $"attack {attackId} of {NameOf(_target)} is now \"{name.Trim()}\" (saved in {MoveCatalog.NamesFile})");
    });

    void ToggleRepeatAll()
    {
        if (_g == null || _hook == null) return;
        if (_repeatAll) { _repeatAll = false; _repeatAllTable.Clear(); WriteRepeatTable(); Say("all enemies repeat: off"); return; }
        _hook.Install();
        _repeatAll = true; RefreshRepeatAll();
        Say($"all enemies repeat their last attack: on ({_repeatAllTable.Count} enemies have attacked so far; more join as they attack)");
    }

    void RefreshRepeatAll()
    {
        if (_g == null) return;
        bool changed = false;
        foreach (var c in _chars)
        {
            if (_repeatAllTable.ContainsKey(c)) continue;
            if (!_ai.TryGetValue(c, out var ai) || ai == 0) continue;
            if (!_history.ContainsKey(c)) continue;           // only after it has attacked while we watched
            var id = LatchableAttack(c);
            if (id == null) continue;
            _repeatAllTable[c] = (ai, id.Value); changed = true;
        }
        if (changed) WriteRepeatTable();
    }

    void WriteRepeatTable()
    {
        if (_hook == null || !_hook.Installed) return;
        var entries = new List<(ulong, int)>();
        if (_repeatTarget) entries.Add((_repeatAi, _repeatId));
        if (_repeatAll)
        {
            var pos = PlayerPos();
            foreach (var (c, (ai, id)) in _repeatAllTable.OrderBy(kv => Dist(kv.Key, pos)))
                if (!(_repeatTarget && ai == _repeatAi)) entries.Add((ai, id));
        }
        _hook.SetTable(entries, RepeatHook.Mask(Settings.RepeatExcluded));
    }

    // ---- positions ----------------------------------------------------------------------------------------------------
    float[]? PlayerPos()
    {
        if (_g == null) return null;
        try { return _g.M.F32s(_pc + Game.MatrixPosOff, 3); } catch (MemoryException) { return null; }
    }

    float Dist(ulong chr, float[]? p)
    {
        if (_g == null || p == null) return float.MaxValue;
        try
        {
            var q = _g.M.F32s(chr + Game.MatrixPosOff, 3);
            return MathF.Sqrt((p[0] - q[0]) * (p[0] - q[0]) + (p[1] - q[1]) * (p[1] - q[1]) + (p[2] - q[2]) * (p[2] - q[2]));
        }
        catch (MemoryException) { return float.MaxValue; }
    }

    public void SavePose(string name, bool slot)
    {
        if (_g == null) return;
        var p = _g.PlayerPose();
        if (p == null) { Say("save position: no player"); return; }
        var sp = new SavedPose { Pos = p.Value.Pos, Face = p.Value.Face, Map = _g.MapId(), Saved = DateTime.Now.ToString("yyyy-MM-dd HH:mm") };
        try { sp.Hp = _g.M.I32(_pc + Game.HpOff); sp.Stamina = _g.M.F32(_pc + Game.StaminaOff); } catch (MemoryException) { }
        sp.Camera = ReadCamera(p.Value.Pos);
        sp.CameraAngles = ReadCameraAngles();
        (slot ? Settings.Slots : Settings.Named)[name] = sp;
        Settings.Save();
        Say($"saved {(slot ? "position " : "")}{name}: {sp.Pos[0]:F2}, {sp.Pos[1]:F2}, {sp.Pos[2]:F2}");
    }

    public void LoadPose(string name, bool slot)
    {
        if (_g == null) return;
        if (!(slot ? Settings.Slots : Settings.Named).TryGetValue(name, out var sp)) { Say($"position {name}: nothing saved"); return; }
        uint map = _g.MapId();
        if (sp.Map != 0 && map != 0 && sp.Map != map && !(_confirmPos == name && Now - _confirmPosT < 3))
        {
            _confirmPos = name; _confirmPosT = Now;
            Say($"position {name} was saved in another map: press again within 3 s to go anyway"); return;
        }
        _confirmPos = "";
        Teleport(sp.Pos, sp.Face, $"restore {name}");
        var extra = new List<string>();
        if (Settings.RestoreState && sp.Hp > 0)
        {
            int cap = _g.M.I32(_pc + Game.CapHpOff);
            W(_pc + Game.HpOff, MemoryExt.I32Bytes(Math.Min(sp.Hp, cap > 0 ? cap : sp.Hp)), $"restore {name}: HP");
            if (sp.Stamina is float st) W(_pc + Game.StaminaOff, MemoryExt.F32Bytes(st), $"restore {name}: stamina");
            extra.Add("HP and stamina");
        }
        if (Settings.RestoreCamera)
        {
            ulong fc = _g.FollowCamera;
            if (sp.CameraAngles is { Length: 2 } ang && fc != 0)
            {
                // the follow camera's own pitch and heading: the game rebuilds the camera's position from them
                W(fc + Game.CamPitchOff, MemoryExt.F32Bytes(ang[0]), $"restore {name}: camera pitch");
                W(fc + Game.CamPitchCopyOff, MemoryExt.F32Bytes(ang[0]), $"restore {name}: camera pitch (copy)");
                W(fc + Game.CamHeadingOff, MemoryExt.F32Bytes(ang[1]), $"restore {name}: camera heading");
                extra.Add("camera");
            }
            else if (sp.CameraAngles == null && sp.Camera != null && ReadCamera(_g.PlayerPose()?.Pos ?? sp.Pos) != null)
            {
                // a position saved before 13 Nov: only the camera's position was kept (hit and miss)
                W(_g.CameraPosAddr, MemoryExt.F32Bytes(sp.Camera), $"restore {name}: camera position (old save)");
                extra.Add("camera (position only: saved before 13 Nov, save it again for the full camera)");
            }
            else extra.Add(fc == 0 ? "no camera (the free camera is not active: locked on, or a cutscene?)"
                                   : "no camera (none saved with this position)");
        }
        Say($"restored {(slot ? "position " : "")}{name}{(extra.Count > 0 ? " with " + string.Join(", ", extra) : "")}");
    }

    /// <summary>the follow camera's pitch and heading (radians), if the free camera is there and both read as sane
    /// angles (pitch within the game's -40 to 70 degrees); else null.</summary>
    float[]? ReadCameraAngles()
    {
        if (_g == null) return null;
        ulong fc = _g.FollowCamera;
        if (fc == 0) return null;
        try
        {
            float pitch = _g.M.F32(fc + Game.CamPitchOff), heading = _g.M.F32(fc + Game.CamHeadingOff);
            if (!float.IsFinite(pitch) || !float.IsFinite(heading)) return null;
            if (pitch < Game.CamPitchMin || pitch > Game.CamPitchMax || MathF.Abs(heading) > 7f) return null;
            return [pitch, heading];
        }
        catch (MemoryException) { return null; }
    }

    /// <summary>the camera position, if it reads as a sane point within 25 m of `near` (else null: the chain is
    /// unconfirmed, see Game.CameraPosAddr).</summary>
    float[]? ReadCamera(float[] near)
    {
        if (_g == null) return null;
        ulong a = _g.CameraPosAddr;
        if (a == 0) return null;
        try
        {
            var c = _g.M.F32s(a, 3);
            if (!c.All(float.IsFinite)) return null;
            float d = MathF.Sqrt((c[0] - near[0]) * (c[0] - near[0]) + (c[1] - near[1]) * (c[1] - near[1]) + (c[2] - near[2]) * (c[2] - near[2]));
            return d < 25 ? c : null;
        }
        catch (MemoryException) { return null; }
    }

    public void DeleteNamed(string name)
    {
        if (Settings.Named.Remove(name)) { Settings.Save(); Say($"deleted {name}"); }
    }

    /// <summary>move the player: the Havok body's three position copies, its velocity, and the facing if given. A long
    /// move (restoring a spot) gets the Boss Arena's downward kick, which makes the map there draw at once; a nudge
    /// gets none (11 Nov: six quick nudges, each with the kick, sank the author half a metre and through the floor). Where
    /// the player stood before is kept for undo and for the fall catch.</summary>
    void Teleport(float[] pos, float[]? face, string why, bool kick = true, bool remember = true)
    {
        if (_g == null) return;
        ulong body = _g.PlayerBody(_pc), morph = _g.PlayerMorph(_pc);
        if (body == 0 || morph == 0) { Say("teleport: no player body"); return; }
        var before = _g.PlayerPose();
        var p = MemoryExt.F32Bytes(pos[0], pos[1], pos[2]);
        foreach (var o in new ulong[] { 0x1A0, 0x1B0, 0x1C0 }) W(body + o, p, $"{why}: position");
        W(body + 0x230, MemoryExt.F32Bytes(0, kick ? -2 : 0, 0), kick ? $"{why}: velocity kick" : $"{why}: velocity 0");
        if (face != null)
        {
            var q = MemoryExt.F32Bytes(face);
            W(morph + 0x30, q, $"{why}: facing"); W(morph + 0x50, q, $"{why}: facing");
        }
        if (remember && before != null)
        {
            _moves.Add(new SavedPose { Pos = before.Value.Pos, Face = before.Value.Face, Saved = why });
            if (_moves.Count > 30) _moves.RemoveAt(0);
            _fallGuard = Settings.CatchFalls ? (before.Value.Pos, before.Value.Face, pos[1], Now) : null;
        }
    }

    void UndoMove()
    {
        if (_moves.Count == 0) { Say("undo move: nothing to undo"); return; }
        var m = _moves[^1];
        _moves.RemoveAt(_moves.Count - 1);
        _fallGuard = null;
        Teleport(m.Pos, m.Face, "undo move", kick: false, remember: false);
        Say($"undo move: back to before \"{m.Saved}\" ({_moves.Count} more to undo)");
    }

    /// <summary>within 5 s of a move, a drop of more than 5 m below where the move put the player = fell through the
    /// map: put the player back where they stood before the move (Settings.CatchFalls).</summary>
    void CheckFall()
    {
        if (_fallGuard is not { } guard || _g == null) return;
        if (Now - guard.T > 5) { _fallGuard = null; return; }
        var pose = _g.PlayerPose();
        if (pose == null || pose.Value.Pos[1] >= guard.TargetY - 5) return;
        _fallGuard = null;
        float y = pose.Value.Pos[1];
        Teleport(guard.Before, guard.Face, "fall catch", kick: false, remember: false);
        if (_moves.Count > 0) _moves.RemoveAt(_moves.Count - 1);      // that move is undone
        Say($"fell through the map after a move (y {y:F1}, the move put you at {guard.TargetY:F1}): put back where you stood before it");
    }

    static float Yaw(float[] q) => 2 * MathF.Atan2(q[1], q[3]);

    void Nudge(int fwd, int right, int up)
    {
        if (_g == null) return;
        var p = _g.PlayerPose();
        if (p == null) { Say("nudge: no player"); return; }
        float th = Yaw(p.Value.Face), s = Settings.NudgeStep;
        float fx = MathF.Sin(th), fz = MathF.Cos(th), rx = MathF.Cos(th), rz = -MathF.Sin(th);
        if (Settings.FlipForward) { fx = -fx; fz = -fz; }
        if (Settings.FlipRight) { rx = -rx; rz = -rz; }
        var pos = p.Value.Pos;
        // a sideways nudge lifts you a little, so a floor that rises under the new spot doesn't swallow you; no kick
        float lift = up == 0 ? Settings.NudgeLift : 0;
        var np = new[] { pos[0] + s * (fwd * fx + right * rx), pos[1] + Settings.NudgeVertical * up + lift, pos[2] + s * (fwd * fz + right * rz) };
        Teleport(np, null, "nudge", kick: false);
    }

    // ---- names, messages, snapshot ------------------------------------------------------------------------------------
    void LoadNames()
    {
        var p = Path.Combine(AppContext.BaseDirectory, "enemy-names.json");
        try
        {
            if (!File.Exists(p)) return;
            var d = JsonSerializer.Deserialize<Dictionary<string, string>>(File.ReadAllText(p));
            if (d != null) foreach (var (k, v) in d) if (int.TryParse(k, out var id)) Names[id] = v;
        }
        catch (Exception e) { WriteLog.Event($"enemy-names.json: {e.Message}"); }
    }

    string NameOf(ulong chr)
    {
        if (_g == null) return "?";
        int id; try { id = _g.M.I32(chr + Game.ParamIdOff); } catch (MemoryException) { return "?"; }
        return Names.TryGetValue(id, out var n) ? $"{n} ({id})" : $"EnemyParam {id}";
    }

    void Say(string text)
    {
        lock (_messages)
        {
            _messages.Add($"{DateTime.Now:HH:mm:ss}  {text}");
            if (_messages.Count > 8) _messages.RemoveAt(0);
        }
        WriteLog.Event(text);
    }

    void Publish()
    {
        ChrInfo? player = null; float[]? pos = null; float yaw = 0; uint map = 0; TargetView? tv = null;
        if (_g != null && _state == GameState.InGame)
        {
            player = _g.ReadChr(_pc);
            var pose = _g.PlayerPose();
            if (pose != null) { pos = pose.Value.Pos; yaw = Yaw(pose.Value.Face) * 180 / MathF.PI; }
            map = _g.MapId();
            if (_target != 0 && _g.ReadChr(_target) is ChrInfo ti)
            {
                int id = ti.ParamId;
                _history.TryGetValue(_target, out var h);
                tv = new TargetView(ti, _targetSource, Names.TryGetValue(id, out var n) ? n : "", _lastAttack.TryGetValue(_target, out var la) ? la : int.MinValue,
                    h?.ToArray() ?? [], _targetNoDeath.Contains(_target) || (_enemiesNoDeath && !_killed.Contains(_target)),
                    _frozenAt.ContainsKey(_target), _frozenAt.TryGetValue(_target, out var fz) ? fz : 0,
                    (_repeatTarget && _repeatChr == _target) || _repeatAllTable.ContainsKey(_target), Dist(_target, PlayerPos()),
                    MovesFor(_target), PickedId());
            }
        }
        uint hits = 0; int asked = -1;
        try { if (_hook is { Installed: true }) { hits = _hook.Hits; asked = _hook.LastAsked; } } catch (MemoryException) { }
        string[] msgs; lock (_messages) msgs = _messages.ToArray();
        Snapshot = new Snapshot(_state, _status, _pm?.Writable == true, _gate?.Describe() ?? "", player, pos, yaw, map, tv,
            _chars.Count, _playerNoDeath, _enemiesNoDeath, _repeatTarget, _repeatId, _repeatTarget ? NameOf(_repeatChr) : "",
            _repeatAll, _repeatAllTable.Count, _hook?.Installed == true, hits, asked, msgs, Settings.Named.Keys.OrderBy(k => k).ToArray(), View.Info, _hideChars, _noGravity, _noCollision, _aiOff,
            _repeatForced, _repeatTarget ? MoveList.Label(RepeatEnemyId(), _repeatId) : "", _labelText);
    }

    // ---- diagnostics (for the first live test: what the pointer routes actually hold) ----------------------------------
    public void WriteDiagnostics() => Post(() =>
    {
        var path = Path.Combine(WriteLog.Folder, $"diag-{DateTime.Now:yyyyMMdd-HHmmss}.txt");
        try
        {
            Directory.CreateDirectory(WriteLog.Folder);
            File.WriteAllText(path, Diagnostics());
            Say($"diagnostics written: {path}");
        }
        catch (Exception e) { Say($"diagnostics: {e.Message}"); }
    });

    string Diagnostics()
    {
        var sb = new StringBuilder();
        sb.AppendLine($"DS2 Practice Tool diagnostics {DateTime.Now:yyyy-MM-dd HH:mm:ss}; state {_state}; {_status}");
        if (_pm == null || _g == null) { sb.AppendLine("no game attached"); return sb.ToString(); }
        var g = _g; var m = g.M;
        string C(ulong a) => a == 0 ? "null" : $"{a:X} [{g.Image.ClassOf(a) ?? "-"}]";
        sb.AppendLine($"pid {_pm.Pid} base {_pm.ModuleBase:X} size {_pm.ModuleSize:X} writable {_pm.Writable} gate {_gate?.Describe()}");
        sb.AppendLine($"GameManagerImp static {g.GmStatic:X} (rva {g.GmStatic - _pm.ModuleBase:X}) -> {C(g.Gmi)}");
        sb.AppendLine($"PlayerCtrl {C(_pc)}; vtables CharacterCtrl {g.Image.VtableOf("CharacterCtrl"):X} PlayerCtrl {g.Image.VtableOf("PlayerCtrl"):X} ChrAi {g.Image.VtableOf("ChrAi"):X}");
        sb.AppendLine("\nlock-on route A: [GMI+0x20] -> +0x28 -> +0xB0 -> +0x18 -> +0xC0");
        ulong a = g.Gmi;
        foreach (var o in new[] { 0x20, 0x28, 0xB0, 0x18, 0xC0 }) { a = a == 0 ? 0 : m.TryU64(a + (ulong)o); sb.AppendLine($"  +{o:X}: {C(a)}"); }
        sb.AppendLine($"target now {C(_target)} via '{_targetSource}'");
        sb.AppendLine("\nGameManagerImp members with an RTTI class (offset: object [class]):");
        ulong gmi = g.Gmi;
        for (int o = 0; gmi != 0 && o < 0x2400; o += 8)
        {
            ulong p = m.TryU64(gmi + (ulong)o);
            if (p != 0 && g.Image.ClassOf(p) is string cn) sb.AppendLine($"  +{o:X}: {p:X} [{cn}]");
        }
        sb.AppendLine("\nPlayerCtrl members with an RTTI class:");
        for (int o = 0; _pc != 0 && o < 0x800; o += 8)
        {
            ulong p = m.TryU64(_pc + (ulong)o);
            if (p != 0 && g.Image.ClassOf(p) is string cn) sb.AppendLine($"  +{o:X}: {p:X} [{cn}]");
        }
        sb.AppendLine($"\ncharacters in the game's list: {_chars.Count}");
        var pos = PlayerPos();
        foreach (var c in _chars.OrderBy(c => Dist(c, pos)).Take(25))
        {
            var info = g.ReadChr(c);
            ulong op = m.TryU64(c + 0xE8), op18 = op == 0 ? 0 : m.TryU64(op + 0x18), ai = op18 == 0 ? 0 : m.TryU64(op18 + 0x20);
            sb.AppendLine($"  {C(c)} param {info?.ParamId} HP {info?.Hp}/{info?.MaxHp} min {info?.MinHp} dist {Dist(c, pos):F1}" +
                          $" | +E8 {C(op)} -> +18 {C(op18)} -> +20 {C(ai)} attack fields +50 / +54 {(ai == 0 ? "-" : g.AttackFields(ai)?.ToString() ?? "?")}" +
                          $" history [{string.Join(",", _history.TryGetValue(c, out var h) ? h : [])}]");
        }
        sb.AppendLine($"\nmap id {g.MapId():X8}");
        var site = g.Image.FindAll(RepeatHook.SitePattern);
        sb.AppendLine($"repeat hook: site pattern matches {site.Count} ({string.Join(",", site.Select(x => (x + RepeatHook.SiteOffset).ToString("X")))}); installed {_hook?.Installed} cave {_hook?.Cave:X} hits {(_hook is { Installed: true } ? _hook.Hits : 0)}");
        if (_hook is { Installed: true }) sb.AppendLine($"  site bytes now {Convert.ToHexString(m.Read(_hook.Site, RepeatHook.SiteLen))}");
        return sb.ToString();
    }

    public void Dispose()
    {
        // undo on the engine thread, then stop it
        var done = new ManualResetEventSlim();
        Post(() => { try { ReleaseAll(); } finally { View.Dispose(); done.Set(); } });
        done.Wait(TimeSpan.FromSeconds(3));
        _running = false;
        _thread.Join(TimeSpan.FromSeconds(2));
        _pm?.Dispose();
    }
}

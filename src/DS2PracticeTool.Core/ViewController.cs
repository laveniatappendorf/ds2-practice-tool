namespace DS2PracticeTool.Core;

/// <summary>What the window shows about the view DLL.</summary>
public sealed record ViewInfo(bool Linked, string Text, uint Version, uint Status, ViewState? State, bool Quiet, bool Loading, bool CanLoad)
{
    public static readonly ViewInfo None = new(false, "view DLL: not loaded", 0, 0, null, false, false, false);
}

/// <summary>The window's side of the view DLL: loads it into the game (only offline, 1.0.3.0), connects to its link
/// (also when something else loaded it: tools\probe_inject.py, or Mod Engine's chain-load), keeps the heartbeat that
/// hands the view keys to this window, sends commands, and reads the state. Driven by the Engine's thread (Tick, Act,
/// Send, BeginLoad); only the loading itself runs on a pool thread.</summary>
public sealed class ViewController : IDisposable
{
    readonly Action<string> _say;
    readonly Func<bool> _takeKeys;
    ViewLink? _link;
    int _pid;
    double _lastTry = -10, _lastSeqChange, _lastRefusal = -10;
    uint _lastSeq;
    string _problem = "";
    volatile bool _loading;
    volatile string _loadResult = "";
    bool _wasWritable;
    LabelRequest? _labelSent;          // what the link holds now (null = unknown: send again)
    double _labelRefusedAt = -100;

    public ViewInfo Info { get; private set; } = ViewInfo.None;

    /// <summary>the on-screen label (view DLL 0.12). Written to the link only when it changes. Hidden while not offline,
    /// like the rest of the view. An older DLL in the game can't draw it: said once a minute.</summary>
    public void SetLabel(LabelRequest want, bool writable, double now)
    {
        if (_link == null) { _labelSent = null; return; }
        if (!writable) want = LabelRequest.Hidden;
        if (_link.Version < ViewLink.LabelVersion)
        {
            if (want.Show && now - _labelRefusedAt > 60)
            {
                _labelRefusedAt = now;
                _say($"move name on screen: needs view DLL 0.12 (this game has {ViewLink.VersionText(_link.Version)}; restart the game and load the view again)");
            }
            return;
        }
        if (want == _labelSent) return;
        try { _link.WriteLabel(want); _labelSent = want; }
        catch (Exception e) when (e is ObjectDisposedException or UnauthorizedAccessException or IOException) { Drop($"link lost: {e.Message}"); }
    }
    /// <summary>for the tests: how long a link may stay without a new frame before it counts as quiet.</summary>
    public double QuietAfter { get; set; } = 2.0;

    public ViewController(Action<string> say, Func<bool> takeKeys) { _say = say; _takeKeys = takeKeys; }

    /// <summary>once per engine loop. pid 0 = no game.</summary>
    public void Tick(int pid, bool versionOk, bool writable, double now)
    {
        if (pid != _pid) { Drop(pid == 0 ? "" : "another game process"); _pid = pid; _lastTry = -10; }
        if (_loadResult.Length > 0) { _say(_loadResult); _loadResult = ""; _lastTry = -10; }
        if (pid != 0 && versionOk && _link == null && now - _lastTry > 1)
        {
            _lastTry = now;
            _link = ViewLink.TryOpen(pid, out _problem);
            if (_link != null)
            {
                _lastSeq = 0; _lastSeqChange = now; _labelSent = null;
                _say($"view DLL {ViewLink.VersionText(_link.Version)} found in the game: {ViewLink.StatusText(_link.Status)}");
                WriteLog.Event($"view link open: pid {pid}, version {_link.Version:X}, status {_link.Status}");
            }
        }
        if (_link != null)
        {
            try
            {
                _link.Heartbeat(_takeKeys());
                var st = _link.ReadState();
                if (st.Seq != _lastSeq) { _lastSeq = st.Seq; _lastSeqChange = now; }
                // the offline rule went from met to not met: put time and the view back to normal (the DLL writes no game
                // value, but pause and slow motion change what the game does)
                if (_wasWritable && !writable)
                {
                    _link.Send(ViewCommand.Time, 0, 1, 0); _link.Send(ViewCommand.Speed, 100); _link.Send(ViewCommand.Control, 0, 99);
                    _say("view: not offline any more: view off, time back to normal; view keys refused until offline again");
                }
                bool quiet = now - _lastSeqChange > QuietAfter;
                Info = new ViewInfo(true, Describe(st, quiet), _link.Version, _link.Status, st, quiet, false, false);
            }
            catch (Exception e) when (e is ObjectDisposedException or UnauthorizedAccessException or IOException)
            {
                Drop($"link lost: {e.Message}");
            }
        }
        else
        {
            string text = _loading ? "view DLL: loading into the game ..."
                : pid == 0 ? "view DLL: no game"
                : !versionOk ? "view DLL: not for this game version"
                : _problem is "" or "not loaded" ? "view DLL: not loaded" : $"view DLL: {_problem}";
            Info = new ViewInfo(false, text, 0, 0, null, false, _loading, pid != 0 && versionOk && writable && !_loading);
        }
        _wasWritable = writable;
    }

    static string Describe(ViewState s, bool quiet)
    {
        if (quiet) return "view DLL: no new frame for a while (loading screen, menu or the game is minimised)";
        var time = !s.TimeOk ? "no time control" : s.Paused ? $"PAUSED{(s.Advance > 0 ? $" ({s.Advance} to run)" : "")}"
            : s.Speed != 100 ? $"slow motion {s.Speed} %" : s.Hold > 1 ? $"each frame held {s.Hold}" : "running";
        return $"{ViewLink.ModeText(s.Mode)}, {(s.Layer == 1 ? "contact" : "drawn")} layer  |  {time}";
    }

    void Drop(string why)
    {
        if (_link == null) return;
        try { _link.Dispose(); } catch (Exception) { }
        _link = null;
        Info = ViewInfo.None;
        if (why.Length > 0) _say($"view DLL: {why}");
    }

    /// <summary>a view hotkey or button. Refused while not offline (the DLL itself writes no game value, but its time
    /// control changes what the game does).</summary>
    public void Act(ActionId a, bool writable, double now)
    {
        var (cmd, arg) = a switch
        {
            ActionId.ViewNextMode => (ViewCommand.NextMode, 0u),
            ActionId.ViewOtherLayer => (ViewCommand.OtherLayer, 0u),
            ActionId.ViewNextPass => (ViewCommand.NextPass, 0u),
            ActionId.ViewPause => (ViewCommand.Pause, 0u),
            ActionId.ViewFrame => (ViewCommand.Frames, 1u),
            ActionId.ViewSlow => (ViewCommand.NextSpeed, 0u),
            ActionId.ViewDump => (ViewCommand.Dump, 0u),
            ActionId.ViewLines => (ViewCommand.Lines, 0u),
            _ => (default(ViewCommand), 0u),
        };
        if (cmd == default) return;
        Send(cmd, arg, 0, 0, writable, now, ActionNames.Of(a));
    }

    /// <summary>send one command (panel buttons). False if refused or not sent.</summary>
    public bool Send(ViewCommand cmd, uint a, uint b, uint c, bool writable, double now, string what = "")
    {
        string label = what.Length > 0 ? what : cmd.ToString();
        if (_link == null) { Refuse(now, $"{label}: the view DLL is not loaded (Load into the game first)"); return false; }
        bool restoring = cmd == ViewCommand.Control && a == 0 || cmd == ViewCommand.Speed && a == 100 || cmd == ViewCommand.Time && a == 0 && b <= 1;
        // 0.10 had no check on the game's draw memory: medium / thick crashed the game (D4b, 11 Nov). Thin stays allowed.
        if (cmd == ViewCommand.Lines && a != 1 && _link.Version < 0x000B00) { Refuse(now, $"{label}: needs view DLL 0.11 (this game has {ViewLink.VersionText(_link.Version)}, whose thick lines can crash the game; restart the game to load the new one)"); return false; }
        if (!writable && !restoring) { Refuse(now, $"{label}: refused while not offline"); return false; }
        if (!_link.Send(cmd, a, b, c)) { Refuse(now, $"{label}: the DLL is not taking commands (no frames: loading screen?)"); return false; }
        WriteLog.Event($"view command {cmd} ({a}, {b}, {c}){(what.Length > 0 ? $": {what}" : "")}");
        return true;
    }

    void Refuse(double now, string text)
    {
        if (now - _lastRefusal < 0.5) return;       // a held key would repeat it
        _lastRefusal = now;
        _say(text);
    }

    /// <summary>load the DLL into the game: only for 1.0.3.0, only offline (checked again here, at this moment), not
    /// twice, not beside the probe DLL (same hook). The loading runs on a pool thread; Tick reports the result.</summary>
    public void BeginLoad(int pid, bool versionOk, Func<int, OfflineGate.Result> gateCheck, string? dll = null, string? runFolder = null)
    {
        if (_loading) return;
        if (pid == 0) { _say("view DLL: no game to load it into"); return; }
        if (!versionOk) { _say("view DLL: the game is not SOTFS 1.0.3.0; not loaded"); return; }
        if (_link != null || ViewInjector.IsLoaded(pid, ViewInjector.DllName)) { _say("view DLL: already loaded in this game (a new build loads only after a full game restart)"); return; }
        if (ViewInjector.IsLoaded(pid, ViewInjector.ProbeName)) { _say("view DLL: the probe DLL is loaded and uses the same hook: restart the game first"); return; }
        var gate = gateCheck(pid);
        if (!gate.Ok) { _say($"view DLL: not loaded: {gate.Describe()}"); return; }
        _loading = true;
        var source = dll ?? ViewInjector.ShippedDll;
        var folder = runFolder ?? ViewInjector.RunFolder;
        _say("view DLL: loading into the game ...");
        Task.Run(() =>
        {
            try
            {
                var path = ViewInjector.Stage(source, folder);
                ViewInjector.LoadInto(pid, path);
                WriteLog.Event($"view DLL loaded into pid {pid} from {path}");
                _loadResult = $"view DLL loaded (log: {Path.ChangeExtension(path, ".log")})";
            }
            catch (Exception e)
            {
                WriteLog.Event($"view DLL load failed: {e}");
                _loadResult = $"view DLL: loading failed: {e.Message}";
            }
            finally { _loading = false; }
        });
    }

    public void Dispose() => Drop("");
}

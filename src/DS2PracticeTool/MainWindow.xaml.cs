using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Media;
using System.Windows.Threading;
using DS2PracticeTool.Core;

namespace DS2PracticeTool;

public partial class MainWindow : Window
{
    readonly Settings _settings = Settings.Load();
    readonly Engine _engine;
    readonly HotkeyPoller _hotkeys;
    readonly DispatcherTimer _timer = new() { Interval = TimeSpan.FromMilliseconds(100) };
    string[] _lastMessages = [];
    string[] _lastSpots = [];
    bool _refreshFailed, _refreshed;
    /// <summary>what the move picker is showing, so the list is only rebuilt when it really changes (a rebuild every
    /// tenth of a second would fight the user for the selection).</summary>
    string _lastMoveKey = "";
    /// <summary>set while the refresh fills the picker, so its SelectionChanged does not go back to the engine.</summary>
    bool _fillingMoves;
    /// <summary>set while the form is filled from the settings, so the label boxes don't save half-filled values.</summary>
    bool _loadingForm;

    public MainWindow()
    {
        InitializeComponent();
        WriteLog.Event("--- DS2 Practice Tool started ---");
        _engine = new Engine(_settings);
        _hotkeys = new HotkeyPoller(_engine);
        LoadSettingsIntoForm();
        _timer.Tick += (_, _) =>
        {
            try { Refresh(); }
            catch (Exception ex) { if (!_refreshFailed) WriteLog.Event($"window refresh: {ex}"); _refreshFailed = true; }
        };
        ContentRendered += (_, _) => WriteLog.Event("window shown");
        Loaded += (_, _) => WriteLog.Event("window loaded");
        Dispatcher.UnhandledException += (_, ex) => WriteLog.Event($"window error: {ex.Exception}");
        _timer.Start();
        Closed += (_, _) =>
        {
            _timer.Stop();
            _hotkeys.Dispose();
            _engine.Dispose();             // undoes every change it made in the game
            _settings.Save();
            WriteLog.Event("--- DS2 Practice Tool closed ---");
        };
    }

    void LoadSettingsIntoForm()
    {
        NudgeStep.Text = _settings.NudgeStep.ToString(CultureInfo.InvariantCulture);
        NudgeVertical.Text = _settings.NudgeVertical.ToString(CultureInfo.InvariantCulture);
        NudgeLift.Text = _settings.NudgeLift.ToString(CultureInfo.InvariantCulture);
        CatchFalls.IsChecked = _settings.CatchFalls;
        RestoreState.IsChecked = _settings.RestoreState;
        RestoreCamera.IsChecked = _settings.RestoreCamera;
        OnTop.IsChecked = Topmost = _settings.AlwaysOnTop;
        FlipForward.IsChecked = _settings.FlipForward;
        FlipRight.IsChecked = _settings.FlipRight;
        Excluded.Text = string.Join(", ", _settings.RepeatExcluded);
        FocusOnly.IsChecked = _settings.HotkeysOnlyWhenFocused;
        ViewKeys.IsChecked = _settings.ViewKeysFromWindow;
        _loadingForm = true;
        LabelOn.IsChecked = _settings.MoveLabel;
        LabelPlace.SelectedIndex = Math.Clamp(_settings.MoveLabelPlace, 0, 1);
        LabelStyle.SelectedIndex = Math.Clamp(_settings.MoveLabelStyle, 0, 2);
        var size = LabelSize.Items.OfType<ComboBoxItem>().FirstOrDefault(i => i.Tag is string t && t == _settings.MoveLabelSize.ToString());
        LabelSize.SelectedItem = size ?? LabelSize.Items[1];
        LabelDrafts.IsChecked = _settings.MoveLabelDrafts;
        _loadingForm = false;
        ShowHotkeys();
    }

    void Label_Changed(object sender, RoutedEventArgs e)
    {
        if (_loadingForm || !IsInitialized) return;
        _settings.MoveLabel = LabelOn.IsChecked == true;
        if (LabelPlace.SelectedIndex >= 0) _settings.MoveLabelPlace = LabelPlace.SelectedIndex;
        if (LabelStyle.SelectedIndex >= 0) _settings.MoveLabelStyle = LabelStyle.SelectedIndex;
        if (LabelSize.SelectedItem is ComboBoxItem { Tag: string t } && int.TryParse(t, out var size)) _settings.MoveLabelSize = size;
        _settings.MoveLabelDrafts = LabelDrafts.IsChecked == true;
        _settings.Save();
    }

    void ShowHotkeys() =>
        HotkeyText.Text = string.Join("\n", _settings.Hotkeys.Where(kv => kv.Value.Length > 0).OrderBy(kv => kv.Key)
            .Select(kv => $"{kv.Value,-14} {ActionNames.Of(kv.Key)}"));

    void Refresh()
    {
        if (!_refreshed) { _refreshed = true; WriteLog.Event("first refresh"); }
        var s = _engine.Snapshot;
        StatusText.Text = s.State switch
        {
            GameState.InGame => $"In game  |  {(s.Writable ? "offline: changes allowed" : "NOT OFFLINE: " + s.OfflineText + " (read only)")}",
            GameState.Loading => $"{s.Status}  |  {(s.Writable ? "offline" : "read only")}",
            _ => s.Status,
        };
        Dot.Fill = s.State == GameState.InGame && s.Writable ? Brushes.LimeGreen
                 : s.State is GameState.InGame or GameState.Loading ? Brushes.Orange
                 : s.State == GameState.WrongVersion ? Brushes.Red : Brushes.Gray;

        var p = s.Player;
        PlayerText.Text = p == null ? "-" : $"HP {p.Hp} / {p.CapHp} (max {p.MaxHp}, min {p.MinHp})   stamina {p.Stamina:F0} / {p.StaminaMax:F0}";
        PosText.Text = s.Pos == null ? "-" : $"x {s.Pos[0]:F2}  y {s.Pos[1]:F2}  z {s.Pos[2]:F2}   facing {s.Yaw:F0} deg   map {s.Map:X8}";
        PlayerNoDeath.IsChecked = s.PlayerNoDeath;

        var t = s.Target;
        if (t == null)
        {
            TargetName.Text = "no target"; TargetText.Text = "";
        }
        else
        {
            var i = t.Info;
            TargetName.Text = $"{(t.Name.Length > 0 ? t.Name + "  " : "")}EnemyParam {i.ParamId}   ({t.Source}, {t.Distance:F1} m)";
            var bu = string.Join("  ", i.Buildups.Where(b => b.Max > 0).Select(b => $"{b.Name} {b.Cur:F0}/{b.Max:F0}"));
            TargetText.Text =
                $"HP {i.Hp} / {i.MaxHp}  (min {i.MinHp}){(t.Frozen ? $"  FROZEN at {t.FrozenAt}" : "")}{(t.NoDeath ? "  can't die" : "")}\n" +
                $"poise {i.Poise:F1} / {i.PoiseMax:F1}   posture {i.Posture:F1} / {i.PostureMax:F1}\n" +
                (bu.Length > 0 ? bu + "\n" : "") +
                $"last attack {(t.LastAttack == int.MinValue ? "-" : t.LastAttack.ToString())}   recent [{string.Join(", ", t.History)}]";
        }
        TargetFreeze.IsChecked = t?.Frozen == true;
        TargetNoDeath.IsChecked = t?.NoDeath == true;
        RefreshMoves(t);
        ForceSelected.IsChecked = s.RepeatTarget && s.RepeatForced;
        RepeatTarget.IsChecked = s.RepeatTarget && !s.RepeatForced;
        RepeatText.Text = (s.RepeatTarget ? $"{(s.RepeatForced ? "forcing" : "repeating")} {s.RepeatMove} for {s.RepeatWho}\n" : "") +
                          (s.HookIn ? $"hook in: {s.RepeatHits} attacks replaced so far (last asked for: {s.RepeatAsked})" : "hook not in");
        EnemiesText.Text = $"{s.Characters} characters loaded" + (s.RepeatAll ? $"; {s.RepeatAllCount} repeating" : "");
        EnemiesNoDeath.IsChecked = s.EnemiesNoDeath;
        RepeatAll.IsChecked = s.RepeatAll;

        RefreshView(s.View ?? ViewInfo.None, s.State is GameState.InGame or GameState.Loading, s.Writable);
        LabelStatus.Text = LabelText(s);
        if (HideChars.IsChecked != s.HideCharacters) HideChars.IsChecked = s.HideCharacters;
        if (NoGravity.IsChecked != s.NoGravity) NoGravity.IsChecked = s.NoGravity;
        if (NoCollision.IsChecked != s.NoCollision) NoCollision.IsChecked = s.NoCollision;
        if (AiOff.IsChecked != s.AiOff) AiOff.IsChecked = s.AiOff;

        if (!s.Messages.SequenceEqual(_lastMessages))
        {
            _lastMessages = s.Messages.ToArray();
            Messages.ItemsSource = _lastMessages.Reverse().ToArray();
        }
        if (!s.NamedSpots.SequenceEqual(_lastSpots))
        {
            _lastSpots = s.NamedSpots.ToArray();
            var sel = Spots.SelectedItem as string;
            Spots.ItemsSource = _lastSpots;
            if (sel != null && _lastSpots.Contains(sel)) Spots.SelectedItem = sel;
        }
    }

    /// <summary>the move picker. The list is rebuilt only when the target's moves change; the selection follows the
    /// engine (which the Next / Previous hotkeys also move) unless the user has the list open.</summary>
    void RefreshMoves(TargetView? t)
    {
        var moves = t?.Moves ?? [];
        string key = $"{t?.Info.ParamId ?? -1}|" + string.Join("|", moves.Select(m => m.Label));
        if (key != _lastMoveKey)
        {
            _lastMoveKey = key;
            _fillingMoves = true;
            MovePick.ItemsSource = moves;
            MovePick.DisplayMemberPath = nameof(MoveInfo.Label);
            _fillingMoves = false;
            MoveName.Text = "";
        }
        if (!MovePick.IsDropDownOpen)
        {
            var want = moves.FirstOrDefault(m => m.Id == t?.PickedId);
            if (!ReferenceEquals(want, MovePick.SelectedItem))
            {
                _fillingMoves = true;
                MovePick.SelectedItem = want;
                _fillingMoves = false;
                if (want != null && !MoveName.IsKeyboardFocusWithin) MoveName.Text = want.Name;
            }
        }
        string why = _engine.MoveList.Problem.Length > 0 ? _engine.MoveList.Problem : "it is not in moves.json";
        MoveDetail.Text = MovePick.SelectedItem is MoveInfo sel ? sel.Detail
            : moves.Count == 0 && t != null ? $"no move list for this enemy ({why}); the repeat box below still works"
            : "";
        bool can = moves.Count > 0;
        if (ForceSelected.IsEnabled != can) ForceSelected.IsEnabled = can;
    }

    void MovePick_Changed(object sender, SelectionChangedEventArgs e)
    {
        if (_fillingMoves || MovePick.SelectedItem is not MoveInfo m) return;
        MoveName.Text = m.Name;
        _engine.PickMove(m.Id);
    }

    void RenameMove_Click(object sender, RoutedEventArgs e)
    {
        if (MovePick.SelectedItem is not MoveInfo m) { MessageBox.Show(this, "Pick a move first.", "Name a move"); return; }
        _engine.RenameMove(m.Id, MoveName.Text);
        _lastMoveKey = "";          // the label changes: rebuild the list on the next refresh
    }

    void RefreshView(ViewInfo v, bool game, bool writable)
    {
        ViewStatus.Text = v.Linked ? $"{ViewLink.VersionText(v.Version)}: {v.Text}" : v.Text;
        ViewLoad.IsEnabled = v.CanLoad;
        ViewLoad.ToolTip = v.Linked ? "Already loaded (it stays until the game closes)"
            : !game ? "Start the game first" : !writable ? "Only while the game is offline (Steam in offline mode, no connection)"
            : "Loads ds2pt_view.dll into the running game (1.0.3.0, offline only). It stays until the game closes; a new build needs a full game restart.";
        // the buttons show the DLL's state, however it was changed (panel, hotkey, the DLL's own keys); set only on change
        var st = v.State;
        static void Show(ToggleButton b, bool on, bool enabled)
        {
            if (b.IsEnabled != enabled) b.IsEnabled = enabled;
            if (b.IsChecked != on) b.IsChecked = on;
        }
        foreach (var b in new[] { ViewMode0, ViewMode1, ViewMode2, ViewMode3 })
            Show(b, st != null && b.Tag is string t && t == st.Mode.ToString(), v.Linked);
        Show(ViewContact, st?.Layer == 1, v.Linked);
        Show(ViewDrawn, st?.Layer == 0, v.Linked);
        Show(ViewRagdoll, st != null && (st.Parts & 2) != 0, v.Linked);
        foreach (var b in new[] { ViewLines1, ViewLines2, ViewLines3 })
            Show(b, st != null && b.Tag is string t && t == st.Lines.ToString(), v.Linked && v.Version >= 0x000B00);
        bool time = v.Linked && st?.TimeOk == true;
        foreach (var b in new[] { ViewSpeed100, ViewSpeed50, ViewSpeed25, ViewSpeed12 })
            Show(b, st != null && b.Tag is string t && t == st.Speed.ToString(), time);
        ViewPauseButton.Content = st?.Paused == true ? "Resume" : "Pause";
        ViewCounts.Text = st == null ? "" :
            $"hitboxes {st.Normal} normal, {st.Phantom} phantom; {st.Characters} characters, {st.Bodies} bodies\n" +
            $"player HP {st.PlayerHp}, roll i-frames {(st.IFrames != 0 ? st.IFrames.ToString() : "off")}; dumps {st.Dumps}; " +
            $"keys: {(st.WindowHasKeys ? "this window" : "the DLL's own")}" + DrawMemoryText(st, v.Version);
    }

    /// <summary>the line under the label boxes: what is being sent and what the DLL did with it.</summary>
    string LabelText(Snapshot s)
    {
        if (!_settings.MoveLabel) return "";
        var v = s.View ?? ViewInfo.None;
        if (!v.Linked) return "load the in-game view first (view panel)";
        if (v.Version < ViewLink.LabelVersion) return $"needs view DLL 0.12; the game has {ViewLink.VersionText(v.Version)} (restart the game, load the view again)";
        if (!s.Writable) return "hidden: not offline";
        if (s.LabelText.Length == 0) return s.Target == null ? "waiting for a target" : "waiting for the target's next attack";
        var st = v.State;
        string what = st == null ? "" : ViewLink.LabelStatusText(st.LabelStatus);
        string extra = st is { LabelStatus: 1 } ? $" ({st.LabelKb} KB{(st.LabelStyle != _settings.MoveLabelStyle ? ", drawn in a lighter style for room" : "")})" : "";
        return $"\"{s.LabelText}\": {what}{extra}";
    }

    /// <summary>the game's draw memory line (view DLL 0.11 on): shown so the live tests give real figures.</summary>
    static string DrawMemoryText(ViewState st, uint version)
    {
        if (version < 0x000B00) return "";
        string heap = st.HeapKb == 0 ? "game draw memory not read" : $"game draw memory {st.HeapUsedKb / 1024.0:0.00} of {st.HeapKb / 1024.0:0.00} MB in use";
        string room = st.Thinned + st.LeftOut == 0 ? "" : $"; no room: {st.Thinned} drawn thin, {st.LeftOut} left out";
        string cut = st.Short == 0 ? "" : $"; frames cut short {st.Short}";
        string failed = st.Failed == 0 ? "" : $"; COPIES REFUSED {st.Failed}";
        return $"\n{heap}, ours {st.OursKb} KB{room}{cut}{failed}";
    }

    void ViewLoad_Click(object sender, RoutedEventArgs e) => _engine.LoadView();

    void ViewLog_Click(object sender, RoutedEventArgs e)
    {
        var log = ViewInjector.LogPath;
        if (File.Exists(log)) Process.Start(new ProcessStartInfo(log) { UseShellExecute = true });
        else MessageBox.Show(this, $"No view log yet ({log}). It is written once the DLL is loaded from this window.", "View log");
    }

    static uint TagOf(object sender) => sender is FrameworkElement { Tag: string t } && uint.TryParse(t, out var v) ? v : 0;

    /// <summary>a click toggles the button by itself; put it back, the next refresh shows what the DLL actually did.</summary>
    static void Unclick(object sender)
    {
        if (sender is ToggleButton b) b.IsChecked = !b.IsChecked;
    }

    void ViewMode_Click(object sender, RoutedEventArgs e) { Unclick(sender); _engine.ViewSend(ViewCommand.Control, TagOf(sender), 99); }
    void ViewLayer_Click(object sender, RoutedEventArgs e) { Unclick(sender); _engine.ViewSend(ViewCommand.Layer, TagOf(sender)); }
    void ViewParts_Click(object sender, RoutedEventArgs e) { Unclick(sender); _engine.ViewSend(ViewCommand.Parts, ViewRagdoll.IsChecked == true ? 1u : 3u); }
    void ViewSpeed_Click(object sender, RoutedEventArgs e) { Unclick(sender); _engine.ViewSend(ViewCommand.Speed, TagOf(sender)); }
    void ViewLines_Click(object sender, RoutedEventArgs e) { Unclick(sender); _engine.ViewSend(ViewCommand.Lines, TagOf(sender)); }
    void ViewFrames_Click(object sender, RoutedEventArgs e) => _engine.ViewSend(ViewCommand.Frames, TagOf(sender));

    void Act(object sender, RoutedEventArgs e)
    {
        if (sender is FrameworkElement { Tag: string tag } && Enum.TryParse<ActionId>(tag, out var a)) _engine.Do(a);
    }

    void Toggle(object sender, RoutedEventArgs e)
    {
        // the box shows the engine's state on the next refresh, not the click
        if (sender is CheckBox cb) cb.IsChecked = !cb.IsChecked;
        Act(sender, e);
    }

    void SaveNamed_Click(object sender, RoutedEventArgs e)
    {
        var name = SpotName.Text.Trim();
        if (name.Length == 0) { MessageBox.Show(this, "Type a name for the spot first.", "Save spot"); return; }
        _engine.Post(() => _engine.SavePose(name, false));
    }

    void LoadNamed_Click(object sender, RoutedEventArgs e)
    {
        if (Spots.SelectedItem is string name) _engine.Post(() => _engine.LoadPose(name, false));
    }

    void DeleteNamed_Click(object sender, RoutedEventArgs e)
    {
        if (Spots.SelectedItem is string name) _engine.Post(() => _engine.DeleteNamed(name));
    }

    void Settings_Changed(object sender, RoutedEventArgs e)
    {
        float F(TextBox tb, float old) =>
            float.TryParse(tb.Text, NumberStyles.Float, CultureInfo.InvariantCulture, out var v) && v > 0 && v < 100 ? v : old;
        _settings.NudgeStep = F(NudgeStep, _settings.NudgeStep);
        _settings.NudgeVertical = F(NudgeVertical, _settings.NudgeVertical);
        _settings.NudgeLift = float.TryParse(NudgeLift.Text, NumberStyles.Float, CultureInfo.InvariantCulture, out var lift) && lift is >= 0 and <= 2
            ? lift : _settings.NudgeLift;
        _settings.CatchFalls = CatchFalls.IsChecked == true;
        _settings.RestoreState = RestoreState.IsChecked == true;
        _settings.RestoreCamera = RestoreCamera.IsChecked == true;
        _settings.AlwaysOnTop = OnTop.IsChecked == true;
        _settings.FlipForward = FlipForward.IsChecked == true;
        _settings.FlipRight = FlipRight.IsChecked == true;
        _settings.HotkeysOnlyWhenFocused = FocusOnly.IsChecked == true;
        _settings.ViewKeysFromWindow = ViewKeys.IsChecked == true;
        var ids = new List<int>();
        foreach (var part in Excluded.Text.Split([',', ' ', ';'], StringSplitOptions.RemoveEmptyEntries))
            if (int.TryParse(part, out var id) && id is >= 0 and < 64) ids.Add(id);
        _settings.RepeatExcluded = ids.Distinct().ToList();
        _settings.Save();
        LoadSettingsIntoForm();
    }

    void Hotkeys_Click(object sender, RoutedEventArgs e)
    {
        _hotkeys.Paused = true;
        try
        {
            var w = new HotkeyWindow(_settings) { Owner = this };
            if (w.ShowDialog() == true) { _settings.Hotkeys = w.Result; _settings.Save(); ShowHotkeys(); }
        }
        finally { _hotkeys.Paused = false; }
    }

    void Diag_Click(object sender, RoutedEventArgs e) => _engine.WriteDiagnostics();

    void Logs_Click(object sender, RoutedEventArgs e)
    {
        Directory.CreateDirectory(WriteLog.Folder);
        Process.Start(new ProcessStartInfo("explorer.exe", WriteLog.Folder) { UseShellExecute = true });
    }
}

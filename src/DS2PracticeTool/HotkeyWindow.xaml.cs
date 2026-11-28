using System.Windows;
using System.Windows.Input;
using DS2PracticeTool.Core;

namespace DS2PracticeTool;

public partial class HotkeyWindow : Window
{
    public sealed class Row
    {
        public ActionId Action { get; init; }
        public string Name { get; init; } = "";
        public string Key { get; set; } = "";
    }

    readonly List<Row> _rows;
    bool _capturing;
    public Dictionary<ActionId, string> Result { get; private set; } = new();

    public HotkeyWindow(Settings settings)
    {
        InitializeComponent();
        _rows = Enum.GetValues<ActionId>().Select(a => new Row
        {
            Action = a, Name = ActionNames.Of(a), Key = settings.Hotkeys.TryGetValue(a, out var k) ? k : "",
        }).ToList();
        List.ItemsSource = _rows;
    }

    void Set_Click(object sender, RoutedEventArgs e)
    {
        if (List.SelectedItem is not Row) { Prompt.Text = "select an action first"; return; }
        _capturing = true; Prompt.Text = "press a key ... (Esc cancels)";
        List.Focus();
    }

    void Clear_Click(object sender, RoutedEventArgs e)
    {
        if (List.SelectedItem is Row r) { r.Key = ""; List.Items.Refresh(); }
    }

    void Window_PreviewKeyDown(object sender, KeyEventArgs e)
    {
        if (!_capturing) return;
        e.Handled = true;
        var key = e.Key == System.Windows.Input.Key.System ? e.SystemKey : e.Key;
        if (key == System.Windows.Input.Key.Escape) { _capturing = false; Prompt.Text = ""; return; }
        // modifiers alone are not keys; nor are the Windows keys (D4b, 11 Nov: "Can't die" ended up on the left Windows
        // key, VK5B, and fired whenever the Start key was pressed)
        if (key is System.Windows.Input.Key.LeftCtrl or System.Windows.Input.Key.RightCtrl or System.Windows.Input.Key.LeftShift
            or System.Windows.Input.Key.RightShift or System.Windows.Input.Key.LeftAlt or System.Windows.Input.Key.RightAlt
            or System.Windows.Input.Key.LWin or System.Windows.Input.Key.RWin) return;
        int vk = KeyInterop.VirtualKeyFromKey(key);
        var mods = Keyboard.Modifiers;
        var chord = new KeyChord(vk, mods.HasFlag(ModifierKeys.Control), mods.HasFlag(ModifierKeys.Shift), mods.HasFlag(ModifierKeys.Alt));
        if (!KeyChord.TryParse(chord.ToString(), out _)) { Prompt.Text = $"that key ({key}) can't be used"; return; }
        if (List.SelectedItem is Row r)
        {
            var text = chord.ToString();
            foreach (var other in _rows.Where(x => x != r && x.Key == text)) other.Key = "";   // one action per key
            r.Key = text;
            List.Items.Refresh();
        }
        _capturing = false; Prompt.Text = "";
    }

    void Defaults_Click(object sender, RoutedEventArgs e)
    {
        var d = Settings.DefaultHotkeys();
        foreach (var r in _rows) r.Key = d.TryGetValue(r.Action, out var k) ? k : "";
        List.Items.Refresh();
    }

    void Ok_Click(object sender, RoutedEventArgs e)
    {
        // every action, "" = unbound (so a cleared view key stays cleared: Settings.Upgrade only fills in missing ones)
        Result = _rows.ToDictionary(r => r.Action, r => r.Key);
        DialogResult = true;
    }
}

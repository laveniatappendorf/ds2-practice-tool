using System.IO.MemoryMappedFiles;

namespace DS2PracticeTool.Core;

/// <summary>Commands the view DLL runs from the link (dll\view\src\lib.rs, run_command). Each runs once, in the
/// game's next frame (draw pass 0).</summary>
public enum ViewCommand : uint
{
    Control = 1,    // a = mode (0 off, 1 hitboxes, 2 + player hurtbox, 3 + everyone's, 9 test box), b = pass (99 = keep)
    Layer = 2,      // a = 0 drawn, 1 contact
    Parts = 3,      // a = 1 hit model, 2 ragdoll, 3 both
    Time = 4,       // a = paused 0 / 1, b = hold (1 = full speed), c = frames to run now while paused
    Speed = 5,      // a = per cent, 5 to 100
    Dump = 6,       // write the next drawn frame's shapes to the DLL's log
    NextMode = 7, OtherLayer = 8, NextPass = 9, Pause = 10,
    Frames = 11,    // a = game frames on (pauses first)
    NextSpeed = 12,
    Lines = 13,     // a = 1 thin, 2 medium, 3 thick, 0 = the next one (DLL 0.10 on; medium / thick only from 0.11)
}

/// <summary>What the DLL publishes every frame (offsets +200 onwards of the block). From DLL 0.11, the game's draw
/// memory: its capacity and use (KB, 0 = not read), what our last drawn frame took (KB), shapes drawn thin instead
/// of thick and shapes left out in that frame (no room), frames cut short and draw copies the game refused (both
/// since loading; refused copies crashed the game in 0.10 and should stay 0). A 0.10 DLL leaves these 0.
/// From DLL 0.12, the on-screen label: its status (<see cref="ViewLink.LabelStatusText"/>), frames drawn since
/// loading, KB in the last frame, and the style it was drawn in (it steps down when the frame has no room).</summary>
public sealed record ViewState(uint Seq, uint Mode, uint Layer, uint Parts, uint Pass, bool Paused, uint Hold, uint Speed,
    uint Advance, bool TimeOk, bool SceneHook, bool WindowHasKeys, uint Draws, uint Normal, uint Phantom, uint Characters,
    uint Bodies, uint Frame, uint Held, uint Dumps, int PlayerHp, int IFrames, uint Calls, uint Commands, uint Lines,
    uint HeapKb, uint HeapUsedKb, uint OursKb, uint Thinned, uint LeftOut, uint Short, uint Failed,
    uint LabelStatus, uint LabelFrames, uint LabelKb, uint LabelStyle);

/// <summary>What the on-screen label should show (DLL 0.12): the text, the character to stand above (place 0), size
/// in thousandths of the screen height, style 0 white with a black edge / 1 white thick / 2 white thin, place 0
/// above the character / 1 top of the screen.</summary>
public sealed record LabelRequest(bool Show, string Text, ulong Chr, uint Size, uint Style, uint Place)
{
    public static readonly LabelRequest Hidden = new(false, "", 0, 0, 0, 0);
}

/// <summary>The shared memory block the view DLL makes when it loads: "Local\DS2PT_View_&lt;game pid&gt;", 4 KB.
/// Layout 1, as described at the top of dll\view\src\lib.rs:
/// +000 magic "DS2V", +004 layout, +008 DLL version, +00C status, +010 pid;
/// window -> DLL: +040 heartbeat (GetTickCount), +044 1 = the window reads the keys, +048 commands written,
/// +04C commands done (the DLL's), +050 16 slots of (id, a, b, c);
/// DLL -> window: +200 onwards (ViewState, in order);
/// window -> DLL, the label (0.12, dll\view\src\label.rs): +400 sequence (odd while being written), +404 show, +408
/// character (8 bytes), +410 size, +414 style, +418 place, +420 text (128 bytes, ASCII, 0-terminated).</summary>
public sealed class ViewLink : IDisposable
{
    public const uint Magic = 0x5632_5344, Layout = 1;
    public const int Size = 0x1000, Slots = 16;
    /// <summary>the first DLL that draws the label.</summary>
    public const uint LabelVersion = 0x000C00;
    public const int LabelTextMax = 127;
    const int OMagic = 0x00, OLayout = 0x04, OVersion = 0x08, OStatus = 0x0C, OPid = 0x10;
    const int OHeartbeat = 0x40, OAppKeys = 0x44, OWrite = 0x48, ORead = 0x4C, ORing = 0x50, OState = 0x200;
    public const int OLabelSeq = 0x400, OLabelShow = 0x404, OLabelChr = 0x408, OLabelSize = 0x410, OLabelStyle = 0x414,
        OLabelPlace = 0x418, OLabelText = 0x420;

    readonly MemoryMappedFile _file;
    readonly MemoryMappedViewAccessor _view;
    readonly object _gate = new();

    public int Pid { get; }
    public uint Version => _view.ReadUInt32(OVersion);
    public uint Status => _view.ReadUInt32(OStatus);
    /// <summary>commands sent and not yet run by the DLL.</summary>
    public uint Pending => _view.ReadUInt32(OWrite) - _view.ReadUInt32(ORead);

    ViewLink(MemoryMappedFile f, MemoryMappedViewAccessor v, int pid) { _file = f; _view = v; Pid = pid; }

    public static string NameFor(int pid) => $@"Local\DS2PT_View_{pid}";

    /// <summary>the DLL's block in that process, or null with the reason (not loaded, another layout).</summary>
    public static ViewLink? TryOpen(int pid, out string problem)
    {
        problem = "";
        MemoryMappedFile f;
        try { f = MemoryMappedFile.OpenExisting(NameFor(pid), MemoryMappedFileRights.ReadWrite); }
        catch (FileNotFoundException) { problem = "not loaded"; return null; }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { problem = $"can't open the link: {e.Message}"; return null; }
        try
        {
            var v = f.CreateViewAccessor(0, Size);
            uint magic = v.ReadUInt32(OMagic), layout = v.ReadUInt32(OLayout);
            if (magic == Magic && layout == Layout && v.ReadUInt32(OPid) == (uint)pid) return new ViewLink(f, v, pid);
            problem = magic != Magic ? "the link block is not ready" : layout != Layout ? $"the DLL speaks link layout {layout}, this window {Layout}: use matching builds"
                : "the link block names another process";
            v.Dispose();
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { problem = $"can't map the link: {e.Message}"; }
        f.Dispose();
        return null;
    }

    /// <summary>queue one command; false when all 16 slots are waiting (the DLL is not running frames: loading screen).</summary>
    public bool Send(ViewCommand c, uint a = 0, uint b = 0, uint d = 0)
    {
        lock (_gate)
        {
            uint w = _view.ReadUInt32(OWrite), r = _view.ReadUInt32(ORead);
            if (w - r >= Slots) return false;
            long slot = ORing + (w % Slots) * 16;
            _view.Write(slot, (uint)c); _view.Write(slot + 4, a); _view.Write(slot + 8, b); _view.Write(slot + 12, d);
            Interlocked.MemoryBarrier();            // the slot before the counter: the DLL reads the counter first
            _view.Write(OWrite, w + 1);
            return true;
        }
    }

    /// <summary>tell the DLL this window is alive (GetTickCount, the clock the DLL reads) and whether it reads the keys.</summary>
    public void Heartbeat(bool takeKeys)
    {
        _view.Write(OHeartbeat, (uint)Environment.TickCount);    // low 32 bits of GetTickCount64 = GetTickCount
        _view.Write(OAppKeys, takeKeys ? 1u : 0u);
    }

    public ViewState ReadState()
    {
        uint U(int i) => _view.ReadUInt32(OState + 4 * i);
        return new ViewState(U(0), U(1), U(2), U(3), U(4), U(5) != 0, U(6), U(7), U(8), U(9) != 0, U(10) != 0, U(11) != 0,
            U(12), U(13), U(14), U(15), U(16), U(17), U(18), U(19), (int)U(20), (int)U(21), U(22), U(23), Math.Max(U(24), 1u),
            U(25), U(26), U(27), U(28), U(29), U(30), U(31), U(32), U(33), U(34), U(35));
    }

    /// <summary>write the label (DLL 0.12). The sequence is odd while the fields change, so the DLL never draws half of
    /// an old text and half of a new one; it keeps the last whole text meanwhile.</summary>
    public void WriteLabel(LabelRequest r)
    {
        lock (_gate)
        {
            uint seq = _view.ReadUInt32(OLabelSeq);
            if (seq % 2 == 0) seq++;
            _view.Write(OLabelSeq, seq);
            Interlocked.MemoryBarrier();
            var text = LabelBytes(r.Text);
            var buf = new byte[LabelTextMax + 1];
            text.CopyTo(buf, 0);
            _view.WriteArray(OLabelText, buf, 0, buf.Length);
            _view.Write(OLabelChr, r.Chr);
            _view.Write(OLabelSize, r.Size);
            _view.Write(OLabelStyle, r.Style);
            _view.Write(OLabelPlace, r.Place);
            _view.Write(OLabelShow, r.Show ? 1u : 0u);
            Interlocked.MemoryBarrier();
            _view.Write(OLabelSeq, seq + 1);
        }
    }

    /// <summary>the text as the DLL's font can draw it: ASCII 32-126, at most 127 bytes. Accents are dropped (é ->
    /// e) and typographic punctuation becomes plain (’ -> ', “ -> ", – -> -, … -> ...); anything else becomes '?'.</summary>
    public static byte[] LabelBytes(string text)
    {
        var sb = new System.Text.StringBuilder();
        foreach (char c in text.Normalize(System.Text.NormalizationForm.FormD))
        {
            if (System.Globalization.CharUnicodeInfo.GetUnicodeCategory(c) == System.Globalization.UnicodeCategory.NonSpacingMark) continue;
            sb.Append(c switch
            {
                '‘' or '’' or '‛' or '′' => "'",
                '“' or '”' or '‟' or '″' => "\"",
                '‐' or '‑' or '‒' or '–' or '—' or '−' => "-",
                '…' => "...",
                ' ' or '\t' => " ",
                _ when c >= ' ' && c <= '~' => c.ToString(),
                _ => "?",
            });
        }
        var s = sb.ToString();
        if (s.Length > LabelTextMax) s = s[..LabelTextMax];
        return System.Text.Encoding.ASCII.GetBytes(s);
    }

    public static string LabelStatusText(uint s) => s switch
    {
        0 => "off",
        1 => "on screen",
        2 => "not drawn: no usable camera (see the view log)",
        3 => "not drawn: the target is gone, dead or has no hit model",
        4 => "not drawn: the spot is behind the camera",
        5 => "not drawn: no room in this frame's draw allowance",
        6 => "not drawn: no text",
        _ => $"status {s}",
    };

    public void Dispose()
    {
        try { _view.Write(OAppKeys, 0u); } catch (Exception) { }   // the DLL's own keys come back at once
        _view.Dispose();
        _file.Dispose();
    }

    public static string VersionText(uint v) => $"{v >> 16}.{(v >> 8) & 0xFF}.{v & 0xFF}";

    public static string StatusText(uint s) => s switch
    {
        0 => "loaded, not hooked yet",
        1 => "views and time control in place",
        2 => "views in place, no time control (the step table held something else)",
        3 => "did nothing: the game is not SOTFS 1.0.3.0",
        4 => "did nothing: the draw slot was taken (the probe DLL or another tool)",
        5 => "did nothing: could not unprotect the draw slot",
        6 => "did nothing: no exe module",
        _ => $"status {s}",
    };

    public static string ModeText(uint m) => m switch
    {
        0 => "off", 1 => "attack hitboxes", 2 => "hitboxes + my hurtbox", 3 => "hitboxes + everyone's hurtboxes", 9 => "test box", _ => $"mode {m}",
    };
}

using System.Buffers.Binary;
using System.Text.RegularExpressions;
using Microsoft.Win32;

namespace DS2PracticeTool.Core;

/// <summary>The same rule as the project's pcmem.py and the Boss Arena table: writes only while Steam is offline
/// (loginusers.vdf WantsOfflineMode = 1 for the most recent account, or since 18 Nov 2026: the Steam client running
/// with no outside TCP connection) AND the game has no TCP connection to anything but this machine.</summary>
public static class OfflineGate
{
    public record Result(bool Ok, bool? SteamOffline, IReadOnlyList<string> Connections)
    {
        public string Describe() => Ok ? "offline"
            : SteamOffline != true ? $"Steam is not in offline mode{(SteamOffline == null ? " (setting not found)" : "")}"
            : $"the game has {Connections.Count} network connection(s): {string.Join(", ", Connections.Take(3))}";
    }

    /// <summary>Steam counts as offline when loginusers.vdf says so, OR when steam.exe is running and no Steam process
    /// (steam / steamwebhelper / steamservice) has a TCP connection off this machine. Added 18 Nov 2026: Steam was in
    /// offline mode (confirmed by the author; steam.exe and its web helper had no outside connections) while loginusers.vdf
    /// still said WantsOfflineMode 0, so the file flag alone refused the tool.</summary>
    public static Result Check(int pid)
    {
        var steam = SteamOfflineSetting();
        var conns = TcpConnections(pid);
        bool steamOff = steam == true;
        if (!steamOff)
        {
            var (running, steamConns) = SteamClientConnections();
            steamOff = running && steamConns.Count == 0;
        }
        return new Result(steamOff && conns.Count == 0, steamOff ? true : steam, conns);
    }

    /// <summary>(steam.exe running?, the outside TCP connections of steam.exe / steamwebhelper.exe / steamservice.exe)</summary>
    public static (bool Running, List<string> Connections) SteamClientConnections()
    {
        bool running = false; var res = new List<string>();
        foreach (var name in new[] { "steam", "steamwebhelper", "steamservice" })
            foreach (var p in System.Diagnostics.Process.GetProcessesByName(name))
            {
                using (p)
                {
                    if (name == "steam") running = true;
                    res.AddRange(TcpConnections(p.Id).Select(c => $"{name}:{c}"));
                }
            }
        return (running, res);
    }

    public static string SteamFolder()
    {
        try
        {
            if (Registry.GetValue(@"HKEY_CURRENT_USER\Software\Valve\Steam", "SteamPath", null) is string s && s.Length > 0)
                return s.Replace('/', '\\');
        }
        catch (Exception) { }
        return @"C:\Program Files (x86)\Steam";
    }

    /// <summary>WantsOfflineMode of the most recent account in loginusers.vdf (else the first account); null if unknown.</summary>
    public static bool? SteamOfflineSetting()
    {
        var p = Path.Combine(SteamFolder(), "config", "loginusers.vdf");
        if (!File.Exists(p)) return null;
        string text;
        try { text = File.ReadAllText(p); } catch (IOException) { return null; }
        return ParseLoginUsers(text);
    }

    public static bool? ParseLoginUsers(string text)
    {
        bool? first = null;
        foreach (Match blk in Regex.Matches(text, "\"\\d{10,}\"\\s*\\{([^{}]*)\\}"))
        {
            var body = blk.Groups[1].Value;
            var m = Regex.Match(body, "\"WantsOfflineMode\"\\s+\"(\\d)\"");
            bool? v = m.Success ? m.Groups[1].Value == "1" : null;
            first ??= v;
            if (Regex.IsMatch(body, "\"MostRecent\"\\s+\"1\"")) return v;
        }
        return first;
    }

    /// <summary>the process's TCP connections whose remote end is not loopback / unspecified, as "ip:port".</summary>
    public static List<string> TcpConnections(int pid)
    {
        var res = new List<string>();
        foreach (var (af, rowLen) in new[] { (2, 24), (23, 56) })
        {
            int size = 0;
            Native.GetExtendedTcpTable(null, ref size, false, af, 5, 0);
            var buf = new byte[size + 4096]; size = buf.Length;
            if (Native.GetExtendedTcpTable(buf, ref size, false, af, 5, 0) != 0) continue;
            int n = BinaryPrimitives.ReadInt32LittleEndian(buf);
            for (int i = 0; i < n; i++)
            {
                int o = 4 + rowLen * i;
                if (af == 2)
                {
                    uint ra = BinaryPrimitives.ReadUInt32LittleEndian(buf.AsSpan(o + 12));
                    int rp = Port(BinaryPrimitives.ReadUInt32LittleEndian(buf.AsSpan(o + 16)));
                    int owner = BinaryPrimitives.ReadInt32LittleEndian(buf.AsSpan(o + 20));
                    byte b0 = (byte)ra;
                    if (owner == pid && b0 != 127 && ra != 0)
                        res.Add($"{(byte)ra}.{(byte)(ra >> 8)}.{(byte)(ra >> 16)}.{(byte)(ra >> 24)}:{rp}");
                }
                else
                {
                    var rip = buf.AsSpan(o + 24, 16);
                    int rp = Port(BinaryPrimitives.ReadUInt32LittleEndian(buf.AsSpan(o + 44)));
                    int owner = BinaryPrimitives.ReadInt32LittleEndian(buf.AsSpan(o + 52));
                    bool zero = rip.IndexOfAnyExcept((byte)0) < 0;
                    bool loop = rip[..15].IndexOfAnyExcept((byte)0) < 0 && rip[15] == 1;
                    if (owner == pid && !zero && !loop) res.Add($"[{Convert.ToHexString(rip)}]:{rp}");
                }
            }
        }
        return res;
    }

    static int Port(uint p) => (int)(((p & 0xFF) << 8) | ((p >> 8) & 0xFF));
}

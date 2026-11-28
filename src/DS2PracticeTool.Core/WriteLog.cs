namespace DS2PracticeTool.Core;

/// <summary>A log of every write to the game (time, what, address, old -> new bytes) and of notable events, in
/// logs\ next to the tool, one file per day. Never throws.</summary>
public static class WriteLog
{
    static readonly object Gate = new();
    public static string Folder { get; set; } = Path.Combine(AppContext.BaseDirectory, "logs");
    public static bool Enabled { get; set; } = true;

    public static void Write(string label, ulong addr, byte[] old, byte[] now) =>
        Line($"write\t{label}\t{addr:X}\t{Convert.ToHexString(old)} -> {Convert.ToHexString(now)}");

    public static void Event(string text) => Line($"event\t{text}");

    static void Line(string text)
    {
        if (!Enabled) return;
        try
        {
            lock (Gate)
            {
                Directory.CreateDirectory(Folder);
                File.AppendAllText(Path.Combine(Folder, $"ds2pt-{DateTime.Now:yyyy-MM-dd}.log"),
                    $"{DateTime.Now:HH:mm:ss.fff}\t{text}{Environment.NewLine}");
            }
        }
        catch (Exception) { }
    }
}

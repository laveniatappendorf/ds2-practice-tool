using System.Text;

namespace DS2PracticeTool.Core;

/// <summary>"Repeat attack": a code hook in the ChrAi update, where an attack the AI asked for (ChrAi + 0x350 bit 0,
/// id at ChrAi + 0x35C, set by the AI command 1:5204 through the setters at 0x14012601B / 0x1404264A0) is handed to
/// the character's animation network (attack id -> [ChrAi + 0x40] + 0x50, request 3; ids 50-56 -> +0x54, request 4).
/// Found 2026-11-06 from the exe (static reading only; NOT yet tested live).
///
/// At 0x14042783A the game does  mov ecx, [rdi + 0x35C] ; mov r8b, 1  (9 bytes, rdi = ChrAi). Those become a jump to
/// a cave that looks the ChrAi up in a table of {ChrAi, attack id}; on a match (and when the id the AI asked for is not
/// in the excluded set, e.g. 30 / 31 side steps) it replaces the id, writes it back to +0x35C and counts a hit. rax
/// and rdx are free there (both are overwritten before use); flags are set again by the cmp that follows.</summary>
public sealed class RepeatHook
{
    // the bytes from "cmp dword [rdi+0x35C], 0x3E" (attack 62 = pick from a list) to "cmp eax, 6"; the patch site is
    // "mov ecx, [rdi+0x35C]" at +0x27
    public const string SitePattern =
        "83 BF 5C 03 00 00 3E 75 ?? 48 8D 8F C8 02 00 00 E8 ?? ?? ?? ?? 48 8D 8F C8 02 00 00 89 87 5C 03 00 00 " +
        "E8 ?? ?? ?? ?? 8B 8F 5C 03 00 00 41 B0 01 8D 41 CE 83 F8 06";
    public const string PatchedPattern =
        "83 BF 5C 03 00 00 3E 75 ?? 48 8D 8F C8 02 00 00 E8 ?? ?? ?? ?? 48 8D 8F C8 02 00 00 89 87 5C 03 00 00 " +
        "E8 ?? ?? ?? ?? E9 ?? ?? ?? ?? 90 90 90 90 8D 41 CE 83 F8 06";
    public const int SiteOffset = 0x27, SiteLen = 9;
    public static readonly byte[] Original = [0x8B, 0x8F, 0x5C, 0x03, 0x00, 0x00, 0x41, 0xB0, 0x01];
    public static readonly byte[] Magic = Encoding.ASCII.GetBytes("DS2PT-REPEAT-v1\0");
    public const int MaxEntries = 32;
    // cave layout
    public const int OffMagic = 0x100, OffOrig = 0x110, OffCount = 0x120, OffHits = 0x124, OffMask = 0x128,
        OffLastAsked = 0x130, OffTable = 0x140, CaveSize = 0x1000;

    readonly Game _g;
    readonly ICodeMemory _m;
    public ulong Site { get; private set; }
    public ulong Cave { get; private set; }
    public bool Installed { get; private set; }

    public RepeatHook(Game g, ICodeMemory m) { _g = g; _m = m; }

    /// <summary>the cave's bytes for a cave at <paramref name="cave"/> returning to <paramref name="site"/> + 9.</summary>
    public static byte[] BuildCave(ulong cave, ulong site)
    {
        var a = new Asm(cave);
        a.Bytes(0x8B, 0x8F, 0x5C, 0x03, 0x00, 0x00);          // mov ecx, [rdi+0x35C]     (the id the AI asked for)
        a.Bytes(0x83, 0xF9, 0x3F);                            // cmp ecx, 63
        a.Jmp8(0x77, "search");                               // ja search                (no exclusion above 63)
        a.RipOp([0x48, 0x8B, 0x05], "mask");                  // mov rax, [rip+mask]
        a.Bytes(0x48, 0x0F, 0xA3, 0xC8);                      // bt rax, rcx
        a.Jmp8(0x72, "done");                                 // jc done                  (excluded: leave it)
        a.Label("search");
        a.RipOp([0x48, 0x8D, 0x05], "table");                 // lea rax, [rip+table]
        a.RipOp([0x8B, 0x15], "count");                       // mov edx, [rip+count]
        a.Label("loop");
        a.Bytes(0x85, 0xD2);                                  // test edx, edx
        a.Jmp8(0x74, "done");                                 // jz done
        a.Bytes(0x48, 0x39, 0x38);                            // cmp [rax], rdi
        a.Jmp8(0x74, "hit");                                  // je hit
        a.Bytes(0x48, 0x83, 0xC0, 0x10);                      // add rax, 16
        a.Bytes(0xFF, 0xCA);                                  // dec edx
        a.Jmp8(0xEB, "loop");                                 // jmp loop
        a.Label("hit");
        a.RipOp([0x89, 0x0D], "lastasked");                   // mov [rip+lastasked], ecx
        a.Bytes(0x8B, 0x48, 0x08);                            // mov ecx, [rax+8]         (the latched id)
        a.Bytes(0x89, 0x8F, 0x5C, 0x03, 0x00, 0x00);          // mov [rdi+0x35C], ecx
        a.RipOp([0xF0, 0xFF, 0x05], "hits");                  // lock inc dword [rip+hits]
        a.Label("done");
        a.Bytes(0x41, 0xB0, 0x01);                            // mov r8b, 1               (the other replaced instruction)
        a.JmpAbs(site + SiteLen);                             // back to lea eax, [rcx-0x32]
        if (a.Length > OffMagic) throw new InvalidOperationException("cave code too long");
        while (a.Length < OffMagic) a.Bytes(0xCC);
        a.Label("magic").Bytes(Magic);
        a.Label("orig").Bytes(Original).Bytes(new byte[OffCount - OffOrig - Original.Length]);
        a.Label("count").Bytes(0, 0, 0, 0);
        a.Label("hits").Bytes(0, 0, 0, 0);
        a.Label("mask").Bytes(new byte[8]);
        a.Label("lastasked").Bytes(0xFF, 0xFF, 0xFF, 0xFF).Bytes(new byte[OffTable - OffLastAsked - 4]);
        a.Label("table").Bytes(new byte[16 * MaxEntries]);
        if (a.Offset("count") != OffCount || a.Offset("mask") != OffMask || a.Offset("table") != OffTable)
            throw new InvalidOperationException("cave layout mismatch");
        return a.Build();
    }

    /// <summary>finds the site (or a cave this tool left behind), builds the cave, puts the jump in. Throws with a
    /// reason when the exe does not look as expected.</summary>
    public void Install()
    {
        if (Installed) return;
        var hits = _g.Image.FindAll(SitePattern);
        if (hits.Count == 1)
        {
            Site = hits[0] + SiteOffset;
            if (!_m.Read(Site, SiteLen).AsSpan().SequenceEqual(Original)) throw new MemoryException("repeat hook: unexpected bytes at the site");
            Cave = _m.AllocNear(Site, CaveSize);
            if (Cave == 0) throw new MemoryException("repeat hook: no free memory near the game's code");
            _m.Write(Cave, BuildCave(Cave, Site));
            WriteLog.Event($"repeat hook: cave {Cave:X} for site {Site:X}");
            var patch = Asm.JumpPatch(Site, Cave, SiteLen);
            if (!_m.WithThreadsSuspended([(Site, SiteLen)], () => _m.Write(Site, patch)))
                throw new MemoryException("repeat hook: the game kept running the site; not patched");
            WriteLog.Write("repeat hook: jump to cave", Site, Original, patch);
            Installed = true;
            return;
        }
        var old = _g.Image.FindAll(PatchedPattern);   // the code section image was read at attach: a hook from an earlier run
        if (old.Count == 1)
        {
            Site = old[0] + SiteOffset;
            var cur = _m.Read(Site, 5);
            long rel = BitConverter.ToInt32(cur, 1);
            ulong cave = (ulong)((long)Site + 5 + rel);
            if (cur[0] == 0xE9 && _m.Read(cave + OffMagic, Magic.Length).AsSpan().SequenceEqual(Magic))
            {
                Cave = cave; Installed = true;
                WriteLog.Event($"repeat hook: reusing the cave {Cave:X} left at {Site:X}");
                return;
            }
        }
        throw new MemoryException($"repeat hook: site not found ({hits.Count} matches; not the 1.0.3.0 exe?)");
    }

    /// <summary>puts the original instructions back (the cave stays allocated: a game thread may be inside it).</summary>
    public void Uninstall()
    {
        if (!Installed) return;
        SetTable([], 0);
        var now = _m.Read(Site, SiteLen);
        if (now[0] == 0xE9 && _m.WithThreadsSuspended([(Site, SiteLen)], () => _m.Write(Site, Original)))
            WriteLog.Write("repeat hook: original code back", Site, now, Original);
        Installed = false;
    }

    /// <summary>the table: each ChrAi asking for an attack whose id is not in <paramref name="excludedMask"/> (bit n =
    /// id n, 0-63) gets the given id instead. Count goes to 0 first and is set last, so the game never reads a half-written entry.</summary>
    public void SetTable(IReadOnlyList<(ulong ChrAi, int Attack)> entries, ulong excludedMask)
    {
        if (Cave == 0) return;
        if (entries.Count > MaxEntries) entries = entries.Take(MaxEntries).ToList();
        _m.Write(Cave + OffCount, MemoryExt.U32Bytes(0));
        _m.Write(Cave + OffMask, MemoryExt.U64Bytes(excludedMask));
        if (entries.Count > 0)
        {
            var t = new byte[16 * entries.Count];
            for (int i = 0; i < entries.Count; i++)
            {
                MemoryExt.U64Bytes(entries[i].ChrAi).CopyTo(t, 16 * i);
                MemoryExt.I32Bytes(entries[i].Attack).CopyTo(t, 16 * i + 8);
            }
            _m.Write(Cave + OffTable, t);
            _m.Write(Cave + OffCount, MemoryExt.U32Bytes((uint)entries.Count));
        }
    }

    public uint Hits => Cave == 0 ? 0 : _m.U32(Cave + OffHits);
    public int LastAsked => Cave == 0 ? -1 : _m.I32(Cave + OffLastAsked);

    public static ulong Mask(IEnumerable<int> excluded)
    {
        ulong m = 0;
        foreach (var id in excluded) if (id is >= 0 and < 64) m |= 1UL << id;
        return m;
    }
}

using System.Buffers.Binary;
using System.Text;

namespace DS2PracticeTool.Core;

/// <summary>The game module as loaded: its sections (read once), byte-pattern search in its code, and MSVC RTTI
/// (class name of an object from its vtable; the vtable of a class by name).</summary>
public sealed class ModuleImage
{
    public record Section(string Name, ulong Va, int Size, byte[] Data);

    public ulong Base { get; }
    public IReadOnlyList<Section> Sections { get; }
    readonly IMemory _m;
    readonly Dictionary<ulong, string?> _classOfVtable = new();
    readonly Dictionary<string, ulong> _vtableOfClass = new();

    public ModuleImage(IMemory m, ulong moduleBase)
    {
        _m = m; Base = moduleBase;
        var hdr = m.Read(moduleBase, 0x1000);
        int pe = BinaryPrimitives.ReadInt32LittleEndian(hdr.AsSpan(0x3C));
        if (hdr[pe] != 'P' || hdr[pe + 1] != 'E') throw new MemoryException("not a PE image");
        int nsec = BinaryPrimitives.ReadUInt16LittleEndian(hdr.AsSpan(pe + 6));
        int opt = BinaryPrimitives.ReadUInt16LittleEndian(hdr.AsSpan(pe + 20));
        var list = new List<Section>();
        for (int i = 0; i < nsec; i++)
        {
            int o = pe + 24 + opt + 40 * i;
            string name = Encoding.ASCII.GetString(hdr, o, 8).TrimEnd('\0');
            int vsize = BinaryPrimitives.ReadInt32LittleEndian(hdr.AsSpan(o + 8));
            uint va = BinaryPrimitives.ReadUInt32LittleEndian(hdr.AsSpan(o + 12));
            if (name is ".text" or ".rdata" or ".data")
                list.Add(new Section(name, moduleBase + va, vsize, ReadLoose(m, moduleBase + va, vsize)));
        }
        Sections = list;
    }

    /// <summary>a section's bytes; pages that cannot be read come back as zeros.</summary>
    static byte[] ReadLoose(IMemory m, ulong a, int n)
    {
        var buf = new byte[n];
        for (int off = 0; off < n; off += 0x1000)
        {
            int len = Math.Min(0x1000, n - off);
            try { m.Read(a + (ulong)off, len).CopyTo(buf, off); } catch (MemoryException) { }
        }
        return buf;
    }

    /// <summary>the first .text section (the game's code; the second one belongs to the Steam wrapper).</summary>
    public Section Text => Sections.First(s => s.Name == ".text");

    /// <summary>every address in the first .text section where the pattern ("48 8B 05 ?? ..") matches.</summary>
    public List<ulong> FindAll(string pattern)
    {
        var (bytes, mask) = ParsePattern(pattern);
        var res = new List<ulong>();
        var d = Text.Data.AsSpan();
        int first = Array.IndexOf(mask, true);
        if (first < 0) return res;
        int pos = 0;
        while (true)
        {
            int k = d[(pos + first)..].IndexOf(bytes[first]);
            if (k < 0) break;
            int start = pos + k;
            if (start + bytes.Length > d.Length) break;
            bool ok = true;
            for (int i = 0; i < bytes.Length && ok; i++) ok = !mask[i] || d[start + i] == bytes[i];
            if (ok) res.Add(Text.Va + (ulong)start);
            pos = start + 1;
            if (pos + first >= d.Length) break;
        }
        return res;
    }

    /// <summary>the one match of the pattern, or throws (none or several).</summary>
    public ulong FindOne(string pattern, string what)
    {
        var hits = FindAll(pattern);
        if (hits.Count != 1) throw new MemoryException($"{what}: {hits.Count} matches of its byte pattern (want 1)");
        return hits[0];
    }

    /// <summary>a RIP-relative target: the 32-bit displacement at instruction + dispOffset, from the instruction's end.</summary>
    public ulong RipTarget(ulong instruction, int dispOffset, int instructionLength)
    {
        var sec = Text;
        int i = (int)(instruction - sec.Va);
        int disp = BinaryPrimitives.ReadInt32LittleEndian(sec.Data.AsSpan(i + dispOffset));
        return (ulong)((long)instruction + instructionLength + disp);
    }

    public static (byte[] Bytes, bool[] Mask) ParsePattern(string pattern)
    {
        var parts = pattern.Split(' ', StringSplitOptions.RemoveEmptyEntries);
        var b = new byte[parts.Length]; var mk = new bool[parts.Length];
        for (int i = 0; i < parts.Length; i++)
        {
            if (parts[i] is "??" or "?") continue;
            b[i] = Convert.ToByte(parts[i], 16); mk[i] = true;
        }
        return (b, mk);
    }

    bool InModule(ulong a) => Sections.Any(s => a >= s.Va && a < s.Va + (ulong)s.Size);

    /// <summary>the RTTI class name of the object at obj ("CharacterCtrl"), or null if it does not have one.</summary>
    public string? ClassOf(ulong obj)
    {
        ulong vt = _m.TryU64(obj);
        if (vt == 0) return null;
        if (_classOfVtable.TryGetValue(vt, out var cached)) return cached;
        string? name = null;
        try
        {
            if (InModule(vt))
            {
                ulong col = _m.U64(vt - 8);
                if (InModule(col) && _m.I32(col) == 1)
                {
                    ulong td = Base + _m.U32(col + 0xC);
                    var raw = _m.Ascii(td + 0x10, 120);
                    name = raw.StartsWith(".?AV") && raw.EndsWith("@@") ? raw[4..^2] : raw;
                }
            }
        }
        catch (MemoryException) { name = null; }
        if (_classOfVtable.Count < 100000) _classOfVtable[vt] = name;
        return name;
    }

    /// <summary>the address of the vtable of a class (its complete object locator with offset 0), or 0.</summary>
    public ulong VtableOf(string className)
    {
        if (_vtableOfClass.TryGetValue(className, out var v)) return v;
        v = 0;
        var needle = Encoding.ASCII.GetBytes($".?AV{className}@@\0");
        ulong td = 0;
        foreach (var s in Sections.Where(s => s.Name == ".data"))
        {
            int k = s.Data.AsSpan().IndexOf(needle);
            if (k >= 0) { td = s.Va + (ulong)k - 0x10; break; }
        }
        if (td != 0)
        {
            uint tdRva = (uint)(td - Base);
            var rdata = Sections.First(s => s.Name == ".rdata");
            var d = rdata.Data;
            for (int i = 0; i + 24 <= d.Length; i += 4)
            {
                // complete object locator {signature 1, offset, cd offset, type descriptor rva, hierarchy rva, self rva}
                if (BinaryPrimitives.ReadUInt32LittleEndian(d.AsSpan(i + 12)) != tdRva) continue;
                if (BinaryPrimitives.ReadInt32LittleEndian(d.AsSpan(i)) != 1) continue;
                if (BinaryPrimitives.ReadInt32LittleEndian(d.AsSpan(i + 4)) != 0) continue;
                ulong col = rdata.Va + (ulong)i;
                if (BinaryPrimitives.ReadUInt32LittleEndian(d.AsSpan(i + 20)) != (uint)(col - Base)) continue;
                var colBytes = new byte[8]; BinaryPrimitives.WriteUInt64LittleEndian(colBytes, col);
                for (int j = 0; j + 8 <= d.Length; j += 8)
                {
                    if (!d.AsSpan(j, 8).SequenceEqual(colBytes)) continue;
                    v = rdata.Va + (ulong)j + 8;
                    break;
                }
                if (v != 0) break;
            }
        }
        _vtableOfClass[className] = v;
        return v;
    }
}

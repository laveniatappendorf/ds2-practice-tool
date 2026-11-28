using System.Buffers.Binary;

namespace DS2PracticeTool.Core;

/// <summary>A tiny x64 code builder for hook caves: raw bytes plus labels, with rel8 / rel32 jumps and RIP-relative
/// operands fixed up at Build. Code is placed at a known address, so jumps out of the cave are rel32 to absolute
/// targets (the cave sits within 1.5 GB of the game's code).</summary>
public sealed class Asm(ulong origin)
{
    readonly List<byte> _b = new();
    readonly Dictionary<string, int> _labels = new();
    readonly List<(int At, string Label, int Size, int End)> _fix = new();     // rel8 / rel32 to a label
    readonly List<(int At, ulong Target)> _abs = new();                        // rel32 to an absolute address

    public ulong Origin => origin;
    public int Length => _b.Count;

    public Asm Bytes(params byte[] b) { _b.AddRange(b); return this; }
    public Asm Label(string name) { _labels[name] = _b.Count; return this; }

    /// <summary>bytes of an instruction whose last 4 bytes before <paramref name="tail"/> are a RIP-relative
    /// displacement to a label, e.g. RipOp([0x48, 0x8B, 0x05], "data") = mov rax, [rip + data].</summary>
    public Asm RipOp(byte[] opcode, string label, params byte[] tail)
    {
        _b.AddRange(opcode);
        int at = _b.Count;
        _b.AddRange(new byte[4]);
        _b.AddRange(tail);
        _fix.Add((at, label, 4, _b.Count));
        return this;
    }

    /// <summary>a short jump / jcc (opcode 0xEB or 0x7x) to a label.</summary>
    public Asm Jmp8(byte opcode, string label)
    {
        _b.Add(opcode); int at = _b.Count; _b.Add(0);
        _fix.Add((at, label, 1, _b.Count));
        return this;
    }

    /// <summary>jmp rel32 to an absolute address.</summary>
    public Asm JmpAbs(ulong target)
    {
        _b.Add(0xE9); int at = _b.Count; _b.AddRange(new byte[4]);
        _abs.Add((at, target));
        return this;
    }

    public Asm Align(int n, byte fill = 0xCC)
    {
        while (_b.Count % n != 0) _b.Add(fill);
        return this;
    }

    public int Offset(string label) => _labels[label];
    public ulong Address(string label) => origin + (ulong)_labels[label];

    public byte[] Build()
    {
        var b = _b.ToArray();
        foreach (var (at, label, size, end) in _fix)
        {
            if (!_labels.TryGetValue(label, out var to)) throw new InvalidOperationException($"no label {label}");
            long rel = to - end;
            if (size == 1)
            {
                if (rel is < -128 or > 127) throw new InvalidOperationException($"short jump to {label} out of range");
                b[at] = (byte)(sbyte)rel;
            }
            else BinaryPrimitives.WriteInt32LittleEndian(b.AsSpan(at), (int)rel);
        }
        foreach (var (at, target) in _abs)
        {
            long rel = (long)target - (long)(origin + (ulong)at + 4);
            if (rel is < int.MinValue or > int.MaxValue) throw new InvalidOperationException("jump target out of rel32 range");
            BinaryPrimitives.WriteInt32LittleEndian(b.AsSpan(at), (int)rel);
        }
        return b;
    }

    /// <summary>the 5-byte jmp rel32 from <paramref name="from"/> to <paramref name="to"/>, padded with nops to n bytes.</summary>
    public static byte[] JumpPatch(ulong from, ulong to, int n)
    {
        long rel = (long)to - (long)(from + 5);
        if (rel is < int.MinValue or > int.MaxValue) throw new InvalidOperationException("cave out of rel32 range");
        var b = new byte[n];
        b[0] = 0xE9; BinaryPrimitives.WriteInt32LittleEndian(b.AsSpan(1), (int)rel);
        for (int i = 5; i < n; i++) b[i] = 0x90;
        return b;
    }
}

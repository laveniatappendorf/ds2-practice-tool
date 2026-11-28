using System.Buffers.Binary;
using System.Text;

namespace DS2PracticeTool.Core;

/// <summary>A failed read or write of game memory (an address that is not mapped, a process that has gone).</summary>
public class MemoryException(string message) : Exception(message);

/// <summary>Access to a 64-bit little-endian address space: the game process, or a fake one in the offline tests.</summary>
public interface IMemory
{
    /// <summary>n bytes at addr; throws MemoryException if any of them cannot be read.</summary>
    byte[] Read(ulong addr, int n);

    /// <summary>reads n bytes at addr into buf (no new array: the character search reads ~270 MB each pass).</summary>
    void ReadInto(ulong addr, byte[] buf, int n) => Read(addr, n).CopyTo(buf, 0);

    /// <summary>writes data at addr (code pages included); throws MemoryException on failure.</summary>
    void Write(ulong addr, byte[] data);

    /// <summary>the committed, readable regions [(start, size)] inside [lo, hi): what a heap search reads.</summary>
    IEnumerable<(ulong Start, ulong Size)> Regions(ulong lo, ulong hi);

    /// <summary>the allocation (VirtualAlloc block) that contains addr: [(start, size)] of its readable regions.</summary>
    IEnumerable<(ulong Start, ulong Size)> AllocationOf(ulong addr);
}

/// <summary>What a code hook needs beyond reads and writes: a page near the game's code, and a moment when no game
/// thread is executing the bytes being replaced.</summary>
public interface ICodeMemory : IMemory
{
    /// <summary>a new read-write-execute block within 1.5 GB of target (for 5-byte jumps), or 0.</summary>
    ulong AllocNear(ulong target, int size);

    /// <summary>runs act with the game's threads suspended and none inside the given ranges; false if it never could.</summary>
    bool WithThreadsSuspended(IReadOnlyList<(ulong Start, int Len)> ranges, Action act);
}

/// <summary>The attached game: memory plus what the engine needs to know about the process.</summary>
public interface IGameProcess : ICodeMemory, IDisposable
{
    int Pid { get; }
    ulong ModuleBase { get; }
    int ModuleSize { get; }
    string ExePath { get; }
    bool Alive { get; }
    bool Writable { get; }
    void EnableWrites();
    void DisableWrites();
}

public static class MemoryExt
{
    public static ulong U64(this IMemory m, ulong a) => BinaryPrimitives.ReadUInt64LittleEndian(m.Read(a, 8));
    public static uint U32(this IMemory m, ulong a) => BinaryPrimitives.ReadUInt32LittleEndian(m.Read(a, 4));
    public static int I32(this IMemory m, ulong a) => BinaryPrimitives.ReadInt32LittleEndian(m.Read(a, 4));
    public static ushort U16(this IMemory m, ulong a) => BinaryPrimitives.ReadUInt16LittleEndian(m.Read(a, 2));
    public static byte U8(this IMemory m, ulong a) => m.Read(a, 1)[0];
    public static float F32(this IMemory m, ulong a) => BinaryPrimitives.ReadSingleLittleEndian(m.Read(a, 4));

    public static float[] F32s(this IMemory m, ulong a, int n)
    {
        var b = m.Read(a, 4 * n); var r = new float[n];
        for (int i = 0; i < n; i++) r[i] = BinaryPrimitives.ReadSingleLittleEndian(b.AsSpan(4 * i));
        return r;
    }

    /// <summary>a pointer read that answers 0 instead of throwing (for chains through objects that may be gone).</summary>
    public static ulong TryU64(this IMemory m, ulong a)
    {
        if (a < 0x10000) return 0;
        try { return m.U64(a); } catch (MemoryException) { return 0; }
    }

    /// <summary>[[[start] + o1] + o2] ... with every offset followed by a read; 0 as soon as a link is null or unreadable.</summary>
    public static ulong Chain(this IMemory m, ulong start, params int[] offsets)
    {
        ulong a = start;
        foreach (var o in offsets)
        {
            a = m.TryU64(a + (ulong)(long)o);
            if (a == 0) return 0;
        }
        return a;
    }

    public static string Ascii(this IMemory m, ulong a, int max)
    {
        var b = m.Read(a, max); int n = Array.IndexOf(b, (byte)0);
        return Encoding.ASCII.GetString(b, 0, n < 0 ? max : n);
    }

    public static byte[] I32Bytes(int v) { var b = new byte[4]; BinaryPrimitives.WriteInt32LittleEndian(b, v); return b; }
    public static byte[] U32Bytes(uint v) { var b = new byte[4]; BinaryPrimitives.WriteUInt32LittleEndian(b, v); return b; }
    public static byte[] U64Bytes(ulong v) { var b = new byte[8]; BinaryPrimitives.WriteUInt64LittleEndian(b, v); return b; }

    public static byte[] F32Bytes(params float[] v)
    {
        var b = new byte[4 * v.Length];
        for (int i = 0; i < v.Length; i++) BinaryPrimitives.WriteSingleLittleEndian(b.AsSpan(4 * i), v[i]);
        return b;
    }
}

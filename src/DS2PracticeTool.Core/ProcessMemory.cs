using System.Diagnostics;
using System.Runtime.InteropServices;

namespace DS2PracticeTool.Core;

/// <summary>The running DarkSoulsII.exe, opened read-only; write rights are taken only through EnableWrites, which the
/// engine calls after the offline check has passed (and drops again when it fails).</summary>
public sealed class ProcessMemory : IGameProcess
{
    public const string ProcessName = "DarkSoulsII";
    public int Pid { get; }
    public ulong ModuleBase { get; }
    public int ModuleSize { get; }
    public string ExePath { get; }
    public bool Writable => _w != IntPtr.Zero;

    IntPtr _r, _w;

    ProcessMemory(Process p)
    {
        Pid = p.Id;
        var mod = p.MainModule ?? throw new MemoryException("no main module yet");
        ModuleBase = (ulong)mod.BaseAddress; ModuleSize = mod.ModuleMemorySize; ExePath = mod.FileName ?? "";
        _r = Native.OpenProcess(Native.PROCESS_VM_READ | Native.PROCESS_QUERY_INFORMATION, false, Pid);
        if (_r == IntPtr.Zero) throw new MemoryException($"OpenProcess (read) failed ({Marshal.GetLastWin32Error()})");
    }

    /// <summary>why the last TryOpen found the game but could not open it ("" when it was not running).</summary>
    public static string LastOpenProblem { get; private set; } = "";

    /// <summary>the game process if it is running and its module list is ready, else null.</summary>
    public static ProcessMemory? TryOpen()
    {
        LastOpenProblem = "";
        foreach (var p in Process.GetProcessesByName(ProcessName))
        {
            try { return new ProcessMemory(p); }
            catch (Exception e) { LastOpenProblem = e.Message; /* starting up, exiting, or running as administrator */ }
            finally { p.Dispose(); }
        }
        return null;
    }

    public bool Alive => Native.GetExitCodeProcess(_r, out var c) && c == Native.STILL_ACTIVE;

    public void EnableWrites()
    {
        if (_w != IntPtr.Zero) return;
        _w = Native.OpenProcess(Native.PROCESS_VM_READ | Native.PROCESS_VM_WRITE | Native.PROCESS_VM_OPERATION
                                | Native.PROCESS_QUERY_INFORMATION, false, Pid);
        if (_w == IntPtr.Zero) throw new MemoryException($"OpenProcess (write) failed ({Marshal.GetLastWin32Error()})");
    }

    public void DisableWrites()
    {
        if (_w != IntPtr.Zero) { Native.CloseHandle(_w); _w = IntPtr.Zero; }
    }

    public byte[] Read(ulong addr, int n)
    {
        var buf = new byte[n];
        if (n == 0) return buf;
        if (!Native.ReadProcessMemory(_r, (IntPtr)(long)addr, buf, n, out var done) || done != n)
            throw new MemoryException($"read {n} bytes at {addr:X} failed");
        return buf;
    }

    public void ReadInto(ulong addr, byte[] buf, int n)
    {
        if (!Native.ReadProcessMemory(_r, (IntPtr)(long)addr, buf, n, out var done) || done != n)
            throw new MemoryException($"read {n} bytes at {addr:X} failed");
    }

    public void Write(ulong addr, byte[] data)
    {
        if (_w == IntPtr.Zero) throw new MemoryException("writes are off (offline check not passed)");
        if (Native.WriteProcessMemory(_w, (IntPtr)(long)addr, data, data.Length, out var done) && done == data.Length) return;
        // a code or read-only page: lift the protection for the write, then put it back
        if (!Native.VirtualProtectEx(_w, (IntPtr)(long)addr, data.Length, Native.PAGE_EXECUTE_READWRITE, out var old))
            throw new MemoryException($"write {data.Length} bytes at {addr:X} failed ({Marshal.GetLastWin32Error()})");
        try
        {
            if (!Native.WriteProcessMemory(_w, (IntPtr)(long)addr, data, data.Length, out done) || done != data.Length)
                throw new MemoryException($"write {data.Length} bytes at {addr:X} failed ({Marshal.GetLastWin32Error()})");
        }
        finally
        {
            Native.VirtualProtectEx(_w, (IntPtr)(long)addr, data.Length, old, out _);
            Native.FlushInstructionCache(_w, (IntPtr)(long)addr, data.Length);
        }
    }

    static bool Readable(in Native.MEMORY_BASIC_INFORMATION m) =>
        m.State == Native.MEM_COMMIT && (m.Protect & 0xEE) != 0 && (m.Protect & 0x101) == 0;   // not guard / no-access

    public IEnumerable<(ulong Start, ulong Size)> Regions(ulong lo, ulong hi)
    {
        ulong a = lo;
        while (a < hi && Native.VirtualQueryEx(_r, (IntPtr)(long)a, out var m, Marshal.SizeOf<Native.MEMORY_BASIC_INFORMATION>()) != 0)
        {
            if (Readable(m)) yield return (m.BaseAddress, m.RegionSize);
            var next = m.BaseAddress + m.RegionSize;
            if (next <= a) break;
            a = next;
        }
    }

    public IEnumerable<(ulong Start, ulong Size)> AllocationOf(ulong addr)
    {
        if (Native.VirtualQueryEx(_r, (IntPtr)(long)addr, out var m, Marshal.SizeOf<Native.MEMORY_BASIC_INFORMATION>()) == 0) yield break;
        ulong alloc = m.AllocationBase, a = alloc;
        while (Native.VirtualQueryEx(_r, (IntPtr)(long)a, out m, Marshal.SizeOf<Native.MEMORY_BASIC_INFORMATION>()) != 0
               && m.AllocationBase == alloc)
        {
            if (Readable(m)) yield return (m.BaseAddress, m.RegionSize);
            a = m.BaseAddress + m.RegionSize;
        }
    }

    /// <summary>a new executable page within 1.5 GB below or above the module, so a 5-byte jump reaches it; 0 if none.
    /// Never freed: a game thread may still be inside it after the hook is taken out.</summary>
    public ulong AllocNear(ulong target, int size)
    {
        if (_w == IntPtr.Zero) throw new MemoryException("writes are off (offline check not passed)");
        const ulong Gran = 0x10000, Reach = 0x60000000;
        for (int dir = -1; dir <= 1; dir += 2)
        {
            ulong a = target & ~(Gran - 1);
            for (int step = 0; step < 0x6000; step++)
            {
                a = dir < 0 ? a - Gran : a + Gran;
                if (a < 0x10000 || (dir < 0 && target - a > Reach) || (dir > 0 && a - target > Reach)) break;
                if (Native.VirtualQueryEx(_w, (IntPtr)(long)a, out var m, Marshal.SizeOf<Native.MEMORY_BASIC_INFORMATION>()) == 0) continue;
                if (m.State != Native.MEM_FREE) { a = dir < 0 ? (m.AllocationBase & ~(Gran - 1)) : ((m.BaseAddress + m.RegionSize + Gran - 1) & ~(Gran - 1)) - Gran; continue; }
                var p = Native.VirtualAllocEx(_w, (IntPtr)(long)a, size, Native.MEM_COMMIT | Native.MEM_RESERVE, Native.PAGE_EXECUTE_READWRITE);
                if (p != IntPtr.Zero) return (ulong)p;
            }
        }
        return 0;
    }

    /// <summary>runs <paramref name="act"/> with every game thread suspended and none of them executing inside any of
    /// <paramref name="ranges"/> (tries again a few times if one is); returns false if that never happened.</summary>
    public bool WithThreadsSuspended(IReadOnlyList<(ulong Start, int Len)> ranges, Action act)
    {
        for (int attempt = 0; attempt < 20; attempt++)
        {
            var held = new List<IntPtr>();
            bool clear = true;
            var snap = Native.CreateToolhelp32Snapshot(Native.TH32CS_SNAPTHREAD, 0);
            try
            {
                var e = new Native.THREADENTRY32 { dwSize = (uint)Marshal.SizeOf<Native.THREADENTRY32>() };
                for (bool ok = Native.Thread32First(snap, ref e); ok; ok = Native.Thread32Next(snap, ref e))
                {
                    if (e.th32OwnerProcessID != (uint)Pid) continue;
                    var t = Native.OpenThread(Native.THREAD_SUSPEND_RESUME | Native.THREAD_GET_CONTEXT | Native.THREAD_QUERY_INFORMATION, false, e.th32ThreadID);
                    if (t == IntPtr.Zero) continue;
                    if (Native.SuspendThread(t) == uint.MaxValue) { Native.CloseHandle(t); continue; }
                    held.Add(t);
                    var rip = ThreadRip(t);
                    if (rip == null) continue;              // context not readable: the thread is in the kernel
                    foreach (var (s, len) in ranges)
                        if (rip >= s && rip < s + (ulong)len) clear = false;
                }
                if (clear) { act(); return true; }
            }
            finally
            {
                Native.CloseHandle(snap);
                foreach (var t in held) { Native.ResumeThread(t); Native.CloseHandle(t); }
            }
            Thread.Sleep(2);
        }
        return false;
    }

    /// <summary>a suspended thread's instruction pointer (CONTEXT_CONTROL; the 1232-byte x64 CONTEXT, 16-aligned).</summary>
    static ulong? ThreadRip(IntPtr thread)
    {
        var raw = Marshal.AllocHGlobal(1232 + 16);
        try
        {
            var ctx = (IntPtr)(((long)raw + 15) & ~15L);
            for (int i = 0; i < 1232; i += 8) Marshal.WriteInt64(ctx, i, 0);
            Marshal.WriteInt32(ctx, 0x30, 0x100001);                       // ContextFlags = CONTEXT_AMD64 | CONTEXT_CONTROL
            return Native.GetThreadContext(thread, ctx) ? (ulong)Marshal.ReadInt64(ctx, 0xF8) : null;   // Rip
        }
        finally { Marshal.FreeHGlobal(raw); }
    }

    public void Dispose()
    {
        DisableWrites();
        if (_r != IntPtr.Zero) { Native.CloseHandle(_r); _r = IntPtr.Zero; }
    }
}

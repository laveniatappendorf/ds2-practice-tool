using System.Buffers.Binary;
using DS2PracticeTool.Core;

namespace DS2PracticeTool.Tests;

/// <summary>A fake address space: the real DarkSoulsII.exe mapped section by section at 0x140000000 (so the byte
/// patterns and RTTI are the real ones), plus heap blocks the tests fill with fake game objects.</summary>
public sealed class FakeMemory : IGameProcess
{
    readonly SortedDictionary<ulong, byte[]> _regions = new();
    public List<(ulong Addr, byte[] Data)> Writes { get; } = new();
    public int Pid => 4242;
    public ulong ModuleBase { get; }
    public int ModuleSize { get; set; } = Game.ImageSize103;
    public string ExePath { get; }
    public bool Alive { get; set; } = true;
    public bool Writable { get; private set; }
    public int SuspendCalls;
    ulong _nextAlloc;

    public FakeMemory(string exe)
    {
        ExePath = exe;
        ModuleBase = 0x140000000;
        var f = File.ReadAllBytes(exe);
        int pe = BinaryPrimitives.ReadInt32LittleEndian(f.AsSpan(0x3C));
        int nsec = BinaryPrimitives.ReadUInt16LittleEndian(f.AsSpan(pe + 6));
        int opt = BinaryPrimitives.ReadUInt16LittleEndian(f.AsSpan(pe + 20));
        Map(ModuleBase, f.AsSpan(0, 0x1000).ToArray());
        for (int i = 0; i < nsec; i++)
        {
            int o = pe + 24 + opt + 40 * i;
            int vs = BinaryPrimitives.ReadInt32LittleEndian(f.AsSpan(o + 8));
            uint va = BinaryPrimitives.ReadUInt32LittleEndian(f.AsSpan(o + 12));
            int rs = BinaryPrimitives.ReadInt32LittleEndian(f.AsSpan(o + 16));
            int ro = BinaryPrimitives.ReadInt32LittleEndian(f.AsSpan(o + 20));
            var data = new byte[(Math.Max(vs, rs) + 0xFFF) & ~0xFFF];
            Array.Copy(f, ro, data, 0, Math.Min(rs, f.Length - ro));
            Map(ModuleBase + va, data);
        }
        _nextAlloc = ModuleBase - 0x10000000;
    }

    public void Map(ulong start, byte[] data) { lock (_regions) _regions[start] = data; }

    (byte[] Data, int Off) Find(ulong addr, int n)
    {
        lock (_regions)
        foreach (var (s, d) in _regions)
        {
            if (addr >= s && addr + (ulong)n <= s + (ulong)d.Length) return (d, (int)(addr - s));
            if (s > addr) break;
        }
        throw new MemoryException($"fake: {n} bytes at {addr:X} not mapped");
    }

    public byte[] Read(ulong addr, int n) { var (d, o) = Find(addr, n); return d.AsSpan(o, n).ToArray(); }

    public void Write(ulong addr, byte[] data)
    {
        if (!Writable) throw new MemoryException("fake: writes are off");
        var (d, o) = Find(addr, data.Length);
        data.CopyTo(d, o);
        Writes.Add((addr, data.ToArray()));
    }

    /// <summary>a write that bypasses the write check (setting up the fake world).</summary>
    public void Poke(ulong addr, byte[] data) { var (d, o) = Find(addr, data.Length); data.CopyTo(d, o); }
    public void PokeU64(ulong a, ulong v) => Poke(a, MemoryExt.U64Bytes(v));
    public void PokeI32(ulong a, int v) => Poke(a, MemoryExt.I32Bytes(v));
    public void PokeF32(ulong a, params float[] v) => Poke(a, MemoryExt.F32Bytes(v));

    public IEnumerable<(ulong Start, ulong Size)> Regions(ulong lo, ulong hi) =>
        _regions.Where(r => r.Key < hi && r.Key + (ulong)r.Value.Length > lo).Select(r => (r.Key, (ulong)r.Value.Length));

    public IEnumerable<(ulong Start, ulong Size)> AllocationOf(ulong addr) =>
        _regions.Where(r => addr >= r.Key && addr < r.Key + (ulong)r.Value.Length).Select(r => (r.Key, (ulong)r.Value.Length));

    public ulong AllocNear(ulong target, int size)
    {
        if (!Writable) throw new MemoryException("fake: writes are off");
        ulong a = _nextAlloc; _nextAlloc += 0x10000;
        Map(a, new byte[(size + 0xFFF) & ~0xFFF]);
        return a;
    }

    public bool WithThreadsSuspended(IReadOnlyList<(ulong Start, int Len)> ranges, Action act) { SuspendCalls++; act(); return true; }
    public void EnableWrites() => Writable = true;
    public void DisableWrites() => Writable = false;
    public void Dispose() { }
}

/// <summary>A fake game world inside FakeMemory: GameManagerImp, the player, three enemies (one with a ChrAi), and
/// the lock-on chain, laid out at the offsets the tool reads.</summary>
public sealed class FakeWorld
{
    public const ulong Heap = 0x2000_0000_0000, Other = 0x3000_0000_0000;
    public FakeMemory M { get; }
    public Game G { get; }
    public ulong Gmi, Pc, Body, Morph, LockLink;
    public ulong[] Enemies = new ulong[3];
    public ulong Ai, Net, DrawSwitches, GravityByte, PhantomByte, AiByte, CameraPos;

    public FakeWorld(string exe)
    {
        M = new FakeMemory(exe);
        G = new Game(M, M.ModuleBase);
        M.Map(Heap, new byte[0x200000]);          // the allocation holding the player and the characters
        M.Map(Other, new byte[0x100000]);         // anything else
        ulong vtPc = G.Image.VtableOf("PlayerCtrl"), vtChr = G.Image.VtableOf("CharacterCtrl"), vtAi = G.Image.VtableOf("ChrAi");
        if (vtPc == 0 || vtChr == 0 || vtAi == 0) throw new Exception("vtables not found in the exe");

        Gmi = Other + 0x1000;
        M.PokeU64(G.GmStatic, Gmi);
        Pc = Heap + 0x10000;
        M.PokeU64(Pc, vtPc);
        M.PokeU64(Gmi + 0xD0, Pc);
        Chr(Pc, 0, 500, -99999, 700);
        // body [[[pc+0x100]+0x320]+0x20], morph [[pc+0xF8]+0xF0]
        ulong a = Other + 0x2000, b = Other + 0x3000; Body = Other + 0x4000;
        M.PokeU64(Pc + 0x100, a); M.PokeU64(a + 0x320, b); M.PokeU64(b + 0x20, Body);
        M.PokeF32(Body + 0x1A0, 10, 20, 30);
        ulong m1 = Other + 0x5000; Morph = Other + 0x6000;
        M.PokeU64(Pc + 0xF8, m1); M.PokeU64(m1 + 0xF0, Morph);
        float th = MathF.PI / 2;                       // yaw 90 degrees
        M.PokeF32(Morph + 0x30, 0, MathF.Sin(th / 2), 0, MathF.Cos(th / 2));

        for (int i = 0; i < 3; i++)
        {
            Enemies[i] = Heap + 0x40000 + (ulong)i * 0x8000;
            M.PokeU64(Enemies[i], vtChr);
            Chr(Enemies[i], 100000 + i, 1000, i == 2 ? 0 : -99999, 1000);
            M.PokeF32(Enemies[i] + Game.MatrixPosOff, 10 + 5 * i, 20, 30);
        }
        // a stale copy of the CharacterCtrl vtable in a dead block with a broken HP block: must not count
        M.PokeU64(Heap + 0x100000, vtChr);
        M.PokeI32(Heap + 0x100000 + Game.MaxHpOff, -5);

        // ChrAi of enemy 0: [[[chr+0xE8]+0x18]+0x20]
        ulong op = Other + 0x7000, op18 = Other + 0x8000; Ai = Other + 0x9000;
        M.PokeU64(Enemies[0] + 0xE8, op); M.PokeU64(op + 0x18, op18); M.PokeU64(op18 + 0x20, Ai);
        M.PokeU64(Ai, vtAi);
        M.PokeI32(Ai + 0x35C, -1);                      // the hand-off slot: -1 in play (the table, live 10 Nov)
        // the animation object [ChrAi + 0x40]: last attack at +0x50, ids 50 to 56 as id - 50 at +0x54
        Net = Other + 0xF000;
        M.PokeU64(Ai + 0x40, Net); M.PokeI32(Net + 0x50, -1); M.PokeI32(Net + 0x54, -1);

        // the game's character list: CharacterManager [GMI + 0x18], pointers +0x10 / +0x18. The player, the enemies,
        // a null and an object of no character class (GameManagerImp itself) are in it; the stale copy above is not.
        ulong cm = Other + 0xE000, arr = Other + 0xE100;
        var list = new[] { Pc, Enemies[0], 0UL, Enemies[1], Gmi, Enemies[2] };
        for (int i = 0; i < list.Length; i++) M.PokeU64(arr + 8 * (ulong)i, list[i]);
        M.PokeU64(cm + 0x10, arr); M.PokeU64(cm + 0x18, arr + 8 * (ulong)list.Length); M.PokeU64(Gmi + 0x18, cm);

        // the draw switches: [[exe+16751F8] + 0x348] + 0x1FDC / DD / DE, all on (the static found by its code pattern)
        ulong drawGlobal = Other + 0x20000; DrawSwitches = Other + 0x30000;
        M.PokeU64(M.ModuleBase + 0x16751F8, drawGlobal); M.PokeU64(drawGlobal + 0x348, DrawSwitches);
        M.Poke(DrawSwitches + 0x1FDC, [1, 1, 1]);

        // DS2S-META's switches: no gravity [[pc + 100] + 134], phantom id [[pc + B0] + 3C], AI off [[GMI + 28] + 18];
        // the camera at CameraManager [GMI + 20] + 1A0 (a point near the player); the player's stamina at +1AC
        GravityByte = a + 0x134;
        ulong ptype = Other + 0x40000, aiObj = Other + 0x41000;
        M.PokeU64(Pc + 0xB0, ptype); PhantomByte = ptype + 0x3C;
        M.PokeU64(Gmi + 0x28, aiObj); AiByte = aiObj + 0x18;
        CameraPos = Other + 0xA000 + 0x1A0;             // CameraManager = the lock-on chain's first link, set below
        M.PokeF32(CameraPos, 12, 22, 26);
        M.PokeF32(Pc + 0x1AC, 90);

        // lock-on route A: [[[[[GMI+0x20]+0x28]+0xB0]+0x18]+0xC0], target set by LockOn()
        ulong l1 = Other + 0xA000, l2 = Other + 0xB000, l3 = Other + 0xC000; LockLink = Other + 0xD000;
        M.PokeU64(Gmi + 0x20, l1); M.PokeU64(l1 + 0x28, l2); M.PokeU64(l2 + 0xB0, l3); M.PokeU64(l3 + 0x18, LockLink);
        // that last link is the follow camera (13 Nov probes): its class, pitch +6CC (copy +6F4), heading +6D0
        ulong vtCam = G.Image.VtableOf("ExFollowCameraOperator");
        if (vtCam == 0) throw new Exception("ExFollowCameraOperator vtable not found in the exe");
        M.PokeU64(LockLink, vtCam);
        M.PokeF32(LockLink + Game.CamPitchOff, 0.07f); M.PokeF32(LockLink + Game.CamPitchCopyOff, 0.07f);
        M.PokeF32(LockLink + Game.CamHeadingOff, 2.54f);
    }

    void Chr(ulong c, int param, int hp, int min, int max)
    {
        M.PokeI32(c + Game.ParamIdOff, param);
        M.PokeI32(c + Game.HpOff, hp); M.PokeI32(c + Game.MinHpOff, min);
        M.PokeI32(c + Game.MaxHpOff, max); M.PokeI32(c + Game.CapHpOff, max);
    }

    public void LockOn(ulong chr) => M.PokeU64(LockLink + 0xC0, chr);

    /// <summary>enemy 0 starts an attack, as the ChrAi update records it in the animation object.</summary>
    public void Attack(int id)
    {
        if (id is >= 50 and <= 56) M.PokeI32(Net + 0x54, id - 50);
        else M.PokeI32(Net + 0x50, id);
    }
    public int I32(ulong a) => M.I32(a);
}

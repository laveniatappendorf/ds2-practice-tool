using System.Buffers.Binary;

namespace DS2PracticeTool.Core;

/// <summary>A live character as the target panel shows it (one read of the CharacterCtrl's first 0x230 bytes).
/// Offsets: the project's live-tested pcmem / arenalib work and the community table "Bob Edition" v4.09.5.</summary>
public record ChrInfo(ulong Addr, string Class, int ParamId, int Hp, int MinHp, int MaxHp, int CapHp,
                      float Stamina, float StaminaMax, float Poise, float PoiseMax, float Posture, float PostureMax,
                      (string Name, float Cur, float Max)[] Buildups, float X, float Y, float Z);

/// <summary>Pointers into DarkSoulsII.exe 1.0.3.0 (Steam SOTFS). Every object found through a pointer is checked by
/// its RTTI class before use.</summary>
public sealed class Game
{
    public const int ImageSize103 = 0x1D76000;
    // GameManagerImp static pointer (pcmem.py / DS2S-META): mov rax, [rip + X]; mov rbx, [rax + 0x38]; test rbx, rbx; jz; test
    public const string BaseAPattern = "48 8B 05 ?? ?? ?? ?? 48 8B 58 38 48 85 DB 74 ?? F6";
    public const int PlayerOff = 0xD0;                       // GameManagerImp + 0xD0 = PlayerCtrl
    public const int HpOff = 0x168, MinHpOff = 0x16C, MaxHpOff = 0x170, CapHpOff = 0x174;
    public const int ParamIdOff = 0x28;                      // EnemyParam row id ("ChrParam ID")
    public const int MatrixPosOff = 0x90;                    // translation row of the transform at +0x60
    public static readonly string[] ChrClasses = ["CharacterCtrl", "PlayerCtrl"];

    public IMemory M { get; }
    public ModuleImage Image { get; }
    public ulong GmStatic { get; }

    public Game(IMemory m, ulong moduleBase)
    {
        M = m;
        Image = new ModuleImage(m, moduleBase);
        GmStatic = Image.RipTarget(Image.FindOne(BaseAPattern, "GameManagerImp"), 3, 7);
    }

    public ulong Gmi => M.TryU64(GmStatic);

    /// <summary>the player's PlayerCtrl, or 0 (title screen, loading).</summary>
    public ulong PlayerCtrl
    {
        get
        {
            ulong gm = Gmi; if (gm == 0) return 0;
            ulong pc = M.TryU64(gm + PlayerOff);
            return pc != 0 && Image.ClassOf(pc) == "PlayerCtrl" ? pc : 0;
        }
    }

    public bool IsChr(ulong a) => a != 0 && Image.ClassOf(a) is string c && ChrClasses.Contains(c);

    // ---- player position (arenalib.py, live-tested in the Boss Arena) -----------------------------------------------
    /// <summary>hkpRigidBody [[[PlayerCtrl + 0x100] + 0x320] + 0x20]: position at +0x1A0 (copies +0x1B0 / +0x1C0),
    /// velocity +0x230.</summary>
    public ulong PlayerBody(ulong pc) => pc == 0 ? 0 : M.Chain(pc, 0x100, 0x320, 0x20);

    /// <summary>MorphemeChrCtrl [[PlayerCtrl + 0xF8] + 0xF0]: facing quaternion (x, y, z, w) at +0x30 and +0x50.</summary>
    public ulong PlayerMorph(ulong pc) => pc == 0 ? 0 : M.Chain(pc, 0xF8, 0xF0);

    public (float[] Pos, float[] Face)? PlayerPose()
    {
        ulong pc = PlayerCtrl, body = PlayerBody(pc), morph = PlayerMorph(pc);
        if (body == 0 || morph == 0) return null;
        try { return (M.F32s(body + 0x1A0, 3), M.F32s(morph + 0x30, 4)); }
        catch (MemoryException) { return null; }
    }

    // ---- characters --------------------------------------------------------------------------------------------------
    public ChrInfo? ReadChr(ulong chr)
    {
        if (chr == 0) return null;
        byte[] b;
        try { b = M.Read(chr, 0x230); } catch (MemoryException) { return null; }
        var cls = Image.ClassOf(chr);
        if (cls == null || !ChrClasses.Contains(cls)) return null;
        int I(int o) => BinaryPrimitives.ReadInt32LittleEndian(b.AsSpan(o));
        float F(int o) => BinaryPrimitives.ReadSingleLittleEndian(b.AsSpan(o));
        // stats block at +0x168 (community table "Stats"): each entry = current, min, max
        var bu = new (string, float, float)[]
        {
            ("Poison", F(0x168 + 0x5C), F(0x168 + 0x5C + 8)), ("Bleed", F(0x168 + 0x68), F(0x168 + 0x68 + 8)),
            ("Curse", F(0x168 + 0x80), F(0x168 + 0x80 + 8)), ("Toxic", F(0x168 + 0x98), F(0x168 + 0x98 + 8)),
            ("Petrify", F(0x168 + 0xA4), F(0x168 + 0xA4 + 8)),
        };
        return new ChrInfo(chr, cls, I(ParamIdOff), I(HpOff), I(MinHpOff), I(MaxHpOff), I(CapHpOff),
            F(0x168 + 0x44), F(0x168 + 0x44 + 8), F(0x168 + 0xB0), F(0x168 + 0xB0 + 8), F(0x168 + 0x50), F(0x168 + 0x50 + 8),
            bu, F(MatrixPosOff), F(MatrixPosOff + 4), F(MatrixPosOff + 8));
    }

    /// <summary>ChrAi [[[chr + 0xE8] + 0x18] + 0x20] (community table; +0xE8 = EnemyOperator), checked by class.</summary>
    public ulong ChrAi(ulong chr)
    {
        ulong ai = M.Chain(chr, 0xE8, 0x18, 0x20);
        return ai != 0 && Image.ClassOf(ai) == "ChrAi" ? ai : 0;
    }

    /// <summary>where the AI's last attack is kept. ChrAi + 0x35C is only a hand-off slot (the request setters at
    /// 0x14012601B / 0x1404264A0 write it, the ChrAi update at 0x140427813 consumes it, and it reads -1 the rest of
    /// the time: the Cheat Engine table, live 10 Nov). The update copies the id into the animation object
    /// [ChrAi + 0x40]: +0x50 for most ids, +0x54 (as id - 50) for ids 50 to 56. Null if unreadable.</summary>
    /// <summary>the AI's attack request, as the setters at 0x14012601B / 0x1404264A0 (the end of AI command 1:5204)
    /// write it: <see cref="AiAttackIdOff"/> = the attack id, then bit 0 of <see cref="AiAttackFlagOff"/> = "an attack
    /// is requested". The ChrAi update at 0x140427813 consumes both on its next tick. Writing them ourselves is how
    /// "attack now" asks for a move without waiting for the AI to decide: EXPERIMENTAL, not tested live.</summary>
    public const int AiAttackFlagOff = 0x350, AiAttackIdOff = 0x35C;

    public (int A50, int A54)? AttackFields(ulong ai)
    {
        try
        {
            ulong net = ai == 0 ? 0 : M.TryU64(ai + 0x40);
            return net == 0 ? null : (M.I32(net + 0x50), M.I32(net + 0x54));
        }
        catch (MemoryException) { return null; }
    }

    // ---- the game's own character list ----------------------------------------------------------------------------------
    /// <summary>every character but the player: CharacterManager [GameManagerImp + 0x18], pointer array +0x10 / +0x18
    /// (read from the exe 11 Nov and used live by the view DLL every frame since). Entries are kept only if their class
    /// is CharacterCtrl or PlayerCtrl (cutscene characters, DemoCharacterCtrl, are left out). No memory search.</summary>
    public List<ulong> Characters(ulong pc)
    {
        var res = new List<ulong>();
        try
        {
            ulong cm = M.TryU64(Gmi + 0x18);
            if (cm == 0) return res;
            ulong beg = M.U64(cm + 0x10), end = M.U64(cm + 0x18);
            if (beg == 0 || end <= beg || (end - beg) % 8 != 0 || (end - beg) / 8 > 1024) return res;
            var raw = M.Read(beg, (int)(end - beg));
            for (int i = 0; i < raw.Length; i += 8)
            {
                ulong c = BinaryPrimitives.ReadUInt64LittleEndian(raw.AsSpan(i));
                if (c != 0 && c != pc && IsChr(c) && !res.Contains(c)) res.Add(c);
            }
        }
        catch (MemoryException) { }
        return res;
    }

    // ---- lock-on target ------------------------------------------------------------------------------------------------
    /// <summary>the character the player is locked on to, or 0: the camera's lock-on target "Targeted Entity Info"
    /// [[[[[GameManagerImp + 0x20] + 0x28] + 0xB0] + 0x18] + 0xC0] (live 10 Nov through the Cheat Engine table). The
    /// community table's second route, through the player's AI object, never worked live and was dropped.</summary>
    public (ulong Chr, string Route) LockOnTarget(ulong pc)
    {
        if (pc == 0) return (0, "");
        ulong a = M.Chain(GmStatic, 0, 0x20, 0x28, 0xB0, 0x18, 0xC0);
        if (a != pc && IsChr(a)) return (a, "lock-on");
        return (0, "");
    }

    // ---- switches taken from DS2S-META (MIT; Nordgaren, pseudostripy and contributors), SOTFS 1.0.3 -------------------
    // Its chains start at the same GameManagerImp static as ours (same byte pattern). Not yet used live by this tool.
    /// <summary>byte, 1 = the player has no gravity: [[PlayerCtrl + 0x100] + 0x134] (DS2S-META "Gravity").</summary>
    public ulong NoGravityAddr(ulong pc) { ulong a = pc == 0 ? 0 : M.TryU64(pc + 0x100); return a == 0 ? 0 : a + 0x134; }
    /// <summary>byte, the player's network phantom id: [[PlayerCtrl + 0xB0] + 0x3C]; 18 = no collision with the map and
    /// characters, 0 = normal (DS2S-META "Collision").</summary>
    public ulong PhantomIdAddr(ulong pc) { ulong a = pc == 0 ? 0 : M.TryU64(pc + 0xB0); return a == 0 ? 0 : a + 0x3C; }
    public const byte NoCollisionPhantomId = 18;
    /// <summary>byte, 1 = every AI is switched off: [[GameManagerImp + 0x28] + 0x18] (DS2S-META "DisableAI", 1.03 only).</summary>
    public ulong DisableAiAddr { get { ulong a = Gmi == 0 ? 0 : M.TryU64(Gmi + 0x28); return a == 0 ? 0 : a + 0x18; } }
    /// <summary>the camera position, three floats at CameraManager [GameManagerImp + 0x20] + 0x1A0. DS2S-META restores the
    /// camera from +0x1A0 of an object it reaches as [[base + 0] + 0x20]; on Scholar its base is GameManagerImp, whose +0
    /// is a vtable, so that literal chain cannot be right there; CameraManager is our reading. Unconfirmed: positions only
    /// keep a camera that reads as a point near the player.</summary>
    public ulong CameraPosAddr { get { ulong c = Gmi == 0 ? 0 : M.TryU64(Gmi + 0x20); return c == 0 ? 0 : c + 0x1A0; } }
    /// <summary>the free (follow) camera's own state, which the game rebuilds the camera from every frame (live read-only
    /// probes, 13 Nov): ExFollowCameraOperator = [[[[GameManagerImp + 20] + 28] + B0] + 18] (CameraManager ->
    /// IngameCameraOperator -> its operator list -> the follow camera; the lock-on route A goes on from here, +C0).
    /// Pitch +6CC (copy +6F4), radians, -0.698 to 1.222 (-40 to 70 degrees, the game's limits); heading +6D0, radians,
    /// the world direction the camera looks. CameraManager + 1A0 (above) is only the camera position built from these, so
    /// writing it alone was hit and miss (D4b, 13 Nov: "sometimes worked, once facing into the sky").
    public ulong FollowCamera
    {
        get
        {
            ulong a = M.Chain(GmStatic, 0, 0x20, 0x28, 0xB0, 0x18);
            return a != 0 && Image.ClassOf(a) == "ExFollowCameraOperator" ? a : 0;
        }
    }
    public const int CamPitchOff = 0x6CC, CamPitchCopyOff = 0x6F4, CamHeadingOff = 0x6D0;
    public const float CamPitchMin = -0.70f, CamPitchMax = 1.23f;
    public const int StaminaOff = 0x1AC;                     // float, the stats block's stamina (current)

    // ---- the developers' draw switches -----------------------------------------------------------------------------------
    /// <summary>The game builds its scene draw mask at exe+30C390 from three bytes of the object [[exe+16751F8] + 0x348]:
    /// +0x1FDC characters, +0x1FDD objects, +0x1FDE map (1 = drawn; 0 drops that bit). exe+16751F8 is the debug-draw
    /// global the view DLL uses; exe+EBE88 sets all three at once. DebugManager's "Disable character / object / map
    /// drawing" writes these bytes (its DLL, read 11 Nov). Found from code only; not yet used live.</summary>
    public const string DrawMaskPattern = "48 8B 05 ?? ?? ?? ?? 83 CA FF 48 8B 88 48 03 00 00 48 85 C9 74 ?? 80 B9 DC 1F 00 00 00";
    public const int DrawCharactersOff = 0x1FDC, DrawObjectsOff = 0x1FDD, DrawMapOff = 0x1FDE;
    ulong _drawStatic;
    bool _drawStaticTried;

    /// <summary>the object holding the draw switches, or 0 (not created yet, or the pattern is not in this exe).</summary>
    public ulong DrawSwitches
    {
        get
        {
            if (!_drawStaticTried)
            {
                _drawStaticTried = true;
                try { _drawStatic = Image.RipTarget(Image.FindOne(DrawMaskPattern, "draw mask"), 3, 7); }
                catch (MemoryException) { _drawStatic = 0; }
            }
            if (_drawStatic == 0) return 0;
            ulong x = M.TryU64(_drawStatic);
            return x == 0 ? 0 : M.TryU64(x + 0x348);
        }
    }

    // ---- current map (draw-whole-map chain, findings\draw-whole-map-pc.md) --------------------------------------------
    /// <summary>an id of the map the player stands in (MapAreaCtrlOwner + 8 of the current slot), or 0. Used only to warn
    /// before restoring a position saved in another map.</summary>
    public uint MapId()
    {
        try
        {
            ulong w = M.Chain(GmStatic, 0, 0x38, 0x8);
            if (w == 0) return 0;
            int cur = M.I32(w + 0x30);
            if (cur is < 0 or > 64) return 0;
            ulong slot = M.TryU64(w + 0x38 + 8 * (ulong)cur);
            return slot == 0 ? 0 : M.U32(slot + 8);
        }
        catch (MemoryException) { return 0; }
    }
}

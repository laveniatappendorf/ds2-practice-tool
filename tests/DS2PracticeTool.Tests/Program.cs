using System.Diagnostics;
using System.IO.MemoryMappedFiles;
using System.Runtime.InteropServices;
using System.Text.Json;
using DS2PracticeTool.Core;
using DS2PracticeTool.Tests;

// Offline tests: the real DarkSoulsII.exe 1.0.3.0 image (patterns, RTTI, the hook site) plus a fake game world.
// Run: dotnet run --project tests\DS2PracticeTool.Tests [path to DarkSoulsII.exe]
string exe = args.Length > 0 ? args[0]
    : @"E:\SteamLibrary\steamapps\common\Dark Souls II Scholar of the First Sin\Game\DarkSoulsII.exe";
int fails = 0, passes = 0;
void Check(bool ok, string what)
{
    Console.WriteLine((ok ? "PASS  " : "FAIL  ") + what);
    if (ok) passes++; else fails++;
}
bool WaitFor(Func<bool> cond, double secs = 4)
{
    var t = DateTime.Now;
    while ((DateTime.Now - t).TotalSeconds < secs) { if (cond()) return true; Thread.Sleep(20); }
    return cond();
}

WriteLog.Folder = Path.Combine(AppContext.BaseDirectory, "test-logs");
Console.WriteLine($"exe: {exe}");

// ---- A. the exe image ---------------------------------------------------------------------------------------------------
var w = new FakeWorld(exe);
var g = w.G;
Check(g.GmStatic - w.M.ModuleBase == 0x16148F0, $"GameManagerImp static at rva {g.GmStatic - w.M.ModuleBase:X} (pcmem: 16148F0)");
foreach (var c in new[] { "CharacterCtrl", "PlayerCtrl", "ChrAi", "CharacterLockTargetCtrl" })
    Check(g.Image.VtableOf(c) != 0, $"vtable of {c}: {g.Image.VtableOf(c):X}");
Check(g.Image.ClassOf(w.Pc) == "PlayerCtrl" && g.Image.ClassOf(w.Enemies[0]) == "CharacterCtrl" && g.Image.ClassOf(w.Ai) == "ChrAi",
    "ClassOf reads the fake objects' RTTI back");
Check(g.Image.ClassOf(FakeWorld.Other + 0x50000) == null, "ClassOf of a zero block is null");
var sites = g.Image.FindAll(RepeatHook.SitePattern);
Check(sites.Count == 1 && sites[0] + RepeatHook.SiteOffset == 0x14042783A, $"repeat hook site: {sites.Count} match(es) at {string.Join(",", sites.Select(s => (s + RepeatHook.SiteOffset).ToString("X")))}");
Check(w.M.Read(0x14042783A, 9).AsSpan().SequenceEqual(RepeatHook.Original), "site bytes = mov ecx,[rdi+35C]; mov r8b,1");
Check(g.Image.FindAll(RepeatHook.PatchedPattern).Count == 0, "no patched site in the clean exe");
// the two attack-request setters the notes name: or dword [rcx+0x350],1 ; mov [rcx+0x35C],edx ; ret
var setter = new byte[] { 0x83, 0x89, 0x50, 0x03, 0x00, 0x00, 0x01, 0x89, 0x91, 0x5C, 0x03, 0x00, 0x00, 0xC3 };
Check(w.M.Read(0x14012601B, 14).AsSpan().SequenceEqual(setter) && w.M.Read(0x1404264A0, 14).AsSpan().SequenceEqual(setter),
    "attack request setters at 14012601B and 1404264A0");

var cave = RepeatHook.BuildCave(0x13F000000, 0x14042783A);
Check(cave.Length == RepeatHook.OffTable + 16 * RepeatHook.MaxEntries, $"cave size {cave.Length:X}");
Check(cave.AsSpan(RepeatHook.OffMagic, RepeatHook.Magic.Length).SequenceEqual(RepeatHook.Magic), "cave magic");
int jmpAt = Array.LastIndexOf(cave[..RepeatHook.OffMagic], (byte)0xE9);
long back = 0x13F000000 + jmpAt + 5 + BitConverter.ToInt32(cave, jmpAt + 1);
Check(back == 0x14042783A + 9, $"cave returns to {back:X} (site + 9)");
var patch = Asm.JumpPatch(0x14042783A, 0x13F000000, 9);
Check(patch[0] == 0xE9 && 0x14042783A + 5 + BitConverter.ToInt32(patch, 1) == 0x13F000000 && patch[5..].All(b => b == 0x90), "jump patch");
Directory.CreateDirectory(WriteLog.Folder);
File.WriteAllBytes(Path.Combine(WriteLog.Folder, "cave.bin"), cave);
File.WriteAllText(Path.Combine(WriteLog.Folder, "cave.json"), JsonSerializer.Serialize(new
{
    cave = 0x13F000000L, site = 0x14042783AL, offCount = RepeatHook.OffCount, offHits = RepeatHook.OffHits,
    offMask = RepeatHook.OffMask, offLastAsked = RepeatHook.OffLastAsked, offTable = RepeatHook.OffTable,
}));

// ---- B. reads through the fake world --------------------------------------------------------------------------------------
Check(g.PlayerCtrl == w.Pc, "PlayerCtrl via GameManagerImp + 0xD0");
var pose = g.PlayerPose();
Check(pose != null && pose.Value.Pos.SequenceEqual(new[] { 10f, 20f, 30f }), "player position from the rigid body");
var chars = new CharacterScanner(g).Scan(w.Pc);
Check(chars.Count == 3 && w.Enemies.All(chars.Contains), $"character search finds the 3 enemies, not the player or the stale copy ({chars.Count})");
Check(g.Characters(w.Pc).SequenceEqual(w.Enemies), "the game's character list: the 3 enemies, not the player, a null, another class or the stale copy");
Check(g.ChrAi(w.Enemies[0]) == w.Ai && g.ChrAi(w.Enemies[1]) == 0, "ChrAi chain + class check");
Check(g.AttackFields(w.Ai) == (-1, -1) && g.AttackFields(0) == null, "attack fields read from [ChrAi + 40] + 50 / + 54");
Check(g.DrawSwitches == w.DrawSwitches, $"draw switches: the static found by the draw-mask code pattern in the real exe ({g.DrawSwitches:X})");
Check(g.LockOnTarget(w.Pc).Chr == 0, "no lock-on target");
w.LockOn(w.Enemies[1]);
Check(g.LockOnTarget(w.Pc) == (w.Enemies[1], "lock-on"), "lock-on target via route A");
w.LockOn(w.Pc);
Check(g.LockOnTarget(w.Pc).Chr == 0, "the player is never the target");
w.LockOn(0);
var info = g.ReadChr(w.Enemies[0]);
Check(info is { ParamId: 100000, Hp: 1000, MaxHp: 1000 } && info.X == 10, "ReadChr");

// ---- B2. the move list (moves.json + move-names.json) ---------------------------------------------------------------------
var moveDir = Path.Combine(AppContext.BaseDirectory, "test-moves");
Directory.CreateDirectory(moveDir);
File.Delete(Path.Combine(moveDir, MoveCatalog.NamesFile));
File.WriteAllText(Path.Combine(moveDir, MoveCatalog.MovesFile), """
{
 "_note": "test data",
 "enemies": {
  "100000": {"name": "Forest Grotesque", "model": "c1000", "moves": [
    {"id": 10, "anim": "Attack_10_1_1", "group": "Second 1", "routed": true, "used": true, "draft": "Overhead chop"},
    {"id": 13, "anim": "Attack_13_1_1", "group": "Second 4", "routed": true, "used": true},
    {"id": 20, "anim": "Attack_20_Shot", "group": "Third 1", "routed": true, "shot": true},
    {"id": 21, "group": "Third 2"},
    {"id": 50, "combo": 17, "used": true}
  ]}
 }
}
""");
var cat = new MoveCatalog(moveDir);
Check(cat.EnemyCount == 1 && cat.MoveCount == 5, $"move list read: {cat.EnemyCount} enemies, {cat.MoveCount} moves");
Check(cat.Label(100000, 10) == "10 - Overhead chop", $"label from the clip sheet's draft: {cat.Label(100000, 10)}");
Check(cat.Label(100000, 13) == "13 - Attack_13_1_1", $"no name yet: the animation stands in ({cat.Label(100000, 13)})");
Check(cat.Label(100000, 20) == "20 - Attack_20_Shot   (unused)", $"an attack the AI never asks for is marked ({cat.Label(100000, 20)})");
Check(cat.Label(100000, 50) == "50 - combo of attack 17", $"a combo says what it plays ({cat.Label(100000, 50)})");
Check(cat.Label(100000, 99) == "attack 99" && cat.Label(999, 1) == "attack 1", "an attack or enemy the file does not know");
Check(cat.For(100000).First(m => m.Id == 21).Detail.Contains("cannot play"),
    "an attack with no route is called out as unplayable");
Check(cat.Rename(100000, 13, "Overhead smash", out _) && cat.Label(100000, 13) == "13 - Overhead smash",
    $"naming a move takes effect at once ({cat.Label(100000, 13)})");
Check(cat.Rename(100000, 10, "Side swipe", out _) && cat.Label(100000, 10) == "10 - Side swipe",
    "your own name wins over the clip sheet's draft");
Check(File.Exists(cat.NamesPath) && File.ReadAllText(cat.NamesPath).Contains("\"c1000\""),
    $"{MoveCatalog.NamesFile} written, keyed by the animation network");
Check(new MoveCatalog(moveDir).Label(100000, 13) == "13 - Overhead smash", "the names are read back on the next start");
Check(cat.Rename(100000, 10, "", out _) && cat.Label(100000, 10) == "10 - Overhead chop",
    "clearing your name brings the draft back");
Check(new MoveCatalog(Path.Combine(moveDir, "nothing-here")).Problem.Contains(MoveCatalog.MovesFile),
    "no moves.json: the picker says why, it does not throw");
// the in-game label's text: your name, else the draft only when asked for, else just the number
Check(cat.ScreenLabel(100000, 13, false) == "Move 13 - Overhead smash", $"label: your name ({cat.ScreenLabel(100000, 13, false)})");
Check(cat.ScreenLabel(100000, 10, false) == "Move 10" && cat.ScreenLabel(100000, 10, true) == "Move 10 - Overhead chop",
    $"label: the draft only with drafts on ({cat.ScreenLabel(100000, 10, false)} / {cat.ScreenLabel(100000, 10, true)})");
Check(cat.ScreenLabel(100000, 13, true) == "Move 13 - Overhead smash", "label: your name still wins with drafts on");
Check(cat.ScreenLabel(100000, 99, true) == "Move 99" && cat.ScreenLabel(999, 4, true) == "Move 4", "label: an attack or enemy the list does not know");

// the real file the tool ships with
var shipped = new MoveCatalog(Path.Combine(AppContext.BaseDirectory));
Check(shipped.Problem.Length == 0 && shipped.EnemyCount > 400 && shipped.MoveCount > 5000,
    $"the generated moves.json: {shipped.EnemyCount} enemies, {shipped.MoveCount} attacks ({shipped.Problem})");
Check(shipped.Title(326000, 13).Length > 0 && shipped.For(326000).Any(m => m.Id == 51 && m.Combo == 10),
    $"The Rotten's moves came through (13 = \"{shipped.Title(326000, 13)}\", 51 = combo of 10)");

// ---- C. the engine against the fake game --------------------------------------------------------------------------------
var gateOk = true;
var settings = new Settings();
using (var eng = new Engine(settings, () => w.M, _ => new OfflineGate.Result(gateOk, gateOk, gateOk ? [] : ["1.2.3.4:50031"]),
                            new MoveCatalog(moveDir)))
{
    Check(WaitFor(() => eng.Snapshot.State == GameState.InGame && eng.Snapshot.Writable), "engine attaches, in game, writes allowed");
    Check(WaitFor(() => eng.Snapshot.Characters == 3), $"engine sees 3 characters ({eng.Snapshot.Characters})");

    eng.Do(ActionId.PlayerNoDeath);
    Check(WaitFor(() => w.I32(w.Pc + Game.MinHpOff) == 1), "player can't die: min HP 1");
    eng.Do(ActionId.PlayerNoDeath);
    Check(WaitFor(() => w.I32(w.Pc + Game.MinHpOff) == -99999), "player can't die off: min HP back to -99999");
    eng.Do(ActionId.PlayerOneHp);
    Check(WaitFor(() => w.I32(w.Pc + Game.HpOff) == 1), "player 1 HP");
    eng.Do(ActionId.PlayerRedTearstone);
    Check(WaitFor(() => w.I32(w.Pc + Game.HpOff) == 203), $"Red Tearstone: 29 % of 700 = 203 ({w.I32(w.Pc + Game.HpOff)})");
    w.M.PokeI32(w.Pc + Game.CapHpOff, 500);
    eng.Do(ActionId.PlayerRedTearstone);
    Check(WaitFor(() => w.I32(w.Pc + Game.HpOff) == 145), $"Red Tearstone: a lower cap wins, 29 % of 500 = 145 ({w.I32(w.Pc + Game.HpOff)})");
    w.M.PokeI32(w.Pc + Game.CapHpOff, 700); w.M.PokeI32(w.Pc + Game.MaxHpOff, 400);
    eng.Do(ActionId.PlayerRedTearstone);
    Check(WaitFor(() => w.I32(w.Pc + Game.HpOff) == 116), $"Red Tearstone: a lower max wins, 29 % of 400 = 116 ({w.I32(w.Pc + Game.HpOff)})");
    w.M.PokeI32(w.Pc + Game.MaxHpOff, 700);
    settings.TearstonePercent = 80;
    eng.Do(ActionId.PlayerRedTearstone);
    Check(WaitFor(() => w.I32(w.Pc + Game.HpOff) == 210), $"Red Tearstone: a setting over 30 is held at 30 % = 210 ({w.I32(w.Pc + Game.HpOff)})");
    settings.TearstonePercent = 29;
    eng.Do(ActionId.PlayerFullHp);
    Check(WaitFor(() => w.I32(w.Pc + Game.HpOff) == 700), "player full HP (cap)");

    eng.Do(ActionId.EnemiesNoDeath);
    Check(WaitFor(() => w.Enemies.All(e => w.I32(e + Game.MinHpOff) == 1)), "all enemies can't die: min HP 1 x3");
    eng.Do(ActionId.EnemiesNoDeath);
    Check(WaitFor(() => w.I32(w.Enemies[0] + Game.MinHpOff) == -99999 && w.I32(w.Enemies[2] + Game.MinHpOff) == 0),
        "all enemies off: each back to its own old minimum (-99999, -99999, 0)");

    w.LockOn(w.Enemies[1]);
    Check(WaitFor(() => eng.Snapshot.Target?.Info.Addr == w.Enemies[1]), "target panel follows the lock-on");
    w.M.PokeI32(w.Enemies[1] + Game.HpOff, 640);
    eng.Do(ActionId.TargetFreezeHp);
    Check(WaitFor(() => w.I32(w.Enemies[1] + Game.MinHpOff) == 640), "freeze target HP: min HP = current HP 640");
    eng.Do(ActionId.TargetFreezeHp);
    Check(WaitFor(() => w.I32(w.Enemies[1] + Game.MinHpOff) == -99999), "unfreeze: min HP back");
    eng.Do(ActionId.TargetNoDeath);
    Check(WaitFor(() => w.I32(w.Enemies[1] + Game.MinHpOff) == 1), "target can't die");
    eng.Do(ActionId.TargetKill);
    Check(WaitFor(() => w.I32(w.Enemies[1] + Game.HpOff) == 0 && w.I32(w.Enemies[1] + Game.MinHpOff) <= 0), "kill target: HP 0, min HP restored");

    w.LockOn(0);
    w.M.PokeI32(w.Enemies[0] + Game.HpOff, 900);
    Check(WaitFor(() => eng.Snapshot.Target?.Info.Addr == w.Enemies[0] && eng.Snapshot.Target.Source == "last hit"),
        $"not locked on: the target is the last enemy hit ({eng.Snapshot.Target?.Source})");

    // repeat attack: the enemy starts 5, then 30 (a side step, excluded), 52 (kept in the second field as 2), 7, 31
    foreach (var id in new[] { 5, 30, 52, 7, 31 }) { w.Attack(id); Thread.Sleep(150); }
    Check(WaitFor(() => eng.Snapshot.Target?.History.SequenceEqual(new[] { 5, 30, 52, 7, 31 }) == true),
        $"attack history of the target, from both fields [{string.Join(",", eng.Snapshot.Target?.History ?? [])}]");
    Check(eng.Snapshot.Target?.LastAttack == 31, $"last attack shown: {eng.Snapshot.Target?.LastAttack}");
    eng.Do(ActionId.RepeatTargetAttack);
    Check(WaitFor(() => eng.Snapshot.RepeatTarget && eng.Snapshot.HookIn), "repeat attack on, hook in");
    Check(eng.Snapshot.RepeatId == 7, $"latched the last attack that is not a side step: {eng.Snapshot.RepeatId}");
    var site = 0x14042783AUL;
    var now = w.M.Read(site, 9);
    ulong caveAt = (ulong)((long)site + 5 + BitConverter.ToInt32(now, 1));
    Check(now[0] == 0xE9 && w.M.Read(caveAt + RepeatHook.OffMagic, 16).AsSpan().SequenceEqual(RepeatHook.Magic), $"site jumps to the cave at {caveAt:X}");
    Check(w.M.SuspendCalls >= 1, "the site was patched with the game's threads suspended");
    Check(w.M.U32(caveAt + RepeatHook.OffCount) == 1 && w.M.U64(caveAt + RepeatHook.OffTable) == w.Ai
          && w.M.I32(caveAt + RepeatHook.OffTable + 8) == 7, "cave table = {ChrAi, 7}");
    Check(w.M.U64(caveAt + RepeatHook.OffMask) == ((1UL << 30) | (1UL << 31)), "excluded mask = 30, 31");
    eng.Do(ActionId.RepeatTargetAttack);
    Check(WaitFor(() => !eng.Snapshot.RepeatTarget && w.M.U32(caveAt + RepeatHook.OffCount) == 0), "repeat off: table empty");
    eng.Do(ActionId.RepeatAllAttacks);
    Check(WaitFor(() => eng.Snapshot.RepeatAll && w.M.U32(caveAt + RepeatHook.OffCount) == 1), "all enemies repeat: the one that attacked is in the table");
    eng.Do(ActionId.RepeatAllAttacks);
    Check(WaitFor(() => !eng.Snapshot.RepeatAll && w.M.U32(caveAt + RepeatHook.OffCount) == 0), "all enemies repeat off");

    // the move picker: choose an attack instead of waiting for it. The list is moves.json's five plus the five ids
    // this enemy was actually seen to use above (5, 7, 30, 31, 52), which the test file does not list.
    int[] wanted = [5, 7, 10, 13, 20, 21, 30, 31, 50, 52];
    Check(WaitFor(() => eng.Snapshot.Target?.Moves.Select(m => m.Id).SequenceEqual(wanted) == true),
        $"move list = the file's attacks plus the ones seen in play [{string.Join(",", eng.Snapshot.Target?.Moves.Select(m => m.Id) ?? [])}]");
    Check(eng.Snapshot.Target?.Moves.First(m => m.Id == 10).Label == "10 - Overhead chop", "the list shows the names");
    eng.PickMove(20);
    eng.Do(ActionId.ForceSelectedAttack);
    Check(WaitFor(() => eng.Snapshot.RepeatTarget && eng.Snapshot.RepeatForced && eng.Snapshot.RepeatId == 20),
        $"an attack can be forced without ever having seen it ({eng.Snapshot.RepeatId})");
    Check(WaitFor(() => w.M.U32(caveAt + RepeatHook.OffCount) == 1 && w.M.U64(caveAt + RepeatHook.OffTable) == w.Ai
                        && w.M.I32(caveAt + RepeatHook.OffTable + 8) == 20), "cave table = {ChrAi, the picked 20}");
    Check(eng.Snapshot.RepeatMove == "20 - Attack_20_Shot   (unused)", $"the window is told which move ({eng.Snapshot.RepeatMove})");
    eng.PickMove(13);
    Check(WaitFor(() => w.M.I32(caveAt + RepeatHook.OffTable + 8) == 13),
        "picking another move while forcing switches to it straight away");
    eng.Do(ActionId.ForceNextAttack);
    Check(WaitFor(() => eng.Snapshot.RepeatId == 20 && eng.Snapshot.Target?.PickedId == 20),
        $"Next steps to the following attack and forces it ({eng.Snapshot.RepeatId})");
    eng.Do(ActionId.ForcePrevAttack);
    eng.Do(ActionId.ForcePrevAttack);
    Check(WaitFor(() => eng.Snapshot.RepeatId == 10), $"Previous steps back up the list ({eng.Snapshot.RepeatId})");
    eng.PickMove(5);
    eng.Do(ActionId.ForcePrevAttack);
    Check(WaitFor(() => eng.Snapshot.RepeatId == 52), $"Previous past the first wraps round to the last ({eng.Snapshot.RepeatId})");
    eng.Do(ActionId.RepeatTargetAttack);
    Check(WaitFor(() => eng.Snapshot.RepeatTarget && !eng.Snapshot.RepeatForced && eng.Snapshot.RepeatId == 7),
        $"the repeat key while a move is forced switches over to latching, in one press ({eng.Snapshot.RepeatId})");
    eng.Do(ActionId.ForceSelectedAttack);
    Check(WaitFor(() => eng.Snapshot.RepeatForced && eng.Snapshot.RepeatId == 52), $"and back to the picked move ({eng.Snapshot.RepeatId})");
    eng.Do(ActionId.ForceSelectedAttack);
    Check(WaitFor(() => !eng.Snapshot.RepeatTarget && !eng.Snapshot.RepeatForced && w.M.U32(caveAt + RepeatHook.OffCount) == 0),
        "forcing off: the table is emptied and the enemy picks its own attacks again");

    // "attack now" (experimental): writes the request the AI command 1:5204 writes - the id, then the request bit
    w.M.PokeI32(w.Ai + Game.AiAttackIdOff, -1);
    w.M.Poke(w.Ai + Game.AiAttackFlagOff, MemoryExt.U32Bytes(0x40));
    eng.PickMove(13);
    eng.Do(ActionId.AttackNow);
    Check(WaitFor(() => w.M.I32(w.Ai + Game.AiAttackIdOff) == 13 && w.M.U32(w.Ai + Game.AiAttackFlagOff) == 0x41),
        $"attack now writes the id and sets bit 0, leaving the other bits alone ({w.M.I32(w.Ai + Game.AiAttackIdOff)}, {w.M.U32(w.Ai + Game.AiAttackFlagOff):X})");

    // positions
    eng.Do(ActionId.SavePos1);
    Check(WaitFor(() => settings.Slots.TryGetValue("1", out var sp) && sp.Pos.SequenceEqual(new[] { 10f, 20f, 30f })), "save position 1");
    w.M.PokeF32(w.Body + 0x1A0, 99, 98, 97);
    eng.Do(ActionId.LoadPos1);
    Check(WaitFor(() => w.M.F32s(w.Body + 0x1A0, 3).SequenceEqual(new[] { 10f, 20f, 30f })
                       && w.M.F32s(w.Body + 0x1C0, 3).SequenceEqual(new[] { 10f, 20f, 30f })
                       && w.M.F32s(w.Body + 0x230, 3).SequenceEqual(new[] { 0f, -2f, 0f })), "restore position 1 (3 copies + velocity kick)");
    bool At(float x, float y, float z) => w.M.F32s(w.Body + 0x1A0, 3) is var p
        && MathF.Abs(p[0] - x) < 1e-4 && MathF.Abs(p[1] - y) < 1e-4 && MathF.Abs(p[2] - z) < 1e-4;
    eng.Do(ActionId.NudgeForward);
    Check(WaitFor(() => At(11, 20.2f, 30)), "nudge forward at yaw 90: x + 1, lifted 0.2 m");
    Check(w.M.F32s(w.Body + 0x230, 3).All(v => v == 0), "a nudge sets the velocity to 0 (no downward kick)");
    eng.Do(ActionId.NudgeUp);
    Check(WaitFor(() => At(11, 21.2f, 30)), "nudge up: y + 1, no lift");
    eng.Do(ActionId.UndoMove);
    Check(WaitFor(() => At(11, 20.2f, 30)), "undo: back to before the nudge up");
    eng.Do(ActionId.UndoMove);
    Check(WaitFor(() => At(10, 20, 30)), "undo again: back to before the nudge forward");
    // falling through the map after a nudge: put back where the player stood before it
    eng.Do(ActionId.NudgeForward);
    Check(WaitFor(() => At(11, 20.2f, 30)), "nudge forward again");
    w.M.PokeF32(w.Body + 0x1A0, 11, 12, 30);
    Check(WaitFor(() => At(10, 20, 30)) && WaitFor(() => eng.Snapshot.Messages.Any(m => m.Contains("fell through the map after a move"))),
        "a drop of 8 m right after the nudge: put back where the player stood, and told");
    w.M.PokeF32(w.Body + 0x1A0, 10, 13, 30);
    Thread.Sleep(300);
    Check(At(10, 13, 30), "the catch is used up: a later drop is left alone");

    eng.WriteDiagnostics();
    Check(WaitFor(() => Directory.GetFiles(WriteLog.Folder, "diag-*.txt").Any(f => File.ReadAllText(f).Contains("lock-on route A"))), "diagnostics file written");

    // the view DLL is not in the fake game: the panel says so, offers loading, and view keys are refused with the reason
    Check(WaitFor(() => eng.Snapshot.View is { Linked: false, CanLoad: true } v && v.Text == "view DLL: not loaded"),
        $"view panel: not loaded, can load ({eng.Snapshot.View?.Text})");
    eng.Do(ActionId.ViewPause);
    Check(WaitFor(() => eng.Snapshot.Messages.Any(m => m.Contains("Time: pause / resume: the view DLL is not loaded"))), "view key without the DLL: refused, with the reason");

    // hide character models: the game's own switch, kept off while on, back on when switched off
    byte DrawChars() => w.M.U8(w.DrawSwitches + 0x1FDC);
    eng.Do(ActionId.HideCharacters);
    Check(WaitFor(() => DrawChars() == 0 && eng.Snapshot.HideCharacters), "hide character models: the draw-characters switch goes to 0");
    Check(w.M.U8(w.DrawSwitches + 0x1FDD) == 1 && w.M.U8(w.DrawSwitches + 0x1FDE) == 1, "objects and map stay drawn");
    w.M.Poke(w.DrawSwitches + 0x1FDC, [1]);
    Check(WaitFor(() => DrawChars() == 0), "the game sets it back (a load): put back to 0 within half a second");
    eng.Do(ActionId.HideCharacters);
    Check(WaitFor(() => DrawChars() == 1 && !eng.Snapshot.HideCharacters), "shown again: the switch back to 1");
    eng.Do(ActionId.HideCharacters);
    Check(WaitFor(() => DrawChars() == 0), "hidden again (for the online test below)");

    // DS2S-META's switches: each byte set while on, kept on, and put back to what it was
    eng.Do(ActionId.NoGravity);
    Check(WaitFor(() => w.M.U8(w.GravityByte) == 1 && eng.Snapshot.NoGravity), "no gravity: [[pc + 100] + 134] = 1");
    eng.Do(ActionId.NoCollision);
    Check(WaitFor(() => w.M.U8(w.PhantomByte) == 18 && eng.Snapshot.NoCollision), "no collision: phantom id [[pc + B0] + 3C] = 18");
    eng.Do(ActionId.DisableAi);
    Check(WaitFor(() => w.M.U8(w.AiByte) == 1 && eng.Snapshot.AiOff), "AI off: [[GMI + 28] + 18] = 1");
    w.M.Poke(w.GravityByte, [0]);
    Check(WaitFor(() => w.M.U8(w.GravityByte) == 1), "no gravity is kept on if the game clears it");
    eng.Do(ActionId.NoCollision);
    Check(WaitFor(() => w.M.U8(w.PhantomByte) == 0 && !eng.Snapshot.NoCollision), "no collision off: phantom id back to 0");
    // 13 Nov live: AI off on, a loading screen (death), then off: the byte stayed 1 (the remembered 0 was dropped at the
    // load); and the next session took that leftover 1 as the original
    void ALoad()
    {
        w.M.PokeU64(w.Gmi + 0xD0, 0);
        WaitFor(() => eng.Snapshot.State == GameState.Loading);
        w.M.PokeU64(w.Gmi + 0xD0, w.Pc);
        WaitFor(() => eng.Snapshot.State == GameState.InGame);
        Thread.Sleep(700);                                   // a hold pass or two after the load
    }
    ALoad();
    Check(w.M.U8(w.AiByte) == 1 && eng.Snapshot.AiOff, "AI off kept on through a load");
    eng.Do(ActionId.DisableAi);
    Check(WaitFor(() => w.M.U8(w.AiByte) == 0 && !eng.Snapshot.AiOff), "AI off switched off after a load: the byte back to 0 (live 13 Nov it stayed 1)");
    w.M.Poke(w.AiByte, [1]);                                 // left at 1 by an earlier session
    eng.Do(ActionId.DisableAi);
    Check(WaitFor(() => eng.Snapshot.AiOff) && w.M.U8(w.AiByte) == 1, "AI off on while the byte is already 1");
    eng.Do(ActionId.DisableAi);
    Check(WaitFor(() => w.M.U8(w.AiByte) == 0 && !eng.Snapshot.AiOff), "...and off again: back to the normal 0, not the leftover 1");
    eng.Do(ActionId.DisableAi);
    Check(WaitFor(() => w.M.U8(w.AiByte) == 1 && eng.Snapshot.AiOff), "AI off on again (for the online test: release after a load)");
    w.M.PokeU64(w.Gmi + 0xD0, 0);                            // a load, and the release comes right after it
    WaitFor(() => eng.Snapshot.State == GameState.Loading);
    w.M.PokeU64(w.Gmi + 0xD0, w.Pc);
    WaitFor(() => eng.Snapshot.State == GameState.InGame);

    // restoring a position with HP, stamina and the camera
    settings.RestoreState = true; settings.RestoreCamera = true;
    int hpSaved = w.I32(w.Pc + Game.HpOff);
    eng.Do(ActionId.SavePos2);
    Check(WaitFor(() => settings.Slots.TryGetValue("2", out var s2p) && s2p.Hp == hpSaved && s2p.Stamina == 90
                        && s2p.Camera?.SequenceEqual(new[] { 12f, 22f, 26f }) == true), "save position 2: with HP, stamina and the camera");
    w.M.PokeI32(w.Pc + Game.HpOff, 100); w.M.PokeF32(w.Pc + 0x1AC, 5); w.M.PokeF32(w.CameraPos, 11, 21, 29);
    eng.Do(ActionId.LoadPos2);
    Check(WaitFor(() => w.I32(w.Pc + Game.HpOff) == hpSaved && w.M.F32(w.Pc + 0x1AC) == 90),
        "restore position 2: HP and stamina back (the camera: below)");
    // 13 Nov: the camera is restored by the follow camera's pitch and heading, not by its position
    ulong fc = w.LockLink;
    float Pitch() => w.M.F32(fc + Game.CamPitchOff);
    Check(settings.Slots["2"].CameraAngles is { Length: 2 } a2 && a2[0] == 0.07f && a2[1] == 2.54f,
        "save position 2: the follow camera's pitch 0.07 and heading 2.54 saved too");
    w.M.PokeF32(fc + Game.CamPitchOff, 1.1f); w.M.PokeF32(fc + Game.CamPitchCopyOff, 1.1f); w.M.PokeF32(fc + Game.CamHeadingOff, -1.0f);
    w.M.PokeF32(w.CameraPos, 500, 500, 500);
    eng.Do(ActionId.LoadPos2);
    Check(WaitFor(() => Pitch() == 0.07f && w.M.F32(fc + Game.CamPitchCopyOff) == 0.07f && w.M.F32(fc + Game.CamHeadingOff) == 2.54f),
        "restore position 2: pitch (both copies) and heading back");
    Check(w.M.F32s(w.CameraPos, 3).SequenceEqual(new[] { 500f, 500f, 500f }), "...and the camera position is left to the game (not written)");
    var oldSave = settings.Slots["2"]; oldSave.CameraAngles = null;          // a position saved before 13 Nov
    w.M.PokeF32(w.CameraPos, 11, 21, 29);
    eng.Do(ActionId.LoadPos2);
    Check(WaitFor(() => w.M.F32s(w.CameraPos, 3).SequenceEqual(new[] { 12f, 22f, 26f }))
          && eng.Snapshot.Messages.Any(m => m.Contains("position only: saved before 13 Nov")), "an old save: only the camera position, said so");
    ulong vt = w.M.U64(fc);
    w.M.PokeU64(fc, w.M.U64(w.Pc));                          // the free camera not active (another class there)
    settings.Slots["2"].CameraAngles = [0.2f, 0.3f];
    eng.Do(ActionId.LoadPos2);
    Check(WaitFor(() => eng.Snapshot.Messages.Any(m => m.Contains("the free camera is not active"))) && Pitch() == 0.07f,
        "the follow camera not there (locked on?): nothing written, said so");
    w.M.PokeU64(fc, vt);
    settings.RestoreState = false; settings.RestoreCamera = false;

    // going online: everything undone, writes off
    eng.Do(ActionId.PlayerNoDeath);
    eng.Do(ActionId.RepeatAllAttacks);
    Check(WaitFor(() => w.I32(w.Pc + Game.MinHpOff) == 1), "player can't die again (before the online test)");
    gateOk = false;
    Check(WaitFor(() => !eng.Snapshot.Writable, 6), "not offline: writes off");
    Check(w.I32(w.Pc + Game.MinHpOff) == -99999, "not offline: player min HP restored first");
    Check(w.M.Read(site, 9).AsSpan().SequenceEqual(RepeatHook.Original), "not offline: original code back at the hook site");
    Check(DrawChars() == 1, "not offline: character models drawn again");
    Check(w.M.U8(w.GravityByte) == 0 && w.M.U8(w.AiByte) == 0 && !eng.Snapshot.NoGravity && !eng.Snapshot.AiOff,
        "not offline: gravity and enemy AI back to normal");
    eng.Do(ActionId.PlayerOneHp);
    Thread.Sleep(300);
    Check(w.I32(w.Pc + Game.HpOff) != 1, "not offline: actions refused");
    gateOk = true;
    Check(WaitFor(() => eng.Snapshot.Writable, 6), "offline again: writes back on");
}

// ---- D. small parts --------------------------------------------------------------------------------------------------------
Check(KeyChord.TryParse("Ctrl+Shift+NumPad5", out var k) && k is { Vk: 0x65, Ctrl: true, Shift: true, Alt: false } && k.ToString() == "Ctrl+Shift+NumPad5", "hotkey parse");
Check(!KeyChord.TryParse("Ctrl+Nope", out _), "bad hotkey refused");
Check(OfflineGate.ParseLoginUsers("\"users\"{\"76561190000000001\"{\"MostRecent\" \"0\" \"WantsOfflineMode\" \"0\"}\"76561190000000002\"{\"WantsOfflineMode\" \"1\" \"MostRecent\" \"1\"}}") == true,
    "loginusers.vdf: the most recent account's offline flag");
var tmp = Path.Combine(WriteLog.Folder, "settings-test.json");
var s1 = new Settings { NudgeStep = 2.5f }; s1.Slots["1"] = new SavedPose { Pos = [1, 2, 3] }; s1.Save(tmp);
var s2 = Settings.Load(tmp);
Check(s2.NudgeStep == 2.5f && s2.Slots["1"].Pos[2] == 3 && s2.Hotkeys[ActionId.RepeatTargetAttack] == "Ctrl+F9", "settings round trip");
var d0 = Settings.DefaultHotkeys();
Check(d0.Values.All(v => !v.Contains("NumPad") && v is not ("PageUp" or "PageDown" or "Pause" or "Home" or "End" or "Add" or "Subtract")),
    "default hotkeys: F keys only (no numpad, Pause or Page keys: a Mac keyboard has none)");
Check(d0[ActionId.ViewNextMode] == "F11" && d0[ActionId.ViewOtherLayer] == "Shift+F11" && d0[ActionId.ViewPause] == "F1"
      && d0[ActionId.ViewFrame] == "F2" && d0[ActionId.ViewSlow] == "F3" && d0[ActionId.ViewDump] == "F10", "view keys default to the DLL's own");
var older = Settings.Upgrade(new Settings { Hotkeys = new() { [ActionId.SavePos1] = "NumPad7", [ActionId.ViewDump] = "", [ActionId.TargetKill] = "F1" } });
Check(older.Hotkeys[ActionId.ViewNextMode] == "F11" && older.Hotkeys[ActionId.ViewDump] == "" && older.Hotkeys[ActionId.SavePos1] == "NumPad7"
      && !older.Hotkeys.ContainsKey(ActionId.ViewPause),
    "an older settings file gains the view keys; a cleared one stays cleared; a key already used elsewhere is not doubled");
Check(System.Text.Encoding.ASCII.GetString(ViewLink.LabelBytes("Café – ‘big’ “swing”…\tΩ")) == "Cafe - 'big' \"swing\"... ?",
    $"label text folded to the font's ASCII ({System.Text.Encoding.ASCII.GetString(ViewLink.LabelBytes("Café – ‘big’ “swing”…\tΩ"))})");
Check(ViewLink.LabelBytes(new string('a', 300)).Length == 127, "label text cut at 127 bytes (the DLL's 128 with the end mark)");
var s3 = Settings.Load(Path.Combine(WriteLog.Folder, "no-such-settings.json"));
Check(!s3.MoveLabel && s3.MoveLabelSize == 19 && s3.MoveLabelStyle == 0 && s3.MoveLabelPlace == 0 && !s3.MoveLabelDrafts,
    "label settings default: off, medium, white with a black edge, above the target, no drafts");

// ---- E. the view DLL: its link against the real DLL, and loading it into a throwaway process (never the game) ----------
string root = AppContext.BaseDirectory;
while (root.Length > 3 && !Directory.Exists(Path.Combine(root, "dll", "view"))) root = Path.GetDirectoryName(root.TrimEnd('\\'))!;
string viewDll = Path.Combine(root, "dll", "view", "target", "x86_64-pc-windows-msvc", "release", ViewInjector.DllName);
Check(File.Exists(viewDll), $"the view DLL is built ({viewDll})");
if (File.Exists(viewDll))
{
    // in this process: DllMain makes the link for this pid; the exe is not the game, so nothing is hooked (status 3)
    var lib = NativeLibrary.Load(ViewInjector.Stage(viewDll, Path.Combine(WriteLog.Folder, "view-inproc")));
    var pump = Marshal.GetDelegateForFunctionPointer<Action>(NativeLibrary.GetExport(lib, "ViewPump"));
    var link = ViewLink.TryOpen(Environment.ProcessId, out var why);
    Check(link != null, $"link opens for the process the DLL is in ({why})");
    if (link != null)
    {
        Check(link.Version == 0xC00 && link.Status == 3, $"link: version {ViewLink.VersionText(link.Version)}, status {link.Status} = {ViewLink.StatusText(link.Status)}");
        // the label block (0.12), checked byte by byte through a second view of the same memory
        using (var raw = MemoryMappedFile.OpenExisting(ViewLink.NameFor(Environment.ProcessId)))
        using (var a = raw.CreateViewAccessor(0, ViewLink.Size))
        {
            uint seq0 = a.ReadUInt32(ViewLink.OLabelSeq);
            link.WriteLabel(new LabelRequest(true, "Move 9 - Hop away and lunge", 0x7FF012345678, 19, 0, 1));
            var txt = new byte[128]; a.ReadArray(ViewLink.OLabelText, txt, 0, 128);
            Check(a.ReadUInt32(ViewLink.OLabelSeq) == seq0 + 2 && a.ReadUInt32(ViewLink.OLabelShow) == 1 && a.ReadUInt64(ViewLink.OLabelChr) == 0x7FF012345678
                  && a.ReadUInt32(ViewLink.OLabelSize) == 19 && a.ReadUInt32(ViewLink.OLabelStyle) == 0 && a.ReadUInt32(ViewLink.OLabelPlace) == 1
                  && System.Text.Encoding.ASCII.GetString(txt).TrimEnd('\0') == "Move 9 - Hop away and lunge",
                "label written where the DLL reads it (+400 to +49F), sequence even again (+2)");
            link.WriteLabel(new LabelRequest(true, "Move 13", 0, 19, 0, 0));
            a.ReadArray(ViewLink.OLabelText, txt, 0, 128);
            Check(System.Text.Encoding.ASCII.GetString(txt).TrimEnd('\0') == "Move 13", "a shorter text leaves nothing of the longer one behind");
            pump();
            Check(link.ReadState() is { LabelStatus: 0, LabelFrames: 0, LabelKb: 0 }, "label state (0.12) reads back; nothing drawn in a foreign exe");
            link.WriteLabel(LabelRequest.Hidden);
        }
        Check(link.ReadState() is { HeapKb: 0, HeapUsedKb: 0, OursKb: 0, Thinned: 0, LeftOut: 0, Short: 0, Failed: 0 },
            "draw memory fields (0.11) read back, all 0 in a foreign exe (nothing drawn)");
        Check(link.Send(ViewCommand.Control, 2, 1) && link.Send(ViewCommand.Layer, 0) && link.Send(ViewCommand.Parts, 3) && link.Pending == 3, "three commands queued");
        pump();
        var st = link.ReadState();
        Check(link.Pending == 0 && st is { Mode: 2, Pass: 1, Layer: 0, Parts: 3, Commands: 3, Speed: 100, Hold: 1, TimeOk: false } && st.Seq > 0,
            $"the DLL ran them, and its state reads back in ViewState's order ({st})");
        Check(st.Lines == 1, "lines: thin by default");
        link.Send(ViewCommand.Lines, 3); pump();
        Check(link.ReadState().Lines == 3, "lines command: thick, read back at the end of the state");
        link.Send(ViewCommand.Lines, 0); pump();
        Check(link.ReadState().Lines == 1, "lines command 0: the next one (thick -> thin)");
        link.Send(ViewCommand.Pause); pump();
        Check(!link.ReadState().Paused, "no time control in a foreign exe: the DLL refuses pause");
        link.Heartbeat(true); pump();
        Check(link.ReadState().WindowHasKeys, "heartbeat + keys flag: the DLL hands the keys to the window");
        for (int i = 0; i < ViewLink.Slots; i++) link.Send(ViewCommand.NextPass);
        Check(!link.Send(ViewCommand.NextPass), "a 17th command is refused while 16 wait (the DLL is not running frames)");
        pump();
        Check(link.Pending == 0, "the 16 run at the next frame");
        link.Dispose(); pump();
        using var again = ViewLink.TryOpen(Environment.ProcessId, out _);
        Check(again != null && !again.ReadState().WindowHasKeys, "closing the window's link gives the keys back to the DLL at once");
    }

    // a game that still has the 0.10 DLL in it (its thick lines crashed the game, D4b): a stand-in link block with
    // version 0.10 under a made-up pid. Medium and thick are refused; thin still goes through.
    {
        const int oldPid = 0x7FF0_0011;
        using var mm = MemoryMappedFile.CreateNew(ViewLink.NameFor(oldPid), ViewLink.Size);
        using (var a = mm.CreateViewAccessor(0, ViewLink.Size))
        {
            a.Write(0x00, ViewLink.Magic); a.Write(0x04, ViewLink.Layout); a.Write(0x08, 0x000A00u); a.Write(0x0C, 1u); a.Write(0x10, (uint)oldPid);
        }
        var heard = new List<string>();
        var old = new ViewController(m => heard.Add(m), () => false);
        old.Tick(oldPid, true, true, 1.0);
        Check(old.Info.Linked && old.Info.Version == 0x000A00, $"a 0.10 link block is found ({old.Info.Text})");
        Check(!old.Send(ViewCommand.Lines, 3, 0, 0, true, 2.0) && heard.Any(m => m.Contains("needs view DLL 0.11")),
            $"0.10 in the game: thick refused, with the reason ({(heard.Count > 0 ? heard[^1] : "")})");
        Check(!old.Send(ViewCommand.Lines, 0, 0, 0, true, 3.0), "0.10 in the game: 'next thickness' (the hotkey) refused too");
        Check(old.Send(ViewCommand.Lines, 1, 0, 0, true, 4.0), "0.10 in the game: thin still allowed (back to safety)");
        old.SetLabel(new LabelRequest(true, "Move 13", 0, 19, 0, 1), true, 5.0);
        using (var a = mm.CreateViewAccessor(0, ViewLink.Size))
            Check(a.ReadUInt32(ViewLink.OLabelSeq) == 0 && heard.Any(m => m.Contains("needs view DLL 0.12")),
                "0.10 in the game: the label is not written, and the window says why");
        old.Dispose();
    }

    // a game with a 0.12 DLL: the controller writes the label only when it changes, and hides it while not offline
    {
        const int newPid = 0x7FF0_0012;
        using var mm = MemoryMappedFile.CreateNew(ViewLink.NameFor(newPid), ViewLink.Size);
        using var a = mm.CreateViewAccessor(0, ViewLink.Size);
        a.Write(0x00, ViewLink.Magic); a.Write(0x04, ViewLink.Layout); a.Write(0x08, ViewLink.LabelVersion); a.Write(0x0C, 1u); a.Write(0x10, (uint)newPid);
        var vc12 = new ViewController(_ => { }, () => false);
        vc12.Tick(newPid, true, true, 1.0);
        var want = new LabelRequest(true, "Move 13 - Beam Attack", 0x7FF000AA0000, 19, 0, 0);
        vc12.SetLabel(want, true, 1.1);
        uint seq1 = a.ReadUInt32(ViewLink.OLabelSeq);
        vc12.SetLabel(want with { }, true, 1.2);
        Check(seq1 == 2 && a.ReadUInt32(ViewLink.OLabelSeq) == 2 && a.ReadUInt32(ViewLink.OLabelShow) == 1,
            $"0.12: the label is written once, the same request again writes nothing (sequence {a.ReadUInt32(ViewLink.OLabelSeq)})");
        vc12.SetLabel(want with { Text = "Move 14" }, true, 1.3);
        Check(a.ReadUInt32(ViewLink.OLabelSeq) == 4, "0.12: a new text is written");
        vc12.SetLabel(want, false, 1.4);
        Check(a.ReadUInt32(ViewLink.OLabelShow) == 0, "0.12: not offline: the label is hidden");
        vc12.Dispose();
    }

    // a throwaway process: the controller's refusals, then a real load through CreateRemoteThread
    var child = Process.Start(new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, "ping.exe"), "-n 40 127.0.0.1")
        { UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true })!;
    try
    {
        Thread.Sleep(300);
        var said = new List<string>();
        string Last() { lock (said) return said.Count > 0 ? said[^1] : ""; }
        var vc = new ViewController(m => { lock (said) said.Add(m); }, () => true) { QuietAfter = 0.5 };
        var folder = Path.Combine(WriteLog.Folder, "view-inject");
        var ok = new OfflineGate.Result(true, true, []);
        vc.BeginLoad(child.Id, false, _ => ok, viewDll, folder);
        Check(Last().Contains("not SOTFS 1.0.3.0; not loaded"), $"load refused for another game version ({Last()})");
        vc.BeginLoad(child.Id, true, _ => new OfflineGate.Result(false, false, []), viewDll, folder);
        Check(Last() == "view DLL: not loaded: Steam is not in offline mode", $"load refused while not offline ({Last()})");
        Check(!ViewInjector.IsLoaded(child.Id, ViewInjector.DllName), "the refusals loaded nothing");
        double t = 0;
        vc.BeginLoad(child.Id, true, _ => ok, viewDll, folder);
        Check(WaitFor(() => { vc.Tick(child.Id, true, true, t += 0.1); return vc.Info.Linked; }, 10), $"loaded into the throwaway process and linked ({vc.Info.Text})");
        Check(ViewInjector.IsLoaded(child.Id, ViewInjector.DllName), "the module is in that process");
        lock (said) Check(said.Any(m => m.StartsWith("view DLL loaded (log: ")) && said.Any(m => m.Contains("did nothing: the game is not SOTFS 1.0.3.0")),
            "load reported; the DLL saw a foreign exe and did nothing");
        Check(vc.Send(ViewCommand.Control, 1, 99, 0, true, t), "a command is queued");
        for (int i = 0; i < 10; i++) vc.Tick(child.Id, true, true, t += 0.1);
        Check(vc.Info is { Quiet: true } && vc.Info.Text.Contains("no new frame"), $"no frames in that process: the panel says so ({vc.Info.Text})");
        Check(!vc.Send(ViewCommand.Pause, 0, 0, 0, false, t += 1), "not offline: time commands refused");
        vc.Tick(child.Id, true, false, t += 0.1);
        lock (said) Check(said.Any(m => m.Contains("not offline any more")), "going not offline: view off and time normal sent, reported");
        vc.BeginLoad(child.Id, true, _ => ok, viewDll, folder);
        Check(Last().Contains("already loaded"), $"a second load is refused ({Last()})");
        vc.Tick(0, false, false, t += 0.1);
        Check(!vc.Info.Linked && vc.Info.Text == "view DLL: no game", "game gone: link dropped");
        var log = File.ReadAllText(Path.Combine(folder, "ds2pt_view.log"));
        Check(log.Contains($"Local\\DS2PT_View_{child.Id}") && log.Contains("not SOTFS 1.0.3.0"), "the DLL's log sits next to the loaded copy");
        vc.Dispose();
    }
    finally { try { child.Kill(); } catch (Exception) { } }
}

Console.WriteLine($"\n{passes} passed, {fails} failed");
return fails == 0 ? 0 : 1;

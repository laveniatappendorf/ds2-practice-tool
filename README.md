# DS2 Practice Tool

A practice tool for **Dark Souls II: Scholar of the First Sin** on PC (Steam, game version 1.0.3.0), in the spirit of
the Elden Ring practice tool. It is for challenge runners: SL1, no-hit and boss practice. It runs beside DS2S-META
and the Boss Arena mod and covers things they don't.

**Status (11 Nov 2026, evening): the window drives the in-game view DLL** (hitboxes, hurtboxes, pause, frame
advance, slow motion, shape dumps; see "In-game view" below). Loading and driving it from the window worked in the
game on 11 Nov (test D4a). Built after that and **not yet tried in the game** (test D4b, DLL-PLAN.md section 6):
line thickness, hiding character models, safer nudges with undo and a fall catch, always on top, and the Cheat
Engine table's live fixes for the target and repeat-attack side (last attack read from the right place, the
lock-on route that works, the game's own character list instead of a memory search). **D4b's first run (11 Nov
night):** loading, always on top and the hotkeys passed; medium / thick lines with view DLL 0.10 crashed the game
(they overfilled the game's own draw memory). **View DLL 0.11 fixes that** (see "Lines" below); `app\` now ships
0.11.1 (the same, plus the game step in each shape dump); it has not been in the game yet. Offline tests: 158 checks
here, 159 for the DLL.

**20 Nov 2026: the move picker.** The target panel now lists every attack an enemy can be asked for, by name, and
can force the one you choose instead of waiting for it to come up - for boss practice and for recording clips for
the wiki. Built and tested offline; **tried in the game by the author, 19 Dec 2026: all working** (PLAYTESTS.md, P12 to P15).

**28 Nov 2026: the move name on screen (view DLL 0.12).** Under "Pick a move", **Move name on screen** shows the
target's last attack in the game as "Move 13 - your name for it", above the target or at the top of the screen,
in white letters with a black edge (the style picked from the mock-ups in `mockups\move-label`). Built and tested
offline (174 checks here, 192 for the DLL); **tried in the game by the author, 19 Dec 2026: working** (PLAYTESTS.md, P16). The game needs a
restart to take the new DLL.

## Offline only

The tool changes nothing while the game can reach the internet. It only makes changes when **Steam is in offline
mode** and the game has **no network connection**, and it checks this every 3 seconds. If either check fails, it puts
back everything it changed and stops making changes. Never use it online.

## Running it

1. Start Steam in offline mode, then the game.
2. Run `app\DS2PracticeTool.exe` (needs the .NET 10 Desktop Runtime; already installed on this PC).
3. The dot at the top turns green when you're in game and changes are allowed.

Closing the tool puts back everything it changed in the game (no-death settings, the repeat-attack hook, hidden
character models). **Keep this window on top** is in the "Window and hotkeys" box.

## What it does

| Area | Feature | Default key |
|---|---|---|
| View | Off -> attack hitboxes -> + my hurtbox -> + everyone's | F11 |
| View | Contact layer / drawn layer | Shift+F11 |
| View | Write this frame's shapes and gaps to the view log | F10 |
| View | Lines thin / medium / thick | window only |
| View | Hide character models (only the shapes show) | window only |
| Time | Pause / resume | F1 |
| Time | One game frame on | F2 |
| Time | Slow motion 50 / 25 / 12 % / full | F3 |
| Player | Full HP / 1 HP / die | window only |
| Player | Red Tearstone range: HP to 29 % of max, where the tearstone rings work (30 % and below). Uses the lower of max HP and the hollowing cap. The percentage is `TearstonePercent` in `settings.json` (1 to 30) | window only (bind one in Hotkeys...) |
| Player | Can't die (HP stops at 1) | Ctrl+F7 |
| Position | Save and restore 3 quick slots | Ctrl+F5 save, Ctrl+F6 restore (slot 1) |
| Position | Named spots (save, go, delete) | window only |
| Position | Nudge forward / back / left / right / up / down | window only |
| Position | Undo the last move (nudge, restore, go to spot), up to 30 back | Ctrl+F4 |
| Position | Restore HP and stamina, and the camera (experimental), with saved positions | window settings |
| Player | No gravity / no collision (through walls; both = fly) | window only |
| All enemies | AI off (they stand still) | window only |
| Target | Panel: name, HP, poise, posture, build-ups, distance, recent attack ids | |
| Target | Kill / 1 HP / full HP | Ctrl+F8 = kill |
| Target | Freeze HP (it can't drop below its current HP) | window only |
| Target | Can't die | window only |
| Target | **Pick a move and make it always use that one** | Ctrl+F1 |
| Target | Force the next / previous move in the list | Ctrl+F2 / Ctrl+F3 |
| Target | Name the picked move (kept for every enemy with that model) | window only |
| Target | Attack now with the picked move (experimental) | window only |
| Target | **Repeat its last attack** | Ctrl+F9 |
| All enemies | Can't die | window only |
| All enemies | Each repeats its own last attack | window only |

Default keys are F keys only, since not every keyboard has a numpad, Pause or Page Up / Down. The view keys are the
same as the DLL's own; the others use Ctrl so they stay clear of the Boss Arena trainer's F4 to F9 and Steam's F12.
Any action can be given a key in **Hotkeys...**.

- The **target** is the enemy you're locked on to. When you're not locked on, it's the last enemy you locked on to
  or hit, whichever was more recent.
- **Pick a move**: the drop-down lists every attack that enemy can be asked for, by name where we have one
  ("13 - Overhead chop with low arm sweep"). Tick **Always use this one** and from then on, every time the enemy
  starts an attack it uses the one you picked - no waiting for it to come up. **Next** and **Previous** step through
  the list and force the new one straight away, which is the quick way to record a boss's moves one after another.
  Attacks marked **(unused)** are ones the enemy's own AI never asks for (cut content); some of those have no route
  in the animation network and cannot play at all - the line under the picker says which.
  The enemy still walks, turns and closes in between attacks as its own script says, so a forced move sometimes
  plays at a distance the script chose for a different one.
- **Naming moves**: type a name for the picked move and press **Save name**. Names are kept per animation network in
  `move-names.json` next to the exe, so naming a Dragonrider's move names it for every Dragonrider. They replace the
  draft names, which come from the boss clip renders and have not been reviewed. An empty box takes your name off
  again and the draft comes back.
- **Attack now** is **experimental**: it writes the attack request the AI itself writes, so the enemy should start
  the picked move without waiting for its script to decide. It worked when tried in the game on 19 Dec 2026
  (PLAYTESTS.md P15; which enemies and moves were not recorded), so it may still do nothing on some, or play at the
  wrong distance.
- **Repeat attack** is the other way round: wait for the attack you want to practise, then press its key. From then
  on, every time that enemy starts an attack, it uses that one. Side steps (attack ids 30 and 31) are left alone, and
  you can change that list. Press the key again to stop. The panel shows how many attacks the tool has replaced so
  far. Both this and the move picker use the same code hook, so only one of them is on at a time.
- Hotkeys are read without taking the key away from the game, and by default only work while the game or the tool
  is the window in front.
- **Nudges** lift you 0.2 m on sideways moves (setting "Lift"), so a floor that rises under the new spot can't
  swallow you, and set your speed to 0. **Catch falls through the map** (on by default): within 5 s of any move, a
  drop of more than 5 m puts you back where you stood before the move. **Undo last move** steps back through moves.
- **No gravity** keeps you at the height you are put at, so nudging up and down just works; with **No collision**
  as well you can move through walls and floors. **AI off** stops every enemy where it stands (to study a boss's
  hurtbox, or set up a spot). All three are put back when unticked, when the window closes, or if the offline rule
  fails. They come from DS2S-META (see Credits); not yet tried with this tool in the game.
- **Restore HP and stamina too** puts back what you had when the position was saved. **Restore camera too** is
  experimental: the camera's address is not confirmed yet, so the tool only uses it when it reads as a point near you.

## In-game view

The top-left panel loads `ds2pt_view.dll` (shipped next to the exe) into the running game with **Load into the
game**, only for 1.0.3.0 and only while the offline rule holds. It stays loaded until the game closes; a new build of
it needs a full game restart. If the DLL is already in the game (loaded by `tools\probe_inject.py view` or by Mod
Engine's chain-load), the window finds it and connects by itself.

- Red = normal attack hitbox, yellow = phantom (multi-hit or expanding: bombs, map hazards), cyan = your hit model
  (the hurtbox), white = your hit model while roll i-frames are on, green = everyone else's, blue = ragdolls (only if
  ticked: attacks pass through them). Orange (view DLL 0.13) = a character's hit model while it can be counter-hit:
  an enemy inside its attack's counter window, or you mid-attack (white wins while your i-frames are on). It has no
  shape of its own; the window comes from each animation's data, not from its hitbox.
- **Contact layer** (default): where the physics has everything this frame. Red touching cyan here is a hit on this
  frame (checked in the game with pause and slow motion). **Drawn layer**: DebugManager's picture, with hitboxes one
  frame ahead.
- **Write this frame's shapes** (F10): every hitbox (both layers), every hit-model part within 50 m, HP, the roll
  i-frame counter, the game step count (from view DLL 0.11.1), and each hitbox's gap to each character's nearest
  part, written to `run\ds2pt_view.log` (Open view log). Best on a paused frame. `tools\dump_read.py` puts a log's
  dumps side by side: whose each hitbox is (a weapon touching its own wielder is marked "own"), the frame a hitbox
  first touched each character against the frame its HP dropped, and with `--params` each damage id against its
  DAMAGE_PARAM row.
- **Lines**: thin, medium or thick. Thicker lines are the same lines drawn again about a pixel to each side, so
  medium costs 5 times the memory and thick 9. Everything the view draws goes through the game's own draw memory
  (2.75 MB, shared with the game's drawing; when it runs out the game crashes, which 0.10's thick lines did). From
  view DLL 0.11 the view reads how much of it is free before every draw, always leaves 1 MB for the game and takes
  at most 1.25 MB a frame: when that runs short the hurtboxes go thin first, then are left out; the hitboxes are
  kept. The panel's third line shows the figures ("game draw memory ... in use, ours ... KB"). Medium and thick are
  refused while the game still has an older DLL loaded (restart the game).
- **Move name on screen** (view DLL 0.12): the text comes from the window (the target's last attack and the name
  you saved for it; drafts only if ticked, else just "Move 13") and the DLL draws it every frame with the same line
  call as the hitboxes, in Hershey's single-stroke letters, laid flat to the screen at a fixed size in pixels using
  the frame's own camera (`findings\camera-record.md`). It changes when the target starts a different attack, so the
  same attack twice in a row keeps the same text. A long name that would take too much of the frame's draw memory
  steps down to white thick, then thin. It disappears within 1.5 s of the window closing, and while not offline.
- **Hide character models**: the game's own developer switch for drawing characters (the one DebugManager's
  "Disable character drawing" uses), so only the shapes show. The window writes it (one byte, logged), keeps it off
  while ticked, and puts it back when unticked, when the window closes, or if the offline rule fails.
- While the window is connected it reads the view keys itself, so they can be rebound; when the window closes, the
  DLL's own keys (the same F keys) come back at once. Untick "This window reads the view keys" to leave them to the
  DLL.
- If the offline rule stops holding, the window switches the view off and puts time back to normal, and refuses view
  and time actions until it holds again. The DLL's own keys can't be stopped that way (known limit, DLL-PLAN.md).
- Saved spots and settings are kept in `settings.json` next to the exe. Every change to the game is logged in
  `logs\` next to the exe, with the old and new bytes.

## How it works (for maintainers)

- `src\DS2PracticeTool.Core`: memory access (read-only until the offline check passes), the exe's RTTI class names
  (every pointer is checked by class before use), byte-pattern search, the character search, the repeat-attack hook,
  and the engine thread that runs everything. `ViewLink.cs` (the shared block the view DLL makes, layout 1),
  `ViewInjector.cs` (LoadLibrary on a thread in the game), `ViewController.cs` (load, connect, heartbeat, commands).
- `dll\view`: the view DLL (Rust, no runtime; DLL-PLAN.md). Build it before the app so the build can copy it.
  `src\label.rs` draws the on-screen label; `src\font.rs` is generated by `tools\make_stroke_font.py` (Hershey
  Simplex taken from OpenCV 4 and checked pixel for pixel against OpenCV's own drawing; needs
  `opencv-python-headless<5`, since OpenCV 5 dropped these fonts). `tools\mock_move_label.py` made the 28 Nov
  mock-ups; `tools\label_preview.py` draws the DLL's own label output (from `view_test.py` with
  `DS2PT_LABEL_PREVIEW` set) onto the same frame.
- `src\DS2PracticeTool`: the WPF window and hotkey editor.
- `tests\DS2PracticeTool.Tests`: offline tests. They map the real `DarkSoulsII.exe` into a fake address space (so the
  byte patterns and class names are the game's own) and build a fake game world around it.
- `tests\cave_emu.py`: runs the repeat-attack hook's code in the Unicorn x64 emulator.
- `tools\make_enemy_names.py`: builds `enemy-names.json` from the community enemy-defences sheet and the Boss Arena
  boss list.
- `tools\make_moves.py`: builds `moves.json`, the move picker's list - every attack each enemy can be asked for,
  with its animation, whether its own AI ever asks for it, whether the animation network routes it, and the draft
  name from the boss clip sheet. It reads two files already built elsewhere in the project:
  `Research\DS2 Scholar PC\findings\unused_attacks_pc.tsv` and `DS2 Boss Move Renders\DS2 Boss Move Clips\DS2 boss moves.xlsx`.
  It never touches `move-names.json`, which holds the names typed in the window; that file is not copied by a build
  either, so neither a rebuild nor a regenerated `moves.json` can overwrite them.
  An enemy whose attacks come through its weapon slots rather than EnemyParam's behaviour row is missing from that
  table. The blue Smelter Demon (305200) was found on 19 Dec 2026 (no search for others yet): `make_moves.py` gives
  him the red Smelter's list (same model) until `unused_attacks_pc.py` follows weapon slots.
  The Boss Arena's remixed bosses (Looking Glass Armour 504100, Nameless Alonne 680100, Crucible Dragonslayer 625100)
  are copies on new enemy ids, so they are missing from that table too. `make_moves.py` reads
  `DS2 Boss Arena\remixed\remixed.json` and gives each one its original's attack ids, without the original's draft
  names, since the moves are different ones. Until 20 Dec 2026 that was a separate patch on `app\moves.json`
  (`anim_port\practice_moves.py`), which every regeneration wiped.

Build and test:

```bash
cd dll/view && cargo build --release --offline && cd ../..
uv run --no-project --python 3.12 --with openpyxl python -I -X utf8 tools/make_moves.py   # only when the research changes
uv run --python 3.12 python tools/view_test.py
uv run --python 3.12 python -I tools/dump_read.py selftest
dotnet build DS2PracticeTool.sln -c Release
dotnet run --project tests/DS2PracticeTool.Tests -c Release --no-build
dotnet publish src/DS2PracticeTool/DS2PracticeTool.csproj -c Release -o app
```

### Where the addresses come from

- Player, HP block, position, facing, enemy rows: the project's own Python tools (pcmem.py, arenalib.py), tested live
  in the Boss Arena work.
- Lock-on target, stats block layout (poise, posture, build-ups), the AI object chain: the community Cheat Engine
  table "Bob Edition" v4.09.5. Lock-on (route A) confirmed live through this project's Cheat Engine table on 10 Nov;
  the AI's last attack lives at `[ChrAi + 40] + 50 / + 54` (found live 10 Nov).
- The repeat-attack hook: found in the exe on 6 Nov 2026 (see SESSION-2026-11-06.md).
- The game's character list (CharacterManager), the hit model, the collision layers, the time-control hooks and the
  draw-characters switch: found in the exe and the running game for the view DLL, 11 Nov (DLL-PLAN.md).
- No gravity, no collision, enemy AI off, the camera position, and restoring positions without a velocity kick:
  DS2S-META (see Credits). Its other chains matched ours where both exist.

## Credits and licence

This tool stands on other people's work. Thank you to:

- **DS2S-META**, the Scholar practice tool by **Nordgaren** and **pseudostripy** with contributors R3sus,
  Stennis, Meander5 and JeffTheBigLizard (github.com/pseudostripy/DS2S-META; MIT licence; itself based on
  LordRadai's Cheat Engine table and TKGP's DS Gadget and PropertyHook). The chains for no gravity, no collision and
  enemy AI off, the camera position the "restore camera" option reads, and the idea of restoring HP and stamina with
  positions come from it. Nordgaren's vanilla version, **DS2-META** (github.com/Nordgaren/DS2-META, MIT; based on
  Atvaark's Cheat Engine table), was read for ideas. Reviewed 11 Nov 2026: `findings\ds2-meta-review.md`.
- **LordRadai** for DebugManager: how the game's own debug draw can show hitboxes and hit models, its pause and game
  speed, and its "Disable character drawing" switch showed where to look. Its source is not public; we studied what
  it does in the game, and copied no code. Also for the community work on phantom hitboxes and frame timing.
- **kh0nsu**'s EldenRingTool for the idea of a practice tool with views and a window. It has no licence, so ideas only.
- The community Cheat Engine tables ("Bob Edition" v4.09.5 and others) for many of the first pointer chains.
- Christer Ericson, *Real-Time Collision Detection*, for the segment-to-segment distance the shape dump uses.
- The on-screen label's letters are the **Hershey Simplex** font (A. V. Hershey, U.S. National Bureau of Standards,
  1967; public domain), taken from OpenCV's copy.
- **Evan** (known as "Evan the Half Grown Hollow" on Discord) for the community sheet "Dark Souls 2 SOTFS -
  Comprehensive Enemy Defenses V2", which he built by hand from the game's params. The enemy names in
  `enemy-names.json` come from it (`tools\make_enemy_names.py`). Evan did not make, check or approve this tool.
  Original: https://docs.google.com/spreadsheets/d/1Nx5TWlQfiEGv2Q5-o_GcH5EAOhE8YXMtMH4J5bBXKa4/edit?gid=442198114#gid=442198114

What was taken from the others above is facts about the game (addresses and pointer chains, which DS2S-META
publishes under the MIT licence) and ideas. No one else's code is copied into this tool.

Licence: MIT (see `LICENSE`). Keep this list with any copy.

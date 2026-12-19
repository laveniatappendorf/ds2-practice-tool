# DS2 Practice Tool: in-game DLL version (plan)

Started 10 Nov 2026 (night). The author asked whether the practice tool could load into the game the way the Boss Arena
loads through Mod Engine, so it can do what a Cheat Engine table can't (hitbox and hurtbox views), with an
Elden Ring Tool style window and hotkeys.

**Short answer: yes.** Research and a first test build are done; nothing has run in the game yet. The Cheat Engine
table (CE-TABLE-PLAN.md) is untouched and stays the first release.

**Status at the end of 11 Nov 2026:** the view DLL runs in the game: attack hitboxes, hit models for the player
and enemies, a contact layer that matches real hits, pause, frame advance and slow motion, all tested live by
the author. **Later the same day (offline, not yet in the game): view DLL 0.9** (F10 shape dump with hitbox-to-hit-model
gaps, the aid V1 and the first-touch tests needed; a shared-memory link for the window) **and D4 part 1** (the WPF app
loads the DLL, connects to it, and drives it from a new view panel and rebindable F-key hotkeys). Live tests waiting:
D4a and P1 (section 6). **D4a then ran (mostly PASS); its fixes, D4 part 2, line thickness (0.10) and a "hide
character models" switch are built offline; next live test D4b.** **D4b (11 Nov evening): steps 1 to 3 PASS; medium /
thick lines crashed the game three times (0.10 overfilled the game's 2.75 MB draw memory). Fixed offline in view DLL
0.11 (section 9); D4b goes on from step 4 with 0.11.** **Late that night (offline): 0.11.1 (game step count in the
F10 dumps) and `tools\dump_read.py` (reads the dumps: P1's first-touch / HP-drop frames, V1 by numbers against the
params); the Cheat Engine table got the app's nudge fixes (0.2.4-dev).** Short version and next steps:
`SESSION-2026-11-11.md`. Sections 1 to 4 below are as first
written on 10 Nov; sections 5a, 5b and 9 carry what changed since.

## 1. What tonight settled

| Question | Answer | How sure |
|---|---|---|
| Does the community viewer (DebugManager) use a built-in hitbox viewer or its own renderer? | Neither: it builds the shapes itself and draws them through the **game's own debug draw context**. Detail: `findings\debugmanager-hitbox-view.md` | Read from the files |
| Can we draw the same way? | Yes. The draw context, its two calls and the scene callback are identified | Static; needs a live proof (D1) |
| Can a DLL of ours load beside Mod Engine and the Boss Arena? | Yes, two ways (section 3). Mod Engine's `chainDInput8DLLPath` is real code, not just a setting name | Read from Mod Engine's code; not run |
| Can we build a DLL on this PC? | Yes, **today, with nothing installed**: Rust 1.87 is here, and a DLL with no C runtime links with Rust's own linker | Built and tested offline |
| Is there a C++ compiler here? | No (no Visual Studio, no Windows SDK) | Checked |

## 2. Shape of the tool

- **The DLL** (inside the game): draw hook, shape drawing, per-frame reads on the game's own thread, code hooks
  (repeat attack). Small, no dependencies.
- **The window** (outside the game): the existing C# WPF app (`src\`, built 6 Nov, parked on 10 Nov). Always on
  top, global hotkeys, lists and tick boxes. It loads the DLL into the game and talks to it over a named pipe.
- **The Cheat Engine table**: stays as it is, for players who would rather not run a new program. Its live-proven
  addresses and fixes are the source for both.

What the DLL adds over the table: hitbox / hurtbox / other views, exact per-frame timing (i-frame and hit overlap
on the frame they happen), hooks without Cheat Engine, and a game list of characters instead of memory scans.

## 3. Loading, and living beside Mod Engine and the Boss Arena

Mod Engine is the `dinput8.dll` in the game folder, and the Boss Arena needs it there. Three ways in:

| Route | How | Works with Boss Arena | Works on a plain install | Notes |
|---|---|---|---|---|
| **A. The window injects the DLL** (recommended) | The app starts a thread in the game that calls `LoadLibrary` | Yes, nothing shared | Yes | No file in the game folder, no ini edit, arena updates can't undo it. Also fine beside DebugManager or the ASI loader. Loads after the game has started, which is early enough for every hook we need |
| **B. Mod Engine chain-loads it** | `modengine.ini`: `chainDInput8DLLPath="\ds2pt.dll"` (game folder + that path; the DLL must export `DirectInput8Create`) | Yes, but it edits the arena's ini, and each arena update ships a fresh ini | Only with Mod Engine installed | Loads at boot. One chain slot, so nothing else can use it |
| C. Our DLL as `dinput8.dll`, loading Mod Engine itself | rename games | Fragile | Yes | Not planned |

- The DLL is built so **A and B both work** (it exports `DirectInput8Create` and forwards it), and on a plain install
  it can even sit in the `dinput8.dll` slot itself.
- **Hooks don't collide with Mod Engine**: it hooks file opening, `SteamAPI_Init`, the save path and `WSAStartup`.
  We hook the scene draw (a vtable slot), the AI request site (exe+42783A) and later the hitbox constructors.
- **DebugManager** hooks the same scene callback (by MinHook, at the function; ours is at the vtable slot, so both
  can coexist in principle) and an AI function nearby (exe+427570, a different function from ours). Running both is
  not a goal; keep DebugManager off in tests as before (its heap crash).
- **Offline rule**: with the arena's ini (`blockNetworkAccess=1`) the game can't go online at all. On a plain
  install the window applies the existing rule (Steam's offline setting + no outside connection) before it injects
  and keeps re-checking, as the app and the table already do.

## 4. Decisions for the author

My recommendation is first in each row. **Accepted 11 Nov 2026** (the author: "Yes, as recommended"): E1-E6 all as
recommended.

| # | Question | Recommended | Alternative |
|---|---|---|---|
| E1 | Go ahead with a DLL version at all | **Yes, after the table's tests**, starting with the two-minute probe test (L1) | Leave views to DebugManager |
| E2 | How it loads | **Route A** (window injects), with B kept working | B only ("it's a Mod Engine add-on") |
| E3 | Language for the DLL | **Rust, no runtime** (builds here now; the test DLL is 20 KB) | C++ with MinHook: needs Visual Studio Build Tools installed (several GB), but DebugManager's and most community code is C++ |
| E4 | The window | **Bring the parked WPF app back** as the window, once the table's live fixes are carried into it | No window at first: the DLL reads hotkeys and a settings file; the table stays the "panel" |
| E5 | First view | **Attack hitboxes** (data known from 2 and 6 Nov), then hurtboxes (needs tracing) | Hurtboxes first |
| E6 | Trust | The 7 Nov point stands: a new exe + DLL is a harder sell than a table. **Open source on GitHub, MIT, small, with build steps**; the table stays the low-trust option | |

## 5. Milestones

| # | What | Needs | Size |
|---|---|---|---|
| **L1** | Probe test by injection (section 6) | The author, 2 minutes, game running offline | **PASS 11 Nov** (section 9) |
| **L2** | Probe test by Mod Engine chain-load (section 6) | The author, 5 minutes, the Mod Engine test copy | **PASS 11 Nov** (section 9) |
| **D1** | Proof: draw one wire box at the player from the scene callback | L1's answers help (which passes run, context class) but the build can try each pass by key | **PASS 11 Nov** (pass 1; section 9) |
| **D2** | Attack hitboxes: read the game's own list each frame (DamageManager, found live 6 Nov; no constructor hooks needed), spheres and capsules drawn; red = normal, yellow = phantom. Later: colours by state (already hit) | D1 | **PASS 11 Nov** (section 9); yellow (phantom) not seen yet |
| **D3** | Hurtboxes. The player's is in D2's second mode (ragdoll capsules, found live 6 Nov). Then other characters from the game's character list, the player's i-frame colour, and the contact layer (section 5a) | D2 | **PASS 11 Nov**, but on the ragdoll, which turned out not to be the hurtbox: superseded by D3b |
| **D3b** | Enemy hit models. Live 11 Nov: of 21 characters in the game's list only the player and human-shaped NPCs have a ragdoll at [[chr + 100] + 458]; the rest gave nothing. Find where an enemy's hit model lives (DebugManager's "Draw character hit models", DLL+18690 / DLL+18820, is the guide) | D3 | **PASS 11 Nov** (0.6 to 0.8): hit models for everyone, dead ones left out, and shown to be the hurtbox by the game's collision table |
| **T1** | Time control: pause, one frame on, slow motion, by wrapping the in-game step (section 5b) | D1 | **PASS 11 Nov**: pause, frame advance, frame holding (0.4.1), smooth slow motion (0.5) |
| **V1** | Check against DebugManager (the author, 11 Nov): same scene in both, compare shapes by eye and, if possible, by numbers (section 5b) | D3b, T1 | steps written (section 6); by numbers now possible without DebugManager running (F10 dump, 0.9); not started |
| **D4** | Window link: the app injects, a shared memory block (not a pipe: no thread needed in the DLL) carries commands and state; carry the table's live fixes into the app (teleport without read-back, attack id at `[ChrAi+40]+50 / +54`, lock-on route A only, no always-on search: the game's CharacterManager list instead) | E4 | **part 1: D4a mostly PASS 11 Nov**; part 2 (the table's fixes), the D4a fixes, 0.10 lines and hide models BUILT offline 11 Nov evening; **D4b steps 1-3 PASS, step 4 crashed (thick lines), fixed in 0.11 offline**; D4b steps 4-10 next |
| **D5** | Move the repeat-attack hook and the enemy list into the DLL (no scans, no Cheat Engine) | table M3 result | one session + live |
| **D6** | More views, one at a time: poise, AI sight cones, event areas, map collision | D2 | half a session each |
| **D7** | Release: README, offline warning, hotkey sheet, GitHub | | one session |

## 5a. Two layers: what is drawn and what is tested

The author, 11 Nov: the earlier hitbox findings matter for this tool. They are in
`Research\DS2 Scholar PC\findings\phantom-hitboxes-pc.md` (LordRadai's claims checked in code 2 Nov, live 6 and 7 Nov). In short:

| Finding | Status | What it means for a viewer |
|---|---|---|
| Frame order: characters part 1 -> physics step -> characters part 2 | code | |
| A normal hitbox (`PXBulletRigidBody`, about 94 % of damage rows) is hard-keyframed: its Havok body only reaches this frame's target in the next step | live, every frame | the body is where the target was one frame ago |
| The hurtbox is set to the new pose after the step, so the step tests the previous pose | live, in effect | hitbox and hurtbox are both one pose behind, so they cancel out |
| Damage lands the frame after the drawn overlap, never earlier | live, 8 of 12 clean hits exactly | a red overlap on screen = damage next frame |
| A phantom hitbox (`PXBulletPhantom`: `cycle_period` > 0 or `hitbox_expand_speed` > 0; multi-hit and expanding attacks, map hazards) tests at once, swept from its last place to its new one | code only | it is one frame ahead of the hurtbox: damage on the frame of the drawn overlap |
| The damage check uses this frame's i-frame counter while the shapes are one pose old | live, 12 of 12 | against the drawn models the i-frame window sits one frame early |
| A touch blocked on the last protected frame carries over (2 ghost hits of 12) | live | a hit can land after the blade has left |
| A hitbox's first frame never hurts, and its last drawn position is never tested | live, few cases | |

**From 0.8 the layers are (this replaces the list below, which described 0.3 to 0.7):**

- **Contact layer (default):** everything where the physics has it now. Normal hitboxes at their Havok body,
  phantom hitboxes at their target, hit models at their bodies. The pair is consistent, both being the animation
  state of one frame ago, so a normal hitbox touching a hit model here is the contact behind damage on this
  frame (6 Nov: HP dropped on the frame the hitbox body first touched, in 8 of 12 clean hits). On screen both
  trail the character models by one frame.
- **Drawn layer (Shift + F11):** DebugManager's picture, for comparing with it. Hitboxes at this frame's target,
  where the weapon is on screen; hit models still at their bodies, one frame behind. A red overlap here is one
  frame early on the hitbox side only, which is the mismatch Radai's video set out to explain.
- Not available: the hit model at this frame's pose (its target). It is not in the body wrapper; it would have
  to be rebuilt from the skeleton. Phantom pairing (phantom now against a hit model one frame behind) is still
  from code only; bombs make it testable.

What the view DLL did with this (0.3 to 0.7):

- **Drawn layer** (default): hitboxes at their target, hurtboxes at this frame's pose. It matches the models on screen
  and DebugManager. Read it as: a **red** overlap is tested by the next step, a **yellow** one was tested already.
- **Contact layer** (Shift + F11): what this frame's physics tested. Normal hitboxes at their Havok body (last
  frame's target), phantoms where they are now, hurtboxes at **last game frame's** pose (the DLL keeps one frame of
  history, keyed on the game frame counter GameManagerImp +104). An overlap here is the one behind damage on this
  very frame, for both kinds. For normal hitboxes it is the drawn layer one frame late.
- **White player hurtbox** = the roll counter [PlayerCtrl + B8] + 5F0 is not 0 this frame, which is the value the
  damage check uses.

**Correction, 11 Nov (section 9):** the hurtbox is the 11-part hit model on collision layer 3, not the ragdoll
this section was written around; the game's collision table says attacks do not collide with the ragdoll. The
hurtbox rows above were measured on the ragdoll. Whether the hit model's own bodies trail the pose by a frame is
being measured (`tools\lag_probe.py`); until then treat the contact layer's hurtbox timing as unconfirmed.

Not proven: that the draw pass always sees a finished game frame (it runs on a pool thread). The DLL counts how its
draws line up with game frames ("one game frame on / same again / skipped") and logs that at every switch. Phantom
timing is still code-only; a contact-layer test against Force or a fire pillar would be the first live check.

Ideas this opens (not built): mark a hitbox on its first frame; flash when the player's HP drops, to compare with
the overlap; a frame-advance key for studying one swing.

## 5b. Time control, and checking against DebugManager (the author, 11 Nov)

**Time control.** The author: slowing or stopping the game would help, other mods do it, is it compatible with what we
do? Yes, and with the same no-patch method as the draw hook:

- GameManagerImp's per-frame update (vtable slot 3, exe+1C32D0) reads its state at +24AC and calls
  `table[state](GameManagerImp, dt*)` from a table of 32 step functions at exe+10C49E0. **In game the state is 30** (read from the running game, 11 Nov), so entry 30 (exe+10C4AD0 -> exe+1BF810) is the
  in-game step. Its body is obfuscated (it jumps into the exe's second code section). Entry 28 (exe+1BF200, the
  function the 6 Nov work read for the frame order) is never called through the table in normal play: my first
  build wrapped that one and F1 did nothing (0.4, 11:33).
- DebugManager pauses at this same step (its hook `GameManagerImpUpdateIngame`, detour DLL+33470): paused and no
  step request = it does **not** run the step, and instead calls the camera update exe+492880 ([GameManagerImp +
  20], dt*) and the front end update exe+501C20 ([GameManagerImp + 22E0], dt). A "step" flag runs the step once.
  Its "Game Speed" is a different mechanism: it scales dt for the whole game and divides it back out for the camera
  and the front end (detours DLL+344B0 / DLL+344E0).
- The view DLL (0.4.1) swaps table entry 30 for a wrapper, exactly as it swaps the draw callback's vtable slot. It
  writes no game value. **F1** (or Pause) = hold every frame; **F2** (or Page Down) = run one game frame; **F3** (or Page Up) = slow
  motion. Held frames update the camera and front end the way DebugManager does.
- **Slow motion, second version (0.5).** The first version held each game frame for 2, 4 or 8 display frames, so
  every game frame stayed a normal 1/60 step. The author found it very jerky (at 1/8 it is 7.5 pictures a second). 0.5
  does what DebugManager's Game Speed does (its detour DLL+34460 on exe+30C0D0): scale the frame's dt at the
  scene update, class `ModelTestScene`, vtable slot 2 at exe+10DEC88, (this, dt by value). Smaller steps, so it
  is smooth. If that slot is never called the DLL scales the in-game step's dt instead and says so in the log.
  Costs: (1) frame counts are no longer those of normal play (at 25 % an attack spans four times as many game
  frames, and the one-frame lag is a quarter of a normal frame), so **exact frame study = F1 + F2**, not F3;
  (2) the camera and HUD slow down too (DebugManager divides dt back out for them with two code hooks; we have
  no pointer to swap for that); (3) anything tied to frame count rather than time runs more often per second of
  game time (weapon wear is the known DS2 case). Frame holding is still there for the window (`ViewTime` hold).
- Drawing continues while held, so both layers can be studied on a frozen frame (Shift + F11 no longer drops the
  hurtbox history, for this reason).
- Seen live: the health bar's yellow "just lost" part is not shown while the step is held; read HP as a number.
- Not known until live: whether input, sound or anything else misbehaves while held; whether the pad still moves
  the camera; that the game frame counter stands still. This is the first feature that changes what the game does.

**Checking against DebugManager (V1).** The author wants our shapes checked against LordRadai's menu, which is known to
be right, by eye and if possible by numbers, because the sizes of every enemy's capsules are not known by heart.

- Both can run in one process in principle: DebugManager patches the code of exe+30CB60 (MinHook), we swap the
  vtable pointer to it, so our hook calls through its hook. Same for the step: it hooks inside the step, we swap
  the table entry. Not tested. DebugManager only runs in the debug copy (`DS2 Scholar PC Debug`, its
  `dinput8.dll.off`), and it has crashed that copy before (`DS2 Boss Arena\findings\crash-debugmanager.md`).
- By eye: same save, same enemy, game paused on one frame, its "Draw damage collisions" / "Draw character hit
  models" on, ours on: the two wireframes should coincide (drawn layer). Our colours differ from its, which helps.
- By numbers: add a key that writes every shape we draw (type, radius, ends, position, damage id, owner) to the
  log on one frame; compare with what DebugManager reads (its record builder DLL+1D280 for hitboxes) or with the
  param data (DAMAGE_PARAM radius / length per damage id, which our 6 Nov logs already matched for two enemies).
- D3b comes first: DebugManager's hit-model code is also where we learn where enemy hit models live.

## 6. Live tests (after the table's T3): L1, then D1, then L2

The probe draws nothing and writes no game value. It swaps one vtable pointer for a pass-through that counts calls
and writes a short log. Any other exe or game version: it does nothing. Offline self tests pass
(`tools\probe_test.py` 19 / 19 on a fake image; `tools\probe_inject.py selftest`).

### L1: injection (2 minutes, any install, Steam Offline)
1. Start the game, load a save.
2. Run:

   ```
   uv run --python 3.12 python "E:\DS2\DS2 Practice Tool\tools\probe_inject.py"
   ```

   It refuses unless the game is 1.0.3.0 and offline.
3. Play for a minute: walk, open a menu, rest at a bonfire or travel (a loading screen).
4. Close the game normally. The log is `E:\DS2\DS2 Practice Tool\dll\run\ds2pt_probe.log`.

**What I need from it**: "hook in place"; which pass numbers appear (0 to 3 expected) and how often; the thread;
"context vtable exe+11DA738" (or another class). **Watch for**: any stutter, crash or oddity at loading screens.

### L2: Mod Engine chain-load (5 minutes, `E:\DS2\DS2 Boss Arena ModEngine Test\Game`)
1. Copy `dll\probe\target\x86_64-pc-windows-msvc\release\ds2pt_probe.dll` into that `Game` folder.
2. In its `modengine.ini`, set `chainDInput8DLLPath="\ds2pt_probe.dll"`.
3. Start that copy, load the arena save, play for a minute, close.
4. The log is `Game\ds2pt_probe.log`. Expect "DirectInput8Create called", "hook in place", the pass lines, and the
   arena working as before (bonfire list, a boss fight).
5. Undo: set the line back to `""`, delete the DLL and the log.

### D1: one box at the player (5 minutes, any install, Steam Offline; after L1)
Unlike the probe, this one **calls the game's draw functions**, so a crash is possible. Nothing is drawn until you
press the key, so if it crashes we know it was the drawing. It writes no game value.

1. Start the game fresh (the probe and the view DLL can't share a game process) and load a save.
2. Run:

   ```
   uv run --python 3.12 python "E:\DS2\DS2 Practice Tool\tools\probe_inject.py" view
   ```

3. In the game press **F11**. Expected: a green wire box around your character (0.8 m wide, 1.8 m tall) that
   follows you. F11 again = off.
4. If there is no box, press **Ctrl + F11** to move to the next draw pass (1 -> 0 -> 2 -> 3 -> 1) and look again.
5. Walk behind a wall and a pillar: is the box hidden by them or drawn through them? Open a menu: is it drawn over
   the menu?
6. Close the game. The log is `dll\run\ds2pt_view.log`.

**What I need from it**: which pass showed the box (the log says); hidden by walls or not; over or under the HUD;
anything odd (flicker, wrong place, colours, a crash and when).

How the box is drawn (read from the game's own grid routine and DebugManager's line drawer): the game's helper
ctor exe+B40490(helper, context), the four render states the game's own routine sets (0x19 = 0, 6 = 1, 7 = 3,
8 = 1), then context vtable +40 = draw (1 = line list, 24 vertices, vertex pointer, 0x20 bytes per vertex).

### D2: attack hitboxes and the player's hurtbox (10 minutes, any install, Steam Offline; after D1)
Same loading as D1, same risk class (it calls the same draw functions, more often). It reads the game's hitbox
list and writes nothing.

1. Start the game fresh, load a save near enemies (Forest of Fallen Giants is fine).
2. Run:

   ```
   uv run --python 3.12 python "E:\DS2\DS2 Practice Tool\tools\probe_inject.py" view
   ```

3. Press **F11** once = attack hitboxes. Swing a weapon, let an enemy swing, cast a spell if you have one.
   Expected: a **red** wire capsule or sphere on each attack while it is active; **yellow** for multi-hit or
   expanding ones (Force, fire storm, poison mist, map hazards). A magenta cross = a shape it can't draw yet.
4. Press **F11** again = the same plus your own hurtbox: about 18 **cyan** capsules on your limbs and body.
   Roll and walk: do they follow the character?
5. Press **F11** a third time = off. Close the game. The log is `dll\run\ds2pt_view.log`.

**What I need from it**: do hitboxes sit on the weapons (right place, right size, turning with the swing); do they
appear and vanish with the attack; does the hurtbox sit on the body; anything in the wrong place, left behind,
flickering, or a frame-rate drop in a busy fight; and with a large enemy between you and the camera, whether the
lines are hidden by it (the open depth question from D1).

Where it is drawn: at the place the game is moving the hitbox to this frame (the bullet's target, +20 / +30), which
matches the weapon on screen and DebugManager; the physics body is one frame behind that (6 Nov finding).

### D3: enemy hurtboxes, i-frame colour, contact layer (10 to 15 minutes, any install, Steam Offline; after D2)
View DLL 0.3. Same loading, same risk class. New here: it reads the game's character list (CharacterManager,
[GameManagerImp + 18], read from the exe on 11 Nov, never used live before) and draws many more shapes.

1. Start the game fresh, load a save near several enemies. Run the same command as D2.
2. **F11** three times = attack hitboxes + all hurtboxes. Expected: your own capsules in **cyan**, enemies within
   50 m in **green**. Look at a hollow, something large, and a boss if one is handy: is the green model on the body?
   Any magenta crosses (a shape it can't draw)? Any frame-rate drop?
3. Roll: your capsules should turn **white** for the protected part of the roll and back to cyan.
4. **Shift + F11** = contact layer. Expected: your hurtbox and the red hitboxes trail the models by one frame when
   moving fast (hard to see at 60 fps; a fast roll or a sprint shows it best). Let an enemy hit you a few times.
5. **Shift + F11** back, **F11** to off. Close the game. The log is `dll\run\ds2pt_view.log`.

**What I need from it**: green models on enemies or not (and which enemies have none or a wrong one); the white
flash on rolls; whether the contact layer looks sane (not left behind, not jumping); frame rate; crashes. The log
gives me the character counts, any class or shape type it did not know, and how draws lined up with game frames.

### D3b: enemy hit models (5 minutes, any install, Steam Offline)
View DLL 0.6. Same loading. F11 three times near enemies.

Expected: every enemy within 50 m wears 11 **green** shapes (head, chest, pelvis, arms, legs) that follow its
animation; you wear the same 11 in **cyan** plus the 18 thinner **blue** ragdoll capsules; both of yours turn
white while rolling. Look at a hollow, a large enemy and a non-human one (a dog, a boss): the log tells me if any
use the other form or a shape it can't draw. Use F1 / F2 to freeze a swing and look closely.

**What I need from it**: are the green parts on the enemies' bodies and the right size by eye; anything missing
on big or odd-shaped enemies; frame rate with many enemies; crashes.

### V1: side by side with DebugManager (15 minutes, the debug copy; not started, the author's call when)
DebugManager only runs in `E:\DS2\DS2 Scholar PC Debug\Game` (its `dinput8.dll.off` renamed to `dinput8.dll`),
and it has crashed that copy before, so this is for a short, deliberate session.

1. In the debug copy, rename `dinput8.dll.off` to `dinput8.dll`. Start that copy (Steam Offline), get into a
   map with enemies.
2. Run the same `probe_inject.py view` command. It should say the game is 1.0.3.0 and offline, then "hook in
   place" and "time control in place" (if DebugManager changed either pointer first, the log says which).
3. In DebugManager's menu switch on "Draw damage colliders" and "Draw character hit models"; in ours F11 three
   times. Pause (F1, or its own pause) on a swing.
4. Compare: our red / yellow against its damage colliders, our cyan / green against its hit models. They should
   lie on top of each other in our drawn layer. Screenshots of two or three enemies would do.
5. Afterwards rename the DLL back to `dinput8.dll.off`.

By numbers, without DebugManager: hitbox sizes can be checked against the params (radius and length per damage
id in DAMAGE_PARAM); the 6 Nov logs already matched two enemies that way. **From 0.9, F10 writes every shape of a
frame to the log** (type, radius, ends in world space, damage id, collision layer and group, owner, HP), so one
paused frame per enemy gives the numbers to set against DAMAGE_PARAM, or against DebugManager's own drawing of the
same paused frame (step 4: pause, F10, screenshot). **`tools\dump_read.py --params`** (11 Nov night) does the param
side for every dump in a log: the Forest hollow's swing 110301010 in the D4a dumps matches its EnemyDamageParam row
exactly (capsule r 0.4, length 0.6). So V1 by numbers only needs F10 on a few more enemies (big ones, bosses, a
player weapon, a bomb); the by-eye half still needs DebugManager.

### T1: time control (5 to 10 minutes, any install, Steam Offline)
View DLL 0.4. New risk: this is the first build that changes what the game does (it can skip the game's update
for a frame). It still writes no game value. Use a save you don't mind, in a quiet spot first.

1. Start the game fresh, load a save, run the same command as D2. F11 twice so hitboxes and your hurtbox show.
2. **F1** = pause (the author's Mac keyboard has no Pause key; Pause / Page Down / Page Up still work too). Expected: the world and your character freeze, the picture stays, the shapes stay. Try
   the camera stick: does the camera still turn? Does the HUD look normal? Any sound stuck?
3. **F2** a few times = one game frame each. Expected: the world moves on one frame per press.
4. **F1** again = resume. Then **F3** = slow motion (50 %, then 25 %, 12 %, then full speed on the next
   presses; smooth from 0.5 on, with the camera and HUD slowed too). Swing or roll in slow motion; try **Shift + F11** while paused to compare the two layers on one frame.
5. Near an enemy: pause mid-swing and step through the hit.
6. Back to full speed, close the game. The log is `dll\run\ds2pt_view.log`.

**What I need from it**: does pause freeze everything it should and nothing it shouldn't; does resuming leave the
game normal (no jump, no stuck input, sound fine); is slow motion smooth; does frame advance move exactly one
frame; anything odd with the camera, menus or loading screens while paused (don't pause on a loading screen on
purpose the first time).

Not done on purpose: I did not start the game or change any install.

### D4a: the window loads and drives the DLL (10 minutes, retail install, Steam Offline; view DLL 0.9 + app)
New: the first time the window (not the Python injector) loads the DLL, and the first time 0.9 runs in the game.
The view and time features are the same code as 0.8; what is new is the link, the F10 dump and the window's keys.

1. Start the game fresh (a 0.8 DLL from an earlier run must not still be loaded), load a save near enemies.
2. Run `E:\DS2\DS2 Practice Tool\app\DS2PracticeTool.exe`. Wait for the green dot ("In game | offline").
3. Top left, **Load into the game**. Expected messages: "view DLL loaded (log: ...)", then "view DLL 0.9.0 found in
   the game: views and time control in place". The panel line reads "off, contact layer | running".
4. Click through the panel: Show (Off / Attack hitboxes / + my hurtbox / + everyone's), Contact / Drawn, Also
   ragdolls, Pause / +1 frame / +5 frames, speed 100 / 50 / 25 / 12. The game should follow each click within a frame.
5. Back in the game: F11, Shift + F11, F1, F2, F3 as before (the window reads them now; the panel's last line says
   "keys: this window").
6. Pause on an enemy's swing near you, **F10** (or the panel's "Write this frame's shapes"), then **Open view log**:
   a "==== shape dump 1" block with the hitboxes, your hit model, the enemy's, and a "gaps" line per hitbox.
7. **Hotkeys...**: give one view action another key, OK, try it in the game.
8. Close the window while the game runs: F11 / F1 in the game should still work (the DLL takes its keys back;
   the log says "keys: back to the DLL's own keys").
9. Close the game. Send `app\run\ds2pt_view.log` and `app\logs\ds2pt-<date>.log` if anything was odd.

**What I need from it**: does loading from the window work; does every panel control do what it says; do the keys
work from the window, and after it closes; is the dump readable and do its gaps look right on a frame where you
can see the overlap; anything odd (a stall when loading, keys firing twice, the panel showing a wrong state).

### D4b: the fixes after D4a (10 to 15 minutes, retail install, Steam Offline; view DLL 0.11 + app)
A full game restart is needed (an older DLL stays loaded until the game closes).

**First run, 11 Nov 18:19-19:22 (view DLL 0.10):** steps 1 to 3 PASS (loaded, on top, hotkeys light the buttons;
app log: F11 x 20, Shift + F11 x 4, F3 x 8, F1 x 2, all run). **Step 4 crashed the game three times**, 0.3 to 3 s
after Thick with everyone's hurtboxes on (18:21:52, 18:23:37, 18:24:51; Medium ran 4 s without a crash). All three
crash reports: access violation at exe+1C31725, a memory copy from address 0, inside the game's playback of a
recorded draw (exe+96A161), copying 31,248 vertices = one of our draw calls. Cause and fix: section 9, last entry
(view DLL 0.11). A fourth game ran pause / frame-on / two dumps without trouble; then the game hung on exit and
Windows closed it at 19:22 ("stopped responding"): the same hang signature is on record on 25 Oct (before any
view DLL) and 10 Nov, so it is the game's own. Steps 5 to 10 have no writes in the app log, so they are still to
do. Side find: "Can't die" was bound to the left Windows key (VK5B) in `app\settings.json` and fired at 18:29; the
hotkey editor now ignores the Windows keys (rebind it in Hotkeys...).

**Go on from step 4 with 0.11** (`app\` now ships 0.11.1: the same draw-memory fix, plus a game step count in the
F10 dumps for P1):

1. Game, then `app\DS2PracticeTool.exe`, **Load into the game**. Expect "view DLL 0.11.1 found in the game", and in
   `app\run\ds2pt_view.log` a line "draw memory: DrawCmdBuffer 2816 KB, ... KB in use; we keep 1024 KB free".
2. **Keep this window on top** (Window and hotkeys box): the window should stay over the game.
3. **Hotkeys and buttons**: F11, Shift + F11, F3 in the game; the Show / layer / speed buttons should light up to
   match each time. (If one doesn't, say which key: the app log now lists every hotkey press.)
4. **Lines**: Thin / Medium / Thick with hitboxes and everyone's hurtboxes on, near a few enemies (where 0.10
   crashed). Which reads best? Any frame-rate drop on Thick? The view panel now shows a third line, "game draw memory
   X of 2.75 MB in use, ours N KB": note the figures on Thin and on Thick, and whether "drawn thin" / "left out"
   appear (no room: the hurtboxes go thin first, then out; the hitboxes are kept). **"COPIES REFUSED" must never
   appear**; if it does, stop and send `app\run\ds2pt_view.log`.
5. **Hide character models** (tick box in the view panel): models gone, shapes still drawn, player included?
   Untick: models back. Does anything else vanish (weapons, effects, the HUD)?
6. **Nudges**: several quick nudges in a row on flat ground and on a slope, then **Undo last move** (or Ctrl+F4) a
   few times. Then nudge off a ledge or into a wall on purpose: if you drop more than 5 m within 5 s, you should be
   put back, with a message.
7. **Repeat attack** on a boss: lock on, wait for the move you want, Ctrl+F9 (or the tick box). The target panel's
   "recent [...]" list should fill with attack ids as the boss attacks; the message names the latched id.
8. **No gravity, then No collision** (Position box): nudge up and down with no gravity (you should stay where you
   are put); walk into a wall with no collision. Untick both on solid ground. **AI off** (All enemies box) near an
   enemy: does it stop, and start again when unticked?
9. **Restore HP and stamina too** and **Restore camera too**: save slot 1, take some damage and turn the camera,
   restore. Is the camera put back, or does the message say "no camera"? (That settles the camera chain.)
10. Close the window (models, gravity, collision, AI and everything else go back), close the game. If anything was
   odd, the logs are `app\logs\ds2pt-<date>.log` and `app\run\ds2pt_view.log`.

**Second run, 13 Nov afternoon (view DLL 0.11.1, retail install, game started 15:40):**
- Step 2 PASS (always on top). Step 5 PASS (Hide character models). Step 6 PASS with a note: nudges can still put
  you through scenery (a nudge is a teleport), and Undo last move puts it right.
- **Step 4 FAIL: hurtbox lines mostly not drawn, a flicker now and then; thin = thick.** The view log says, nearly
  every frame: "draw memory short at the frame's start (2391 of 2815 KB in use): nothing drawn this frame". A
  read-only probe (`scratchpad heapprobe.py`, 615,347 samples over 179 display frames) shows why: the heap's "in use"
  ([heap+40]) rises to 2,815 KB = the whole heap (2,883,056 of 2,883,552 bytes) on EVERY frame and falls back to
  about 2,344 KB, while the game draws normally. So it counts space handed out in chunks, not space filled, and it is
  no measure of room: 0.11's KEEP_FREE (1 MB) guard on it almost never lets us draw. Other heap qwords: +028 =
  2,097,152 (a 2 MB chunk size?), +008 = 4114. Fix = 0.11.2: drop that guard; keep the checked copy (a refused
  vertex copy skips our draw, never reaches playback) and a per-frame cap at what 0.8 / 0.9 drew safely.
- Version banner: 0.11.1 logs "---- ds2pt_view 0.11.1" correctly; the "0.9.0" at the top of `app\run\ds2pt_view.log`
  is an older session (the log is appended across loads).
- Before the boss steps (7 to 9), at the author's request: Hidden Chamber bonfire (25660, Black Gulch) lit with
  `b2.py light 25660` (level 0 -> 1) and 10 Bonfire Ascetics (60527000) given with `arenactl.py give 60527000:10`
  (game pop-up shown), so bosses can be re-armed on the retail install without the Boss Arena mod. Hotkey "Can't
  die" moved off the Cmd key (VK5B) to Ctrl+F7 in `app\settings.json` (it fired at 12:22 today).

**Third run, 13 Nov 16:02-16:10 (view DLL 0.11.2, published ~16:00; game pid 6204):**
- **Step 4 PASS** (the author: "lines working, all settings", no frame-rate cost on a strong PC). View log: 0.11.2 loaded,
  "we take at most 640 KB a frame", first all-hurtbox draw 189 shapes, Thin / Medium / Thick switched several times,
  **no "COPIES REFUSED", no refused copy, no short frame** in the whole run.
- **Step 7 PASS: repeat attack on a boss** (The Rotten, EnemyParam 326000, Black Gulch via the Hidden Chamber): hook
  in place (exe+42783A -> cave), latched attack 15 (16:03:37-16:04:28) and attack 16 (16:04:32-16:05:08). The author:
  "works, same as Elden Ring; some attacks have long interim animations between attacks". Our reading (not checked):
  the hook only changes WHICH attack the AI asks for when its own script decides to attack; between those decisions
  the boss walks / repositions as its script says (and a swapped-in attack may not suit the distance the script chose
  for the one it wanted). Making it attack more often would mean driving the AI's decision timing: backlog (D5).
- Step 6 again PASS (nudges, 8 in a row with no gravity on, 16:06:55). **Step 8: no gravity PASS**; AI off turned on
  16:07:57 (not yet off again in the log); No collision not used yet.
- Also PASS: pause, one frame on (about 40 presses) and slow motion; player can't die, 1 HP, full HP, die; all
  enemies can't die (on at The Rotten, then still applied to the 10 enemies of the next area after the death reload,
  16:09:25). Three "set HP: no target" (target 1 HP / full HP pressed with nothing locked on): correct refusals.
- **Not yet done:** step 8 No collision and AI off back off; step 9 (restore with HP, stamina and camera: no restore
  in the log); step 10 (close the window: everything back). Window and game still open at 16:10 with AI off and all
  enemies can't die still on.

**Steps 8 to 10, 13 Nov 16:10-16:25** (the author: "mostly worked"):
- Target actions (Huntsman's Copse hollows): 1 HP, full HP, can't die / can die, freeze HP at 170 and at 7, unfreeze,
  kill: all PASS (log). Step 10 close: enemy floors and the repeat hook put back.
- **AI off FAIL -> fixed (window, published ~16:40):** AI off on 16:07:57 (`0 -> 1`), then a death reload; closing the
  window at 16:17 put back the floors and the hook but NOT AI off (no "back to 0" line); a new window session on the
  same game then saw the leftover 1 as the original, so on / off wrote nothing; the AI stayed off through a bonfire
  rest until the game was restarted (after which on / off wrote 0 -> 1 -> 0 correctly). Cause: the window drops its
  remembered switch values at every load (right for the player's own switches, whose object is rebuilt) but AI off
  is a global byte ([[GMI + 28] + 18]) that survives loads. Fix (Engine.HoldByte / ReleaseAll): each switch has a
  known normal value (0); with nothing remembered, switching off (or closing) writes the normal value if the byte
  still holds the "on" value; switching on over a leftover "on" value remembers the normal value. App tests 128 / 128
  (5 new: AI off through a load then off; a leftover 1 then on / off; release right after a load); with the old code
  three of them fail.
- **Restore camera: partial.** The author: sometimes right, sometimes not, once the right heading but looking at the sky.
  The log shows why: the restore writes only three floats at CameraManager + 1A0, which are the camera's POSITION
  (about 3 m from the player, 2.7 m up; DS2S-META restores the same three). The follow camera keeps its own angles and
  rebuilds its position from them, so a position alone is sometimes overwritten and can leave the angles
  inconsistent. Proper fix = find the follow camera's yaw / pitch (ExFollowCameraOperator, reached as GMI + 20 -> +28
  -> +B0 -> +18) with a read-only probe while the author turns the camera, then restore those (and maybe distance) with the
  position.
- **Camera probes, 13 Nov 16:53 and 16:55 (read-only, beep-cued; scratchpad camprobe.py / campitch.py, 856 + 560
  samples):** ExFollowCameraOperator = [[[[GMI + 20] + 28] + B0] + 18] (stable; the list at [IngameCameraOperator +
  B0] holds the game's ten camera operators: Action, Default, Subjective, ExFollow, Normal, Demo, FallDead, Grappler,
  Menu, Event). **Heading = +6D0** (radians, world; always the offset angle + 180 degrees, i.e. where the camera
  looks; tracked a full sweep). **Pitch = +6CC, copy +6F4** (radians, -0.698 to 1.222 = the game's -40 / +70 degree
  limits; correlation 1.000). +720 = current distance (shrinks when the camera tilts into the ground, 1.86 to 3.24),
  +724 = 3.60 nominal; +5F0 / +5F4 / +5F8 = camera offset from its target; CameraManager +170 to +1AC = the camera
  matrix (rows + position at +1A0) rebuilt from these each frame. The first run's "pitch" phase recorded no tilt (cue
  unclear); the re-run did.
- **Camera restore fixed in the window (published ~16:58; LIVE PASS 16:59, the author: "It worked"):** save at 16:59:51,
  restore at 16:59:58 wrote pitch 0.347 -> 1.167 (both copies; a steep upward view near the +70 degree limit) and
  heading 3.002 -> 3.085, matching the saved slot; the view came back as saved. Positions now save the follow camera's
  pitch and heading (`SavedPose.CameraAngles`), and a restore writes pitch (+6CC and +6F4) and heading (+6D0) and
  leaves the camera position to the game; positions saved before 13 Nov still restore the old way (position only,
  said so); if the free camera isn't the follow operator (locked on, a cutscene) nothing is written and the message
  says why. App tests 132 / 132 (fake follow camera with the real vtable; 5 new camera checks).
- No collision: not reported either way.
- No collision: not reported either way.

### P1: phantom timing with bombs, and the first-touch frame (10 minutes; after D4a, or with the injector)
Open since 0.8 (section 5a): a phantom hitbox tests at once, so in the contact layer it should hurt on the first
frame it touches a hit model, the same as a normal one. Bombs make it repeatable (11 Nov: damage ids 60570000 urn,
normal; 60570010 explosion, phantom).

1. Near a lone enemy, F11 three times (everyone's hurtboxes), contact layer.
2. Throw a firebomb at it. **F1** as it leaves the hand, then **F2** a frame at a time. On each frame from the urn
   touching down: **F10**. (F10 dumps the next drawn frame; one F10 per F2 is enough. From 0.11.1 each dump carries
   the game step, so a missed or doubled F10 is no longer a problem: just press them in order.)
3. Stop when the enemy's HP has dropped (the dump's "character C2 ... HP" line shows it; the HUD bar does not
   while paused).
4. The same once for a normal hit on you: pause as an enemy's blade comes in, F2 + F10 each frame until your HP drops.
5. Send `run\ds2pt_view.log` (window) or `dll\run\ds2pt_view.log` (injector), or run the reader yourself:
   `uv run --python 3.12 python tools\dump_read.py --last 20` (add `--params` for each damage id against its param).

From the dumps I can read the frame where each gap first goes below 0 ("TOUCH") and the frame where HP drops, for
a phantom and for a normal hitbox. Expected: the same frame for both, in the contact layer. `tools\dump_read.py`
(11 Nov night) does this: its timeline ends with one line per character whose HP dropped, e.g. "first TOUCH in dump
4 (step 1003) by 60570010 (phantom, ...) -> HP dropped on the TOUCH frame" (or "N frames after"). It also marks a
weapon touching its own wielder as "own" (not a hit), which the dumps' TOUCH word does not.

## 7. Risks

- **The scene callback may not run in a normal boot** (the debug copy boots through DebugManager's scene select).
  L1 answers it. Fallback hooks: the front-end draw exe+39A850 or the game scene draw exe+4B12E0.
- **Drawing from the wrong pass or thread** can crash or draw nothing. D1 is deliberately one box.
- **Crashes from our own code inside the game** take the game down with them (an outside tool can't). Keep the DLL
  small, check versions and bytes before every patch, undo on exit.
- **Antivirus** may flag DLL injection. Route B avoids the injection step; signing is not planned.
- **Online bans**: same rule as today (offline only, refuse otherwise).
- **No runtime in the DLL** means no ready-made libraries (no MinHook, no std). Fine for vtable swaps and fixed-site
  patches on one known exe version; if it starts to hurt, switch to E3's alternative.
- **DebugManager's licence**: its source isn't public. We use what its behaviour shows about the game, not its
  code. Credit LordRadai for the method.

## 8. What exists now

| File | What |
|---|---|
| `SESSION-2026-11-11.md` | handover: what works, how to run it, what was learnt, what is next |
| `findings\debugmanager-hitbox-view.md` | the viewer assessment and the game's draw calls |
| `dll\shared\rt.rs` | shared by both DLLs: runtime shims, log, reads that fail instead of crashing, the dinput8 export |
| `dll\probe\` | Rust project: `ds2pt_probe.dll` (21 KB, kernel32 only), the passive probe of L1 / L2 |
| `dll\view\` | Rust project: `ds2pt_view.dll` 0.11.1 (kernel32 + user32): hitboxes, hit models, two layers, time control, F10 shape dump (with the game step from 0.11.1), the window link, line thickness within the game's draw memory (0.11). Build: `cargo build --release --offline` in that folder |
| `tools\probe_test.py` | offline test of the probe on a fake game image (19 checks) |
| `tools\view_test.py` | offline test of the view DLL on a fake game image with a recording draw context (159 checks; the dump and the link from 0.9, line thickness from 0.10, the draw-memory checks from 0.11) |
| `tools\dump_read.py` | reads the F10 dumps from a view log: per dump, a timeline with first TOUCH / HP-drop frames (P1), and `--params` against DAMAGE_PARAM (V1 by numbers); `selftest` (11 checks) |
| `src\DS2PracticeTool.Core\ViewLink.cs`, `ViewInjector.cs`, `ViewController.cs` | the window's side: the link (layout 1, mirrors the top of `lib.rs`), LoadLibrary in the game, load / connect / heartbeat / commands. The panel is in `src\DS2PracticeTool\MainWindow.xaml`. Tests: `tests\DS2PracticeTool.Tests` section E (link against the real DLL in the test process; a real load into a throwaway `ping.exe`) |
| `tools\probe_inject.py` | injector with the offline rule; `view` picks the view DLL; `selftest` and `log` commands |
| `tools\hitmodel_probe.py`, `tools\lag_probe.py`, `tools\contact_snapshot.py` | read-only probes of a running game (hit models; frame lag; HP and gaps on one frame) |
| `dll\run\` | loaded copies and logs; kept: `L2-chainload-ds2pt_probe.log`, `contact_snapshots.txt`, `lag_probe.json` |

## 9. Progress

- 10 Nov 2026 (night): research, probe DLL, injector, this plan. No live run. Next: the author's answers to E1-E6 and
  tests L1 / L2.
- 11 Nov 2026 (morning): **E1-E6 accepted.** Draw calls pinned down from the exe and DebugManager's line drawer:
  helper ctor exe+B40490 (sets the debug shader and matrices, needs a 16-byte aligned 0x60 block), draw = context
  vtable +40 (primitive 1 = line list, vertex count, vertices, 0x20), indexed draw = +58 (primitive 3 = triangle
  list). **D1 built offline** (`dll\view`: F11 box, Ctrl + F11 pass; refuses unknown context classes, no player, no
  debug-draw object); shared code moved to `dll\shared\rt.rs`, probe rebuilt (19 / 19 still). No live run yet.
  Next: L1, then D1 live, then L2; D2 (attack hitboxes) after D1 passes.
- 11 Nov 2026 10:07: **L1 PASS** (retail install, injection; the author saw no issue). Log `dll\run\ds2pt_probe.log`:
  hook in place; the scene callback **does run in a normal boot**; passes 0, 1, 2 and 3 each run once per frame
  (1500 each per 6000 calls, about 60 a second), **each on its own thread with its own context**; every context is a
  `DrawDeferredContext` (vtable exe+11DB4B8), not the plain `DrawContext`. Read from the exe afterwards: the
  deferred context's draw (slot 8, exe+B47000) takes the same arguments and **copies the vertices** into its own
  command buffer (count is 16-bit), and its set-state (slot 21, exe+B484E0) takes the same arguments, so the D1
  build's calls are right for it. Consequences: anything our hook shares between passes must be thread-safe; the
  view DLL now reads the keyboard in pass 0 only (rebuilt, 25 / 25). A `DINPUT8.dll` sits in the retail `Game`
  folder and was loaded alongside (not ours; the probe ran beside it).
  Slip: I ran the injector's self test while the author's D1 game was running; it deleted the first lines of
  `ds2pt_view.log` (load, hook, first call per pass). Self tests now use `dll\run\selftest`.
- 11 Nov 2026 10:12-10:15: **D1 PASS** (retail install, injection; the author's report). One F11 press showed the green
  box at the player, so **pass 1 draws in the 3D scene** (no Ctrl + F11 was needed; DebugManager's pass). No flicker,
  no crash. A pillar appeared to hide the box, so the pass looks depth-tested, but only a few pixels could be judged
  (the camera pulls in when a wall is in the way); a large enemy between camera and box would settle it. Not
  checked: over or under the menu / HUD. The log's key and "drew the box" lines were lost to the slip above (the
  press came before the deletion), so thread and context for the draw are not on record; the next run records them.
  Next: L2 (the author, in progress), then D2.
- 11 Nov 2026 (after D1): **D2 built offline** (`dll\view` 0.2, 44 KB). No constructor hooks: the 6 Nov live
  work (`Research\DS2 Scholar PC\tools\hitlog_pc.py`) already had the game's list, DamageManager [[exe+16148F0] + 10], vector
  +10 / +18 of 0x128-byte records with the PXBullet at +08. Each frame in pass 1 the DLL reads that list with
  fail-safe reads, places each sphere / capsule by the bullet's target position and rotation, and draws it as lines
  (capsule 136 vertices, sphere 96; at most 160 shapes a frame). F11 now cycles off -> attack hitboxes -> + player
  hurtbox (ragdoll capsules [[PlayerCtrl + 100] + 458]) -> off; the D1 box stays as a test mode. Bad data is
  skipped: unknown bullet class, radius or position not a sane number, rotation not unit length, list size not a
  whole number of records. Big buffers are static (a stack frame over 4 KB would need the C runtime's probe).
  `tools\view_test.py` 48 / 48. Not run in the game. Next: L2 result, then D2 live (section 6).
- 11 Nov 2026 10:17: **L2 PASS** (Mod Engine test copy, `chainDInput8DLLPath="\ds2pt_probe.dll"`; the author saw no
  issue, arena as before). Log kept as `dll\run\L2-chainload-ds2pt_probe.log`: Mod Engine loaded the probe at
  start-up and called its `DirectInput8Create`, which forwarded to the system dinput8; hook in place before the
  first frame; same four passes, 1500 each per 6000 calls, all `DrawDeferredContext`. New detail: at the first
  frame passes 0, 1 and 2 ran on one thread and pass 3 on another, so **a pass is not tied to a thread** (a job
  pool); our code must not assume either way (the view DLL's busy flag covers it). The author undid the ini line and
  removed the DLL. So both loading routes work: injection (E2's choice) and chain-load beside the Boss Arena.
  Next: D2 live.
- 11 Nov 2026: **D2 PASS** (retail install, injection; the author: enemy attacks in red where expected, own
  hurtbox cyan and following the character, all in the right place). Log: every draw in pass 1 on a
  `DrawDeferredContext`; hitbox counts 0 to 4, all normal (damage ids 130000000 / 130000001, 10004001 / 10004004,
  10060, and 9000 = the roll's own collider); 18 hurtbox bodies; no refusal, no unknown shape. No phantom was seen,
  so yellow is untested.
- 11 Nov 2026 (after D2): the author asked for the lag and phantom findings to be taken into account: section 5a.
  **View DLL 0.3 built offline** (58 KB, `tools\view_test.py` 65 / 65):
  - **Enemy hurtboxes**: the game's own character list, found in the exe: class `CharacterManager` (vtable
    exe+10E16D8) at [GameManagerImp + 18], pointer array +10 / +18 (its update, slot 1 exe+35A1E0, copies that
    range into a vector and calls each entry). Entries are accepted only if their vtable is `CharacterCtrl` or
    `PlayerCtrl`; anything else is counted and named in the log. Characters over 50 m from the player are skipped.
    No memory search (the table's suspect for the 10 Nov hang).
  - **i-frame colour**: the player's hurtbox is white while the roll counter is not 0.
  - **Contact layer** (Shift + F11), section 5a. Boxes (Havok type 3) are drawn; other types get a magenta cross and
    one log line per type.
  - F11 now cycles off -> hitboxes -> + player hurtbox -> + all hurtboxes -> off. One draw call per frame (all
    shapes in one vertex buffer, split at 32,640 vertices because the game's count is 16-bit) instead of one per
    shape. New export `ViewLayer(0 drawn | 1 contact)`; `ViewControl` modes 0 / 1 / 2 / 3 / 9.
  Not run in the game. Next: D3 live (section 6), then D4 (the window).
- 11 Nov 2026: **D3 mostly PASS** (0.3, retail install; the author: a clear one-frame difference between the
  drawn and contact layers, white flashes on rolls, green models on NPCs, red attack capsules, no lag or glitches).
  Log:
  - Draws line up with game frames exactly: 8,006 and 7,951 draws one game frame on, 0 repeats, 2 skips in all
    (around a loading screen). So the draw pass sees one finished game frame per draw.
  - The game's character list works: 21 characters in the Forest, all `CharacterCtrl`; one other class appeared
    later, `DemoCharacterCtrl` (exe+10DFFE8, cutscene characters), correctly left out.
  - **Gap: ordinary enemies were not drawn.** In the Forest only 2 characters had bodies: the player (18) and one
    with a single body. In the second area an NPC with a human ragdoll (18 bodies) was drawn. So
    [[chr + 100] + 458] is the hit model of the player and human-shaped NPCs only; hollows and other enemies keep
    theirs somewhere else. -> D3b. The 50 m cull also never triggered in the Forest ("0 too far" of 21), so the
    position chain may not hold for enemies either.
  - Shape types seen: 0 (sphere, a hitbox of radius 1.0) and 4 (capsule). No phantom hitbox yet.
- 11 Nov 2026 (after D3): the author's two requests are section 5b. **View DLL 0.4 built offline** (`view_test.py`
  77 / 77): time control by swapping step-table entry exe+10C4AC0 (Pause, Page Down, Page Up; export
  `ViewTime(paused, hold, advance)`); the layer switch keeps the hurtbox history. Not run in the game.
  Next: T1 live, D3b research (enemy hit models), then V1 (DebugManager comparison), then D4.
- 11 Nov 2026 11:33: **T1 first try, 0.4: F1 did not pause** (the author). Log: the keys were read ("time: PAUSED"
  lines) but no frame was ever held, so the wrapped function was never called. Read from the running game
  (read-only, `pcmem`): GameManagerImp +24AC = **30** in play, not 28. DebugManager's hook address exe+1BEC2B7 is
  a real function start in the second code section that reads [rdx] as dt and GameManagerImp +24B2, which fits
  entry 30's obfuscated body. **0.4.1** wraps entry 30 (exe+10C4AD0, expects exe+1BF810); 77 / 77 offline. What
  exe+1BF200 is called from is open again (it has no direct caller and is not the state-30 entry).
  Same session: the first **phantom hitboxes** were drawn (5 at once, damage id 210100120 = map hazards), so the
  yellow path ran without trouble; whether the author saw them is not known. Time keys are F1 / F2 / F3 (Mac keyboard).
- 11 Nov 2026: **T1 PASS** (0.4.1; the author: "that all worked"). Log: first held frame on thread 16360,
  pause / resume five times, frame holding 2 / 4 / 8, no trouble on resume. The author's notes: (1) **slow motion was
  very jerky** -> 0.5 below; (2) **a thrown bomb gives an expanding, so phantom, hitbox, drawn yellow, easy to
  place and repeat**: the log has damage id 60570000 (the thrown urn, normal) and 60570010 (its explosion,
  phantom), the ids the 2 Nov param work predicted. That makes bombs the tool for the open phantom timing test.
  Also seen: state 10 at the title screen (DebugManager's `GameManagerImpUpdateTitle` is entry 10), state 30 in play.
- 11 Nov 2026 (after T1): **View DLL 0.5 built offline** (`view_test.py` 83 / 83): smooth slow motion, F3 = 50 /
  25 / 12 % (section 5b); export `ViewSpeed(percent)`. Not run in the game.
  **D3b, read from DebugManager** (not checked live): its per-character drawer (DLL+19191) has separate switches
  for ragdoll, hit model, physical proxy and grab area, so **the hit model is not the ragdoll**. Its hit-model
  drawer (DLL+183E0) takes H = [X + 258] for a per-character object X: if the byte H+5E0 is 0, up to 11 slots of
  0x80 bytes from H+60, each with an `hkpRigidBody` pointer at slot +20; otherwise a pointer array at
  H+5E8 +60 / +68. It colours the model from state bytes X+E6 to X+F1 (likely the invincibility kinds: worth
  reading later). What X is (not `CharacterCtrl`; its first field is a pointer, not a vtable) needs the running
  game: `tools\hitmodel_probe.py` (read-only) tries the character, its members and their members. The game was
  at the title screen when I tried, so it has not produced anything yet.
  Next: the author tests 0.5's slow motion, then stands near enemies with the game running so the probe can read them.
- 11 Nov 2026: **0.5 slow motion PASS** (the author: "now smooth"; log: "slow motion through the scene
  update, dt 16.67 ms -> 8.33 / 4.17 / 2.00 ms", so the scene update slot is the live one).
  **D3b solved by reading the running game** (read-only, the author standing among hollows in the Forest):
  - Every character, player and enemy, has a **hit model**: class `CharacterRigidBody` (vtable exe+10E0798), owner
    `CharacterCtrl` at +08, 11 slots of 0x80 bytes from +60 (per slot: `PXUserDataCharacterCtrl` +08, `PXWorld`
    +18, `hkpRigidBody` +20, `PXKeyframedRigidBody` +30), all on collision layer 3. A hollow's and the player's
    are the same 11 parts: head sphere r 0.125, four arm capsules r 0.07, chest capsule and pelvis sphere r 0.2,
    four leg capsules r 0.1. One of 15 characters had the flag at +5E0 set and no slot bodies (the list form).
  - Reached from the character through its action controller: [[CharacterCtrl + E0] + 1B8] for `EnemyActionCtrl`
    (vtable exe+10E64B8), + 1F8 for `PlayerActionCtrl` (exe+10E4968). Held for all 15 characters in the list.
    DebugManager's own route ([X + 258]) was not found within two levels of the character and is not needed.
  - The position chain [[chr + F8] + F0] + 20 is wrong for enemies (it gave the same distance for all of them),
    which is why the 50 m cull never fired; the cull now uses a character's first body.
  - **Two models, one open question.** The player also has the ragdoll (18 thinner capsules, layer 5) that the
    6 Nov test matched to hits. DebugManager calls the 11-part one the hit model and draws the ragdoll under a
    separate switch. Which one the damage check uses is not settled; the 6 Nov fit does not decide it, since
    the two overlap closely. A paused, frame-advanced graze (hitbox touching one model but not the other on
    the contact layer) would. Whether the hit model's keyframed bodies lag like hitbox bodies is also open.
  **View DLL 0.6 built offline** (`view_test.py` 91 / 91): hit models for everyone (cyan = player, green =
  others), ragdolls in blue, both of the player's white during roll i-frames; export `ViewParts(1 hit model |
  2 ragdoll)`. Not run in the game. Next: D3b live, then V1.
- 11 Nov 2026: **D3b mostly PASS** (0.6; the author, with a screenshot): green hit models on enemies, the
  player's in cyan. Log: up to 12 characters and 145 hit-model bodies drawn at once, the 50 m cull working (10
  to 18 of 21 too far), only sphere and capsule shapes. One character had 24 bodies: the large ogre, through the
  **list form** (flag +5E0 set), which the author saw drawn correctly, so that form is now live-proven too.
  **Bug: a killed hollow's green model stayed frozen where it died** (the ogre's vanished). The hit model object
  outlives the character's death. **0.6.1** (`view_test.py` 95 / 95, not run in the game) leaves out (1) any
  character whose HP ([CharacterCtrl + 168]) is 0 or less, and (2) any hit-model body that is not in a physics
  world (`hkpWorldObject` world pointer at body +10 is null), and logs both counts. It also counts ragdoll
  bodies that are not in a world without hiding them: if the player's ragdoll turns out not to be in the
  world, it cannot be what attacks collide with, which would settle the two-model question. The game was
  closed before I could read a dead hollow, so which of the two checks does the work is not known yet.
- 11 Nov 2026: **0.6.1 PASS** (the author: the green model disappears immediately on death). Log: the HP check
  did it ("1 dead left out", then 2); no hit-model body of a living character was out of the world. The
  player's ragdoll bodies are in the physics world, so that count did not settle the two-model question.
  **The collision filter did** (read-only, from the running game): hkpWorld +C0 is an `hkpCollisionFilterList`
  whose first filter is FromSoftware's `PXGroupFilter`, with a 64 x 64 layer table at filter +48. Layer = low 6
  bits of a body's filter info (+4C), group = the high 16 bits.
  - Attack hitbox bodies are on **layer 26** (group = the attacker's: 33 for the player, 36 for a hollow).
  - Layer 26 collides with **layer 3 (the hit model): yes**; with **layer 5 (the ragdoll): no**.
  - Layer 3 collides with 0, 22, 26, 27, 44, 45, 51 (0x33, a bullet's second body), 54, 56-63. Layer 5 with 0, 41,
    42, 44, 56-63.
  So **the hurtbox is the 11-part hit model**, for the player as for enemies; attacks pass through the ragdoll.
  The 6 Nov note that took the ragdoll as the hit model was wrong on that point (the two overlap closely, which
  is why its hits fitted). Its timing results were measured on the ragdoll and need re-checking on the hit
  model: the hit model's bodies are `PXKeyframedRigidBody`, like hitbox bodies, so they may trail the pose by a
  frame, which is Radai's claim 1 ("hurtboxes are one frame behind") and would change what the contact layer
  should show. `tools\lag_probe.py` (read-only) measures it from 10 seconds of the player running, stopping
  and rolling; the game had left play before I could run it.
  **View DLL 0.7** (`view_test.py` 96 / 96, not run in the game): only the hit model is drawn by default; the
  ragdoll is still available through `ViewParts(3)` for study.
  Next: run `lag_probe.py` while the author moves, fix the layers if the hit model lags, then V1.
- 11 Nov 2026 (0.7 loaded; the author confirmed by moving for the sample): **the hit model trails the pose by one
  frame.** `lag_probe.py`, 713 game frames with running, stops, turns and rolls, read-only. On the 52 frames
  where the movement changed by more than 2 cm, the hit model pelvis's step matched the ragdoll pelvis's step of
  the frame before best (mean error 0.018 m at one frame behind, against 0.031 m same frame, 0.028 m two behind,
  0.043 m one ahead); the same against the root (0.026 m at one behind, 0.046 m same frame). The slot's
  `PXKeyframedRigidBody` holds the body's current position at +50; no field in its first 0x100 bytes leads the
  body, so the hit model's target pose is not readable there. This is Radai's claim 1 ("hurtboxes are one frame
  behind, and the debug drawing shows the real data"), now measured on the real hurtbox. With the 6 Nov result
  for hitbox bodies it gives a simple rule: **the physics has both the hitbox body and the hit model body at
  the animation state of one frame ago, and tests those two against each other.**
  **View DLL 0.8** (`view_test.py` 95 / 95, not run in the game): the layers follow that rule (section 5a,
  rewritten). Contact is now the default layer; character bodies are drawn as read in both layers and the
  one-frame hurtbox history is gone (it was built for the ragdoll, which follows the pose at once).
  Next: 0.8 live, then V1.
- 11 Nov 2026 (0.8 live, the author): **the contact layer matches real hits.** Paused on a hollow's swing with F1 /
  F2, then several more hits in slow motion: the hit sound and the damage come on the frame the red hitbox
  touches the cyan hit model in the contact layer. My read-only snapshot of his paused frame
  (`tools\contact_snapshot.py`, kept in `dll\run\contact_snapshots.txt`): hitbox 110301010 (r 0.40, length
  0.60, group 35) 0.37 m inside the head part at its body, 0.45 m inside an arm at its target; HP 2329 against
  a cap of 2380 (max 2505), i-frame counter 0. Two things learnt about pausing: (1) the HUD does not show the
  yellow "health just lost" part of the bar while the step is held (the author), so the bar is not a guide on a
  frozen frame; the HP number is. (2) GameManagerImp +104 keeps counting while the step is held, so it counts
  display frames, not game steps; the log wording is corrected in 0.8.1 (`view_test.py` 95 / 95).
  Not yet looked at on a frozen frame: the first-touch frame exactly (the snapshot was already deep), a
  phantom (bomb) hit, and an i-frame boundary.
- 11 Nov 2026 (evening, second session, offline; the game was not running): **view DLL 0.9 and D4 part 1.**
  - **F10 shape dump** (also `ViewDump`, link command 6): on the next drawn frame, shown or not, the log gets every
    hitbox with its damage id, kind, collision layer and group, and both places (contact = the Havok body, drawn =
    the target); every character within 50 m with HP, max, min and (player) the roll i-frame counter; every
    hit-model part with layer, group and shape in world space; and per hitbox the gap (surface to surface) to
    each character's nearest hit-model part within 2 m, marked TOUCH below 0. Segment-to-segment distance
    (Ericson 5.1.9) on spheres and capsules; boxes are listed, not measured. For V1 by numbers and test P1.
  - **The link**: a 4 KB shared memory block `Local\DS2PT_View_<pid>` made in DllMain (layout 1, described at the
    top of `lib.rs`): header with status (1 views + time, 2 views only, 3 not 1.0.3.0, 4 slot taken, ...), a
    16-slot command ring the DLL empties once a frame in draw pass 0 (12 commands: the four exports plus the key
    actions), and a state block rewritten every frame (mode, layer, parts, pass, time, counts of the last drawn
    frame, display frame, player HP and i-frame counter, dumps, commands). Shared memory rather than the planned
    named pipe: no thread or blocking call in the DLL. While the window says it reads the keys and its heartbeat
    (GetTickCount) is under 1.5 s old, the DLL's own keys are off; they come back at once when the window closes.
  - **The window (D4 part 1)**: `ViewInjector` (CreateRemoteThread on LoadLibraryW, as `probe_inject.py`; copies the
    DLL to `app\run\` first), `ViewController` (refuses unless 1.0.3.0 and offline, checked again at that moment;
    not twice; not beside the probe DLL; connects by itself to a DLL loaded any other way; on losing the offline
    rule sends view off and time normal and refuses view actions), `ViewLink`. A view panel at the top left of the
    window; seven view actions in the hotkey editor. **Default hotkeys are now F keys only** (the author's Mac keyboard
    has no numpad, Pause or Page keys): the view keys as the DLL's, the rest Ctrl + F5 to F9, others unbound.
    Older settings files gain the view keys; the editor now saves cleared keys as "" so they stay cleared.
  - Tests: `view_test.py` 131 / 131 (36 new: dump content and gaps against hand-worked values, every command,
    the ring wrapping and getting out of step, key hand-over, status codes); app tests 90 / 90 (28 new, among them
    the link against the real DLL loaded into the test process, and a real load of the DLL into a throwaway
    `ping.exe` through the window's own code). `probe_inject.py view selftest` PASS. The app was published to
    `app\` and opened once (rendered, refreshed, closed cleanly; no game running).
  - Known limit: once loaded, the DLL's own keys work whether or not the offline rule holds (the DLL has no check
    of its own); the window only covers its own actions. The DLL writes no game value either way.
  - Not done: D4 part 2 (the table's live fixes into the app's memory side); in the game: D4a, P1, V1.
- 11 Nov 2026 (17:23-17:31): **D4a run by the author, mostly PASS.** The window loaded 0.9 (`app\run\ds2pt_view.log`:
  hooked, "keys: the window reads the keyboard now"), the panel drove views and time, F10 dumped a frame (6
  characters, 79 bodies, the ogre's 24 parts), no frame-rate trouble. The author's notes and what the logs showed:
  - **Fell through the floor while nudging**: every nudge wrote the Boss Arena teleport's downward velocity kick
    (0, -2, 0) as well as the position. Six nudges in about a second sank the player from y -16.77 to -17.30, falling
    at 2.6 m/s, and through. The author killed the character with the tool.
  - **Buttons did not light up after hotkeys**: the DLL log has no "window:" lines for F11 or F3, so every mode and
    speed change in it came from panel clicks; Ctrl+F9 did reach the engine 5 times. Which hotkey left a button unlit
    is not clear from the logs (the window did not log hotkeys then; it does now).
  - Asked for: always on top; slightly thicker lines to try; hiding the character models so only the shapes show.
  - Repeat attack "seems to work" against a 3-move enemy; the author will test on a boss. The app's attack history still
    read ChrAi + 35C then (-1 in play), so that impression was not from a working latch.
- 11 Nov 2026 (evening, after D4a, offline; game closed during the work): **fixes, D4 part 2, view DLL 0.10.**
  - Nudges: no kick (velocity 0), a 0.2 m lift on sideways nudges (setting), **Undo last move** (Ctrl+F4, 30 steps,
    covers nudges, slot restores and named spots), and a **fall catch**: within 5 s of any move a drop of more than
    5 m below where the move put you puts you back where you stood before it (setting, on by default).
  - D4 part 2, the Cheat Engine table's live fixes in the app: attack history from `[ChrAi + 40] + 50 / + 54` (ids
    50-56 as id - 50 at +54), lock-on route A only, and the character list from CharacterManager (every second, no
    memory search; `CharacterScanner` kept but unused). Teleports never read back, so nothing to change there.
  - Window: always-on-top setting; the panel's mode / layer / speed / lines controls are toggle buttons set only from
    the DLL's state (no radio-group logic); every hotkey press and view command is written to the app log.
  - **Hide character models**: the game builds its scene draw mask at exe+30C390 from three bytes of
    `[[exe+16751F8] + 348]`: +1FDC characters, +1FDD objects, +1FDE map (exe+EBE88 sets all three; exe+16751F8 is
    the debug-draw global the DLL already uses). DebugManager's "Disable character drawing" writes +1FDC (its DLL
    keeps menu bytes +25D..+260 and copies them inverted; read with capstone). The window writes +1FDC = 0 (found by
    a unique code pattern, logged, re-applied every 0.5 s, undone on close or if the offline rule fails). Static only.
  - **View DLL 0.10, line thickness**: thin / medium / thick (command 13, state +260, export `ViewLines`): each line
    drawn again offset one step to each side, four copies per step, step = 0.8 mm per metre from the player + 4.5 m
    (a stand-in for the camera distance), about a pixel. The deferred context's vertex copy uses a chunked
    allocator that grows (exe+B47000 -> exe+B551B0, read 11 Nov), so no fixed limit; a 130,000-vertex budget per
    frame keeps the copies in check, with room kept for hitboxes first.
  - Tests: `view_test.py` 141 / 141, app 109 / 109. Not yet in the game: all of the above (test D4b, section 6).
- 11 Nov 2026 (late): **DS2-META review** (`findings\ds2-meta-review.md`). The linked Nordgaren/DS2-META is vanilla
  32-bit only (ideas only); its Scholar fork pseudostripy/DS2S-META (MIT) uses our exact base pattern and chains.
  The author: ideas only, no plan to run it alongside; add them and keep a credit note. **Added to the window (offline,
  app tests 118 / 118):** no gravity `[[PlayerCtrl + 100] + 134]`, no collision (phantom id `[[PlayerCtrl + B0] +
  3C]` = 18), enemy AI off `[[GMI + 28] + 18]`, each remembering and restoring the byte; HP and stamina (+1AC) saved
  with positions and restored if ticked; camera (CameraManager + 1A0, unconfirmed: DS2S-META's literal chain starts
  from a vtable on Scholar) restored if ticked and only when it reads near the player. README gained a full
  credits section. Live test: D4b steps 9 and 10 (section 6).
  **Backlog from the review**, not started: a hit-landed hook at exe+17AA50 in the view DLL (exact damage frame
  in the log, for P1); "take no damage" (DS2S-META patches exe+17AA65 and exe+138F77, inside the damage calculation
  exe+138D50); Apply SpEffect refills between attempts; Burnt Ivory King phase 1 skip (check against the Boss
  Arena first); the real camera distance for the view's thicker lines once the camera chain is confirmed live.
- 11 Nov 2026 (night): **D4b first run, the thick-line crash, view DLL 0.11.** Results: section 6, D4b.
  - **Cause**, from the three crash dumps (`%LOCALAPPDATA%\CrashDumps\DarkSoulsII.exe.{10932,14564,11544}.dmp`, read
    with a small minidump reader; capstone on the exe): every DrawDeferredContext records into ONE heap,
    **"DrawCmdBuffer", 0x2C0000 bytes = 2.75 MB**, made at start-up (exe+AEEAD3: `[KatanaMainApp + 48]` = a 0x648-byte
    holder, exe+B4DC60 carves the heap from heap 3; class
    `DynamicHeapMemoryTemplate<...DLRegularHeap, DLMultiThreadingPolicy...>`, allocator interface
    `DLKRD::HeapAllocator<DLDynamicHeap<...>>` at vtable exe+10E4538). The deferred draw exe+B47000 records the
    command (exe+B55580 on context + 260) and then copies the vertices (exe+B551B0 on context + 2C0; 8 KB and over go
    straight to the heap, vtable +48). **When the heap is full the copy returns 0 and the game records the draw
    anyway**; at playback exe+96A0A0 maps a vertex buffer and copies count x stride from that 0 (memcpy at
    exe+1C31725, rbp = 0x7A10 = 31,248 vertices, our draw). 0.10 allowed up to 130,000 vertices (4.2 MB) a frame:
    more than the whole heap. Medium (5 copies) stayed under it in that scene, thick (9) did not.
  - **Heap figures, readable without calls**: heap = `[allocator + 8]`; capacity `[heap + 460]` (vtable +20 ->
    exe+378030 -> exe+857050 reads regular heap + 438), in use `[heap + 40]` (vtable +28 -> exe+377F00 -> exe+857060
    reads regular heap + 18, under the heap's lock at + 468).
  - **View DLL 0.11** (built, offline tests only): (1) before the first shape and before every draw call the DLL reads
    the heap's capacity and use, and never takes the free space below **1 MB** (KEEP_FREE; the game's own drawing
    needs it); (2) at most **1.25 MB a frame** of ours (40,960 vertices; 512 KB if the heap can't be read); (3) draw
    calls of at most 4096 vertices (128 KB), so the check stops close to its line; (4) on DrawDeferredContext the DLL
    records the draw itself with the game's two allocators, **only if exe+B47000 is byte for byte the 187 bytes we
    copied** (checked at load): vertex copy first, record only if the copy succeeded, nothing written if the record
    fails; else the game's draw is called as before, within the same limits; (5) thickness: hurtboxes go thick only
    with room for every hitbox thick after them; each shape thick while the rest still fit thin, then thin, then left
    out; the hitboxes are kept. (6) State +264 to +27C: heap capacity / use (KB), ours (KB), thinned, left out,
    frames cut short, copies refused; the window shows them as a third line in the view panel. `view_test.py` 157 /
    157 (new: the real B47000 bytes, the allocators as stand-ins, refusals, memory taken by "another pass" mid-frame,
    no heap, unknown B47000).
  - **Window**: refuses medium / thick (and "next thickness") while the game has a DLL older than 0.11 (thin is still
    allowed); the hotkey editor ignores the Windows keys ("Can't die" had landed on VK5B). App tests 123 / 123.
  - **Hang on exit**: the game was closed by Windows at 19:22 as not responding after the window closed at 19:19. The
    same WER hang bucket (Critical_DarkSoulsII.exe_a7669b4...) is on record on 25 Oct and 10 Nov, before and without
    the view DLL: the game's own. Not chased.
  - Still open: the figures to tune KEEP_FREE / the frame share come from D4b step 4's panel line; whether the game
    alone ever gets close to the heap's end in a busy area (then even thin shapes would be cut, which the panel
    shows).
- 11 Nov 2026 (late night, offline, game closed; the author testing in the morning): **view DLL 0.11.1**, the only change
  from 0.11.0 being a **game step count** in each F10 dump's header ("display frame N, game step S, ..."): steps run
  through our step wrapper since loading, a held (paused) frame not counted. The display frame counter keeps ticking
  while paused, so before this a dump could not say whether a frame had passed since the last one. `view_test.py`
  159 / 159 (new: the header carries it; one frame on between two dumps = +1). App tests 123 / 123 (version 0.11.1).
  Published to `app\` (settings kept).
  - **`tools\dump_read.py`** (new, reads the log only): every dump in a log side by side; whose each hitbox is (the
    character whose hit model has the hitbox's collision group), so a weapon touching its own wielder is marked "own";
    a **timeline** per game session (step, HP, gaps) and, for every character whose HP dropped, **the first TOUCH
    frame and the HP-drop frame** (P1's question, answered from the dumps); with `--params`, each damage id against
    its DAMAGE_PARAM row (shape, radius, length, normal / phantom by the cycle / expansion rule): V1 by numbers.
    `selftest` 11 / 11 on a synthetic P1 log in the DLL's own words. On the 11 Nov log: the Forest hollow's swing
    110301010 is a capsule r 0.4 length 0.6, **exactly its EnemyDamageParam row** (first V1-by-numbers result), and
    the D4a dumps' "TOUCH" was that hollow's own arm (part 4), not a hit on anyone; the two dumps were the same paused
    frame (nothing moved; 0.10 had no step count to say so).
  - Cheat Engine table **0.2.4-dev**: the app's nudge fixes carried over (no kick, lift, undo on Num 5, fall catch);
    CE-TABLE-PLAN.md section 8, PLAYTESTS-CE.md T3.
- **13 Nov afternoon (D4b second run, then offline while the author tests the bosses): view DLL 0.11.2, built, not published,
  not live.** D4b step 4 failed on 0.11.1: hurtboxes mostly not drawn (section 6, D4b "Second run"). Cause: 0.11's guard
  read the DrawCmdBuffer heap's "in use" (+40) and kept 1 MB free, but a read-only probe shows that figure reaching the
  whole heap on every frame of normal play (it counts chunks handed out, not space filled), so the guard stopped
  nearly every frame. 0.11.2: the heap figure is no longer a limit (still read, shown to the window as information);
  kept: the checked copies on DrawDeferredContext (a refused copy skips our draw and ends our frame) and a fixed
  640 KB a frame (20,480 vertices = 150 thin capsules; the most 0.6-0.9 drew live without trouble was about 630 KB,
  145 bodies thin; 0.10 crashed at 4.2 MB). Thick lines fall back to thin, hitboxes first, when the frame would go
  over. Load-time log line says so; banner and link version 0.11.2 (0xB02). Tests: view_test 159 / 159 (new: the heap
  reading full still draws; a typical scene of 128 hit-model parts + 10 hitboxes all drawn; the medium-lines case
  re-worked for 640 KB: 16 thick hitboxes then 4 thin, all 64 hurtboxes thin, 20,128 vertices); with the old 1 MB rule
  put back, three of them fail. App tests 123 / 123 (version check 0xB02). **To publish after the game is closed:**
  `dotnet publish src/DS2PracticeTool/DS2PracticeTool.csproj -c Release -o app` (the window copies the DLL to
  `app\run\` at "Load into the game"). Then re-test D4b step 4 (Thin / Medium / Thick near a few enemies; the panel's
  "ours" figure should stay at or under 640 KB, "COPIES REFUSED" never).
  **Published 13 Nov ~16:00** (game and window closed): `app\ds2pt_view.dll` = the tested 0.11.2 build (hash equal,
  banner "ds2pt_view 0.11.2"); `app\settings.json` unchanged (Ctrl+F7 = Can't die kept). Next: D4b step 4 again.
- **28 Nov 2026 (offline, game closed): view DLL 0.12, the on-screen label. Built and published, not live.** The author
  asked for an overlay naming the boss's current move ("Move 13 - Beam Attack"), with the wording chosen by hand, and
  picked style C (white with a black edge) from the mock-ups in `mockups\move-label` (`tools\mock_move_label.py`).
  - **Text:** the window sends it (`Engine.UpdateLabel`: the target's last attack id and `MoveCatalog.ScreenLabel`,
    your name, the draft only if ticked, else "Move 13") into a new part of the link (+400 to +49F, layout still 1:
    sequence odd while being written, show, character, size, style, place, 128 bytes of ASCII). The DLL draws it
    while the window's heartbeat is fresh. State +280 to +28C: status, frames drawn, KB, style used.
  - **Letters:** Hershey Simplex strokes in `src\font.rs`, generated by `tools\make_stroke_font.py` from OpenCV 4's
    copy and checked pixel for pixel against OpenCV's own drawing (392 drawings). Thick lines across each stroke's
    minor axis only: white at -1 / 0 / +1 px, black at -3 / -2 / +2 / +3 px lengthened 2 px each end and set 0.3 % of
    the depth further back (white wins whatever the depth test does): 7 lines a stroke instead of the mock-up's 49,
    the same by eye at 3x zoom. "Move 9 - Hop away and lunge" = 217 strokes = 3,038 vertices = 95 KB. The label is
    drawn first and takes at most 12,288 vertices (384 KB), stepping down to white thick, then thin.
  - **Facing the camera** (`findings\camera-record.md`, static): the scene callback hands each pass's context the
    frame's camera record (exe+B11840 keeps it at context + 250). Its first 64 bytes are the camera's world matrix in
    DirectXMath's left-handed row layout (the projection is `XMMatrixPerspectiveFovLH` arithmetic, fov factor 0.5 at
    exe+10AC694), so rows 0 / 1 are the screen's right / up; +50 fov, +54 near, +5C / +60 pixels. One pixel at depth
    z = 2 z tan(fov / 2) / height, so the text keeps its pixel size. Above the target = the top of its hit model +
    14 px; top of the screen = 0.6 m ahead, capitals 7 % below the top edge. Checked: unit, square axes, sane fov,
    near, size and the plain projection path; anything else refuses the label with a logged reason.
  - **Tests:** `view_test.py` 192 / 192 (33 new; the label is projected back to pixels through a fake camera: size,
    baseline, centring, the same picture with the camera turned 90 degrees and from 26 m, top-of-screen spot, styles,
    torn text, '?' for non-ASCII, the step-down, label + hitboxes, stale heartbeat, every refusal). App tests 174 / 174
    (label text, ASCII folding, the link bytes against the real DLL, write-on-change, hidden while not offline, a 0.10
    game told it needs 0.12); "an old save: only the camera position" failed once on timing and passed on two re-runs.
    The window was started from the build folder: loads, refreshes, closes cleanly. `tools\label_preview.py` draws the
    DLL's own output from the test onto the Alonne frame (`mockups\move-label\dll_output.png`).
  - **Published to `app\`** (window and game closed; `app\settings.json` unchanged; `app\ds2pt_view.dll` = the tested
    0.12.0 build). Next: live test P16 / L55 (needs a game restart).

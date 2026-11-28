# DS2 Practice Table (Cheat Engine): project plan

Started 10 Nov 2026. The author asked whether the DS2 Practice Tool (the Elden Ring Tool equivalent, PLAN.md) could be a
**standalone Cheat Engine table** that sits beside the Boss Arena mod, instead of a Windows app.

**Short answer: yes.** Every feature built in the app on 6 Nov maps onto Cheat Engine (Lua for the logic, an Auto
Assembler script for the repeat-attack hook, Cheat Engine's own hotkeys). The one thing a table does badly is
on-screen drawing (hitbox views), which was a research item in the app plan too. Nothing has been built for the
table yet; this file is the plan.

## 1. What already exists

| Piece | Where | State |
|---|---|---|
| Practice Tool app (C# WPF, .NET 10) | `DS2 Practice Tool\` (PLAN.md, SESSION-2026-11-06.md) | Built 6 Nov: player HP / can't die, 3 position slots + named spots, nudges, target panel and actions, all enemies can't die, repeat attack (target or every enemy), hotkeys, write log, diagnostics. 62 offline checks + 9 emulator checks pass. **Never run in the game**: PLAYTESTS.md P1-P11 not done. |
| Repeat-attack research | memory note ds2-boss-repeat-move; SESSION-2026-11-06.md | Attack request = ChrAi +0x350 bit 0 / +0x35C id; hook site 0x14042783A (9 bytes, unique pattern). No community table patches this site (checked 10 Nov: Bob Edition, basic, Phokz, DS2SPC.CT). |
| Boss Arena CE table | `DS2 Boss Arena\cheat-table\BossArena.CT`, built by `tools\ce_table.py` | v1.0 (shipped): "Light the boss bonfires". v1.01 (built 10 Nov, not uploaded, live test B57 pending): adds "Can't die (practice)". Lua tested offline under lupa on fake memory. Version, RTTI and online checks already written. |
| The author's decision, 7 Nov | memory note ds2-boss-arena-idea | Cheat Engine stays the least-worst tool for players: a known program, where a new exe from an unknown author is not. |
| Live-proven addresses | Boss Arena trainer (arenalib.py, pcmem.py) | Player, HP block, min HP, teleport (hkpRigidBody + velocity kick), facing, kill flags, SetEventFlag, generator kill counter, bonfire warp. |
| Unconfirmed addresses | community "Bob Edition" table | Lock-on target chains, ChrAi chain, poise / posture / build-up layout. These are what P1 / P5 / P8 were meant to check. |

## 2. Why a table (recommended)

- **Trust.** A .CT file is plain text anyone can read. That fits the 7 Nov decision; a downloaded exe from a new
  author is the harder sell.
- **Runners already use Cheat Engine** (the community table is the standard DS2 tool). No .NET runtime to install.
- **Hotkeys come free** and players can rebind them in Cheat Engine without us writing an editor.
- **Same pipeline as the arena table**: generated from Python, Lua tested offline under lupa, one source of truth.
- **Target values become ordinary table rows** (HP, poise, build-ups, attack id) that players can watch, edit or
  freeze with Cheat Engine's own tick box.

Costs:
- Players need Cheat Engine (its installer offers extra software; the README says to decline it).
- No custom window. The "panel" is a group of table rows; messages go through Cheat Engine's dialogs or a small Lua
  form if needed.
- Lua is slow for the enemy search, so it must use Cheat Engine's own memory scan (native speed), or a game list
  found by research.
- The Auto Assembler hook can't run outside Cheat Engine, so its code is also assembled and run in the Unicorn
  emulator offline (as `tests\cave_emu.py` does for the app).

## 3. Decisions for the author

My recommendation is listed first in each row; the plan below assumes it. **Accepted 10 Nov 2026** (the author: "Yes,
start M1").

| # | Question | Recommended | Alternative |
|---|---|---|---|
| D1 | What to ship | **The CE table.** The app is parked (kept as the reference: its code is the spec, its tests hold the addresses). | Ship both; or app only (the 6 Nov plan). |
| D2 | One table or two | **A separate "DS2 Practice Table"** that works on plain SOTFS 1.0.3.0 and alongside Boss Arena. The arena keeps its own small, already-reviewed table. | Fold the practice entries into BossArena.CT (one file, but it ties practice releases to arena releases and arena-only players get a bigger table). |
| D3 | Player "can't die" is in both tables (arena v1.01) | **Keep it in both, same method** (min HP 1 every 0.25 s, back to -99999 on untick). Ticking either works; unticking one while the other is on is fixed by the other within 0.25 s. README says use one. | Leave it to the arena table only (but then the practice table isn't standalone). |
| D4 | First release scope | **Player, positions, target, all enemies can't die, repeat attack, boss revive.** Research items and views later. | Smaller first release without repeat attack (the riskiest item). |
| D5 | Game version | **Steam SOTFS 1.0.3.0 only**, Cheat Engine 7.4 (installed here) and later. | Add vanilla PC 1.12 later. |
| D6 | Where it's published | **Later decision.** Options: optional file on the Boss Arena Nexus page, its own page, or GitHub (MIT). | |

## 4. Feature map

"Live" = proven in the game already (arena work). "Table" = from the community table, not yet confirmed live.

| Feature (Elden Ring Tool idea) | How in the table | Addresses | Confidence |
|---|---|---|---|
| Player full HP / 1 HP / die | Lua actions with hotkeys | PlayerCtrl +0x168 HP block | Live |
| Player can't die | Timer sets min HP (+0x16C) to 1; untick = -99999 (same as arena v1.01) | as above | Live (B57 pending for the table form) |
| Position slots and named spots | Lua; spots saved in a file next to the table | hkpRigidBody +0x1A0..+0x1C0, velocity +0x230, facing quaternion | Live |
| Nudge forward / back / left / right / up / down | Lua; forward from facing yaw | as above | Live parts; the left/right sign is unconfirmed |
| Target (lock-on, else last hit) | Timer resolves the target into a registered symbol; the "Target" group's rows read through it | Lock-on chains, ChrAi chain, stats block | **Table** (P1 / P5 checks) |
| Target kill / 1 HP / full / freeze HP / can't die | Lua actions; freeze and can't die = min HP, as the app | stats block | Live method, target route Table |
| All enemies can't die | Find characters with Cheat Engine's memory scan for the CharacterCtrl / PlayerCtrl vtables (as the app), min HP 1; or a game character list if research finds one | RTTI vtables | Method unproven live |
| **Repeat attack** (target, or every enemy) | Auto Assembler: find the site by byte pattern, put a jump to a code cave with a table of 32 {ChrAi, attack id}; Lua fills the table; game paused while the jump is written; untick restores the bytes | 0x14042783A | Static + emulator only (P8) |
| Boss revive from a list | Drop-down of the 44 fights; clears kill flags (SetEventFlag), zeroes the generator kill count, reloads. Only inside that boss's map (flags only load with their map) | arena re-arm (A2, arenactl) | Live |
| Diagnostics | Lua writes a text file of the chains and classes it found | | |
| Infinite stamina | New: try min stamina = max (stats block +0x44) | Table | To check |
| Poise timer, disable events, mute music, NG+ button, loadouts, free camera | Research first, one at a time (app PLAN.md phase 3) | | Unknown |
| Hitbox / poise / sound views | Research only (app PLAN.md phase 4). A Cheat Engine overlay is impractical; point players to DebugManager if nothing better turns up | | Unknown |
| Not for DS2 | FPS unlock (game speed and durability tied to frame rate), Torrent, rune items | | |

## 5. Milestones

### M0. Confirm the unconfirmed addresses (the author, about 15 minutes, Steam Offline)
The app is already built, so the quickest way to settle the "Table" rows is to run it once: PLAYTESTS.md **P1**
(diagnostics file), **P5** (target panel) and **P8** (repeat attack on a Forest hollow, then the Pursuer). The
results carry straight into the table. Keep DebugManager off (its heap crash). If you'd rather not run the app, M2's
first live test does the same job from the table.

### M1. Foundations (offline, one session)
- `tools\ce_practice.py` with `build` / `check` / `test`, modelled on the arena's `ce_table.py`. Output:
  `cheat-table\DS2PracticeTable.CT`.
- Every entry is an Auto Assembler script with `{$lua}` (as the arena table), so nothing runs until a box is
  ticked and Cheat Engine never asks to run a table-wide script on open.
- A master entry "Practice table on" holds the shared Lua: exe size check (0x1D76000), RTTI class checks on every
  pointer, the online check (the arena's netstat safety net), refusal at the title screen or while loading. Other
  entries are its children, so they only work while it is ticked.
- Offline tests: the Lua under lupa on fake memory (the arena harness, extended with a fake character list and
  lock-on chain); the repeat-attack cave assembled and run in Unicorn.

### M2. Table v0.1: the quick wins (one session + a live test)
Player HP and can't die, positions and nudges, target group and actions, all enemies can't die, diagnostics.
Default hotkeys = the app's numpad set. Live test sheet `PLAYTESTS-CE.md` (T1, T2...), same style as before.

### M3. Repeat attack (one session + a live test)
The Auto Assembler hook, the target latch and "every enemy repeats". Live tests on a Forest hollow, the Pursuer, a
human-type boss (PlayerCtrl, e.g. the Cave of the Dead trio) and one big boss. Watch for attacks from too far away,
freezing or stuck animations.

### M4. Boss revive list (half a session + a live test)
Port the arena re-arm into Lua, with the 44 fights' kill flags and generators from `DS2 Boss Arena\bosses.json`.

### M5. Research items (about half a session each, one at a time)
Infinite stamina, poise timer, mute music, disable events, NG+ button, loadouts. Each gets a short static look,
then a build or a "no".

### M6. Views (research only)
Decide whether hitbox views are possible without an overlay. No build unless something simple turns up.

### M7. Release (one session)
README (offline only, how to load the table, hotkey sheet, using it with Boss Arena or the community table),
credits (community table authors for the chains, DS2S-META if any offset is taken, kh0nsu for the ideas; no code
from the Elden Ring Tool, which has no licence), MIT licence, check that the community enemy-defences sheet's names
can be shipped. Publishing route = D6.

## 6. Working beside the other tools

- **Boss Arena v1.01 table**: both tables' "can't die" write the same values (D3). Nothing else overlaps.
- **Community table / DS2S-META**: the repeat hook site isn't patched by any of them (checked 10 Nov). Before
  release, compare hotkeys with the community table's.
- **Loading two tables**: Cheat Engine asks whether to merge when a second table is opened; the README explains
  this.
- **Online check**: every entry that writes goes through it, as in the arena table. It can't see Steam's Offline
  Mode, so the README is the real guard.

## 7. Risks

- **The target and AI chains may be wrong** (all from the community table). M0 or the first live test settles it;
  the diagnostics entry exists for this.
- **The repeat hook may confuse some AI** (waits, combos). The exclusion list (side steps 30 / 31) and the hit counter
  are there to help; worst case, repeat attack ships as "experimental".
- **Code hook crashes**: small cave, byte check before patching, game paused while patching, restore on untick and
  on Cheat Engine closing the process.
- **DebugManager's heap crash** (Boss Arena finding): keep it off in every test.

## 8. Progress

- 10 Nov 2026 evening: **M1 built** (offline). `tools\ce_practice.py` builds `cheat-table\DS2PracticeTable.CT` from
  `table\core.lua` + `table\diagnostics.lua`: master entry "DS2 Practice Table" (game / version / class checks, the
  offline rule with background re-checks, change log, 0.25 s timer, feature registry), "Write diagnostics"
  (read-only) and "Open the table's folder". `check` passes (addresses recomputed from the exe), `test` 60 / 60 under
  Lua 5.3. Nothing in this build writes to the game. The Unicorn cave test moved to M3 with the hook. Detail:
  SESSION-2026-11-10.md.
- 10 Nov 2026 late evening: **M2 built** (offline), table 0.2-dev: Messages; Player (can't die, full / 1 HP, die);
  Positions (3 slots, nudges, named spots, flip settings); Target (row with name / route / distance / HP / attacks,
  live Values rows, kill / 1 HP / full / freeze / can't die); All enemies can't die; Tools (spoken feedback,
  diagnostics, folder). 14 numpad hotkeys = the app's. `test` 111 / 111, `check` passes. Enemy names are built in
  (licence check still due before release, M7). **Next: T1 + T2 in PLAYTESTS-CE.md, then M3.**
- 10 Nov 2026 night: **live**. 0.2-dev crashed Cheat Engine's Lua (reused scanner) -> 0.2.1-dev; the game then hung on a
  loading screen with the always-on enemy search (unproven) -> 0.2.2-dev (search opt-in). **T1 PASS, T2 mostly PASS**
  with 0.2.2-dev: lock-on route A, AI chain, classes, body / facing, character search, hook site all confirmed live (M0
  done). Two fixes due: teleport writes must not be read back (physics moves the body), and the last attack is at
  `[[ChrAi+40]+50]` / `+54`, not ChrAi +35C (a hand-off slot cleared each frame; matters for M3's latch).
- 10 Nov ~21:45: 0.2.3-dev with those two fixes (`test` 120 / 120).
- 11 Nov 2026 night (offline): **0.2.4-dev**, the app's nudge fixes carried over (no velocity kick on nudges, 0.2 m
  lift, Undo last move on Num 5, fall catch with a setting to switch it off). `test` 131 / 131, `check` passes.
  **Next: T3 (PLAYTESTS-CE.md), then M3.**

## 9. Rough size

M0 15 minutes (the author) · M1 one session · M2 one session + live · M3 one session + live · M4 half a session + live ·
M5 half a session per item · M7 one session. The arena's own v1.01 work comes first if it is still open.

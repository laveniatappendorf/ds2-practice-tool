# DS2 Practice Tool: project plan

Started 2026-11-06. A practice tool for Dark Souls II: Scholar of the First Sin on PC, in the spirit of the
Elden Ring practice tool (github kh0nsu/EldenRingTool), for challenge runners (SL1, no-hit, boss practice). It sits
beside the Boss Arena data mod (E:\DS2\DS2 Boss Arena) and beside DS2S-META, and covers what neither does.

Background: the comparison of the Elden Ring tool against the DS2 tools (community Cheat Engine table "Bob Edition"
v4.09.5, DS2S-META v0.8.0, LordRadai DebugManager v2.0) is in the memory note ds2-practice-tool-idea; the
repeat-move research is in ds2-boss-repeat-move.

## Decisions

The author said "save it, then begin work" (2026-11-06), so my suggestions below are the working defaults. Any can be
changed here.

| # | Question | Working default | Why |
|---|---|---|---|
| 1 | What to build on | **A new tool that runs beside DS2S-META** (not a fork, not a Cheat Engine table) | Almost everything missing is enemy, target and view work META doesn't touch. Our addresses are tested live on 1.03. No dependency on META's maintainer (last update April 2025). General pieces could be offered to META later. |
| 2 | Game versions | **Steam SOTFS 1.0.3.0 only** (image size 0x1D76000) | Each extra version means finding every address again. 1.02 and vanilla 1.12 later, if ever. |
| 3 | Form | **A Windows app (C#, .NET 10, WPF) with global hotkeys** | Same shape as the Elden Ring tool. No C++ compiler needed. .NET 10 rather than 8: .NET 8 support ends on 10 Nov 2026; .NET 10 is the current long-term release and is installed here. |
| 4 | Release | **GitHub, MIT licence** (part of the GitHub publishing plan) | The Elden Ring tool has **no licence**: ideas only, copy no code. DS2S-META is MIT: credit it if any idea or offset is taken from it. |
| 5 | Online safety | **Refuse to write when online** | Same check as pcmem / the arena table: Steam's WantsOfflineMode = 1 and no outside TCP connection of the game. Re-checked every few seconds; a failed check releases everything. |

## Phases

### Phase 0: foundations (offline, no game needed)
- Windows app: attach to DarkSoulsII.exe, check the version (image size), apply the online check, show
  "in game / online / version" in a status line.
- Memory layer ported from pcmem.py / arenalib.py: read / write, byte-pattern search of the exe, RTTI class-name
  checks on every pointer, a write log, and a code-hook helper that checks the original bytes before patching and
  restores them on exit or detach.
- Configurable global hotkeys (saved in a settings file next to the exe).
- Offline tests on simulated memory (a fake game process image), like the arena table's ce_table.py tests.

### Phase 1: quick wins (mostly porting what we know)
- **Enemies can't die**: all loaded enemies, or the target only (min HP 1 at CharacterCtrl +0x16C, as the arena's
  unkillable player does for the player).
- **Target panel**: HP, poise, status build-ups, defences; kill target, freeze target HP, target 1 HP.
- **Player HP**: 1 HP, set HP, full HP, die, no death; all on hotkeys.
- **Position**: save / restore (several slots, named), directional nudges (forward, back, left, right, up, down);
  ported from the arena teleport with its velocity kick so the map draws.
- **Boss revive from a list**: ported from the arena's re-arm (kill flags, generator kill counter, reload).

### Phase 2: repeat last action
1. Find the code behind the AI's "start attack" command (1:5204), via Ghidra (DS2SPC project) or a live
   "what writes" on ChrAi +0x35C (the community table's "Attack ID").
2. Work out how an attack request travels (what the AI writes, what the engine reads).
3. Build the hook: record the last attack per character; a hotkey latches it; while latched, every attack request
   from that character becomes the latched one. Exclude the shared moves (5204 ids 30 / 31 side steps, 6).
4. Live tests on several bosses (Pursuer, Last Giant, a human-type boss).

### Phase 3: medium items (each researched before it is built)
- Poise timer (poise rules partly known from code: frozen during hit reactions, full refill after a break).
- Disable event scripts (find where the game runs event scripts and add an off switch).
- Saved build loadouts (arena item giver + equipping, which is the new part).
- Trigger NG+.
- Free camera: build in, or point runners to Otis_Inf's camera tools.

### Phase 4: on-screen views (a research step before any building)
- Check whether the PC exe still has FromSoftware's debug drawing (the Elden Ring tool only switches it on).
  DebugManager draws hitboxes on the retail exe, so the drawing code exists in some form.
- Fallback: a see-through window over the game, drawing shapes placed with the game's camera data (the community
  table already finds the view and projection matrices). Needs windowed or borderless mode.
- Views, in rough order of value: hitboxes, enemy poise, AI sight (from our notes on sight ranges and cones),
  sound, event areas, collision.

### Phase 5: live tests (with the author, Steam Offline)
- Every feature on the normal install and on the debug copy with the arena mod.
- Results logged as entries in PLAYTESTS.md, as for the arena.
- Check that the tool and META run together without clashing.

### Phase 6: release
README, hotkey sheet, offline warning, GitHub. Telling runners about it (SpeedSouls, the DS2 challenge community) is
the author's call.

## Risks
- **Crashes from code hooks**: keep hooks small, check original bytes before patching, restore everything on exit,
  detach or game restart.
- **Ban risk**: refuses to write online; README says offline only.
- **Clashing with META** if both patch the same code: avoid META's patch points, document the rest.
- **Game updates**: unlikely (exe unchanged since 2022); byte-pattern search catches most moves.
- **The intermittent Lost Bastille load crash** is a separate problem (DebugManager in the debug copy); keep it out of
  the results.

## Rough size and order
- Phase 0: one session, any time.
- Phase 1: one or two sessions, plus a live test.
- Phase 2: one or two sessions, plus a live test.
- Phase 3: about half a session per item.
- Phase 4: one session of research before deciding.
- Phase 6: one session.

Phases 2 to 4 need Ghidra (DS2SPC project), so they wait while another session holds the project lock.

## Progress
- 6 Nov 2026 (evening, offline): Phase 0 and Phase 1 built (all but the boss revive list), plus the Phase 2
  repeat-attack hook, which turned out to be findable without Ghidra. 62 offline checks pass; not yet tested live.
  Details: SESSION-2026-11-06.md. Next: PLAYTESTS.md.
- 10 Nov 2026: the author asked whether this could be a standalone Cheat Engine table beside Boss Arena instead. Yes;
  plan in **CE-TABLE-PLAN.md** (decision 1 above is under review there; nothing built for the table yet).
- 13 Nov 2026: live. Step 7 PASS on The Rotten: the repeat hook latches an attack and the boss uses only that one
  (DLL-PLAN.md section 6). The author: the long interim animations between attacks are fine.
- 20 Nov 2026: **Phase 2 part 2, the move picker.** The author asked whether a move could be chosen rather than waited
  for, for boss practice and for recording clips for the wiki. It could: the hook's table takes any id, so nothing
  about the hook changed. New: `tools\make_moves.py` -> `moves.json` (538 enemies, 7085 attacks, 827 with a draft
  name from the boss clip sheet); `MoveCatalog` with `move-names.json` for names typed in the window; a picker,
  Always use this one, Next / Previous (Ctrl+F1 / F2 / F3) and a rename box in the target panel; and an
  experimental **Attack now** that writes the AI's own attack request so a move starts without waiting for the
  script to decide. 158 offline checks pass. Live: PLAYTESTS.md P12 to P15, not run yet.

See SESSION-*.md files and PLAYTESTS.md.

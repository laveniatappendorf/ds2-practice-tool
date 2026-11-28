# SilkySouls2: target controls and the resistances window (17 Nov 2026)

The author found borgCode/SilkySouls2 (github.com/borgCode/SilkySouls2), a C# WPF practice tool for DS2 aimed at full
runs. The author asked what its target controls are and whether the pop-out resistances / poise window is worth having.
Read from a shallow clone (source only; nothing run, nothing injected). Drafted by Claude.

## 1. The project

- Supports **SOTFS 1.02 / 1.03** and **vanilla 1.11 / 1.12** (64-bit and 32-bit code paths for every hook).
- **MIT licence** (copyright 2025 "Shilkey"). Unlike EldenRingTool, we may reuse code with credit.
- Last commit 22 Aug 2026. Credits LordRadai (debug drawing), pseudostripy, ESDLang, Smithbox.
- Debug drawing ships as **binary DLLs only** (DrawScholar.dll, DrawVanilla.dll, SilkySpeed.dll): no source in the
  repo. Draw types: hitbox, sound, targeting view, ragdoll, collision (+ wireframe, killbox), event areas (general,
  spawn, invasion, leash, other), objects.
- **No online check.** The README warns about bans; the code never checks Steam offline or game connections. Ours
  refuses writes unless offline.

## 2. Target controls (Target tab)

Everything sits behind one tick box, "Enable Target Options", which installs three hooks (target capture, act, distance).
The panel updates every 64 ms (about 15 a second).

| Control | How it works (SOTFS 1.03 RVAs) | Ours |
|---|---|---|
| **Target capture** | Hook at exe+49D192 on `mov [rbx+C0], rdi`: copies every write into its own slot. That field is ExFollowCameraOperator +C0, the same field as our lock-on ROUTE A. Target kept until the game writes a new one or the sanity check fails | Route A read live; class-checked by vtable |
| Validity check | HP 0..10 M, HP <= 1.5 x max, position not NaN and within 10 km. No class check | vtable class check (stronger) |
| HP bar + **Kill / 25 / 50 / 75 / 100 %** | Writes ChrCtrl HP (+168) | Kill / 1 HP / full |
| **Freeze health** | Hook on the damage routine (exe DamageControl site): if the receiver is the locked target, damage amount `[r8+34]` = 0. Same hook does One-shot (9,999,999) and Deal no damage | min HP (+16C) = current HP, no hook |
| **Speed modifier** 0-5 (step 0.25 by hotkey, 0.5 by arrows) | Writes the target's own animation speed **ChrCtrl +2A8** (float). Only that character slows or speeds up | Not built. We only have whole-game slow motion |
| **Disable target AI** | Hook at exe+423397 (AI update): skips the update for any ChrAi in a 20-slot list. Several enemies can be off at once; list cleared at every load | Global AI off `[[GMI+28]+18]` only |
| **Repeat last act** + "Last Act" readout | Replaces the tiny setter at exe+4264A0 (`or [rcx+350],1; mov [rcx+35C],edx; ret`). For the locked target's ChrAi: when repeat is on, writes the saved id instead; otherwise saves the id. Readout decode: 0x32-0x38 = combo (id - 50), 30 / 31 = ladder attacks, else attack id | Our hook is on the consumer side (exe+42783A); same ChrAi +350 / +35C path; same id - 50 combo rule. **Ladder ids 30 / 31 are new to us** |
| **Dist** (gold number) | Hook at exe+4269FB (before the AI's EzState). When the AI being updated belongs to the locked target, it calls the game's own functions (ResolveTargetCtrlFromHandle exe+2485B0, then vtable +148 and +78) to get the **distance the AI itself uses** to the player, and stores it | Straight-line metres between positions |
| **Kill all** (except target) | Walks the AiManager ChrAi linked list, HP = 0 for every other character | Not built |
| **Defenses** window | Read once per new target: ChrParam (ChrCtrl +38) +A0..+B4 = magic, lightning, fire, dark, poison/toxic, bleed resist (ints); ChrCommon (ChrCtrl +40) +270 / +274 / +278 = slash / thrust / strike multipliers (floats) | Not shown |

Hotkeys exist for: enable target options, show all resistances, freeze HP, kill target, disable target AI, target
speed up / down, repeat act. No default keys: bindings load only from saved settings, so the user binds them.

## 3. The pop-out resistances / poise window

- Separate always-on-top window (Win32 topmost), black at 50 % opacity, no frame, drag to move, scale 0.6x-3.0x with
  +/- buttons, position / width / scale saved. Its own tooltip says it only stays on top in **windowed** mode.
- Shows HP, then a bar each for **heavy stagger**, **light stagger**, **bleed**, **poison**, **toxic** (tick boxes on the
  Target tab pick which; "Show all" ticks them all). Bars hide when the target is immune.
- Immunity: poison/toxic or bleed resist = 100 in ChrParam; light stagger immune = byte [ChrCtrl +B8] +5E8 == 1.
- Same fields we already read (Game.cs, community "Stats" block at ChrCtrl +168):

| SilkySouls2 label | Offset (cur / max) | Our label | What we know |
|---|---|---|---|
| Light stagger | +218 / +220 | Poise | **Code-confirmed** as ChrPoiseCtrl poise, max = EnemyParam stat_poise (Scholar PC findings\community-claims-2026-11-02.md) |
| Heavy stagger | +1B8 / +1C0 | Posture | Not traced in code by us. Big pool (Forest Spirit 4400 / 21978) |
| Poison | +1C4 / +1CC | Poison | same |
| Bleed | +1D0 / +1D8 | Bleed | same |
| Toxic | +200 / +208 | Toxic | same |
| (not shown) | +1E8, +1F4 | Curse, Petrify | we show them |

So the window adds no new data for us. What it adds is presentation: a small see-through bar overlay you can park
over the game, and the "IMMUNE" handling. Their names (light / heavy stagger) are friendlier than poise / posture,
but "heavy stagger = posture" is their reading, not something we have checked.

## 4. Worth taking for the Boss Arena practice tool

In order of value for boss practice:

1. **Target-only speed** (ChrCtrl +2A8). Slow one boss while the player moves at full speed: a different kind of
   practice from our whole-game slow motion. One float write; needs a live check that it slows the AI timing too, not
   just the animation.
2. **AI distance readout.** The number the boss AI actually decides with. Fits our Aava leap work (14 / 15 / 16 picked
   by target distance). Needs a hook on the AI update; their asm shows the calls.
3. **Per-target AI off** (list of ChrAi skipped in the AI update) instead of everything off.
4. **Compact pop-out bars** for poise / posture / build-ups, with immunity shown. Our WPF window already does always
   on top; a small see-through strip is a layout job, not new research.
5. **Defences** (resist ints + slash / thrust / strike multipliers): cheap reads, useful next to the damage notes.
6. Ladder attack ids 30 / 31 in the repeat readout.

Not needed: kill all, forlorn, credits, NG+, item spawn, warps, Ivory King skip (run tools).

## 5. Open questions

- Is +1B8 "posture" really the heavy-stagger (knockdown) pool? Check in Ghidra next to ChrPoiseCtrl.
- Does +2A8 speed scale the AI's decisions or only animation playback?
- Does their target slot clear when lock-on is released, or keep the last target?

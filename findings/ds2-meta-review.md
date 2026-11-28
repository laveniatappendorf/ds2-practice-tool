# DS2-META and DS2S-META: what is useful for the practice tool (11 Nov 2026)

The author asked whether Nordgaren's DS2-META (github.com/Nordgaren/DS2-META) has anything useful, given that the tool is
meant to work alongside the Boss Arena. Read from shallow clones (source only; nothing run). Drafted by Claude.

## 1. Which META is which

| Repo | Game | State | Use to us |
|---|---|---|---|
| **Nordgaren/DS2-META** (the link) | **Vanilla DS2 PC, 32-bit** (pre-Scholar). The code says `Version = "Vanilla"`, assembles `use32`, needs the x86 VC 2012 runtime; HP at PlayerCtrl +FC (Scholar +168) | last commit 22 Jan 2023, "Beta 0.4" | ideas only: none of its addresses fit SOTFS 1.0.3.0. Relevant only if we ever do vanilla PC (`DS2 Vanilla PC`) |
| **pseudostripy/DS2S-META** (the Scholar fork, started by Nordgaren) | SOTFS 1.02 / **1.03** and vanilla 1.02 / 1.11 / 1.12 | last commit 8 Apr 2025 | the one that matters; v0.8.0 was compared on 6 Nov (PLAN.md gap list) |

Both MIT (copyright 2021 Nordgaren). Credit DS2S-META for anything taken from it (README already does).

## 2. It agrees with what we found

- Its base pointer "BaseA" is our GameManagerImp static, found with **our exact pattern** (`48 8B 05 ?? ?? ?? ?? 48 8B 58 38 48 85 DB 74 ?? F6`).
- Same chains as ours: PlayerCtrl = BaseA +D0; the body `[[PlayerCtrl +100] +320] +20` with the position at +1A0, +1B0, +1C0
  (its "Stable" / "Warp" position); facing `[[PlayerCtrl +F8] +F0]`; GameState = GameManagerImp **+24AC** (our state
  30 = play).
- Its position restore writes the same three copies **with no velocity kick**, which is what our nudges now do (the kick
  was the 11 Nov fall-through). It also puts the **camera** back (`[GameManagerImp +20] +1A0 / +1A4 / +1A8`) and, with
  "Restore state", HP and stamina.
- No hitbox or hurtbox drawing (LordRadai's DebugManager is separate) and no repeat-attack: the gaps from 6 Nov stand.

## 3. SOTFS 1.03 chains in it that we could use (not yet checked live by us)

| What | Chain (from GameManagerImp = [BaseA]) | Use for us |
|---|---|---|
| **No gravity** | byte `[[PlayerCtrl +100] +134]`, 1 = no gravity | nudge / place the player without falling; with no collision, a fly mode |
| **No collision** | byte `[[PlayerCtrl +B0] +3C]` (network phantom id) = 18; 0 = normal | walk through walls and floors while placing; changes the player's phantom type, so offline only |
| **Disable AI** (all enemies) | byte `[[GMI +28] +18]`, 1 = off; marked SOTFS 1.03 only | freeze a boss to study its hit model, or stop enemies while setting up a spot |
| **Camera position** | `[GMI +20] +1A0 / +1A4 / +1A8` | (a) save and restore the camera with positions; (b) the view DLL's thicker lines could use the real camera distance instead of "player + 4.5 m" |
| Loading state | byte `[[GMI +80] +8] +BB4` | skip writes during loads; tell "loading" from "quiet" in the view panel |
| Quit to title | byte GMI +24B1 | fast reset (the Boss Arena has its own respawn flow, so probably not needed) |
| Infinite stamina | player min stamina = max stamina | a practice toggle |
| Apply SpEffect | game function, pattern `48 89 6C 24 F8 48 8D 64 24 F8 48 8D 2D 33 A7 0A 00` (S103) | "refill everything" between attempts (bonfire-rest effect), buffs |
| Damage multipliers (dealt / taken, e.g. take no damage) | code patches at exe+17AA65 ("am I being hit") and exe+138F77 (inside the damage calculation exe+138D50, the function our 2 Nov distance-falloff work read) | a "take no damage" mode beyond can't-die; and exe+17AA50 is a candidate hook to log the exact frame a hit lands (test P1) |
| Burnt Ivory King phase 1 skip | bytes `[[[GMI +70] +20] +18] +E34` and `+D52` (event manager) | boss-specific practice helper; check against what the Boss Arena already does for that fight |

## 4. Running beside it (and the Boss Arena)

- **No code clash.** META patches exe+17AA65 / exe+138F77 (damage mod) and calls game functions (items, warp, souls,
  SpEffect); its poison / spells / goods mods patch other sites. Our hooks are exe+42783A (repeat attack) and three
  pointer slots (exe+10DED80 draw, exe+10C4AD0 step, exe+10DEC88 scene update). None overlap.
- **Same values written**: META's no-death writes the player's min HP (1 / -99999), as do ours and the Boss Arena
  trainer: use one at a time (PLAYTESTS P11 already says so).
- **Speed**: META's speedhack injects its own DLL that changes the game's clock for the whole process; our pause and
  slow motion scale the game step. Both at once multiply; use one.
- META also injects a DLL (Speedhack.dll); it does not touch the draw slot, so the view DLL is unaffected.

## 5. What was taken (11 Nov, the author: "add those ideas and keep a credit note"; no plan to run META alongside)

Built into the window the same evening, offline tests only (app tests 118): no gravity, no collision, enemy AI off
(toggles that remember and restore the byte, kept on every half second, undone on close or if the offline rule
fails); HP and stamina saved with positions and restored if ticked; the camera saved and restored if ticked
(experimental: read at CameraManager + 1A0 and used only when it reads as a point within 25 m of the player).
Credits: README.md "Credits and licence". Still to do (backlog in DLL-PLAN.md section 9): the hit-landed hook, take
no damage, Apply SpEffect refills, Burnt Ivory King phase 1 skip, and the real camera distance for the view's lines.

## 6. Suggested next steps as first written (before the author's answer)

1. Add **no gravity** and **no collision** to the window's position tools (both live-tested by META's users on 1.03):
   nudging with gravity off is the cleanest fix for falling through floors; the fall catch stays as a net.
2. **Disable AI** toggle for studying a boss's hurtbox and setting up spots.
3. Restore the **camera** with saved positions, and **HP / stamina** as an option ("restore state").
4. Later: a **hit-landed hook** at exe+17AA50 in the view DLL (exact damage frame in the log, for P1 and the i-frame
   work); "take no damage"; Apply SpEffect for refills.

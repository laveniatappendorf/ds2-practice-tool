# DS2 Practice Table (Cheat Engine): live tests

Entries T1, T2... Record PASS / FAIL / notes under each. The table is `cheat-table\DS2PracticeTable.CT`, built by
`tools\ce_practice.py build` (plan: CE-TABLE-PLAN.md). The current build is **0.2.2-dev** (the version is in the
master entry's name): T1 and T2 in one session.

Setup for both:
- Steam in **Offline Mode**, game running (main install or the arena debug copy, either is fine).
- DebugManager off (its heap crash). The Practice Tool app and the arena trainer not running. If Boss Arena's own
  table is loaded too, leave its "Can't die" unticked (both set the same value; harmless, but confusing in a test).
- Cheat Engine 7.4: File > Open Process > DarkSoulsII.exe, then File > Open > `E:\DS2\DS2 Practice Tool\cheat-table\DS2PracticeTable.CT`
  (if it asks to merge with the current list: No).
- **Num Lock on** (the hotkeys are numpad keys; on an Apple keyboard the "clear" key is Num Lock).

**If the game hangs** (stuck loading screen, won't close): before killing it, Task Manager > **Details** > right-click
`DarkSoulsII.exe` > **Create memory dump file** and note where it saved it. Then kill it: `taskkill /F /IM DarkSoulsII.exe`.
The dump shows where the game was stuck.

## T1. First look and diagnostics (read-only)

This replaces the app's P1 (M0): the diagnostics file shows whether the lock-on target, the AI chain and the attack
ids are where the community table says, and whether the repeat-attack hook site is where we expect.

1. **At the title screen**, tick "DS2 Practice Table". It takes a second (the offline check). Expected: the entry reads
   `DS2 Practice Table: ON | title screen or loading | offline, checked hh:mm:ss`, and the groups appear under it
   (Messages, Player, Positions, Target, All enemies, Tools). If a question pops up (the network check or Steam's
   setting could not be read), note which one.
2. **Load your character.** Within a second the entry says `in game`.
3. Go to a few ordinary enemies (Forest of Fallen Giants is ideal). Let one attack you a few times, **lock on to it**,
   then tick **Tools > "Write diagnostics"**. Expected: a message with the file's path; the entry unticks itself and
   shows `[hh:mm:ss written ...]`.
4. Optional, worth it: a second file locked on to the Pursuer (or any boss), and a third locked on to a human-type
   enemy (an NPC invader or the Cave of the Dead trio) if one is handy.
5. Tick **Tools > "Open the table's folder"**: Explorer opens the table's folder with the diag files and today's
   `log-....txt` (on this PC `%USERPROFILE%\DS2 Practice Table`: Cheat Engine gave no Documents path).

The parts of the diag files that matter most:
- `lock-on target now: ... via lock-on` (route A works) or `via lock-on (player AI)` (only route B) or `none`
- `its ChrAi ..., last attack id (+35C) N`: N should change between your files as enemies use different attacks
- `characters ... N found`: roughly the number of enemies loaded around you
- `repeat-attack hook site: pattern matches: 1 (exe+42783A)` and the bytes `8B 8F 5C 03 00 00 41 B0 01`
- `body ... [hkpRigidBody]` and `morpheme ... [MorphemeChrCtrl]` (positions refuse if these classes are wrong)

Result:
- 10 Nov 20:53 (0.2-dev, main install, Cheat Engine 7.4): step 1 PASS (ON at the title screen, offline check passed:
  Steam's setting read, netstat answered, folder made in `%USERPROFILE%`). Then Cheat Engine's Lua Engine window:
  **"Error: Access violation"**, nothing more in the log. Cause (most likely): the background enemy search reused one
  scanner after destroying its found list. Fixed in 0.2.1-dev (a new scanner per scan, Cheat Engine's own pattern;
  the timer now notices and logs a run cut short).
- 10 Nov 21:19 (0.2.1-dev): ON in game at 21:19:46, no writes logged; about a minute later the game **hung on a
  loading screen** and End Task would not close it (Windows logged two "Application Hang"; a forced kill from a
  command worked). No debugger, no suspended threads: the game deadlocked. Not proven, but the hang came within a
  minute of the always-on background search starting (the game had run 25 min without it). 0.2.2-dev: the search is
  **off by default** (Target > "Find enemies...", or All enemies can't die, turns it on), every 5 s instead of 3 s;
  the lock-on target is tracked without it. Re-run T1 with 0.2.2-dev.
- **10 Nov 21:26-21:37 (0.2.2-dev): T1 PASS** (the author: "everything seemed to work"; no Lua errors, no hang, no
  stopped timer runs in the log). Two diag files (Forest, locked on to a Hollow Infantry; a DLC boss in map
  32250000, EnemyParam 679100, `BossOperator`) settle the community-table addresses:
  - classes: all four vtables where expected; GameManagerImp static exe+16148F0; body `hkpRigidBody`, facing
    `MorphemeChrCtrl`, map id read (0A0A0000 Forest).
  - **lock-on route A works** (GameManagerImp +20 CameraManager -> +28 IngameCameraOperator -> +B0 -> +18
    ExFollowCameraOperator -> +C0 = the CharacterCtrl). **Route B never does** (PlayerOperator -> ChrPadManipulator ->
    +28 -> +90 = 600000006, not a pointer): drop it.
  - AI chain works: +E8 EnemyOperator / BossOperator -> +18 ChrAiManipulator -> +20 ChrAi.
  - **ChrAi +35C reads -1 on every enemy** (request flags +350 = 0). The exe (0x140427813..85C): +35C is only the
    hand-off slot; the ChrAi update copies the id to `[[ChrAi+40]+50]` (ids 50-56: id-50 to `+54`) and the request is
    cleared. The table's "attacks:" history and the "Last attack id" row read the wrong field: fix (read +40 -> +50 /
    +54), check live.
  - character search: 21 found in the Forest in 109 ms (2 in the boss arena); enemies' normal floor is -99999 (not 0).
  - hook site: 1 match at exe+42783A, original bytes.

## T2. The quick wins: player, positions, target, all enemies

Every press shows its result on the entry itself and in the **Messages** row at the top. Anything "not done" also
beeps (or is spoken, with Tools > Spoken feedback ticked).

**Player**
1. **Num /** = can't die: the entry shows `[ON]`. Take hits until 1 HP: you stay at 1 and still stagger. **Num /** again:
   off (you can die again).
2. **Num 1** = full HP. Click **1 HP**, then **Full HP** again. Click **Die** with can't die on: it switches can't die
   off and you die normally.
   (Added 28 Nov, never run in the game.) Click **Red Tearstone range**: HP drops to 29 % of max, the Messages row says
   "player HP N, Red Tearstone range", and the entry unticks itself. While hollow, N should be 29 % of the shortened
   bar. The app's P17 in `PLAYTESTS.md` has the damage check.

**Positions** (somewhere safe, with room around you)
3. **Num 7** saves position 1; walk away and turn; **Num 9** puts you back, facing the way you were.
4. Nudges, 1 m each: **Num 8** forward, **Num 2** back, **Num 4** left, **Num 6** right, **Num +** up, **Num -** down.
   If forward moves you backwards, tick "Nudge setting: flip forward / back"; if left and right are swapped, tick the
   other setting. **Tell me which ones you needed**, so I can fix the defaults.
5. **Save a named spot...** (asks a name), walk away, **Go to a named spot...** (pick it from the list), then
   **Delete a named spot...**.
6. Optional: save position 1, travel to another area, press **Num 9**: the first press is refused ("saved in another
   map"), a second press within 3 s takes you anyway (you may fall: only try where that's harmless).

**Target** (Forest hollows, then a boss); the enemy search stays OFF until step 11
7. Lock on to an enemy: the **Target** row reads its name, `lock-on`, the distance and HP. Tick **Values** to watch
   HP, poise and the rest live. Let it attack: `attacks:` lists the attack ids it asks for.
8. **Num *** = freeze HP: hit it, its HP doesn't drop; **Num *** again: unfrozen. Click **Can't die**: hit it to 1 HP,
   it stays alive; click again: it can die.
9. **Num 3** = target 1 HP; **Full HP**; **Num 0** = kill: it dies normally and drops souls.
10. Go through two or three **loading screens with the search off** (rest at a bonfire, travel, die): they should load
    normally. (This is the comparison for step 12.)

**The enemy search** (the suspect for the 21:20 hang: watch loading screens closely from here)
11. Tick **Target > "Find enemies in the background"**. Unlock and hit a different enemy: the Target row switches to
    it with `last hit`.
12. With the search still on, go through two or three **loading screens** (rest at a bonfire, travel, die). If one
    hangs: dump file first (see the top), then kill, and tell me. If they all load fine, the search is probably not
    the cause.
13. **Num .** = all enemies can't die (it uses the search too): fight two or three down to 1 HP, none dies. **Num .**
    again: they can die.

**Switching off**
14. Turn on player can't die and all enemies can't die, then untick "DS2 Practice Table": everything under it unticks,
    you can die again and enemies can die again.

Afterwards the change log (`%USERPROFILE%\DS2 Practice Table\log-<date>.txt`) lists every change with old and new
values, and `positions.txt` holds the saved positions. Leave both there.

Result:
- **10 Nov 21:32-21:37 (0.2.2-dev): mostly PASS** (the author: "everything seemed to work"). Confirmed by the log:
  player can't die on / off twice (floor -99999 <-> 1), full HP (cap 397), save + restore position 1 with facing,
  nudges in all directions, target can't die on four Hollow Infantry (floor -99999 -> 1, put back at untick), target
  full HP (1 -> 200), untick restores. **No hang** this time, with loading screens.
- **Bug**: 4 teleport writes logged "FAILED" (position copy / velocity kick read back different values): the game's
  physics moves the body between the write and the read-back, so the check was wrong for live physics values, and
  each such nudge stopped half-way (later copies not written). Fix: no read-back check for position / velocity /
  facing.
- Not in the log (skipped, or did not go through? ask): target kill, target 1 HP, freeze HP, all enemies can't die,
  the "last hit" target. Nudge flips: none reported needed (confirm).
- Fixed in **0.2.3-dev** (10 Nov ~21:45): teleport writes no longer read back (success = Cheat Engine's write
  succeeded); attacks read from the animation object `[ChrAi+40]` +50 / +54 (Target row history, Values rows "Last
  attack id (+50)" and "Last attack 50-56 (+54)", diagnostics); lock-on route B dropped. `test` 120 / 120.
- Fixed in **0.2.4-dev** (11 Nov night, offline), from the app's D4a run (the author fell through the floor after six
  quick nudges, each with the Boss Arena's downward velocity kick): nudges write velocity 0 instead of the kick
  (restoring a saved position keeps it, so the far map still draws at once); a sideways nudge also lifts you 0.2 m;
  **Undo last move** (Num 5, up to 30 back; a loading screen forgets them); a **fall catch** (a drop of more than
  5 m within 5 s of any move puts you back where you stood before it; a setting switches it off). Same as the app.
  `test` 131 / 131.

## T3. Re-test after the fixes (0.2.4-dev, about 10 minutes)

Reload the table (File > Open, No to merging); the entry should read "DS2 Practice Table 0.2.4-dev". Not at the same
time as the app (both write the player's position and minimum HP).

1. **Nudges and restore**: Num 7, walk, Num 9; then tap Num 8 / Num 2 / Num 4 / Num 6 several times, also while
   running, on flat ground and on a slope. Every press should move you (no beep, no "not done" in Messages), the log
   should have no "FAILED", and you should no longer sink. Then **Num 5** a few times: each press steps back one
   move. Then nudge off a ledge on purpose: a drop of more than 5 m within 5 s should put you back, with a message.
2. **Attacks**: lock on to a Forest hollow and let it attack several times. The Target row's `attacks:` list should
   fill up (e.g. `attacks: 3, 3, 7`), and Target > Values "Last attack id (animation object +50)" should change as it
   attacks. Then a boss for comparison. Write diagnostics once while locked on: its line "its animation object
   [ChrAi +40] ... last attack (+50) N" shows the class of that object.
3. The T2 items with nothing in the log yet: **Num *** freeze HP (hit it: HP doesn't drop; Num * again),
   **Num 3** target 1 HP, **Num 0** kill, **Num .** all enemies can't die (two or three down to 1 HP), and **Target >
   Find enemies**, then unlock and hit a different enemy: the Target row says `last hit`.
4. If any nudge went the wrong way, say which (the flip settings are still there).

Result:

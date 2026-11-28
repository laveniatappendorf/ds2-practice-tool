# DS2 Practice Tool: live tests

Entries P1, P2... Record PASS / FAIL / notes under each. Nothing here has been run yet (first build 6 Nov 2026).

## Setup for the first session (7 Nov)

- Steam in **offline mode**. Main install (E:\SteamLibrary\...\Game) is fine; the arena debug copy works too.
- Don't run the arena trainer (arenactl.py) at the same time for this first session: both change the player's
  minimum HP.
- Run `E:\DS2\DS2 Practice Tool\app\DS2PracticeTool.exe` after the game is at the title screen or in game.
- Num Lock on if you use the numpad keys.
- The test character can be anywhere with a few ordinary enemies nearby (Forest of Fallen Giants is ideal), then
  the Pursuer for a boss.

## P1 Attach and diagnostics (most important)

1. In game, the dot is green and the status says "In game | offline: changes allowed".
2. Lock on to an enemy, then press **Write diagnostics**. A `diag-....txt` file appears in `app\logs`.
3. Tell me, or leave the file: it shows what the lock-on routes, the AI chain and the character search found, which
   is what I need to fix anything below.

## P2 Player HP

- Full HP, 1 HP, Die (you should die normally).
- Can't die on, take damage until 1 HP: you stay at 1. Off again: you can die.

## P3 Positions

- Num7 saves slot 1, walk away, Num9 brings you back (facing too).
- Save a named spot, walk away, select it, Go.

## P4 Nudge

- Num8 forward, Num2 back, Num4 left, Num6 right, Num+ up, Num- down (1 m each).
- If forward moves you backwards, tick "Flip forward"; if left / right are swapped, tick "Flip left / right". Tell
  me which, so I can fix the default.

## P5 Target panel

- Lock on to an enemy: the panel shows its name, HP, poise and "(lock-on, ... m)".
- Unlock, hit a different enemy: the panel switches to it with "(last hit)".
- Watch "last attack" and "recent [...]" change as the enemy attacks.

## P6 Target actions

- Freeze HP, then hit it: its HP should not go down.
- Can't die, hit it to 1 HP: it stays alive. Untick: it can die.
- 1 HP, Full HP, Kill (it should die normally and drop souls).

## P7 All enemies can't die

- Tick "Enemies can't die", fight two or three enemies down to 1 HP: none dies. Untick, hit them: they die.

## P8 Repeat attack (the main new feature)

1. Lock on to a Forest hollow. Let it attack a few times, watching "recent [...]".
2. After an attack you want, press Num5. The message says which attack id it latched.
3. Does it now use only that attack? The panel shows "hook in: N attacks replaced so far"; N should go up each time
   it attacks.
4. Num5 again: back to normal.
5. Then the Pursuer: same steps. Note anything odd (attacks from too far away, freezing in place, stuck animations).

## P9 All enemies repeat

- Tick "Every enemy repeats its own last attack" with a few enemies around after they have each attacked once.

## P10 Closing the tool undoes everything

- Turn on player can't die, enemies can't die and repeat attack, then close the tool. The player can die again and
  enemies attack normally.

## P11 With DS2S-META (optional)

- Run both. Check nothing clashes (META's own no-death and this tool's write the same value).

(The online check was tested offline: going online undoes all changes and blocks new ones. No need to test it live.)

# The move picker (built 20 Nov 2026, offline tests only)

Setup: a boss with named moves is the best test, since the list then reads properly. The Rotten (Black Gulch, Hidden
Chamber bonfire, re-armed with an Ascetic as on 13 Nov) has all 17 of its attacks named in the list, and it is the
boss the repeat hook already passed on. Target panel, "Pick a move".

## P12 The list is right

1. Lock on. The drop-down fills with the target's attacks, e.g. "13 - Overhead chop with low arm sweep".
2. The line under it says the group, the animation, and whether it is unused.
3. Check the names against the clips in `E:\DS2\DS2 Boss Move Renders\DS2 Boss Move Clips\The Rotten (c3260)`:
   does "13 - Overhead chop with low arm sweep" look like `c3260_a65_13_1010_Attack_13_1_1.webm`?
   **This is the first real check of the draft names**, which no one has reviewed yet.
4. On an ordinary enemy (a Forest hollow) the list is shorter and mostly unnamed: ids and animation names only.

## P13 Forcing a move

1. Pick a move you have not seen yet and tick **Always use this one**. The message says which move.
2. From the next attack on, the boss should use only that one. "hook in: N attacks replaced" goes up.
3. Does it look like the clip? Note anything odd: a move that never comes, one that plays at a silly distance, a
   stuck animation, no damage.
4. Pick a different move while it is still on: it should switch at the next attack, with no untick / retick.
5. **Next** (Ctrl+F2) and **Previous** (Ctrl+F3): each press moves one down / up the list and forces that one. This
   is the recording loop - force, record, Next, record.
6. Try one marked **(unused)** that the line says can still play (The Rotten's 0, 20 or 21): does the cut move play?
7. Untick: the boss goes back to choosing its own attacks.

## P14 Naming a move

1. Pick a move, type a name, **Save name**. The list entry changes to "13 - your name".
2. `move-names.json` appears next to the exe with it in.
3. Close and reopen the tool: the name is still there.

## P15 Attack now (experimental, never tried)

**Expect nothing**, and stop if the game misbehaves. It writes the attack request the AI writes (id at ChrAi + 0x35C,
then the request bit at + 0x350), which this project has only ever read in the game, never written.

1. With a move picked, press **Attack now** once, at a distance where the boss is idle.
2. Does it start that attack straight away? Does it do nothing? Does the game stutter or crash?
3. If nothing happens, try again while the boss is walking rather than standing still, and while it is recovering
   from an attack.
4. Note the answer either way: a working "attack now" takes the waiting out of recording.

## P16 Move name on screen (view DLL 0.12, built 28 Nov, never run in the game)

Setup: **restart the game** (a game that already has 0.11 loaded can't take 0.12), offline as always, then **Load into
the game** in the view panel. The Rotten as above. Moves only show your names unless "Use the draft names" is ticked:
either tick it, or name two or three moves first (P14). Under "Pick a move", **Move name on screen**: tick **Show it**
(white with a black edge, medium, above the target).

1. Lock on and let the boss attack. "Move 13 - ..." appears above it; the line under the boxes says "on screen
   (N KB)". Open the view log and copy the three "label camera" / "label first plan" lines.
2. **Is it clear?** In motion, over dark armour and over bright floor or sky. Note anything fuzzy (smoothing, depth
   of field), any colour shift or glow, any flicker.
3. **Facing:** walk round the boss and swing the camera. The text should stay flat to the screen and read left to
   right: never mirrored, upside down or tilted.
4. **Size:** back off to 15-20 m. The text should stay the same size on screen.
5. **Height:** is it just above the head, not inside the body? Try a tall enemy if one is near.
6. **Pillars:** put a pillar or wall between the camera and the boss. Does the name vanish behind it, or show through?
7. **Top of the screen:** switch the place. The name moves to the top centre, below the screen's top edge.
8. **Styles and sizes:** try white thick, white thin, and small to huge. Which reads best?
9. **With hitboxes (F11):** both drawn; the draw memory line shows no "COPIES REFUSED".
10. **Close the window:** the name goes within about 1.5 s. Reopen it: the name comes back at the next attack.
11. **Loading screen and death:** the name goes, and comes back once you are in the game again.

What a wrong result means: mirrored, upside down or sideways text = the camera rows are not right / up as read from
the code (`findings\camera-record.md` is wrong: errata entry). No name and "no usable camera" = the view log's
"label: camera refused: ..." line says which check failed. A name that grows and shrinks with distance = the field of
view or pixel height was read wrong.

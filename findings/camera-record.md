# The frame's camera record (PC Scholar 1.0.3.0)

28 Nov 2026. Read from `DarkSoulsII.exe` 1.0.3.0 with capstone (no Ghidra session). **Static only: nothing here has
been read from the running game yet.** Used by the view DLL's on-screen label (`dll\view\src\label.rs`, 0.12) to lay
text flat to the screen at a fixed pixel size.

## What the code does

| exe address | what it does (from its code) |
|---|---|
| exe+30CB60, the scene draw callback (this, scene info, pass*) | Before branching on the pass, it reads `[GameManagerImp + 20]` (CameraManager), takes the index at CameraManager + 48, and calls exe+B11840(draw context = [scene info + 3F0], CameraManager + 50 + 90 * index). Then pass 0 -> exe+30CDC0, pass 2 -> exe+39A850, pass 3 -> exe+39A910 (as `debugmanager-hitbox-view.md` already had). |
| exe+B11840 (context, camera record) | Keeps the record pointer at **context + 250**. Copies record +5C -> context +110, +60 -> +114, +50 -> +140. Builds context +10..+4F with exe+AE7C10, context +90..+CF with exe+AE7AB0, and context +D0..+10F as the product of the two (from the SSE arithmetic). Then calls exe+2380 on that product. |
| exe+AE7C10 (record, out) | out = exe+2380 applied to the record's first 64 bytes. |
| exe+2380 | 181 instructions, 63 shuffles, 40 packed multiply / add / subtract, one `divps`, and a store through its second argument: the shape of DirectXMath's `XMMatrixInverse(pDeterminant, M)`. Named by that shape only; there is no symbol. |
| exe+AE7AB0 (record, out) | Aspect = float +64, or int +5C / int +60 when +64 is 0. If byte +70 is set it takes another path (not read). Otherwise, if float +74 is 0: exe+1A90(out, float +50, aspect, float +54, float +58). A non-zero +74 takes a third path (not read). |
| exe+1A90 (out, a, aspect, near, far) | Multiplies `a` by the constant at exe+10AC694 = **0.5**, takes two CRT float functions of it (exe+C2CA00, exe+C2CD00; their opening matches the CRT's inf / NaN guard, not read further), range = far / (far - near), and writes rows (w, 0, 0, 0), (0, h, 0, 0), (0, 0, range, 1), (0, 0, -range * near, 0). That is DirectXMath's `XMMatrixPerspectiveFovLH` arithmetic (left-handed, row vectors). Named by its arithmetic; there is no symbol. |

## What follows (inferred from the above, not read live)

- Camera record: **+00..+3F = the camera's world matrix** (its inverse is the view matrix). In DirectXMath's layout,
  row 0 = the screen's right, row 1 = its up, row 2 = the look direction (+z forward, left-handed), row 3 = the
  camera's position. +50 = vertical field of view in radians (the 0.5 factor). +54 near, +58 far. +5C / +60 = width
  and height in pixels (ints). +64 an aspect override. Byte +70 and float +74 pick other projection paths.
- One pixel at depth z (metres along row 2) = 2 z tan(fov / 2) / height.
- Cross-check: record index 2's row 3 is CameraManager + 50 + 2 * 90 + 30 = **CameraManager + 1A0**, which the
  Practice Tool already reads as the camera position (`Game.cs` `CameraPosAddr`, live read-only probes 13 Nov: a
  point near the player; writing it moved the camera "hit and miss" in D4b because the follow camera rebuilds it).
  That fits index 2 being the in-game camera, but the index in play has not been read.

## Not known yet (the label's live test settles these)

- Which index CameraManager + 48 holds in normal play, and whether the +70 / +74 paths are ever taken there.
- Whether the debug lines the view DLL draws use these matrices. Very likely: the draw helper exe+B40490 sets the
  debug shader with an identity world matrix, so the context's own view and projection are what's left.
- Whether the game's post-processing (smoothing, depth of field, colour grading, bloom) touches lines drawn in pass 1.

How to settle them: the label's first live run (`PLAYTESTS.md` P16). Its log prints the camera record, its axes and
the first plan. If the text faces the camera, sits above the target and keeps its size when you back off, the reading
above is right.

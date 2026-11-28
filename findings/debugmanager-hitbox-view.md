# How DebugManager draws hitboxes, and what the game still has (10 Nov 2026)

Question from the author: does the community hitbox viewer (LordRadai's DebugManager v2.0, in the debug copy) switch on
a hitbox viewer built into Scholar, or does it carry its own rendering engine?

Everything here is read from the files (static). Nothing was run in the game.

## Answer

**Neither.** It sits in between:

- **No renderer of its own.** The DLL imports no Direct3D, DXGI or shader compiler, and holds no shaders and no
  ImGui. It cannot put a pixel on screen by itself.
- **No built-in hitbox viewer to switch on.** The retail exe has no hitbox, hurtbox or ragdoll drawing code left.
  What it does keep is the developers' **low-level debug drawer**: a draw context with "set render state" and
  "draw these vertices" calls, a small helper for lines and grids, and one leftover routine that draws a grid and
  axes.
- **So DebugManager does the middle part itself.** It reads the game's collision data, builds the sphere, capsule
  and hull shapes as vertex lists inside the DLL, and hands them to the game's own draw context from a hook on the
  game's scene draw. Its menu is the game's own debug GUI classes, and its text uses the game's debug font.

For our tool this is good news: we can draw the same way, with no renderer to write. The work is in reading the
data and building the shapes.

## Evidence

### The DLL (`DS2 Scholar PC Debug\Game\dinput8.dll.off`, 567,296 bytes, timestamp 0x68BC0ACE)

| Check | Result |
|---|---|
| Imports | KERNEL32, USER32, GDI32, COMCTL32, the C / C++ runtime (maths: `sinf`, `cosf`, `sqrtf`...). **No d3d11, dxgi, d3dcompiler** |
| Strings | no shader text, no ImGui; MinHook is built in; PDB path `F:\GitHub\DebugManager_v2.0\...\Debug_noPDB_noOnline` |
| Hooks | 37 MinHook hooks on game functions, each at exe base + a fixed address |
| Menu | built by calling the game's GUI functions (exe+5xxxxx); the exe's RTTI has the `GuiFramework` tweaker classes |
| Font | loads `title:/font/DbgFont.fontbnd.dcx` (the exe itself only names `DbgFont12`; the debug copy has the font files added) |
| Shape code | `Unknown Havok shape %d`, `Failed to solve horizon edge.` (a convex hull builder), vertex and index arrays built on the stack |

### The draw path

| Step | Where | What |
|---|---|---|
| Scene callback | exe+30CB60, reached through the vtable slot at exe+10DED80 (class `ModelTestSceneImpl` by its RTTI neighbours) | (this, scene info, pass number*). Draw context = [scene info + 3F0]. Sets the camera on the context (exe+B11840), then pass 0 -> exe+30CDC0, pass 2 -> exe+39A850 (front end), pass 3 -> exe+39A910 |
| DebugManager's 3D hook | on exe+30CB60 (its name: `ModelTestScenePostSceneDraw`) | calls the original, then when the pass number is **1** runs its scene drawing (DLL+514B0) with that draw context |
| DebugManager's text | hook on exe+39A850 (`DrawFrontEnd`) | world labels are queued during the 3D pass (0x50-byte records) and drawn here |
| DebugManager's overlay | hook on exe+B4B7F0 (`DrawAppGui`) | the FPS / heap text |
| Pass-through only | exe+30CDC0 (`DrawSceneExtras`), exe+4B12E0 (`DrawGameScene`) | hooked, but the detour is a plain jump to the original |

### The game's draw context (what any drawing has to call)

Class `DrawContext`, vtable exe+11DA738 (base `IDrawContext` exe+11D7228; also `DrawDeferredContext` exe+11DB4B8,
`DrawNativeDeferredContext` exe+11DB7E8, `DrawNullContext` exe+11DF168).

| Call | Address | Arguments as DebugManager and the game use them |
|---|---|---|
| Set render state | vtable +A8 (slot 21, `DrawContext` = exe+B41DA0) | (context, state number, value). The game's own routine sets 0x19 = 0, 6 = 1, 7 = 3, 8 = 1; DebugManager sets 0x19, 6, 7, 8, 0x1E = 5, 0x1D = 4, 0x39 = 0xF |
| Draw vertices from memory | vtable +40 (slot 8, exe+B41280, which forwards to the device object at context +260) | (context, primitive type, vertex count, vertex pointer, vertex size 0x20). DebugManager's line drawer (DLL+41BE0) passes type **1** with 2 vertices = line list |
| Draw indexed vertices from memory | vtable +58 (slot 11, exe+B41250) | (context, primitive type, 0, vertex count, index count, 16-bit index pointer, 0, vertex pointer, vertex size 0x20). One vertex = 4 floats position (w left 0) + 4 floats colour. DebugManager's rectangle (DLL+412C0) passes type **3** with indices 0 1 2 2 3 0 = triangle list |
| Helper: begin | exe+B40490 | (helper, context): a constructor. Writes the context at +00, an identity matrix at +10 to +4F (aligned moves, so the block must be 16-byte aligned), a shader id at +50, then selects the debug shader and sets its matrix through [[exe+16751F8] + 68]. World-space vertices can be drawn straight after it |
| Helper: set transform | exe+B40CE0 | (helper, 4x4 matrix*) |
| Helper: grid | exe+B40A50 | (helper, matrix*, 0x15, a float, colour 0xFF00FF00): my reading from one call |
| Helper: line / axis | exe+B40830 | (helper, matrix*, a float, colour): my reading from two calls |

### What the game itself still draws

- **exe+30CDC0**: runs only when the byte at [[exe+16751F8] + 135] is set, with two more switches at this+5A0 and
  this+5A1. It sets four render states and draws a grid and axis lines with the helper above. DebugManager's
  "Draw Grid" / "Draw Axis" entries most likely flip these (not checked).
- Config names `Debug.Capture.HitDrawMode`, `pHitDrawMaterialId`, `IsHitDrawCheckAngle`, `IsHitDrawOpaque` remain in
  the exe (a map-collision capture mode by the names; not followed).
- Classes `AppDebugManager` and `DebugManager` exist in the exe's RTTI.
- No class or string for damage, hit-model or ragdoll drawing. The labels `AppDebugManager.bDebugDrawEnabled` and
  `Renderer.bShowAabb` are DebugManager's own strings, not the exe's.

### Where DebugManager gets hitbox data (matches our 2 and 6 Nov findings)

Record builder at DLL+1D280, one record per live attack hitbox:

| Read | Meaning |
|---|---|
| entry +00 | damage id |
| entry +08 | the bullet object |
| bullet vtable = exe+11E4668 | `PXBulletRigidBody` (normal hitbox): Havok bodies at bullet +108 and +110 |
| bullet vtable = exe+11E34D8 | `PXBulletPhantom` (multi-hit / expanding): phantom at bullet +F0 |
| bullet +20, +30 | position, rotation |
| [body or phantom + 20] | the Havok shape |
| shape +10 (byte) | 0 = sphere (radius +20), 4 = capsule (radius +20, ends +30 and +40) |

Hooks it uses on the damage path: `CreateDamageBuffer` exe+137AA0, `CreateObjDamageBuffer` exe+3EE840,
`CheckCollisionForDamage` exe+314520, `ApplyDamage` exe+16A300, `ComputeMapHitDamage` exe+3C0BB0.

Hurtboxes ("Draw character hit models", "Draw ragdolls", "Draw character collisions"): drawn from Havok rigid
bodies (`hkpRigidBody` vtable exe+1126578, DLL+18690 / DLL+18820). The chain from a character to its hit-model
bodies was **not** traced tonight.

## Open points

1. **Does the scene callback run in a normal boot?** The debug copy boots through DebugManager's SceneSelect. The
   callback's class is called `ModelTestSceneImpl`, but it draws the real front end for `GameManagerImp`, and the
   front-end draw has no other caller, so it very likely is the normal path. The probe DLL settles this (DLL-PLAN.md,
   test L1). **Answered live 11 Nov: yes.** Passes 0 to 3 each run once per frame, each on its own thread with its
   own `DrawDeferredContext` (vtable exe+11DB4B8). Its draw (slot 8, exe+B47000) copies the vertices into a command
   buffer and its set-state (slot 21, exe+B484E0) takes the same arguments as `DrawContext`'s.
2. Which pass draws over the 3D scene with depth (DebugManager uses pass 1). The primitive-type argument was
   pinned down on 11 Nov (table above); the D1 build tries each pass by key.
3. The list DebugManager walks to find live hitboxes (its record builder is fed from DLL+1D8F0), and the hurtbox
   chain. With our own DLL, hooking the two bullet constructors and destructors we already know
   (exe+BC1A50 / exe+BDA8F0) is the simpler route to a list.

## How this was checked

Scratch scripts (uv Python 3.12 with pefile + capstone): import and string dump of both DLLs, a scan of every
`exe base + constant` in DebugManager (149 game addresses), disassembly of its hook setup, draw detours and
primitive drawers, and RTTI / vtable / caller lookups in `DarkSoulsII.exe` 1.0.3.0. DebugManager's source is not
public (only a release repository), so names are from its log strings.

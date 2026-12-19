r"""Read-only: find the game's own "draw characters / objects / map" switches that DebugManager's Draw System menu
flips ("Disable character drawing" etc.), and print them. Never writes.

    uv run --python 3.12 python tools\draw_flags_probe.py

DebugManager (dinput8.dll.off in the debug copy, read 11 Nov with capstone): its menu keeps its own bytes (+25D map,
+25E characters, +25F objects, +260 SFX) and copies them, inverted, to a game object Y = [[X + 40] + 348]:
Y + 1FDC = draw characters, + 1FDD = draw objects, + 1FDE = draw map (1 = drawn). X is a pointer DebugManager keeps;
this probe tries the game's static objects as X and prints what it finds.
"""
import sys

sys.path.insert(0, r"E:\DS2\Research\DS2 Scholar PC\tools")
import pcmem  # noqa: E402

g = pcmem.Game(write=False)
print(f"game base {g.base:#x}")
gmi = g.u64(g.base + 0x16148F0)
print(f"GameManagerImp {gmi:#x} [{g.class_name(gmi)}]")
candidates = [("GameManagerImp", gmi)]
# GameManagerImp members with a class, as other candidates for X
for off in range(0, 0x100, 8):
    p = g.u64(gmi + off)
    try:
        cn = g.class_name(p)
    except Exception:
        cn = None
    if cn:
        candidates.append((f"[GMI+{off:X}] {cn}", p))
for name, x in candidates:
    try:
        a = g.u64(x + 0x40)
        y = g.u64(a + 0x348) if a else 0
        if not y:
            continue
        flags = g.read(y + 0x1FDC, 3)
        print(f"X = {name}: [X+40] {a:#x} [{g.class_name(a)}] -> +348 {y:#x} [{g.class_name(y)}] "
              f"-> +1FDC/+1FDD/+1FDE = {flags[0]} {flags[1]} {flags[2]}")
    except Exception as e:  # noqa: BLE001
        pass

r"""Read-only probe: does the hit model (the bodies attacks collide with) trail the pose by a frame, like hitbox bodies?

    uv run --python 3.12 python tools\lag_probe.py [seconds]

Run while the player is moving about (run, stop, roll). Each game frame (GameManagerImp +104) it reads, a few ms
after the counter moves and with a second read to confirm the frame did not change:
  root       the player's position object [[PlayerCtrl + F8] + F0] + 20
  ragdoll    body 0 (pelvis) of the ragdoll [[PlayerCtrl + 100] + 458]
  hit model  slot 6 (pelvis sphere) of the CharacterRigidBody [[PlayerCtrl + E0] + 1F8]: its Havok body
It then asks which lag makes the hit model's frame-to-frame movement best match the root's: 0 = same frame,
1 = one frame behind, 2 = two frames behind. Only reads (pcmem.Game() without write).
"""
import struct
import sys
import time

sys.path.insert(0, r"E:\DS2\Research\DS2 Scholar PC\tools")
import pcmem  # noqa: E402

secs = float(sys.argv[1]) if len(sys.argv) > 1 else 10.0
g = pcmem.Game()
B = g.base
gmi = g.u64(B + 0x16148F0)
player = g.u64(gmi + 0xD0)
if g.i32(gmi + 0x24AC) != 30 or not player:
    sys.exit("not in play")
root_obj = g.u64(g.u64(player + 0xF8) + 0xF0)
rag_body = g.u64(g.u64(g.u64(g.u64(player + 0x100) + 0x458) + 0x10))
hm = g.u64(g.u64(player + 0xE0) + 0x1F8)
hit_body = g.u64(hm + 0x80 + 6 * 0x80)
head_body = g.u64(hm + 0x80)
keyframed = g.u64(hm + 0x90 + 6 * 0x80)


def v3(a):
    return struct.unpack("<3f", g.read(a, 12))


rows = []
last = g.i32(gmi + 0x104)
t0 = time.time()
while time.time() - t0 < secs:
    f = g.i32(gmi + 0x104)
    if f == last:
        continue
    last = f
    time.sleep(0.006)
    # also the hit model slot's PXKeyframedRigidBody (slot +30), raw: if it keeps a target like a bullet does, the
    # field that leads the Havok body by one frame will show up in these bytes
    row = (f, v3(root_obj + 0x20), v3(rag_body + 0x1A0), v3(hit_body + 0x1A0), v3(head_body + 0x1A0), g.read(keyframed, 0x100).hex())
    if g.i32(gmi + 0x104) == f:
        rows.append(row)

print("frames sampled:", len(rows))
import json, os
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "dll", "run", "lag_probe.json")
json.dump(rows, open(out, "w"))
seq = {r[0]: r for r in rows}


def dist(a, b):
    return sum((a[i] - b[i]) ** 2 for i in range(3)) ** 0.5


def spread(col_a, col_b, lag):
    """how much the offset a(N) - b(N - lag) wanders, over frames in which the root moved: RMS distance from its mean"""
    offs = []
    for f in sorted(seq):
        if f - lag not in seq or f - 1 not in seq or f - lag - 1 not in seq:
            continue
        if dist(seq[f][1], seq[f - 1][1]) < 0.02:
            continue
        a, b = seq[f][col_a], seq[f - lag][col_b]
        offs.append(tuple(a[i] - b[i] for i in range(3)))
    if len(offs) < 30:
        return None, len(offs)
    mean = tuple(sum(o[i] for o in offs) / len(offs) for i in range(3))
    return (sum(dist(o, mean) ** 2 for o in offs) / len(offs)) ** 0.5, len(offs)


names = {1: "root", 2: "ragdoll pelvis", 3: "hit model pelvis", 4: "hit model head"}
for a, b in ((3, 2), (3, 1), (2, 1), (4, 1)):
    parts = []
    for lag in (-1, 0, 1, 2):
        s_, n = spread(a, b, lag)
        parts.append("lag %+d: %s" % (lag, "%.4f m" % s_ if s_ is not None else "too few (%d)" % n))
    print("%-16s vs %-14s | %s" % (names[a], names[b], " | ".join(parts)))
print("(smallest number = the lag at which the two move together: +1 means the first trails the second by one frame)")

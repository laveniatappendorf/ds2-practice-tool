r"""Read-only probe for D3b (DLL-PLAN.md): where does an enemy's hit model live?

    uv run --python 3.12 python tools\hitmodel_probe.py

Run it while the game is in play with enemies near the player. It only reads (pcmem.Game() without write).

What it looks for comes from DebugManager's hit-model drawer (DLL+183E0): an object H with up to 11 slots of
0x80 bytes from H+60, each slot holding an hkpRigidBody pointer at slot +20 (so H+80, H+100 ...), a flag byte at
H+5E0 and, when that flag is set, a second form at H+5E8 (a pointer array at +60 / +68). DebugManager reaches H as
[X + 258] for some per-character object X. This script finds X and H by trying the character, its members and
their members.
"""
import struct
import sys

sys.path.insert(0, r"E:\DS2\Research\DS2 Scholar PC\tools")
import pcmem  # noqa: E402

g = pcmem.Game()
B = g.base
VT_RIGID_BODY = B + 0x1126578


def u64(a):
    try:
        return g.u64(a)
    except OSError:
        return 0


def is_ptr(p):
    return 0x10000 < p < 0x7FFFFFFF0000 and p % 8 == 0


def cn(p):
    try:
        return g.class_name(p)
    except Exception:
        return None


def is_body(p):
    return is_ptr(p) and u64(p) == VT_RIGID_BODY


def shape_of(body):
    s = u64(body + 0x20)
    try:
        raw = g.read(s, 0x50)
        pos = struct.unpack("<3f", g.read(body + 0x1A0, 12))
    except OSError:
        return "?"
    kind, r = raw[0x10], struct.unpack_from("<f", raw, 0x20)[0]
    a, b = struct.unpack_from("<3f", raw, 0x30), struct.unpack_from("<3f", raw, 0x40)
    fi = struct.unpack("<I", g.read(body + 0x4C, 4))[0]
    return "type %d r %.3f a %s b %s at %s layer %d" % (kind, r, tuple(round(x, 2) for x in a), tuple(round(x, 2) for x in b),
                                                         tuple(round(x, 1) for x in pos), fi & 0x3F)


def hit_model(h):
    """(slot bodies, flag, list bodies) if h looks like DebugManager's hit model object"""
    if not is_ptr(h):
        return None
    slots = [u64(h + 0x80 + i * 0x80) for i in range(11)]
    slot_bodies = [(i, p) for i, p in enumerate(slots) if is_body(p)]
    try:
        flag = g.read(h + 0x5E0, 1)[0]
    except OSError:
        return None
    beg, end = u64(h + 0x5E8 + 0x60), u64(h + 0x5E8 + 0x68)
    listed = []
    if is_ptr(beg) and beg < end <= beg + 8 * 128:
        listed = [p for p in (u64(a) for a in range(beg, end, 8)) if is_body(p)]
    if slot_bodies or listed:
        return slot_bodies, flag, listed
    return None


def members(obj, size):
    try:
        blk = g.read(obj, size)
    except OSError:
        return []
    return [(o, struct.unpack_from("<Q", blk, o)[0]) for o in range(0, size, 8) if is_ptr(struct.unpack_from("<Q", blk, o)[0])]


def probe(chr_, label):
    found = []
    level1 = [("chr", chr_)] + [("chr+%X" % o, p) for o, p in members(chr_, 0x400)]
    seen = set()
    for name, obj in level1:
        if obj in seen:
            continue
        seen.add(obj)
        for path, h in [(name, obj), ("[%s+258]" % name, u64(obj + 0x258))] + [("[%s+%X]" % (name, o), p) for o, p in members(obj, 0x600)]:
            hm = hit_model(h)
            if hm:
                found.append((path, h, hm))
    print("%s: %d candidate(s)" % (label, len(found)))
    done = set()
    for path, h, (slot_bodies, flag, listed) in found:
        if h in done:
            continue
        done.add(h)
        print("   H = %s  (%s, class %s): %d slot bodies, flag +5E0 = %d, %d list bodies" % (path, hex(h), cn(h), len(slot_bodies), flag, len(listed)))
        for i, p in slot_bodies[:11]:
            print("      slot %2d: %s" % (i, shape_of(p)))
        for p in listed[:4]:
            print("      list   : %s" % shape_of(p))
        if len(listed) > 4:
            print("      ... %d more in the list" % (len(listed) - 4))


gmi = g.u64(B + 0x16148F0)
state = g.i32(gmi + 0x24AC)
player = u64(gmi + 0xD0)
if state != 30 or not player:
    sys.exit("not in play (state %d): load a save and stand near enemies" % state)
cm = g.u64(gmi + 0x18)
beg, end = g.u64(cm + 0x10), g.u64(cm + 0x18)
chrs = [u64(a) for a in range(beg, end, 8)]
ppos = struct.unpack("<3f", g.read(g.u64(g.u64(player + 0xF8) + 0xF0) + 0x20, 12))
print("player at", tuple(round(x, 1) for x in ppos), "| characters in the game's list:", len(chrs))
probe(player, "PLAYER")
near = []
for c in chrs:
    if not c or c == player:
        continue
    try:
        pos = struct.unpack("<3f", g.read(g.u64(g.u64(c + 0xF8) + 0xF0) + 0x20, 12))
        d = sum((pos[i] - ppos[i]) ** 2 for i in range(3)) ** 0.5
    except OSError:
        pos, d = None, 1e9
    near.append((d, c, pos))
near.sort()
for d, c, pos in near[:4]:
    rag = u64(u64(c + 0x100) + 0x458)
    print()
    probe(c, "%s %x, %.1f m away, ragdoll at [[+100]+458]: %s" % (cn(c), c, d, "%d bodies" % g.i32(rag + 0x18) if rag else "none"))

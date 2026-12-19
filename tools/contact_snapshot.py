r"""Read-only snapshot of one (paused) frame: the player's HP and how far every live attack hitbox is from the
player's hit model, measured two ways (hitbox at its Havok body = contact layer; hitbox at its target = drawn layer).

    uv run --python 3.12 python tools\contact_snapshot.py

A negative gap means the shapes overlap. Each run appends one block to dll\run\contact_snapshots.txt.
"""
import os
import struct
import sys

sys.path.insert(0, r"E:\DS2\Research\DS2 Scholar PC\tools")
import pcmem  # noqa: E402

g = pcmem.Game()
B = g.base
gmi = g.u64(B + 0x16148F0)
player = g.u64(gmi + 0xD0)
if g.i32(gmi + 0x24AC) != 30 or not player:
    sys.exit("not in play")


def cn(p):
    try:
        return g.class_name(p)
    except Exception:
        return None


def add(a, b): return [a[i] + b[i] for i in range(3)]
def sub(a, b): return [a[i] - b[i] for i in range(3)]
def mul(a, s): return [x * s for x in a]
def dot(a, b): return sum(a[i] * b[i] for i in range(3))
def cross(a, b): return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def rotate(q, v):
    u = q[:3]
    t = mul(cross(u, v), 2.0)
    return add(add(v, mul(t, q[3])), cross(u, t))


def body_frame(body):
    m = struct.unpack("<16f", g.read(body + 0x170, 0x40))
    return (m[0:3], m[4:7], m[8:11], m[12:15])


def world(fr, p):
    x, y, z, pos = fr
    return add(list(pos), add(add(mul(x, p[0]), mul(y, p[1])), mul(z, p[2])))


def shape(body):
    raw = g.read(g.u64(body + 0x20), 0x50)
    kind, r = raw[0x10], struct.unpack_from("<f", raw, 0x20)[0]
    a, b = list(struct.unpack_from("<3f", raw, 0x30)), list(struct.unpack_from("<3f", raw, 0x40))
    if kind != 4:
        a = b = [0.0, 0.0, 0.0]
    return kind, r, a, b


def seg_dist(p1, q1, p2, q2):
    """distance between two segments (a sphere is a segment of no length)"""
    d1, d2, r = sub(q1, p1), sub(q2, p2), sub(p1, p2)
    a, e, f = dot(d1, d1), dot(d2, d2), dot(d2, r)
    if a <= 1e-12 and e <= 1e-12:
        s = t = 0.0
    elif a <= 1e-12:
        s, t = 0.0, max(0.0, min(1.0, f / e))
    else:
        c = dot(d1, r)
        if e <= 1e-12:
            t, s = 0.0, max(0.0, min(1.0, -c / a))
        else:
            b = dot(d1, d2)
            den = a * e - b * b
            s = max(0.0, min(1.0, (b * f - c * e) / den)) if den > 1e-12 else 0.0
            t = (b * s + f) / e
            if t < 0:
                t, s = 0.0, max(0.0, min(1.0, -c / a))
            elif t > 1:
                t, s = 1.0, max(0.0, min(1.0, (b - c) / a))
    c1, c2 = add(p1, mul(d1, s)), add(p2, mul(d2, t))
    return dot(sub(c1, c2), sub(c1, c2)) ** 0.5


def group_of(body):
    return struct.unpack("<I", g.read(body + 0x4C, 4))[0] >> 16


PARTS = ["head", "arm", "arm", "arm", "arm", "chest", "pelvis", "leg", "leg", "leg", "leg"]
hm = g.u64(g.u64(player + 0xE0) + 0x1F8)
parts = []
for i in range(11):
    b = g.u64(hm + 0x80 + i * 0x80)
    if b:
        kind, r, a, bb = shape(b)
        fr = body_frame(b)
        parts.append((i, r, world(fr, a), world(fr, bb)))
my_group = group_of(g.u64(hm + 0x80))

out = []
frame = g.i32(gmi + 0x104)
hp = g.i32(player + 0x168)
iframes = g.i32(g.u64(player + 0xB8) + 0x5F0)
out.append("game frame %d | player HP %d | roll i-frame counter %d | player group %d" % (frame, hp, iframes, my_group))
dm = g.u64(gmi + 0x10)
beg, end = g.u64(dm + 0x10), g.u64(dm + 0x18)
n = 0
for rec in range(beg, end, 0x128):
    try:
        bl = g.u64(rec + 8)
        did = g.i32(rec + 0x1C)
        c = cn(bl)
        if c == "PXBulletRigidBody":
            body = g.u64(bl + 0x108) or g.u64(bl + 0x110)
        elif c == "PXBulletPhantom":
            body = g.u64(bl + 0xF0)
        else:
            continue
        kind, r, a, b = shape(body)
        tpos = list(struct.unpack("<3f", g.read(bl + 0x20, 12)))
        tq = list(struct.unpack("<4f", g.read(bl + 0x30, 16)))
        target = (add(tpos, rotate(tq, a)), add(tpos, rotate(tq, b)))
        grp = group_of(body) if c == "PXBulletRigidBody" else -1
        if c == "PXBulletRigidBody":
            fr = body_frame(body)
            at_body = (world(fr, a), world(fr, b))
        else:
            at_body = target
    except (OSError, struct.error):
        continue
    n += 1

    def gap(where):
        best = min(((seg_dist(where[0], where[1], pa, pb) - r - pr, i) for i, pr, pa, pb in parts), default=(9e9, -1))
        return best

    gb, gt = gap(at_body), gap(target)
    mine = "(your own)" if grp == my_group else ""
    out.append("  hitbox id %-10d %-17s group %-3d r %.2f len %.2f %s| contact layer gap %+.3f m to %s | drawn layer gap %+.3f m to %s" % (
        did, c, grp, r, dot(sub(b, a), sub(b, a)) ** 0.5, mine, gb[0], PARTS[gb[1]], gt[0], PARTS[gt[1]]))
if n == 0:
    out.append("  no attack hitbox is live on this frame")
text = "\n".join(out)
print(text)
path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "dll", "run", "contact_snapshots.txt")
with open(path, "a", encoding="utf-8") as f:
    f.write(text + "\n\n")

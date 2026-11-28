"""Offline test of dll\\view (no game): load the DLL into this Python process and run its hook on a fake image.

    uv run --python 3.12 python tools\\view_test.py

The fake image has the 1.0.3.0 size, the scene-callback vtable slot, a stub "original", a recording stand-in for
the game's draw helper ctor (exe+B40490), a draw context whose vtable sits at DrawContext's address with recording
+A8 (set state) and +40 (draw) entries, and the player-position chain. Checks: nothing is drawn until switched on;
on = the game's ctor, the four states and one line-list draw of a player-sized box, after the original, only in the
chosen pass; unknown context classes, a missing player and a missing debug-draw object draw nothing.
Later parts: hitboxes, hit models, layers, time control (0.3 to 0.8); the shape dump and the window link (0.9: the
link block is opened by name from this process, as the window does, and driven command by command with ViewPump).
"""
import ctypes
import math
import os
import re
import shutil
import struct
import sys
import tempfile
from ctypes import wintypes

HERE = os.path.dirname(os.path.abspath(__file__))
DLL = os.path.join(HERE, "..", "dll", "view", "target", "x86_64-pc-windows-msvc", "release", "ds2pt_view.dll")
IMAGE = 0x1D76000
SLOT, DRAW, CTX = 0x10DED80, 0x30CB60, 0x3F0
CTOR, DRAW_GLOBAL, GMI = 0xB40490, 0x16751F8, 0x16148F0
STEP_SLOT, STEP, CAMERA_UPDATE, FE_UPDATE = 0x10C4AD0, 0x1BF810, 0x492880, 0x501C20
SCENE_SLOT, SCENE_UPDATE = 0x10DEC88, 0x30C0D0
VT_DRAWCONTEXT, VT_NULLCONTEXT = 0x11DA738, 0x11DF168
PLAYER = (10.0, 2.0, -5.0)
VT_RIGID, VT_PHANTOM, RECORD = 0x11E4668, 0x11E34D8, 0x128
OFF, HIT, HIT_HURT, ALL, BOX = 0, 1, 2, 3, 9      # ViewControl modes
DRAWN, CONTACT = 0, 1                             # ViewLayer
VT_CHARACTER, VT_PLAYER, VT_OTHER = 0x10DF218, 0x10E4BB8, 0x10E16D8
RED, YELLOW, CYAN, MAGENTA = (1.0, 0.15, 0.1, 1.0), (1.0, 0.85, 0.0, 1.0), (0.2, 0.85, 1.0, 1.0), (1.0, 0.0, 1.0, 1.0)
WHITE, LIME, BLUE = (1.0, 1.0, 1.0, 1.0), (0.3, 1.0, 0.4, 1.0), (0.45, 0.5, 1.0, 1.0)
VT_HIT_MODEL, VT_HK_BODY = 0x10E0798, 0x1126578
# 0.11, the game's draw memory: DrawDeferredContext, its draw (exe+B47000, the real bytes) and its two allocators
VT_DEFERRED, DEFERRED_DRAW, VERTEX_ALLOC, RECORD_ALLOC = 0x11DB4B8, 0xB47000, 0xB551B0, 0xB55580
VT_DRAW_HEAP, HEAP_CAP = 0x10E4538, 0x2C0000
DEFERRED_DRAW_CODE = bytes.fromhex(
    "48895c240848896c2410488974241857415641574883ec304d8bf9418bf88bda488bf141b9100000004533c0b21f4881c160020000"
    "48c744242008000000e83de500008b6c2470488d8ec002000066893841b8100000004c8bf08858020faffd4863ff488bd7e845e1000048"
    "8bd84885c0740e4c8bc7498bd7488bc8e84f610e0033c049895e08488b5c245041886e03488b6c2458488986400600004889864806000048"
    "898628060000488b742460b0014883c430415f415e5fc3")
assert len(DEFERRED_DRAW_CODE) == 187

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.VirtualAlloc.restype = ctypes.c_void_p
k32.VirtualAlloc.argtypes = [ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD, wintypes.DWORD]

fails = []
events = []          # ("ctor", helper, ctx) / ("state", id, value) / ("draw", prim, count, stride, vertices, original calls so far)
keep = []            # buffers and callbacks that must outlive the calls


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + (("  " + str(detail)) if detail and not ok else ""))
    if not ok:
        fails.append(name)


def put(addr, data):
    ctypes.memmove(addr, data, len(data))


def block(n=0x400):
    b = (ctypes.c_uint8 * n)()
    keep.append(b)
    return ctypes.addressof(b)


class Fake:
    """one fake game image + the objects the view DLL reads"""

    def __init__(self, size=IMAGE, context_vtable=VT_DRAWCONTEXT, player=True, draw_object=True, step_entry=STEP, scene_entry=SCENE_UPDATE,
                 heap=True, used=0x40000, deferred_code=True):
        base = k32.VirtualAlloc(None, IMAGE, 0x3000, 0x40)               # commit + reserve, RWX
        assert base, ctypes.get_last_error()
        self.base = base
        put(base + 0x3C, struct.pack("<I", 0x100))                         # e_lfanew
        put(base + 0x100 + 0x50, struct.pack("<I", size))                  # SizeOfImage
        # original callback: add dword [rcx], 1 ; ret
        put(base + DRAW, bytes.fromhex("830101c3"))
        put(base + SLOT, struct.pack("<Q", base + DRAW))
        self.this = (ctypes.c_uint64 * 4)()
        this = self.this

        @ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
        def ctor(helper, ctx):
            events.append(("ctor", helper, ctx))
            put(helper, struct.pack("<Q", ctx))
            return helper

        @ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32)
        def set_state(ctx, state, value):
            events.append(("state", state, value))

        @ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32)
        def draw(ctx, prim, count, verts, stride):
            raw = ctypes.string_at(verts, count * stride) if stride == 0x20 and count < 70000 else b""
            vs = [struct.unpack_from("<8f", raw, i * 0x20) for i in range(len(raw) // 0x20)]
            events.append(("draw", prim, count, stride, vs, this[0]))

        # time control: the in-game step, the camera update and the front end update, each at its fixed address
        @ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.POINTER(ctypes.c_float))
        def step(gmi, dt):
            events.append(("step", gmi, dt[0]))

        @ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.POINTER(ctypes.c_float))
        def camera(cam, dt):
            events.append(("camera", cam, dt[0]))

        @ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_float)
        def front_end(fe, dt):
            events.append(("fe", fe, dt))

        @ctypes.CFUNCTYPE(ctypes.c_size_t, ctypes.c_void_p, ctypes.c_float)
        def scene(this_, dt):
            events.append(("scene", this_, dt))
            return 7

        # the deferred context's two allocators (0.11): the vertex copy and the "draw" record. Like the game's heap,
        # each copy adds to the heap's use; `eat` = what someone else takes at the same time (another pass)
        self.valloc_fail = self.ralloc_fail = False
        self.eat = 0
        self.records = []           # (record address, vertex copy address)
        self.copies = {}            # copy address -> size

        @ctypes.CFUNCTYPE(ctypes.c_size_t, ctypes.c_size_t, ctypes.c_size_t, ctypes.c_uint32)
        def valloc(alloc, size, align):
            events.append(("valloc", alloc - self.ctx, size, align))
            if self.valloc_fail:
                return 0
            buf = block(size + 16)
            buf = (buf + 15) & ~15
            self.copies[buf] = size
            if self.heap:
                self.set_used(self.used() + size + self.eat)
            return buf

        @ctypes.CFUNCTYPE(ctypes.c_size_t, ctypes.c_size_t, ctypes.c_uint32, ctypes.c_size_t, ctypes.c_uint32, ctypes.c_size_t)
        def ralloc(pair, cid, r8, payload, align):
            events.append(("ralloc", pair - self.ctx, cid & 0xFF, r8, payload, align))
            if self.ralloc_fail:
                return 0
            rec = block(0x20)
            self.records.append(rec)
            return rec

        keep.extend([ctor, set_state, draw, step, camera, front_end, scene, valloc, ralloc])
        self.draw_fn = draw
        for rva, fn in ((VERTEX_ALLOC, valloc), (RECORD_ALLOC, ralloc)):
            put(base + rva, b"\x48\xb8" + struct.pack("<Q", ctypes.cast(fn, ctypes.c_void_p).value) + b"\xff\xe0")
        if deferred_code:
            put(base + DEFERRED_DRAW, DEFERRED_DRAW_CODE)
        # DrawDeferredContext's vtable: draw = exe+B47000 (not run: the DLL records the draw itself), set state recorded
        put(base + VT_DEFERRED + 0xA8, struct.pack("<Q", ctypes.cast(set_state, ctypes.c_void_p).value))
        put(base + VT_DEFERRED + 0x40, struct.pack("<Q", base + DEFERRED_DRAW))
        put(base + SCENE_SLOT, struct.pack("<Q", base + scene_entry))
        for rva, fn in ((STEP, step), (CAMERA_UPDATE, camera), (FE_UPDATE, front_end), (SCENE_UPDATE, scene)):
            put(base + rva, b"\x48\xb8" + struct.pack("<Q", ctypes.cast(fn, ctypes.c_void_p).value) + b"\xff\xe0")
        put(base + STEP_SLOT, struct.pack("<Q", base + step_entry))
        # game ctor at its fixed address: mov rax, imm64 ; jmp rax
        put(base + CTOR, b"\x48\xb8" + struct.pack("<Q", ctypes.cast(ctor, ctypes.c_void_p).value) + b"\xff\xe0")
        for vt in (VT_DRAWCONTEXT, VT_NULLCONTEXT):
            put(base + vt + 0xA8, struct.pack("<Q", ctypes.cast(set_state, ctypes.c_void_p).value))
            put(base + vt + 0x40, struct.pack("<Q", ctypes.cast(draw, ctypes.c_void_p).value))
        self.ctx = block(0x700)
        put(self.ctx, struct.pack("<Q", base + context_vtable))
        put(self.ctx + 0x628, b"\xff" * 0x28)                             # the deferred draw zeroes +628, +640, +648
        self.heap = None
        holder = 0
        if heap:
            holder, allocator, self.heap = block(0x40), block(0x40), block(0x500)
            put(holder, struct.pack("<Q", allocator))
            put(allocator, struct.pack("<QQ", base + VT_DRAW_HEAP, self.heap))
            put(self.heap + 0x460, struct.pack("<Q", HEAP_CAP))
            self.set_used(used)
            put(self.ctx + 0x260, struct.pack("<Q", holder))
        if draw_object:
            g = block()
            put(g + 0x68, struct.pack("<Q", block()))
            put(g + 0x48, struct.pack("<Q", holder))
            put(base + DRAW_GLOBAL, struct.pack("<Q", g))
        gmi, pc, a, p = block(0x2400), block(), block(), block()
        self.gmi, self.pc = gmi, pc
        put(pc + 0x168, struct.pack("<i", 1000))                       # the player's HP
        put(base + GMI, struct.pack("<Q", gmi))
        if player:
            put(gmi + 0xD0, struct.pack("<Q", pc))
        put(pc + 0xF8, struct.pack("<Q", a))
        put(a + 0xF0, struct.pack("<Q", p))
        put(p + 0x20, struct.pack("<3f", *PLAYER))
        self.cam, self.fe = block(), block()
        put(gmi + 0x20, struct.pack("<Q", self.cam)); put(gmi + 0x22E0, struct.pack("<Q", self.fe))
        self.info = block(0x400)
        put(self.info + CTX, struct.pack("<Q", self.ctx))

    # ---- D2: what the view DLL reads for hitboxes and the hurtbox -----------------------------------------------
    def used(self):
        return struct.unpack("<Q", ctypes.string_at(self.heap + 0x40, 8))[0]

    def set_used(self, n):
        put(self.heap + 0x40, struct.pack("<Q", n))

    def recorded(self):
        """the deferred draws recorded so far: (count, primitive, stride, vertices) each"""
        out = []
        for rec in self.records:
            count, prim, stride = struct.unpack_from("<HBB", ctypes.string_at(rec, 4))
            mem = struct.unpack("<Q", ctypes.string_at(rec + 8, 8))[0]
            raw = ctypes.string_at(mem, count * stride) if mem else b""
            out.append((count, prim, stride, [struct.unpack_from("<8f", raw, i * 0x20) for i in range(len(raw) // 0x20)], mem))
        return out

    def shape(self, kind, r, a=(0, 0, 0), b=(0, 0, 0)):
        s = block(0x60)
        put(s + 0x10, bytes([kind])); put(s + 0x20, struct.pack("<f", r))
        put(s + 0x30, struct.pack("<3f", *a)); put(s + 0x40, struct.pack("<3f", *b))
        return s

    def body(self, shape, cols=((1, 0, 0), (0, 1, 0), (0, 0, 1)), pos=(0, 0, 0), vtable=VT_HK_BODY):
        b = block(0x200)
        put(b, struct.pack("<Q", self.base + vtable))
        put(b + 0x10, struct.pack("<Q", 0x7FF000001000))        # hkpWorldObject: the world it is in
        put(b + 0x20, struct.pack("<Q", shape))
        for i, v in enumerate(list(cols) + [pos]):
            put(b + 0x170 + 0x10 * i, struct.pack("<3f", *v))
        return b

    def bullet(self, vt, pos, quat, body, slot):
        b = block(0x200)
        put(b, struct.pack("<Q", self.base + vt if vt else 0x1234))
        put(b + 0x20, struct.pack("<3f", *pos)); put(b + 0x30, struct.pack("<4f", *quat))
        put(b + slot, struct.pack("<Q", body))
        return b

    def set_hitboxes(self, bullets, extra=0):
        """DamageManager at [GameManagerImp + 10] with one 0x128-byte record per bullet (0 = an empty record)"""
        n = len(bullets)
        recs = block(max(n, 1) * RECORD + 0x40)
        for i, b in enumerate(bullets):
            put(recs + i * RECORD + 8, struct.pack("<Q", b)); put(recs + i * RECORD + 0x1C, struct.pack("<I", 1000 + i))
        dm = block()
        put(dm + 0x10, struct.pack("<QQ", recs, recs + n * RECORD + extra))
        put(self.gmi + 0x10, struct.pack("<Q", dm))

    def set_ragdoll(self, bodies, chr=None):
        """hkaRagdollInstance at [[CharacterCtrl + 100] + 458]: bodies +10, count +18 (the player unless chr is given)"""
        phys, rag, arr = block(0x800), block(), block(0x800)
        for i, b in enumerate(bodies):
            put(arr + 8 * i, struct.pack("<Q", b))
        put(rag + 0x10, struct.pack("<Q", arr)); put(rag + 0x18, struct.pack("<i", len(bodies)))
        put(phys + 0x458, struct.pack("<Q", rag)); put((chr or self.pc) + 0x100, struct.pack("<Q", phys))

    def set_hit_model(self, chr, offset, slots):
        """CharacterRigidBody at [[chr + E0] + offset]: owner at +8, body pointers at +80 + slot * 0x80"""
        action, hm = block(0x400), block(0x700)
        put(hm, struct.pack("<QQ", self.base + VT_HIT_MODEL, chr))
        for i, b in slots.items():
            put(hm + 0x80 + i * 0x80, struct.pack("<Q", b))
        put(action + offset, struct.pack("<Q", hm)); put(chr + 0xE0, struct.pack("<Q", action))
        return hm

    def set_iframes(self, n):
        """the roll counter at [PlayerCtrl + B8] + 5F0"""
        flags = block(0x800)
        put(flags + 0x5F0, struct.pack("<i", n)); put(self.pc + 0xB8, struct.pack("<Q", flags))

    def character(self, vt, pos, bodies):
        c, a, p = block(), block(), block()
        put(c, struct.pack("<Q", self.base + vt))
        put(c + 0x168, struct.pack("<i", 100))                         # HP
        put(c + 0xF8, struct.pack("<Q", a)); put(a + 0xF0, struct.pack("<Q", p)); put(p + 0x20, struct.pack("<3f", *pos))
        self.set_ragdoll(bodies, c)
        return c

    def set_characters(self, chrs):
        """CharacterManager at [GameManagerImp + 18]: pointer array +10 / +18"""
        cm, arr = block(), block(8 * len(chrs) + 8)
        for i, c in enumerate(chrs):
            put(arr + 8 * i, struct.pack("<Q", c))
        put(cm + 0x10, struct.pack("<QQ", arr, arr + 8 * len(chrs))); put(self.gmi + 0x18, struct.pack("<Q", cm))

    def set_frame(self, n):
        put(self.gmi + 0x104, struct.pack("<I", n))

    def scene(self, dt=1 / 60):
        """the frame's root update: ModelTestScene slot 2 (this, dt by value)"""
        slot = struct.unpack("<Q", ctypes.string_at(self.base + SCENE_SLOT, 8))[0]
        return ctypes.CFUNCTYPE(ctypes.c_size_t, ctypes.c_void_p, ctypes.c_float)(slot)(0x1234, dt)

    def step_slot(self):
        return struct.unpack("<Q", ctypes.string_at(self.base + STEP_SLOT, 8))[0]

    def step(self, dt=1 / 60):
        """what GameManagerImp's update does each frame in game: table[30](GameManagerImp, dt*)"""
        cell = ctypes.c_float(dt)
        fn = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.POINTER(ctypes.c_float))(self.step_slot())
        fn(self.gmi, ctypes.byref(cell))

    def hook(self):
        return struct.unpack("<Q", ctypes.string_at(self.base + SLOT, 8))[0]

    def call(self, pass_no):
        cell = ctypes.c_uint64(pass_no)
        fn = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(self.hook())
        fn(ctypes.addressof(self.this), self.info, ctypes.addressof(cell))


def main():
    if not os.path.exists(DLL):
        sys.exit("build first: cargo build --release --offline  (in dll\\view)")
    work = tempfile.mkdtemp(prefix="ds2pt_view_")
    dll = os.path.join(work, "ds2pt_view.dll")
    shutil.copy(DLL, dll)
    log = os.path.join(work, "ds2pt_view.log")
    lib = ctypes.WinDLL(dll)
    lib.ViewSelfTest.argtypes = [ctypes.c_size_t]
    lib.ViewSelfTest.restype = None
    lib.ViewControl.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
    lib.ViewControl.restype = None
    lib.ViewLayer.argtypes = [ctypes.c_uint32]
    lib.ViewLayer.restype = None
    lib.ViewTime.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32]
    lib.ViewTime.restype = None
    lib.ViewSpeed.argtypes = [ctypes.c_uint32]
    lib.ViewSpeed.restype = None
    lib.ViewParts.argtypes = [ctypes.c_uint32]
    lib.ViewParts.restype = None

    def text():
        return open(log).read() if os.path.exists(log) else ""

    check("loaded into another exe: no hook", "not SOTFS 1.0.3.0" in text() and "hook in place" not in text(), text())

    f = Fake(size=IMAGE + 0x1000)
    lib.ViewSelfTest(f.base)
    check("other image size: slot untouched", f.hook() == f.base + DRAW)

    # ---- the real shape -------------------------------------------------------------------------------------------
    f = Fake()
    lib.ViewSelfTest(f.base)
    check("slot swapped", f.hook() not in (0, f.base + DRAW))
    for p in (0, 1, 2, 3):
        f.call(p)
    check("off at start: original reached, nothing drawn", f.this[0] == 4 and not events, events)

    lib.ViewControl(BOX, 99)                                  # the D1 test box, keep the default pass (1)
    for p in (0, 2, 3):
        f.call(p)
    check("on: other passes draw nothing", not events, events)
    f.call(1)
    kinds = [e[0] for e in events]
    check("on, pass 1: ctor, four states, one draw, in that order", kinds == ["ctor", "state", "state", "state", "state", "draw"], kinds)
    if kinds[:1] == ["ctor"]:
        check("ctor got an aligned helper and the context", events[0][1] % 16 == 0 and events[0][2] == f.ctx, events[0])
    check("states are the game's own", [e[1:] for e in events if e[0] == "state"] == [(0x19, 0), (6, 1), (7, 3), (8, 1)])
    d = [e for e in events if e[0] == "draw"]
    if d:
        _, prim, count, stride, vs, originals = d[0]
        check("draw: line list, 24 vertices, 0x20 bytes each", (prim, count, stride) == (1, 24, 0x20), (prim, count, stride))
        check("draw came after the game's own callback", originals == 8, originals)
        xs, ys, zs = [v[0] for v in vs], [v[1] for v in vs], [v[2] for v in vs]
        near = lambda a, b: abs(a - b) < 1e-4
        check("box spans the player: x +-0.4, y 0 to 1.8, z +-0.4",
              near(min(xs), PLAYER[0] - 0.4) and near(max(xs), PLAYER[0] + 0.4) and near(min(ys), PLAYER[1])
              and near(max(ys), PLAYER[1] + 1.8) and near(min(zs), PLAYER[2] - 0.4) and near(max(zs), PLAYER[2] + 0.4),
              (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)))
        corners = {}
        for v in vs:
            corners[tuple(round(c, 3) for c in v[:3])] = corners.get(tuple(round(c, 3) for c in v[:3]), 0) + 1
        check("8 corners, each on 3 edges", len(corners) == 8 and set(corners.values()) == {3}, corners)
        edges = [(vs[i][:3], vs[i + 1][:3]) for i in range(0, 24, 2)]
        check("every edge runs along one axis", all(sum(1 for k in range(3) if not near(a[k], b[k])) == 1 for a, b in edges))
        check("green, opaque", all(v[4:] == (0.0, 1.0, 0.0, 1.0) for v in vs))
    else:
        check("a draw call was made", False)
    check("first draw logged with the position", "first draw (test box): pass 1" in text() and "player at 10.00 2.00 -5.00" in text(), text())

    events.clear()
    lib.ViewControl(BOX, 0)                                   # same, in pass 0
    f.call(1)
    check("pass switched to 0: pass 1 draws nothing", not events, events)
    f.call(0)
    check("pass switched to 0: pass 0 draws", [e[0] for e in events].count("draw") == 1)
    events.clear()
    lib.ViewControl(0, 99)
    f.call(0)
    check("switched off: nothing drawn", not events, events)
    before = f.this[0]
    f.call(1)
    check("original still reached when off", f.this[0] == before + 1)

    # ---- hitboxes and hurtboxes ---------------------------------------------------------------------------------------
    def dist_to_segment(p, a, b):
        ab = [b[i] - a[i] for i in range(3)]; ap = [p[i] - a[i] for i in range(3)]
        l2 = sum(c * c for c in ab)
        t = 0.0 if l2 == 0 else max(0.0, min(1.0, sum(ap[i] * ab[i] for i in range(3)) / l2))
        return sum((ap[i] - t * ab[i]) ** 2 for i in range(3)) ** 0.5

    def on_surface(vs, a, b, r):
        return bool(vs) and all(abs(dist_to_segment(v[:3], a, b) - r) < 2e-3 for v in vs)

    def colour(c):
        return tuple(struct.unpack("<4f", struct.pack("<4f", *c)))

    def is_colour(vs, c):
        return bool(vs) and all(v[4:] == colour(c) for v in vs)

    def draws():
        return [e for e in events if e[0] == "draw"]

    def frame(f, pass_no=1):
        """one call of the hook; returns all vertices drawn"""
        events.clear()
        f.call(pass_no)
        return [v for e in draws() for v in e[4]]

    def split(vs, counts):
        out, i = [], 0
        for c in counts:
            out.append(vs[i:i + c]); i += c
        return out if i == len(vs) else None

    h = Fake()
    lib.ViewSelfTest(h.base)
    lib.ViewLayer(DRAWN)
    lib.ViewParts(3)                                                       # both models; the default (hit model only) is checked further down
    lib.ViewControl(HIT, 1)
    frame(h)
    check("hitboxes on, no DamageManager (title screen): nothing drawn, logged", not events and "hitbox list could not be read" in text(), events)
    h.set_hitboxes([])
    frame(h)
    check("empty hitbox list: the context is not touched", not events, events)

    s45 = 0.70710678
    cap_body = h.body(h.shape(4, 0.5, (0, 0, 0), (2, 0, 0)), pos=(20, 0, 0))        # the Havok body lags: it sits elsewhere
    capsule = h.bullet(VT_RIGID, (1, 2, 3), (0, s45, 0, s45), cap_body, 0x108)          # target: 90 degrees about y
    phantom = h.bullet(VT_PHANTOM, (10, 0, 0), (0, 0, 0, 1), h.body(h.shape(0, 1.5), pos=(30, 0, 0)), 0xF0)
    second = h.bullet(VT_RIGID, (0, 5, 0), (0, 0, 0, 1), h.body(h.shape(0, 0.25)), 0x110)                              # only the second body
    boxy = h.bullet(VT_RIGID, (7, 7, 7), (0, 0, 0, 1), h.body(h.shape(3, 0.05, (0.5, 1.0, 2.0))), 0x108)               # a box
    odd = h.bullet(VT_RIGID, (-3, 0, 0), (0, 0, 0, 1), h.body(h.shape(5, 0.3)), 0x108)                                  # a shape we don't draw
    bad_class = h.bullet(0, (1, 1, 1), (0, 0, 0, 1), h.body(h.shape(0, 1.0)), 0x108)
    bad_radius = h.bullet(VT_RIGID, (1, 1, 1), (0, 0, 0, 1), h.body(h.shape(0, float("nan"))), 0x108)
    bad_quat = h.bullet(VT_RIGID, (1, 1, 1), (0, 0, 0, 0), h.body(h.shape(0, 1.0)), 0x108)
    bad_pos = h.bullet(VT_RIGID, (float("inf"), 1, 1), (0, 0, 0, 1), h.body(h.shape(0, 1.0)), 0x108)
    no_body = h.bullet(VT_RIGID, (1, 1, 1), (0, 0, 0, 1), 0, 0x108)
    hits = [capsule, 0, bad_class, phantom, bad_radius, bad_quat, second, bad_pos, no_body, 0xDEAD0000, boxy, odd]
    h.set_hitboxes(hits)
    before = h.this[0]
    events.clear()
    h.call(0); h.call(2); h.call(3)
    check("hitboxes: other passes draw nothing", not events, events)
    vs = frame(h)
    kinds = [e[0] for e in events]
    check("hitboxes: ctor, four states, then ONE draw for the whole frame", kinds == ["ctor"] + ["state"] * 4 + ["draw"], kinds)
    d = draws()
    check("the draw is a line list of 0x20-byte vertices, after the original",
          len(d) == 1 and d[0][1] == 1 and d[0][3] == 0x20 and d[0][5] == before + 4, [e[1:4] + e[5:] for e in d])
    parts = split(vs, [136, 96, 96, 24, 6])
    check("5 of 12 records drawn: capsule 136, sphere 96, sphere 96, box 24, cross 6 vertices", parts is not None, len(vs))
    if parts:
        check("capsule: rotated by the bullet's quaternion, every vertex on its surface",
              on_surface(parts[0], (1, 2, 3), (1, 2, 1), 0.5), [v[:3] for v in parts[0][:4]])
        zs = [v[2] for v in parts[0]]
        check("capsule: spans both end caps", abs(min(zs) - 0.5) < 2e-3 and abs(max(zs) - 3.5) < 2e-3, (min(zs), max(zs)))
        check("normal hitbox is red, phantom yellow, odd shape magenta",
              is_colour(parts[0], RED) and is_colour(parts[1], YELLOW) and is_colour(parts[3], RED) and is_colour(parts[4], MAGENTA))
        check("phantom sphere: every vertex 1.5 m from its centre", on_surface(parts[1], (10, 0, 0), (10, 0, 0), 1.5))
        check("second-body sphere drawn at its bullet", on_surface(parts[2], (0, 5, 0), (0, 5, 0), 0.25))
        corners = sorted(set(tuple(round(c, 3) for c in v[:3]) for v in parts[3]))
        want = sorted((7 + sx * 0.5, 7 + sy * 1.0, 7 + sz * 2.0) for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1))
        check("box: 8 corners at its half extents", corners == want, corners)
        check("odd shape: a small cross at the bullet", on_surface(parts[4], (-3, 0, 0), (-3, 0, 0), 0.15))
        check("w is left 0 in every vertex", all(v[3] == 0.0 for v in vs))
    check("hitbox count logged", "attack hitboxes: 5 (normal 4, phantom 1, other shape 1), first damage id 1000" in text(), text())
    check("new shape types logged once each", text().count("shape type 5 first seen on a hitbox") == 1 and text().count("shape type 4 first seen") == 1, text())

    # contact layer: a normal hitbox is drawn at its Havok body (last frame's target), a phantom where it is now
    lib.ViewLayer(CONTACT)
    # (the two bullets with a broken target are drawn here too: their bodies are sound)
    parts = split(frame(h), [136, 96, 96, 96, 96, 24, 6])
    check("contact layer: normal hitbox at its body, phantom still at its target",
          parts is not None and on_surface(parts[0], (20, 0, 0), (22, 0, 0), 0.5) and on_surface(parts[1], (10, 0, 0), (10, 0, 0), 1.5))
    lib.ViewLayer(DRAWN)

    # the player's hurtbox (mode 2): two ragdoll bodies, one upright, one turned
    upright = h.body(h.shape(4, 0.1, (0, -0.2, 0), (0, 0.2, 0)), pos=(5, 1, 5))
    h.set_ragdoll([upright, h.body(h.shape(4, 0.2, (1, 0, 0), (2, 0, 0)), cols=((0, 0, 1), (0, 1, 0), (-1, 0, 0)))])
    check("mode 1 ignores the ragdoll", len(frame(h)) == 358)
    lib.ViewControl(HIT_HURT, 1)
    parts = split(frame(h), [136, 136, 136, 96, 96, 24, 6])
    check("mode 2: two hurtbox capsules, then the hitboxes, still one draw", parts is not None and len(draws()) == 1, len(draws()))
    if parts:
        check("hurtbox capsule along y (upright body) on its surface", on_surface(parts[0], (5, 0.8, 5), (5, 1.2, 5), 0.1))
        check("hurtbox capsule placed by the body's rotation columns", on_surface(parts[1], (0, 0, 1), (0, 0, 2), 0.2))
        check("player ragdoll is blue", is_colour(parts[0] + parts[1], BLUE))
    h.set_hitboxes([])
    h.set_iframes(2)
    vs = frame(h)
    check("mode 2 with no attack: only the hurtbox", len(vs) == 272)
    check("roll i-frames on: the player's hurtbox turns white", is_colour(vs, WHITE))
    h.set_iframes(0)
    check("i-frames off again: blue", is_colour(frame(h), BLUE))

    # everyone's hurtbox (mode 3): the game's character list
    near = h.character(VT_CHARACTER, (12, 2, -5), [h.body(h.shape(4, 0.3, (0, 0, 0), (0, 1, 0)), pos=(12, 2, -5))])
    far = h.character(VT_CHARACTER, (10, 2, 95), [h.body(h.shape(4, 0.3, (0, 0, 0), (0, 1, 0)), pos=(10, 2, 95))])
    other = h.character(VT_OTHER, (10, 2, -5), [h.body(h.shape(0, 1.0), pos=(10, 2, -5))])
    put(h.pc, struct.pack("<Q", h.base + VT_PLAYER))
    h.set_characters([h.pc, near, 0, far, other, 0xDEAD0000])
    check("mode 2 ignores the character list", len(frame(h)) == 272)
    lib.ViewControl(ALL, 1)
    parts = split(frame(h), [136, 136, 136])
    check("mode 3: the player once, the near enemy, not the far one or the other class", parts is not None, len(draws()) and len(draws()[0][4]))
    if parts:
        check("enemy ragdoll is blue and on its body", is_colour(parts[2], BLUE) and on_surface(parts[2], (12, 2, -5), (12, 3, -5), 0.3))
    check("character list logged", "hurtboxes: 2 characters (hit model 0 bodies, ragdoll 3 bodies); game list 2 characters (1 too far, 1 of another class), 0 dead left out" in text(), text())
    check("the other class is named once", text().count("an entry of another class, vtable exe+10E16D8") == 1, text())

    # the hit model (CharacterRigidBody, 11 slots): what every character has, enemies included
    hm_player = h.set_hit_model(h.pc, 0x1F8, {0: h.body(h.shape(0, 0.125), pos=(10, 3.5, -5)),
                                               5: h.body(h.shape(4, 0.2, (0, -0.1, 0), (0, 0.1, 0)), pos=(10, 3, -5)),
                                               7: h.body(h.shape(0, 0.5), pos=(10, 3, -5), vtable=0x1111)})     # not a Havok body
    hm_near = h.set_hit_model(near, 0x1B8, {2: h.body(h.shape(4, 0.07, (0, -0.12, 0), (0, 0.12, 0)), pos=(12, 3, -5))})
    h.set_hit_model(far, 0x1B8, {0: h.body(h.shape(0, 0.125), pos=(10, 3, 95))})
    lib.ViewParts(1)
    parts = split(frame(h), [96, 136, 136])
    check("hit models only: the player's two parts and the near enemy's one (far enemy and bad slot left out)", parts is not None, len(draws()) and len(draws()[0][4]))
    if parts:
        check("player hit model cyan and in place, enemy hit model green",
              is_colour(parts[0] + parts[1], CYAN) and is_colour(parts[2], LIME) and on_surface(parts[0], (10, 3.5, -5), (10, 3.5, -5), 0.125)
              and on_surface(parts[2], (12, 2.88, -5), (12, 3.12, -5), 0.07))
    lib.ViewParts(3)
    parts = split(frame(h), [96, 136, 136, 136, 136, 136])
    check("both models: hit model then ragdoll for each character", parts is not None, len(draws()) and len(draws()[0][4]))
    if parts:
        check("colours: hit models cyan / green, ragdolls blue",
              is_colour(parts[0] + parts[1], CYAN) and is_colour(parts[2] + parts[3], BLUE) and is_colour(parts[4], LIME) and is_colour(parts[5], BLUE))
    check("both models logged", "hurtboxes: 2 characters (hit model 3 bodies, ragdoll 3 bodies); game list 2 characters (1 too far, 1 of another class)" in text(), text())
    put(hm_near + 8, struct.pack("<Q", 0x12340))
    check("a hit model that names another owner is not used", split(frame(h), [96, 136, 136, 136, 136]) is not None)
    put(hm_near + 8, struct.pack("<Q", near))
    arr = block()
    for i, b in enumerate([h.body(h.shape(0, 0.3), pos=(12, 2.5, -5)), h.body(h.shape(0, 0.3), pos=(12, 3.5, -5))]):
        put(arr + 8 * i, struct.pack("<Q", b))
    put(hm_near + 0x5E0, bytes([1])); put(hm_near + 0x5E8 + 0x60, struct.pack("<QQ", arr, arr + 16))
    parts = split(frame(h), [96, 136, 136, 136, 96, 96, 136])
    check("the other form of hit model (a pointer list) is read too", parts is not None and is_colour(parts[4] + parts[5], LIME), len(draws()) and len(draws()[0][4]))
    h.set_iframes(3)
    parts = split(frame(h), [96, 136, 136, 136, 96, 96, 136])
    check("roll i-frames: both of the player's models turn white, nobody else's",
          parts is not None and is_colour(parts[0] + parts[1] + parts[2] + parts[3], WHITE) and is_colour(parts[4], LIME))
    h.set_iframes(0)
    # a dead enemy keeps its hit model where it died: not drawn
    put(near + 0x168, struct.pack("<i", 0))
    check("dead character (HP 0): none of its models drawn", split(frame(h), [96, 136, 136, 136]) is not None, len(draws()) and len(draws()[0][4]))
    check("dead character counted in the log", ", 1 dead left out" in text(), text())
    put(near + 0x168, struct.pack("<i", 100))
    gone = struct.unpack("<Q", ctypes.string_at(arr, 8))[0]
    put(gone + 0x10, struct.pack("<Q", 0))                                 # one hit-model body taken out of the physics world
    check("a hit-model body that is not in a physics world is left out", split(frame(h), [96, 136, 136, 136, 96, 136]) is not None, len(draws()) and len(draws()[0][4]))
    put(upright + 0x10, struct.pack("<Q", 0))                              # a ragdoll body out of the world: still drawn, but counted
    check("a ragdoll body out of the world is still drawn and is counted",
          split(frame(h), [96, 136, 136, 136, 96, 136]) is not None and "hit model 1 (left out), ragdoll 1 (drawn)" in text(), text())
    put(upright + 0x10, struct.pack("<Q", 0x7FF000001000))
    lib.ViewParts(2)                                                       # ragdolls only for the tests below

    # contact layer: character bodies are drawn where they are now, the same in both layers (they already trail the pose)
    lib.ViewLayer(CONTACT)
    lib.ViewControl(HIT_HURT, 1)
    h.set_frame(100)
    parts = split(frame(h), [136, 136])
    check("contact layer: character bodies where they are now", parts is not None and on_surface(parts[0], (5, 0.8, 5), (5, 1.2, 5), 0.1))
    put(upright + 0x1A0, struct.pack("<3f", 6, 1, 5)); h.set_frame(101)   # the body moves with the new game frame
    parts = split(frame(h), [136, 136])
    check("contact layer: they follow at once (no frame of history)", parts is not None and on_surface(parts[0], (6, 0.8, 5), (6, 1.2, 5), 0.1))
    frame(h); h.set_frame(102); frame(h)
    lib.ViewLayer(DRAWN)
    check("frame pacing logged at the switch", "draws since the last switch: 2 one frame on, 1 same frame again, 0 skipped" in text(), text())
    parts = split(frame(h), [136, 136])
    check("drawn layer: the same character bodies", parts is not None and on_surface(parts[0], (6, 0.8, 5), (6, 1.2, 5), 0.1))

    # limits
    lib.ViewControl(HIT, 1)
    h.set_hitboxes([capsule], extra=8)
    check("a list whose size is not whole records (torn read): nothing drawn", not frame(h) and not events, events)
    h.set_hitboxes([capsule] * 300)
    vs = frame(h)
    # 0.11.2: a frame may take 640 KB = 20,480 vertices (150 thin capsules), in draws of at most 4096 (30 capsules)
    check("300 hitboxes (160 kept): 150 fit the 20,480 vertices a frame may take, in draws of 30 capsules",
          len(vs) == 150 * 136 and [e[2] for e in draws()] == [4080] * 5, (len(vs), [e[2] for e in draws()]))
    many = [h.body(h.shape(4, 0.1, (0, 0, 0), (0, 1, 0)), pos=(10, 2, -5)) for _ in range(64)]
    h.set_ragdoll(many)
    h.set_ragdoll(many, near)
    lib.ViewControl(ALL, 1)
    vs = frame(h)
    red = sum(1 for k in range(0, len(vs), 136) if vs[k][4:] == colour(RED))
    check("288 shapes (39,168 vertices, over the 20,480): the hitboxes come first, 150 drawn, every hurtbox left out",
          len(vs) == 150 * 136 and red == 150, (len(vs) // 136, red))
    # 13 Nov (D4b second run): in normal play the heap's "in use" reads the WHOLE heap every frame; 0.11.1 then drew
    # almost nothing. 0.11.2 does not use it as a limit.
    h.set_used(HEAP_CAP)
    vs = frame(h)
    check("heap's 'in use' reading full (as live, 13 Nov): the same 150 hitboxes still drawn", len(vs) == 150 * 136, len(vs) // 136)
    h.set_hitboxes([capsule] * 10)
    vs = frame(h)
    check("a scene of 128 hit-model parts and 10 hitboxes (18,768 vertices): everything drawn",
          len(vs) == 138 * 136 and all(e[2] <= 4096 for e in draws()), len(vs) // 136)
    h.set_used(0x40000)
    lib.ViewControl(OFF, 1)
    check("off again: nothing drawn", not frame(h) and not events, events)

    # the default after loading: the hit model only (it is what attacks collide with)
    w = Fake()
    lib.ViewSelfTest(w.base)
    lagging = w.body(w.shape(0, 0.5), pos=(40, 0, 0))                     # a normal hitbox whose body trails its target
    w.set_hitboxes([w.bullet(VT_RIGID, (41, 0, 0), (0, 0, 0, 1), lagging, 0x108)])
    w.set_ragdoll([w.body(w.shape(4, 0.1, (0, -0.2, 0), (0, 0.2, 0)), pos=(5, 1, 5))])
    w.set_hit_model(w.pc, 0x1F8, {0: w.body(w.shape(0, 0.125), pos=(10, 3.5, -5))})
    lib.ViewControl(HIT_HURT, 1)
    vs = frame(w)
    parts = split(vs, [96, 96])
    check("by default only the hit model is drawn, not the ragdoll", parts is not None and is_colour(parts[0], CYAN), len(vs))
    check("by default the layer is contact: a normal hitbox is drawn at its body, not its target",
          parts is not None and on_surface(parts[1], (40, 0, 0), (40, 0, 0), 0.5))
    lib.ViewControl(OFF, 1)

    # ---- time control: pause, frame advance, slow motion ----------------------------------------------------------------
    def steps(f, n):
        events.clear()
        for _ in range(n):
            f.step()
        return [e[0] for e in events]

    t = Fake()
    lib.ViewSelfTest(t.base)
    check("step table entry swapped", t.step_slot() not in (0, t.base + STEP))
    k = steps(t, 2)
    check("running: the game's step is called with the game's own arguments, nothing else",
          k == ["step", "step"] and events[0][1] == t.gmi and abs(events[0][2] - 1 / 60) < 1e-6, events)
    lib.ViewTime(1, 1, 0)
    k = steps(t, 3)
    check("paused: the step is not run; camera and front end are, every frame", k == ["camera", "fe"] * 3, k)
    check("paused: they get their own objects and the frame's dt",
          bool(events) and events[0][1] == t.cam and events[1][1] == t.fe and all(abs(e[2] - 1 / 60) < 1e-6 for e in events), events[:2])
    lib.ViewTime(1, 1, 2)
    k = steps(t, 4)
    check("frame advance: exactly the asked number of game frames, then held again", k == ["step", "step", "camera", "fe", "camera", "fe"], k)
    lib.ViewTime(0, 4, 0)
    k = steps(t, 8)
    check("frame holding (hold 4): 2 game frames in 8 display frames, the rest held", k.count("step") == 2 and k.count("camera") == 6 and k.count("fe") == 6, k)
    lib.ViewTime(0, 1, 0)
    check("full speed again: every frame runs", steps(t, 3) == ["step"] * 3)
    put(t.gmi + 0x20, struct.pack("<Q", 0))
    lib.ViewTime(1, 1, 0)
    check("paused with no camera object: only the front end is updated", steps(t, 2) == ["fe", "fe"])
    lib.ViewTime(0, 1, 0)
    check("time control logged", "time control in place" in text() and "time: PAUSED" in text() and "first held frame done" in text(), text())
    check("pausing does not stop drawing: the draw hook still runs", (lambda b: (t.call(1), t.this[0] == b + 1)[1])(t.this[0]))

    # smooth slow motion: the frame's dt is scaled in the scene update
    events.clear()
    r = t.scene()
    check("full speed: the scene update is passed through untouched",
          r == 7 and events == [("scene", 0x1234, events[0][2])] and abs(events[0][2] - 1 / 60) < 1e-7, events)
    lib.ViewSpeed(25)
    events.clear()
    t.scene(); t.step()
    check("25 %: the scene update gets a quarter of the dt", events[0][0] == "scene" and abs(events[0][2] - 1 / 240) < 1e-7, events)
    check("25 %: the step's own dt is left alone (the scene hook is live)", events[1][0] == "step" and abs(events[1][2] - 1 / 60) < 1e-7, events)
    lib.ViewSpeed(100)
    events.clear()
    t.scene()
    check("back to 100 %", abs(events[0][2] - 1 / 60) < 1e-7)
    check("slow motion logged", "time: speed 25 %" in text() and "slow motion through the scene update, dt 16.67 ms -> 4.17 ms" in text(), text())

    v = Fake(scene_entry=0x30C0E0)                                        # the scene slot is not what we expect
    lib.ViewSelfTest(v.base)
    lib.ViewSpeed(50)
    events.clear()
    v.step()
    check("no scene hook: the in-game step's dt is scaled instead",
          "slow motion will scale the in-game step instead" in text() and events and events[0][0] == "step" and abs(events[0][2] - 1 / 120) < 1e-7, events)
    lib.ViewSpeed(100)

    u = Fake(step_entry=0x1BF700)                                         # another tool already changed the table entry
    lib.ViewSelfTest(u.base)
    check("unexpected step table entry: left alone, views still hooked",
          u.step_slot() == u.base + 0x1BF700 and u.hook() not in (0, u.base + DRAW) and "no time control (the views still work)" in text(), text())
    lib.ViewTime(1, 1, 0)
    check("time control refused without the step hook", "time control is not available" in text())

    # ---- 0.9: the shape dump -------------------------------------------------------------------------------------------
    lib.ViewDump.argtypes = []
    lib.ViewDump.restype = None
    lib.ViewPump.argtypes = []
    lib.ViewPump.restype = None
    d = Fake()
    lib.ViewSelfTest(d.base)
    put(d.pc, struct.pack("<Q", d.base + VT_PLAYER))
    head = d.body(d.shape(0, 0.125), pos=(10, 3.5, -5))
    put(head + 0x4C, struct.pack("<I", (33 << 16) | 3))                       # collision filter: group 33, layer 3
    d.set_hit_model(d.pc, 0x1F8, {0: head, 4: d.body(d.shape(4, 0.2, (0, -0.1, 0), (0, 0.1, 0)), pos=(10, 3, -5))})
    enemy = d.character(VT_CHARACTER, (12, 2, -5), [])
    put(enemy + 0x28, struct.pack("<i", 100000)); put(enemy + 0x170, struct.pack("<i", 120))
    d.set_hit_model(enemy, 0x1B8, {3: d.body(d.shape(0, 0.125), pos=(12, 3.5, -5))})
    d.set_characters([d.pc, enemy])
    # a normal hitbox: its body (contact) reaches 0.3 m from the player's head centre, its target is elsewhere
    blade = d.body(d.shape(4, 0.2, (0, 0, 0), (1, 0, 0)), pos=(10.3, 3.5, -5))
    put(blade + 0x4C, struct.pack("<I", (35 << 16) | 26))
    d.set_hitboxes([d.bullet(VT_RIGID, (1, 2, 3), (0, 0, 0, 1), blade, 0x108),
                    d.bullet(VT_PHANTOM, (30, 3, -5), (0, 0, 0, 1), d.body(d.shape(0, 1.5)), 0xF0)])
    lib.ViewControl(OFF, 1)
    before = text()
    lib.ViewDump()
    events.clear()
    d.call(0); d.call(2); d.call(3)
    check("dump: not written in other passes", "==== shape dump" not in text()[len(before):])
    d.call(1)
    dump = text()[len(before):]
    check("dump with the view off: written, nothing drawn", "==== shape dump 1:" in dump and "==== end of shape dump 1" in dump and not events, dump)
    check("dump: header counts", "2 hitboxes, 2 characters within 50 m, 3 bodies" in dump, dump)
    m = re.search(r"==== shape dump 1: display frame \d+, game step (\d+), time (PAUSED|running)", dump)
    check("dump: header carries the game step count (0.11.1)", m is not None, dump[:200])
    dump_step = int(m.group(1)) if m else -1
    check("dump: hitbox id, kind, collision layer and group",
          "hitbox H1: damage id 1000, normal, layer 26 group 35, record 0" in dump and "hitbox H2: damage id 1001, phantom" in dump, dump)
    check("dump: a normal hitbox in both places (contact = body, drawn = target)",
          "  contact capsule r 0.200 a (10.300 3.500 -5.000) b (11.300 3.500 -5.000)" in dump
          and "  drawn   capsule r 0.200 a (1.000 2.000 3.000) b (2.000 2.000 3.000)" in dump, dump)
    check("dump: a phantom once, at its target", "  contact sphere r 1.500 at (30.000 3.000 -5.000)" in dump and dump.count("  drawn ") == 1, dump)
    check("dump: characters with HP and the player's i-frame counter",
          "character C1: the player at " in dump and ", HP 1000 / 0 (min 0), roll i-frame counter 0" in dump
          and "character C2: param 100000 at " in dump and ", HP 100 / 120 (min 0)" in dump, dump)
    check("dump: hit-model parts with layer, group and shape",
          "  C1 part 0: layer 3 group 33, sphere r 0.125 at (10.000 3.500 -5.000)" in dump
          and "  C1 part 4: layer 0 group 0, capsule r 0.200 a (10.000 2.900 -5.000) b (10.000 3.100 -5.000)" in dump
          and "  C2 part 3: layer 0 group 0, sphere r 0.125 at (12.000 3.500 -5.000)" in dump, dump)
    # head: 0.3 - 0.2 - 0.125 = -0.025 (touching); enemy: 0.7 - 0.2 - 0.125 = 0.375; the phantom is 18 m away
    check("dump: gaps per character, nearest part, touching marked",
          "  H1 (1000): C1 part 0 -0.025 m TOUCH; C2 part 3 0.375 m;" in dump and "  H2 (1001): nobody within 2 m" in dump, dump)

    # ---- 0.9: the link with the window -----------------------------------------------------------------------------------
    k32.OpenFileMappingW.restype = wintypes.HANDLE
    k32.OpenFileMappingW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    k32.MapViewOfFile.restype = ctypes.c_void_p
    k32.MapViewOfFile.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t]
    k32.GetTickCount.restype = wintypes.DWORD
    hmap = k32.OpenFileMappingW(0xF001F, False, f"Local\\DS2PT_View_{os.getpid()}")
    check("link: the shared block exists under the game's pid", bool(hmap), ctypes.get_last_error())
    if not hmap:
        print("\nlog:\n" + text())
        sys.exit(1)
    L = k32.MapViewOfFile(hmap, 0xF001F, 0, 0, 0x1000)
    u32 = lambda off: struct.unpack("<I", ctypes.string_at(L + off, 4))[0]
    i32 = lambda off: struct.unpack("<i", ctypes.string_at(L + off, 4))[0]
    setu = lambda off, v: put(L + off, struct.pack("<I", v & 0xFFFFFFFF))
    check("link: magic, layout 1, version 0.12.0, pid", (u32(0), u32(4), u32(8), u32(0x10)) == (0x56325344, 1, 0xC00, os.getpid()),
          (hex(u32(0)), u32(4), hex(u32(8)), u32(0x10)))
    check("link: status 1 (views and time control) on a good image", u32(0xC) == 1, u32(0xC))

    def send(cid, a=0, b=0, c=0, pump=True):
        w_ = u32(0x48)
        put(L + 0x50 + (w_ % 16) * 16, struct.pack("<4I", cid, a, b, c))
        setu(0x48, w_ + 1)
        if pump:
            lib.ViewPump()

    seq = u32(0x200)
    send(1, HIT_HURT, 1)
    check("command 1 (control): run at the pump, counters level, state shows mode 2 / pass 1",
          u32(0x4C) == u32(0x48) and u32(0x204) == HIT_HURT and u32(0x210) == 1 and u32(0x200) == seq + 1, (u32(0x48), u32(0x4C), u32(0x204), u32(0x210)))
    vs = frame(d)
    check("command 1: the view draws the hitboxes and the player's hit model", len(vs) == 96 + 136 + 136 + 96, len(vs))
    lib.ViewPump()                                                          # the counts are published at the next pump
    check("state: counts of the last drawn frame (normal, phantom, characters, bodies)",
          (u32(0x234), u32(0x238), u32(0x23C), u32(0x240)) == (1, 1, 1, 2), (u32(0x234), u32(0x238), u32(0x23C), u32(0x240)))
    send(2, DRAWN); send(3, 3)
    check("commands 2 / 3: layer drawn, both models", (u32(0x208), u32(0x20C)) == (DRAWN, 3), (u32(0x208), u32(0x20C)))
    send(7); send(8); send(9)
    check("commands 7 / 8 / 9: next mode (3), other layer (contact), next pass (0)", (u32(0x204), u32(0x208), u32(0x210)) == (ALL, CONTACT, 0),
          (u32(0x204), u32(0x208), u32(0x210)))
    send(10)
    check("command 10: paused, and the step is held", u32(0x214) == 1 and steps(d, 2) == ["camera", "fe"] * 2, u32(0x214))
    send(11, 2)
    check("command 11 (2 frames on): advance 2 shown, then exactly two steps run", u32(0x220) == 2 and steps(d, 3) == ["step", "step", "camera", "fe"], u32(0x220))
    send(10)
    check("command 10 again: running", u32(0x214) == 0 and steps(d, 1) == ["step"])
    send(12); s1 = u32(0x21C); send(5, 25); s2 = u32(0x21C); send(5, 100)
    check("commands 12 / 5: next speed 50, speed 25, back to 100", (s1, s2, u32(0x21C)) == (50, 25, 100), (s1, s2, u32(0x21C)))
    check("state: time control available, scene hook not called yet", (u32(0x224), u32(0x228)) == (1, 0), (u32(0x224), u32(0x228)))
    put(d.gmi + 0x104, struct.pack("<I", 4242)); d.set_iframes(7); lib.ViewPump()
    check("state: display frame, player HP and i-frame counter", (u32(0x244), i32(0x250), i32(0x254)) == (4242, 1000, 7), (u32(0x244), i32(0x250), i32(0x254)))
    d.set_iframes(0)
    before = text()
    send(6)
    events.clear()
    send(1, OFF, 1)
    d.call(1)
    lib.ViewPump()
    check("command 6: a dump on the next drawn frame, view off, counted in the state",
          "==== shape dump 2:" in text()[len(before):] and not events and u32(0x24C) == 2, u32(0x24C))
    m = re.search(r"==== shape dump 2: display frame 4242, game step (\d+), time", text()[len(before):])
    s2 = int(m.group(1)) if m else -1
    lib.ViewTime(1, 1, 1); d.step(); d.step()          # paused, one frame on: the first step runs, the second is held
    before = text(); send(6); d.call(1); lib.ViewPump()
    check("dump: the game step count went up by the one frame run between two dumps (a held frame does not count)",
          s2 >= dump_step and f"==== shape dump 3: display frame 4242, game step {s2 + 1}, time PAUSED" in text()[len(before):],
          (dump_step, s2, [l for l in text()[len(before):].splitlines() if l.startswith("==== shape dump 3")]))
    n0 = u32(0x25C)
    send(99)
    check("unknown command: logged, counted, nothing else", "link: unknown command 99 (ignored)" in text() and u32(0x25C) == n0 + 1)
    for i in range(10):
        send(9, pump=False)
    lib.ViewPump()
    # pass order 1, 0, 2, 3; command 1 above set pass 1 (index 0), so ten "next pass" end on index 2 = pass 2
    check("ten commands in one frame: all run", u32(0x4C) == u32(0x48) and u32(0x210) == [1, 0, 2, 3][(0 + 10) % 4], (u32(0x48), u32(0x4C), u32(0x210)))
    for i in range(12):
        send(9, pump=False)
    lib.ViewPump()
    check("past the 16th slot (the ring wraps): all run", u32(0x4C) == u32(0x48) and u32(0x48) % 16 != u32(0x48), (u32(0x48), u32(0x4C)))
    setu(0x48, u32(0x4C) + 40); lib.ViewPump()
    check("counters out of step: skipped to the newest, logged", u32(0x4C) == u32(0x48) and "command counters out of step" in text(), (u32(0x48), u32(0x4C)))
    check("keys: the DLL's own while the window has not asked", u32(0x22C) == 0)
    setu(0x40, k32.GetTickCount()); setu(0x44, 1); lib.ViewPump()
    check("keys: the window's while it asks and its heartbeat is fresh", u32(0x22C) == 1 and "the window reads the keyboard now" in text(), u32(0x22C))
    setu(0x40, k32.GetTickCount() - 5000); lib.ViewPump()
    check("keys: back to the DLL when the heartbeat is old", u32(0x22C) == 0 and "back to the DLL's own keys" in text(), u32(0x22C))
    setu(0x40, k32.GetTickCount()); setu(0x44, 0); lib.ViewPump()
    check("keys: back to the DLL when the window lets go", u32(0x22C) == 0)

    # ---- 0.10: thicker lines ------------------------------------------------------------------------------------------------
    lib.ViewLines.argtypes = [ctypes.c_uint32]
    lib.ViewLines.restype = None
    th = Fake()
    lib.ViewSelfTest(th.base)
    lib.ViewPump()
    check("lines: thin by default, shown in the state", u32(0x260) == 1, u32(0x260))
    # one sphere hitbox 2 m from the player (PLAYER = 10, 2, -5)
    th.set_hitboxes([th.bullet(VT_PHANTOM, (12, 2, -5), (0, 0, 0, 1), th.body(th.shape(0, 0.5)), 0xF0)])
    lib.ViewControl(HIT, 1)
    check("thin: 96 vertices for a sphere", len(frame(th)) == 96)
    send(13, 2)
    check("command 13 (lines 2): medium, in the state", u32(0x260) == 2, u32(0x260))
    vs = frame(th)
    check("medium: each line drawn 5 times (480 vertices for a sphere)", len(vs) == 480, len(vs))
    step = 0.0008 * (2 + 4.5)
    # each line is followed in the buffer by its four copies
    groups = [[(vs[j][:3], vs[j + 1][:3]) for j in range(10 * k, 10 * k + 10, 2)] for k in range(48)]

    def offsets(g):
        (a0, b0), rest = g[0], g[1:]
        return [sum((a[i] - a0[i]) ** 2 for i in range(3)) ** 0.5 for a, _ in rest] + \
               [sum((b[i] - b0[i]) ** 2 for i in range(3)) ** 0.5 for _, b in rest]
    check("medium: four copies of each line, each moved one step (0.8 mm per metre from the player + 4.5 m) to the side",
          all(all(abs(o - step) < 1e-5 for o in offsets(g)) for g in groups), offsets(groups[0]))
    check("medium: the copies are moved square to their line",
          all(abs(sum((g[0][1][i] - g[0][0][i]) * (c[0][i] - g[0][0][i]) for i in range(3))) < 1e-6 for g in groups for c in g[1:]))
    send(13, 0)
    check("command 13 (0 = next): thick, 9 copies (864 vertices)", u32(0x260) == 3 and len(frame(th)) == 864, u32(0x260))
    send(13, 0)
    check("next again: back to thin", u32(0x260) == 1 and len(frame(th)) == 96)
    # the allowance (0.11.2): 64 hit-model capsules and 20 hitbox capsules at medium would be 84 x 680 = 57,120 vertices;
    # a frame may take 20,480 (640 KB). Worked by hand from the rule: the hurtboxes (drawn first) go thick only with
    # room for every hitbox thick after them, so none do, and all 64 are drawn thin (8,704); the hitboxes go thick while
    # the rest still fit thin: 16 thick, then 4 thin; 20,128 vertices.
    lib.ViewLines(2)
    cap = th.body(th.shape(4, 0.1, (0, 0, 0), (0, 1, 0)), pos=(10, 2, -5))
    th.set_hitboxes([th.bullet(VT_RIGID, (10, 2, -5), (0, 0, 0, 1), cap, 0x108)] * 20)
    th.set_ragdoll([th.body(th.shape(4, 0.1, (0, 0, 0), (0, 1, 0)), pos=(10, 2, -5)) for _ in range(64)])
    lib.ViewParts(2)
    lib.ViewControl(HIT_HURT, 1)
    vs = frame(th)
    # walk the stream shape by shape: a thick capsule's second line is a copy 3.6 mm from its first, a thin one's is the
    # next segment, about 4 cm on
    kinds, i = [], 0
    while i + 2 < len(vs):
        thick = sum((vs[i][k] - vs[i + 2][k]) ** 2 for k in range(3)) ** 0.5 < 0.01
        kinds.append(thick)
        i += 680 if thick else 136
    hurt_thick, hit_thick = sum(kinds[:64]), sum(kinds[64:])
    check("over the allowance: all 84 drawn, 20,128 vertices (under 20,480), every draw at most 4096",
          len(kinds) == 84 and i == len(vs) and len(vs) == 20_128 and all(e[2] <= 4096 for e in draws()),
          (len(kinds), i, len(vs), [e[2] for e in draws()]))
    check("over the allowance: the hitboxes keep their thickness first (16 thick, then 4 thin), the hurtboxes are all thin",
          hit_thick == 16 and kinds[64:80] == [True] * 16 and kinds[80:] == [False] * 4 and hurt_thick == 0, (hurt_thick, hit_thick))
    lib.ViewPump()
    check("state: 68 shapes drawn thin instead of medium, none left out, 629 KB ours (20,128 x 32 bytes)",
          (u32(0x270), u32(0x274), u32(0x26C)) == (68, 0, 629), (u32(0x270), u32(0x274), u32(0x26C)))
    check("state: the draw memory, 2816 KB with 256 KB in use at the frame's start", (u32(0x264), u32(0x268)) == (2816, 256), (u32(0x264), u32(0x268)))
    lib.ViewLines(1)
    lib.ViewParts(1)
    lib.ViewControl(OFF, 1)

    # ---- 0.11: the deferred context, recorded by the DLL with the game's own allocators, each result checked --------
    dd = Fake(context_vtable=VT_DEFERRED)
    lib.ViewSelfTest(dd.base)
    check("deferred: exe+B47000 is the code we copied, logged with the heap", "deferred draws recorded by us with checked copies" in text()
          and "draw memory: DrawCmdBuffer 2816 KB, 256 KB handed out (information only" in text()
          and "we take at most 640 KB a frame" in text(), text()[-600:])
    sphere = dd.bullet(VT_PHANTOM, (12, 2, -5), (0, 0, 0, 1), dd.body(dd.shape(0, 0.5)), 0xF0)
    dd.set_hitboxes([sphere])
    lib.ViewControl(HIT, 1)
    events.clear()
    dd.call(1)
    kinds = [e[0] for e in events]
    check("deferred: ctor, four states, the vertex copy, then the record; the game's draw is not called",
          kinds == ["ctor", "state", "state", "state", "state", "valloc", "ralloc"], kinds)
    check("deferred: vertex copy from context + 2C0, 96 x 32 bytes, 16-byte aligned; record from context + 260, command 1F, payload 10, alignment 8",
          [e[1:] for e in events if e[0] in ("valloc", "ralloc")] == [(0x2C0, 96 * 32, 16), (0x260, 0x1F, 0, 0x10, 8)],
          [e for e in events if e[0] in ("valloc", "ralloc")])
    rec = dd.recorded()
    check("deferred: the record says 96 vertices, line list, 32 bytes each, and points at the copy",
          len(rec) == 1 and rec[0][:3] == (96, 1, 32) and rec[0][4] in dd.copies, [r[:3] for r in rec])
    if rec:
        check("deferred: the copy holds the sphere (on its surface, yellow)",
              on_surface(rec[0][3], (12, 2, -5), (12, 2, -5), 0.5) and is_colour(rec[0][3], YELLOW))
    check("deferred: context + 628, + 640, + 648 zeroed, as the game's draw does",
          ctypes.string_at(dd.ctx + 0x628, 8) == b"\0" * 8 and ctypes.string_at(dd.ctx + 0x640, 16) == b"\0" * 16)
    # a failed vertex copy (the 0.10 crash): no record, nothing more this frame, counted
    many_hits = [sphere] * 100                                         # 9600 vertices: three draws
    dd.set_hitboxes(many_hits)
    dd.valloc_fail = True
    events.clear(); n_rec = len(dd.records)
    dd.call(1)
    lib.ViewPump()
    check("vertex copy refused: no record made, no second try this frame",
          [e[0] for e in events].count("valloc") == 1 and "ralloc" not in [e[0] for e in events] and len(dd.records) == n_rec,
          [e[0] for e in events])
    check("vertex copy refused: counted (failed 1, frames cut short 1), the other 58 spheres left out, logged",
          (u32(0x27C), u32(0x278), u32(0x274)) == (1, 1, 58) and "the game could not take a draw of 4032 vertices" in text(),
          (u32(0x27C), u32(0x278), u32(0x274)))
    dd.valloc_fail, dd.ralloc_fail = False, True
    events.clear(); n_rec = len(dd.records)
    dd.call(1)
    check("record refused: nothing written, nothing more this frame", len(dd.records) == n_rec and [e[0] for e in events].count("ralloc") == 1)
    dd.ralloc_fail = False
    # 0.11.2: the heap's "in use" reads full and climbs while we draw (as live, 13 Nov): every draw is still made, only a
    # refused copy (above) stops the frame
    dd.set_hitboxes([sphere] * 160)                                    # 15,360 vertices: four draws
    dd.set_used(HEAP_CAP)
    dd.eat = 100_000
    lib.ViewPump(); short_before = u32(0x278)
    events.clear(); n_rec = len(dd.records)
    dd.call(1)
    lib.ViewPump()
    check("heap's 'in use' full and climbing while we draw: all four draws recorded, no frame cut short",
          len(dd.records) - n_rec == 4 and u32(0x278) == short_before, (len(dd.records) - n_rec, u32(0x278), short_before))
    dd.eat = 0
    dd.set_used(0x40000)
    lib.ViewControl(OFF, 1)
    # if exe+B47000 is not the code we know, the game's own draw (the vtable) is used, still within the allowance
    od = Fake(context_vtable=VT_DEFERRED, deferred_code=False)
    put(od.base + VT_DEFERRED + 0x40, struct.pack("<Q", ctypes.cast(od.draw_fn, ctypes.c_void_p).value))   # stands in for the game's draw
    lib.ViewSelfTest(od.base)
    od.set_hitboxes([od.bullet(VT_PHANTOM, (12, 2, -5), (0, 0, 0, 1), od.body(od.shape(0, 0.5)), 0xF0)])
    lib.ViewControl(HIT, 1)
    vs = frame(od)
    check("unknown exe+B47000: left to the game's own draw, logged", len(vs) == 96 and not od.records and "left to the game (exe+B47000" in text(),
          (len(vs), len(od.records)))
    lib.ViewControl(OFF, 1)
    # no draw heap where we expect it: a fixed 512 KB a frame (16,384 vertices), logged
    nh = Fake(heap=False)
    lib.ViewSelfTest(nh.base)
    nh.set_hitboxes([nh.bullet(VT_RIGID, (10, 2, -5), (0, 0, 0, 1), nh.body(nh.shape(4, 0.1, (0, 0, 0), (0, 1, 0))), 0x108)] * 150)
    lib.ViewControl(HIT, 1)
    vs = frame(nh)
    lib.ViewPump()
    check("no heap found: at most 16,384 vertices (120 capsules), the rest left out, heap shown as 0",
          len(vs) == 120 * 136 and u32(0x274) == 30 and u32(0x264) == 0 and "heap was not found" in text(), (len(vs), u32(0x274), u32(0x264)))
    lib.ViewControl(OFF, 1)
    lib.ViewControl(OFF, 1)

    # ---- 0.12: the on-screen label --------------------------------------------------------------------------------------
    # The checks project what was drawn back to screen pixels through the fake camera, so they test the result (where
    # the letters land, how big, which way up), not the DLL's own arithmetic.
    font_src = open(os.path.join(HERE, "..", "dll", "view", "src", "font.rs"), encoding="utf-8").read()
    GL = [(int(a), int(s), int(c)) for a, s, c in re.findall(r"advance: (\d+), start: (\d+), count: (\d+)", font_src)]
    PTS = [int(v) for v in re.search(r"POINTS: \[i8; \d+\] = \[(.*?)\];", font_src, re.S).group(1).replace("\n", " ").split(",") if v.strip()]

    def font_info(t):
        """(segments, width, leftmost x, rightmost x, lowest y, highest y) in font units"""
        n, pen, xs, ys = 0, 0, [], []
        for ch in t:
            a, s, c = GL[(ord(ch) if 32 <= ord(ch) <= 126 else ord("?")) - 32]
            prev = False
            for k in range(s, s + c):
                if PTS[2 * k] == 127:
                    prev = False
                    continue
                xs.append(pen + PTS[2 * k]); ys.append(PTS[2 * k + 1])
                n += prev
                prev = True
            pen += a
        return n, pen, min(xs), max(xs), min(ys), max(ys)

    def set_camera(f, pos, r=(1, 0, 0), u=(0, 1, 0), fw=(0, 0, 1), fov=0.9, near=0.1, w=2560, h=1440, flag70=0):
        rec = block(0x100)
        put(rec, struct.pack("<16f", *r, 0, *u, 0, *fw, 0, *pos, 1))
        put(rec + 0x50, struct.pack("<3f", fov, near, 3000.0))
        put(rec + 0x5C, struct.pack("<2I", w, h))
        put(rec + 0x70, bytes([flag70]))
        put(f.ctx + 0x250, struct.pack("<Q", rec))
        return dict(pos=pos, r=r, u=u, f=fw, fov=fov, h=h)

    def set_label(t, show=1, chr=0, size=0, style=0, place=0, beat=True, finish=True):
        s = u32(0x400)
        if s % 2 == 0:
            setu(0x400, s + 1)                                   # odd while the rest is written
        put(L + 0x420, t.encode("latin-1")[:127].ljust(128, b"\0"))
        put(L + 0x408, struct.pack("<Q", chr))
        setu(0x410, size); setu(0x414, style); setu(0x418, place); setu(0x404, show)
        if finish:
            setu(0x400, u32(0x400) + 1)
        if beat:
            setu(0x40, k32.GetTickCount())

    def dot3(a, b):
        return sum(x * y for x, y in zip(a, b))

    def project(v, cam):
        d = [v[i] - cam["pos"][i] for i in range(3)]
        z = dot3(d, cam["f"])
        k = cam["h"] / 2 / (z * math.tan(cam["fov"] / 2))
        return dot3(d, cam["r"]) * k, dot3(d, cam["u"]) * k, z

    BLACK = (0.0, 0.0, 0.0, 1.0)
    TXT = "Move 9 - Hop away and lunge"
    n, width, left, right, low, high = font_info(TXT)
    cap = 1440 * 19 / 1000
    unit = cap / 21
    lf = Fake()
    lib.ViewSelfTest(lf.base)
    lib.ViewControl(OFF, 1)
    head = lf.body(lf.shape(0, 0.3), pos=(10, 2.0, 2))
    chest = lf.body(lf.shape(4, 0.25, (0, -0.4, 0), (0, 0.4, 0)), pos=(10, 1.2, 2))
    boss = lf.character(VT_CHARACTER, (10, 0, 2), [])
    lf.set_hit_model(boss, 0x1B8, {0: chest, 1: head})
    cam = set_camera(lf, (10, 2.0, -4))
    setu(0x404, 0)
    check("label: nothing drawn while it is not asked for", frame(lf) == [], len(frame(lf)))
    set_label(TXT, chr=boss)
    vs = frame(lf)
    check("label: drawn with the hitboxes off, 7 lines a stroke (4 black, 3 white)", len(vs) == 2 * n * 7, (len(vs), 2 * n * 7))
    black, white = vs[:2 * n * 4], vs[2 * n * 4:]
    if os.environ.get("DS2PT_LABEL_PREVIEW"):
        # for tools\label_preview.py: the drawn lines as screen pixels (x right, y up from the centre) and their colour
        with open(os.environ["DS2PT_LABEL_PREVIEW"], "w") as fh:
            fh.write(repr(dict(head=project((10, 2.3, 2), cam)[:2], lines=[(*project(v, cam)[:2], v[4:]) for v in vs])))
    check("label: every black line first, then the white", is_colour(black, BLACK) and is_colour(white, WHITE))
    pw = [project(v, cam) for v in white]
    pb = [project(v, cam) for v in black]
    head_sy = project((10, 2.3, 2), cam)[1]
    base_sy = head_sy + 14
    check("label: flat to the screen (every white point at the boss's depth, 6 m)", all(abs(p[2] - 6.0) < 1e-3 for p in pw), max(abs(p[2] - 6) for p in pw))
    check("label: black edge a hair further back (0.3 % of the depth)", all(abs(p[2] - 6.018) < 1e-3 for p in pb), max(abs(p[2] - 6.018) for p in pb))
    top_sy, bot_sy = max(p[1] for p in pw), min(p[1] for p in pw)
    check("label: capitals 27.4 px tall at 1440 (19 per mille), baseline 14 px above the head's top",
          abs(top_sy - (base_sy + high * unit + 1)) < 0.6 and abs(bot_sy - (base_sy + low * unit - 1)) < 0.6,
          (round(top_sy, 2), round(base_sy + high * unit + 1, 2), round(bot_sy, 2), round(base_sy + low * unit - 1, 2)))
    lx, rx = min(p[0] for p in pw), max(p[0] for p in pw)
    check("label: centred over the head, reading left to right", abs(lx - (left * unit - width * unit / 2)) < 1.6 and abs(rx - (right * unit - width * unit / 2)) < 1.6,
          (round(lx, 1), round(left * unit - width * unit / 2, 1), round(rx, 1), round(right * unit - width * unit / 2, 1)))
    first_m = [project(v, cam) for v in white[:6]]             # the first strokes belong to 'M', at the left
    check("label: the text starts at the left ('M' strokes have the smallest x)", max(p[0] for p in first_m) < lx + 20 * unit, [round(p[0], 1) for p in first_m])
    check("label: black edge reaches 2-3 px past the white", min(p[0] for p in pb) < lx - 1.5 and max(p[1] for p in pb) > top_sy + 1.5,
          (round(min(p[0] for p in pb) - lx, 2), round(max(p[1] for p in pb) - top_sy, 2)))
    lib.ViewPump()
    check("label: state shows drawn, frames counted, 95 KB, style 0", (u32(0x280), u32(0x288), u32(0x28C)) == (1, 95, 0) and u32(0x284) >= 1,
          (u32(0x280), u32(0x284), u32(0x288), u32(0x28C)))
    check("label: camera and first plan logged", "label camera: record" in text() and "label first plan" in text() and "label text: \"Move 9 - Hop away and lunge\"" in text())
    straight = sorted((round(p[0], 3), round(p[1], 3)) for p in pw)
    # the same boss and distance, camera turned to look along +x: the picture on screen must not change
    cam2 = set_camera(lf, (4, 2.0, 2), r=(0, 0, -1), u=(0, 1, 0), fw=(1, 0, 0))
    turned = sorted((round(p[0], 3), round(p[1], 3)) for p in (project(v, cam2) for v in frame(lf)[2 * n * 4:]))
    check("label: camera turned 90 degrees, same picture on screen (it follows the camera's axes)",
          len(turned) == len(straight) and all(abs(a[0] - b[0]) < 0.01 and abs(a[1] - b[1]) < 0.01 for a, b in zip(straight, turned)))
    # further away: still 27.4 px (the size is held in pixels)
    cam_far = set_camera(lf, (10, 2.0, -24))
    pf = [project(v, cam_far) for v in frame(lf)[2 * n * 4:]]
    check("label: 26 m away, the capitals are still 27.4 px", abs((max(p[1] for p in pf) - min(p[1] for p in pf)) - (top_sy - bot_sy)) < 0.05,
          (round(max(p[1] for p in pf) - min(p[1] for p in pf), 2), round(top_sy - bot_sy, 2)))
    cam = set_camera(lf, (10, 2.0, -4))
    # top of the screen
    set_label(TXT, chr=boss, place=1)
    pt = [project(v, cam) for v in frame(lf)[2 * n * 4:]]
    check("label: place 1 = top of the screen, capitals' top 7 % below it, 0.6 m ahead",
          abs(max(p[1] for p in pt) - (720 - 0.07 * 1440 + 1)) < 0.6 and all(abs(p[2] - 0.6) < 1e-4 for p in pt) and abs(sum(p[0] for p in pt) / len(pt)) < 40,
          (round(max(p[1] for p in pt), 2), round(720 - 0.07 * 1440 + 1, 2)))
    # styles and size
    set_label(TXT, chr=boss, style=1)
    vs = frame(lf)
    check("label: style 1 = white thick only (3 lines a stroke)", len(vs) == 2 * n * 3 and is_colour(vs, WHITE), len(vs))
    set_label(TXT, chr=boss, style=2)
    vs = frame(lf)
    check("label: style 2 = white thin (1 line a stroke)", len(vs) == 2 * n and is_colour(vs, WHITE), len(vs))
    set_label(TXT, chr=boss, style=2, size=38)
    p2 = [project(v, cam) for v in frame(lf)]
    check("label: size 38 per mille = capitals 54.7 px", abs(max(p[1] for p in p2) - (base_sy + high * 1440 * 38 / 1000 / 21)) < 0.3,
          (round(max(p[1] for p in p2), 2), round(base_sy + high * 1440 * 38 / 1000 / 21, 2)))
    # half-written text: the last whole one is kept
    set_label(TXT, chr=boss)
    frame(lf)
    set_label("Move 13 - Beam Attack", chr=boss, finish=False)
    vs = frame(lf)
    check("label: text being written (sequence odd): the last whole text is drawn", len(vs) == 2 * n * 7, len(vs))
    setu(0x400, u32(0x400) + 1)
    n2 = font_info("Move 13 - Beam Attack")[0]
    vs = frame(lf)
    check("label: written: the new text", len(vs) == 2 * n2 * 7, (len(vs), 2 * n2 * 7))
    set_label("Move \xe9", chr=boss)
    check("label: a byte outside ASCII is drawn as '?'", len(frame(lf)) == 2 * font_info("Move ?")[0] * 7)
    # too long for the label's share: steps down to white thick
    long_text = ("Overhead chop with low arm sweep and a spin " * 3)[:127]
    nl = font_info(long_text)[0]
    set_label(long_text, chr=boss)
    vs = frame(lf)
    lib.ViewPump()
    check("label: too big for 12,288 vertices at style 0: drawn thick instead, shown and logged",
          len(vs) == 2 * nl * 3 and 2 * nl * 7 > 12288 >= 2 * nl * 3 and u32(0x28C) == 1 and "drawn in style 1 instead of 0" in text(), (len(vs), nl, u32(0x28C)))
    # with the hitboxes on: label first, then the shapes
    set_label(TXT, chr=boss)
    lf.set_hitboxes([lf.bullet(VT_PHANTOM, (12, 2, -5), (0, 0, 0, 1), lf.body(lf.shape(0, 0.5)), 0xF0)])
    lib.ViewControl(HIT, 1)
    vs = frame(lf)
    check("label + hitboxes: label first, then the sphere", len(vs) == 2 * n * 7 + 96 and is_colour(vs[:2 * n * 4], BLACK) and is_colour(vs[-96:], YELLOW), len(vs))
    lib.ViewControl(OFF, 1)
    # the window goes quiet: no label left frozen on screen
    setu(0x40, k32.GetTickCount() - 5000)
    vs = frame(lf)
    lib.ViewPump()
    check("label: window heartbeat stale: nothing drawn, status off", vs == [] and u32(0x280) == 0, (len(vs), u32(0x280)))
    set_label(TXT, chr=boss, show=0)
    check("label: hidden: nothing drawn", frame(lf) == [])
    # refusals
    set_label(TXT, chr=boss)
    put(lf.ctx + 0x250, struct.pack("<Q", 0))
    vs = frame(lf); lib.ViewPump()
    check("label: no camera record: nothing drawn, status 2, logged", vs == [] and u32(0x280) == 2 and "camera refused: no camera record" in text(), (len(vs), u32(0x280)))
    set_camera(lf, (10, 2.0, -4), r=(2, 0, 0))
    vs = frame(lf); lib.ViewPump()
    check("label: camera axes not unit length: refused", vs == [] and u32(0x280) == 2 and "not unit length" in text(), (len(vs), u32(0x280)))
    set_camera(lf, (10, 2.0, -4), flag70=1)
    check("label: camera on its other path (+70 set): refused", frame(lf) == [])
    cam = set_camera(lf, (10, 2.0, -4), r=(-1, 0, 0), fw=(0, 0, -1))
    vs = frame(lf); lib.ViewPump()
    check("label: boss behind the camera: nothing drawn, status 4", vs == [] and u32(0x280) == 4, (len(vs), u32(0x280)))
    cam = set_camera(lf, (10, 2.0, -4))
    put(boss + 0x168, struct.pack("<i", 0))
    vs = frame(lf); lib.ViewPump()
    check("label: boss dead: nothing drawn, status 3", vs == [] and u32(0x280) == 3, (len(vs), u32(0x280)))
    put(boss + 0x168, struct.pack("<i", 100))
    set_label(TXT, chr=0x7FF000001230)
    vs = frame(lf); lib.ViewPump()
    check("label: character pointer that is not a character: status 3", vs == [] and u32(0x280) == 3, (len(vs), u32(0x280)))
    set_label(TXT, chr=boss, place=1)
    check("label: place 1 needs no character", len(frame(lf)) == 2 * n * 7)
    set_label("", chr=boss)
    vs = frame(lf); lib.ViewPump()
    check("label: empty text: nothing drawn, status 6", vs == [] and u32(0x280) == 6, (len(vs), u32(0x280)))
    setu(0x404, 0)
    frame(lf); lib.ViewPump()
    check("label: switched off: status 0", u32(0x280) == 0, u32(0x280))

    # status codes for the window
    for name, kw, want in (("unexpected step entry: views only", dict(step_entry=0x1BF700), 2), ("other exe size", dict(size=IMAGE + 0x1000), 3)):
        lib.ViewSelfTest(Fake(**kw).base)
        check(f"status {want}: {name}", u32(0xC) == want, u32(0xC))
    taken = Fake()
    put(taken.base + SLOT, struct.pack("<Q", taken.base + 0x123450))
    lib.ViewSelfTest(taken.base)
    check("status 4: the draw slot holds something else", u32(0xC) == 4, u32(0xC))
    nogame = Fake(player=False)
    lib.ViewSelfTest(nogame.base)
    put(nogame.base + GMI, struct.pack("<Q", 0))
    lib.ViewControl(OFF, 1)
    before = text()
    lib.ViewDump(); nogame.call(1)
    check("dump on the title screen: says there is nothing to list", "no game manager (title screen or loading), nothing to list" in text()[len(before):], text()[len(before):])

    # ---- refusals: each on its own fake image (the DLL hooks the newest one) ----------------------------------------
    for name, kw, needle in (
        ("unknown context class", dict(context_vtable=VT_NULLCONTEXT), "not a class we know"),
        ("no player (title screen)", dict(player=False), "no player position"),
        ("no debug-draw object", dict(draw_object=False), "debug draw object is not there"),
    ):
        events.clear()
        g = Fake(**kw)
        lib.ViewSelfTest(g.base)
        lib.ViewControl(BOX, 1)
        for _ in range(10):
            g.call(1)
        check(f"{name}: nothing drawn, original reached", not events and g.this[0] == 10, (events, g.this[0]))
        check(f"{name}: logged, a few times only", 1 <= text().count(needle) <= 6, text().count(needle))

    print("\nlog:\n" + text())
    print(f"{len(fails)} failed" if fails else "all passed")
    sys.exit(1 if fails else 0)


main()

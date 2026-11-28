"""Offline test of dll\\probe (no game): load the DLL into this Python process and run its hook on a fake image.

    uv run --python 3.12 python tools\\probe_test.py

Checks: (1) loaded into a process that is not the game, it installs nothing; (2) on a fake image with the 1.0.3.0
size and the expected vtable slot, the slot is swapped, a call through the slot reaches the original function with
the same arguments, and the log names the pass, the thread and the context class; (3) a wrong slot value or image
size is refused; (4) the dinput8 export forwards to the system DLL.
"""
import ctypes
import os
import shutil
import struct
import sys
import tempfile
from ctypes import wintypes

HERE = os.path.dirname(os.path.abspath(__file__))
DLL = os.path.join(HERE, "..", "dll", "probe", "target", "x86_64-pc-windows-msvc", "release", "ds2pt_probe.dll")
IMAGE = 0x1D76000
SLOT, DRAW, CTX = 0x10DED80, 0x30CB60, 0x3F0

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.VirtualAlloc.restype = ctypes.c_void_p
k32.VirtualAlloc.argtypes = [ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD, wintypes.DWORD]

fails = []


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + (("  " + detail) if detail and not ok else ""))
    if not ok:
        fails.append(name)


def fake_image(size=IMAGE, slot_value=None):
    """an executable block shaped like the game image where the probe looks: PE size, the slot, a stub 'original'"""
    base = k32.VirtualAlloc(None, IMAGE, 0x3000, 0x40)                 # commit + reserve, RWX
    assert base, ctypes.get_last_error()
    ctypes.memmove(base + 0x3C, struct.pack("<I", 0x100), 4)           # e_lfanew
    ctypes.memmove(base + 0x100 + 0x50, struct.pack("<I", size), 4)    # SizeOfImage
    # original: add dword [rcx], 1 ; mov [rcx+8], rdx ; mov [rcx+16], r8 ; ret   (records that it ran, and its args)
    stub = bytes.fromhex("830101" "48895108" "4c894110" "c3")
    ctypes.memmove(base + DRAW, stub, len(stub))
    ctypes.memmove(base + SLOT, struct.pack("<Q", base + DRAW if slot_value is None else slot_value), 8)
    return base


def read_q(addr):
    return struct.unpack("<Q", ctypes.string_at(addr, 8))[0]


def main():
    if not os.path.exists(DLL):
        sys.exit("build first: cargo build --release --offline  (in dll\\probe)")
    work = tempfile.mkdtemp(prefix="ds2pt_probe_")
    dll = os.path.join(work, "ds2pt_probe.dll")
    shutil.copy(DLL, dll)
    log = os.path.join(work, "ds2pt_probe.log")
    lib = ctypes.WinDLL(dll)
    text = open(log).read() if os.path.exists(log) else ""
    check("log written next to the DLL", "ds2pt_probe 0.1 loaded" in text, text)
    check("another exe: no hook", "not SOTFS 1.0.3.0" in text and "hook in place" not in text, text)

    lib.ProbeSelfTest.argtypes = [ctypes.c_size_t]
    lib.ProbeSelfTest.restype = None

    # wrong size and wrong slot are refused, the slot untouched
    b = fake_image(size=IMAGE + 0x1000)
    lib.ProbeSelfTest(b)
    check("other image size: slot untouched", read_q(b + SLOT) == b + DRAW)
    b = fake_image(slot_value=0x1234)
    lib.ProbeSelfTest(b)
    check("unexpected slot value: slot untouched", read_q(b + SLOT) == 0x1234)
    text = open(log).read()
    check("unexpected slot value: logged", "expected exe+30CB60: no hook" in text, text)

    # the real shape
    base = fake_image()
    lib.ProbeSelfTest(base)
    hook = read_q(base + SLOT)
    check("slot swapped", hook != base + DRAW and hook != 0)
    this = (ctypes.c_uint64 * 4)()
    ctx_vt = base + 0x11DA738                                          # DrawContext's vtable RVA, for the log line
    ctx = (ctypes.c_uint64 * 2)(ctx_vt, 0)
    info = (ctypes.c_uint8 * 0x400)()
    ctypes.memmove(ctypes.addressof(info) + CTX, struct.pack("<Q", ctypes.addressof(ctx)), 8)
    fn = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(hook)
    passes = [0, 1, 2, 3, 1, 1, 9]
    cells = []
    for p in passes:
        cell = ctypes.c_uint64(p)
        cells.append(cell)
        fn(ctypes.addressof(this), ctypes.addressof(info), ctypes.addressof(cell))
    check("original reached once per call", this[0] == len(passes), str(this[0]))
    check("original got the same arguments", this[1] == ctypes.addressof(info) and this[2] == ctypes.addressof(cells[-1]))
    for i in range(600 - len(passes)):
        fn(ctypes.addressof(this), ctypes.addressof(info), ctypes.addressof(cells[1]))
    text = open(log).read()
    check("hook logged as in place", "hook in place" in text, text)
    for p in (0, 1, 2, 3, 9):
        check(f"first call of pass {p} logged", f"first call for pass {p} " in text, text)
    check("context class logged", "context vtable exe+11DA738" in text, text)
    check("600-call summary", "600 calls" in text and "per pass 0-6, other: 1 596 1 1 0 0 0 1" in text, text)
    check("original still reached after 600 calls", this[0] == 600, str(this[0]))

    # dinput8 shape: forwards to the system DLL, which hands back a real IDirectInput8W
    lib.DirectInput8Create.restype = ctypes.c_int32
    lib.DirectInput8Create.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    iid = struct.pack("<IHH8B", 0xBF798031, 0x483A, 0x4DA2, 0xAA, 0x99, 0x5D, 0x64, 0xED, 0x36, 0x97, 0x00)  # IID_IDirectInput8W
    out = ctypes.c_void_p(0)
    k32.GetModuleHandleW.restype = ctypes.c_void_p
    hr = lib.DirectInput8Create(k32.GetModuleHandleW(None), 0x800, iid, ctypes.byref(out), None)
    text = open(log).read()
    check("DirectInput8Create forwards", "system dinput8.dll at " in text and "DirectInput8Create at 0\n" not in text.replace("\r", ""), text)
    check("the system DLL returned an interface", hr == 0 and bool(out.value), hex(hr & 0xFFFFFFFF))

    print("\nlog:\n" + text)
    print(f"{len(fails)} failed" if fails else "all passed")
    sys.exit(1 if fails else 0)


main()

r"""Load one of our DLLs into the running game (tests L1 and D1 in DLL-PLAN.md).

    uv run --python 3.12 python tools\probe_inject.py                 the probe (passive: counts draw calls)
    uv run --python 3.12 python tools\probe_inject.py view            the view DLL (F11 = hitboxes / hurtboxes, Shift + F11 = layer)
    uv run --python 3.12 python tools\probe_inject.py [view] log      print that DLL's log
    uv run --python 3.12 python tools\probe_inject.py [view] selftest inject into a throwaway Python process instead

Refuses unless the game is SOTFS 1.0.3.0 and offline (the same rule as pcmem.py: Steam's offline setting and no
outside connection of the game). The DLL is copied to dll\run first, so its log is dll\run\<name>.log.
There is no unload: the DLL stays until the game closes. Load one of the two, not both (they use the same hook).
"""
import ctypes
import os
import shutil
import subprocess
import sys
import time
from ctypes import wintypes

HERE = os.path.dirname(os.path.abspath(__file__))
WHICH = "view" if sys.argv[1:2] == ["view"] else "probe"
if WHICH == "view":
    del sys.argv[1]
NAME = f"ds2pt_{WHICH}"
BUILT = os.path.join(HERE, "..", "dll", WHICH, "target", "x86_64-pc-windows-msvc", "release", NAME + ".dll")
RUN = os.path.abspath(os.path.join(HERE, "..", "dll", "run"))
if "selftest" in sys.argv[1:]:
    RUN = os.path.join(RUN, "selftest")     # its own folder: never touch the DLL / log of a running game (11 Nov slip)
DLL = os.path.join(RUN, NAME + ".dll")
LOG = os.path.join(RUN, NAME + ".log")
OTHER = "ds2pt_probe.dll" if WHICH == "view" else "ds2pt_view.dll"

sys.path.insert(0, r"E:\DS2\Research\DS2 Scholar PC\tools")
import pcmem  # noqa: E402  (find_process, module list, the offline rule)

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.OpenProcess.restype = wintypes.HANDLE
k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
k32.VirtualAllocEx.restype = ctypes.c_void_p
k32.VirtualAllocEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD, wintypes.DWORD]
k32.VirtualFreeEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD]
k32.WriteProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k32.GetModuleHandleW.restype = ctypes.c_void_p
k32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
k32.GetProcAddress.restype = ctypes.c_void_p
k32.GetProcAddress.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
k32.CreateRemoteThread.restype = wintypes.HANDLE
k32.CreateRemoteThread.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p,
                                   wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
k32.GetExitCodeThread.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
k32.CloseHandle.argtypes = [wintypes.HANDLE]

RIGHTS = 0x0002 | 0x0008 | 0x0010 | 0x0020 | 0x0400    # create thread, vm operation, vm read, vm write, query information


def loaded(pid, name=None):
    name = name or NAME + ".dll"
    try:
        pcmem.module(pid, name)
        return True
    except SystemExit:
        return False


def inject(pid):
    """LoadLibraryW(DLL) on a new thread in the process; True when the module is there afterwards"""
    if not os.path.exists(BUILT):
        raise SystemExit(f"build first: cargo build --release --offline  (in dll/{WHICH})")
    os.makedirs(RUN, exist_ok=True)
    shutil.copy(BUILT, DLL)
    h = k32.OpenProcess(RIGHTS, False, pid)
    if not h:
        raise SystemExit(f"OpenProcess failed ({ctypes.get_last_error()})")
    try:
        path = (DLL + "\0").encode("utf-16le")
        mem = k32.VirtualAllocEx(h, None, len(path), 0x3000, 0x04)
        if not mem:
            raise SystemExit(f"VirtualAllocEx failed ({ctypes.get_last_error()})")
        n = ctypes.c_size_t(0)
        if not k32.WriteProcessMemory(h, mem, path, len(path), ctypes.byref(n)):
            raise SystemExit(f"WriteProcessMemory failed ({ctypes.get_last_error()})")
        # kernel32 sits at the same address in every process of this boot
        load = k32.GetProcAddress(k32.GetModuleHandleW("kernel32.dll"), b"LoadLibraryW")
        tid = wintypes.DWORD(0)
        th = k32.CreateRemoteThread(h, None, 0, load, mem, 0, ctypes.byref(tid))
        if not th:
            raise SystemExit(f"CreateRemoteThread failed ({ctypes.get_last_error()})")
        k32.WaitForSingleObject(th, 10000)
        code = wintypes.DWORD(0)
        k32.GetExitCodeThread(th, ctypes.byref(code))
        k32.CloseHandle(th)
        k32.VirtualFreeEx(h, mem, 0, 0x8000)
        return code.value != 0 and loaded(pid)
    finally:
        k32.CloseHandle(h)


def show_log():
    print(open(LOG).read() if os.path.exists(LOG) else f"no log yet at {LOG}")


def main(a):
    if a[:1] == ["log"]:
        return show_log()
    if a[:1] == ["selftest"]:
        if os.path.exists(LOG):
            os.remove(LOG)
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(20)"])
        try:
            time.sleep(1.0)
            ok = inject(child.pid)
            time.sleep(0.3)
            text = open(LOG).read() if os.path.exists(LOG) else ""
            print(text)
            good = ok and "loaded at" in text and "not SOTFS 1.0.3.0" in text and "hook in place" not in text
            print(f"selftest PASS: injected, {NAME} saw a foreign exe and did nothing" if good else "selftest FAIL")
            sys.exit(0 if good else 1)
        finally:
            child.kill()
    pid = pcmem.find_process()
    if not pid:
        raise SystemExit("DarkSoulsII.exe is not running")
    g = pcmem.Game(write=True)                      # raises unless offline and 1.0.3.0
    print(f"game pid {pid}, base {g.base:#x}, image {g.size:#x}: offline rule holds")
    if loaded(pid):
        print(f"{NAME} is already loaded in this game process; its log:")
        return show_log()
    if loaded(pid, OTHER):
        raise SystemExit(f"{OTHER} is loaded in this game process and uses the same hook: restart the game first")
    if os.path.exists(LOG):
        os.remove(LOG)
    ok = inject(pid)
    time.sleep(0.5)
    print("injected" if ok else "LoadLibrary did not report the module: see the log")
    show_log()
    if WHICH == "view":
        print("\nIn the game: F11 = attack hitboxes -> + player hurtbox -> + all hurtboxes -> off; Shift + F11 = drawn / contact layer; Ctrl + F11 = next draw pass; F1 = pause, F2 = one frame on, F3 = slow motion 50 / 25 / 12 % (also Pause / Page Down / Page Up); F10 = write this frame's shapes and gaps to the log. Then:  tools/probe_inject.py view log")
        print("The window (app\\DS2PracticeTool.exe) finds a DLL loaded this way and connects to it by itself.")
    else:
        print("\nPlay for a minute (title screen, load a save, open a menu), then:  tools/probe_inject.py log")


main(sys.argv[1:])

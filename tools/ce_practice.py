"""ce_practice.py - builds the DS2 Practice Table, a Cheat Engine table for Dark Souls II: Scholar of the First Sin
(Steam PC 1.0.3.0), from the Lua in table\\ (CE-TABLE-PLAN.md; M1 foundations, M2 quick wins).

Layout of the table (cheat-table\\DS2PracticeTable.CT): one master entry "DS2 Practice Table" holding the shared Lua
(table\\core.lua + diagnostics.lua + features.lua + the enemy names, global DS2PT). Ticking it checks the game, its
version and the offline rule; everything else sits under it, only shows while it is ticked and is switched off with
it: Messages, Player, Positions, Target (actions + live Values read through the symbols ds2pt_target /
ds2pt_target_ai), All enemies, Tools. Every entry with code is an Auto Assembler script with {$lua} that calls
DS2PT.entryOn / entryOff with its key, so nothing runs until a box is ticked (by hand or by its hotkey) and Cheat
Engine never asks to run a table-wide script when the table is opened.

  ce_practice.py build    write the table
  ce_practice.py check    the addresses (RVAs) recomputed from DarkSoulsII.exe == the ones built in; the table's XML,
                          hotkeys and every Lua section compile (needs lupa)
  ce_practice.py test     the table's Lua run offline under lupa on a fake game (CE's functions stubbed)
  ce_practice.py rva [exe]  print the addresses found in the exe
Run with lupa: uv run --no-project --python 3.12 --with lupa python -I tools\\ce_practice.py test"""
import json, math, os, re, shutil, struct, sys, tempfile, time
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "cheat-table", "DS2PracticeTable.CT")
LUA_DIR = os.path.join(ROOT, "table")
LUA_FILES = ("core.lua", "diagnostics.lua", "features.lua")
NAMES_JSON = os.path.join(ROOT, "enemy-names.json")   # community enemy-defences sheet + Boss Arena; licence check before release
EXE = r"E:\SteamLibrary\steamapps\common\Dark Souls II Scholar of the First Sin\Game\DarkSoulsII.exe"
VERSION = "0.2.4-dev"

# DarkSoulsII.exe 1.0.3.0 (image size 0x1D76000), checked against the exe by "check" (10 Nov 2026)
RVA = dict(gmi=0x16148F0, text=0x1000, text_size=0x10A4A00, hook=0x42783A,
           vt=dict(GameManagerImp=0x10C4C68, PlayerCtrl=0x10E4BB8, CharacterCtrl=0x10DF218, ChrAi=0x10EDB78))
# from "cmp dword [rdi+35C], 3E" (attack 62 = pick from a list) to "cmp eax, 6"; the site is +0x27 (RepeatHook.cs)
HOOK_PATTERN = ("83 BF 5C 03 00 00 3E 75 ?? 48 8D 8F C8 02 00 00 E8 ?? ?? ?? ?? 48 8D 8F C8 02 00 00 89 87 5C 03 00 00 "
                "E8 ?? ?? ?? ?? 8B 8F 5C 03 00 00 41 B0 01 8D 41 CE 83 F8 06")
GMI_PATTERN = "48 8B 05 ?? ?? ?? ?? 48 8B 58 38 48 85 DB 74 ?? F6"

MASTER = "DS2 Practice Table"
MASTER_IDLE = MASTER + f" {VERSION} (tick to start: game at the title screen or in game, Steam in Offline Mode)"

# ------------------------------------------------------------------------------------------------- the table tree
# hotkeys = the app's defaults (numpad, Num Lock on); Windows virtual-key codes
KEYS = {"Num 0": 0x60, "Num 1": 0x61, "Num 2": 0x62, "Num 3": 0x63, "Num 4": 0x64, "Num 5": 0x65, "Num 6": 0x66,
        "Num 7": 0x67, "Num 8": 0x68, "Num 9": 0x69, "Num *": 0x6A, "Num +": 0x6B, "Num -": 0x6D, "Num .": 0x6E,
        "Num /": 0x6F}
ID_MESSAGES, ID_TARGET = 1, 40


def H(i, desc, children=(), hide=False):
    return dict(kind="header", id=i, desc=desc, children=list(children), hide=hide)


def A(i, key, desc, hotkey=None):
    return dict(kind="script", id=i, key=key, desc=desc + (f"  [{hotkey}]" if hotkey else ""), hotkey=hotkey)


def R(i, desc, addr, vt="4 Bytes"):
    return dict(kind="record", id=i, desc=desc, addr=addr, vt=vt)


T = "ds2pt_target"
TREE = [
    H(ID_MESSAGES, "Messages: none yet"),
    H(10, "Player", [
        A(11, "playerNoDeath", "Can't die (HP stops at 1, you still take hits)", "Num /"),
        A(12, "playerFullHp", "Full HP", "Num 1"),
        A(13, "playerOneHp", "1 HP"),
        A(15, "playerRedTearstone", "Red Tearstone range (HP to 29 % of max)"),
        A(14, "playerDie", "Die"),
    ]),
    H(20, "Positions", [
        A(21, "save1", "Save position 1", "Num 7"), A(22, "load1", "Restore position 1", "Num 9"),
        A(23, "save2", "Save position 2"), A(24, "load2", "Restore position 2"),
        A(25, "save3", "Save position 3"), A(26, "load3", "Restore position 3"),
        A(27, "nudge_forward", "Nudge forward 1 m", "Num 8"), A(28, "nudge_back", "Nudge back 1 m", "Num 2"),
        A(29, "nudge_left", "Nudge left 1 m", "Num 4"), A(30, "nudge_right", "Nudge right 1 m", "Num 6"),
        A(31, "nudge_up", "Nudge up 1 m", "Num +"), A(32, "nudge_down", "Nudge down 1 m", "Num -"),
        A(38, "undoMove", "Undo last move (nudge, restore or spot; up to 30 back)", "Num 5"),
        A(33, "saveSpot", "Save a named spot..."), A(34, "goSpot", "Go to a named spot..."),
        A(35, "deleteSpot", "Delete a named spot..."),
        A(36, "flipForward", "Nudge setting: flip forward / back (tick if Num 8 moves you backwards)"),
        A(37, "flipRight", "Nudge setting: flip left / right (tick if Num 4 moves you right)"),
        A(39, "noFallCatch", "Nudge setting: don't catch falls (off: a drop of over 5 m within 5 s of a move puts you back)"),
    ]),
    H(ID_TARGET, "Target", [
        A(41, "targetKill", "Kill", "Num 0"),
        A(42, "targetOneHp", "1 HP", "Num 3"),
        A(43, "targetFullHp", "Full HP"),
        A(44, "targetFreeze", "Freeze HP (again: unfreeze)", "Num *"),
        A(45, "targetNoDeath", "Can't die (again: can die)"),
        A(46, "enemySearch", "Find enemies in the background (for 'last hit'; reads game memory every 5 s; off = lock-on only)"),
        H(100, "Values (tick to show; live, read from the target)", [
            R(101, "HP", f"{T}+168"), R(102, "Min HP (floor)", f"{T}+16C"), R(103, "Max HP", f"{T}+170"),
            R(104, "Poise", f"{T}+218", "Float"), R(105, "Poise max", f"{T}+220", "Float"),
            R(106, "Stamina", f"{T}+1AC", "Float"), R(107, "Stamina max", f"{T}+1B4", "Float"),
            R(108, "Posture (community name)", f"{T}+1B8", "Float"), R(109, "Posture max", f"{T}+1C0", "Float"),
            R(110, "Last attack id (animation object +50)", f"{T}_net+50"),
            R(115, "Last attack 50-56 (animation object +54; add 50)", f"{T}_net+54"), R(111, "EnemyParam id", f"{T}+28"),
            R(112, "Position X", f"{T}+90", "Float"), R(113, "Position Y (up)", f"{T}+94", "Float"),
            R(114, "Position Z", f"{T}+98", "Float"),
            H(120, "Build-ups (tick to show)", [
                R(121, "Poison", f"{T}+1C4", "Float"), R(122, "Poison max", f"{T}+1CC", "Float"),
                R(123, "Bleed", f"{T}+1D0", "Float"), R(124, "Bleed max", f"{T}+1D8", "Float"),
                R(125, "Curse", f"{T}+1E8", "Float"), R(126, "Curse max", f"{T}+1F0", "Float"),
                R(127, "Toxic", f"{T}+200", "Float"), R(128, "Toxic max", f"{T}+208", "Float"),
                R(129, "Petrify", f"{T}+20C", "Float"), R(130, "Petrify max", f"{T}+214", "Float"),
            ], hide=True),
        ], hide=True),
    ]),
    H(70, "All enemies", [A(71, "enemiesNoDeath", "Can't die (HP stops at 1)", "Num .")]),
    H(80, "Tools", [
        A(81, "speech", "Spoken feedback (says what each key did; off = a beep when something is not done)"),
        A(82, "diagnostics", "Write diagnostics (a text file of what the table finds; lock on to an enemy first)"),
        A(83, "folder", "Open the table's folder (change log, positions, diagnostics)"),
    ]),
]


def walk(nodes):
    for n in nodes:
        yield n
        yield from walk(n.get("children", []))


# ------------------------------------------------------------------------------------------------------ build
def lua_str(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "") + '"'


def names_lua():
    try:
        names = json.load(open(NAMES_JSON, encoding="utf-8"))
    except OSError:
        return "DS2PT.NAMES = {}\n"
    rows = [f"  [{int(k)}] = {lua_str(v)}," for k, v in sorted(names.items(), key=lambda kv: int(kv[0]))]
    return ("-- enemy names by EnemyParam id (enemy-names.json: community enemy-defences sheet + Boss Arena boss list)\n"
            "DS2PT.NAMES = {\n" + "\n".join(rows) + "\n}\n")


def core_lua():
    src = "\n".join(open(os.path.join(LUA_DIR, f), encoding="utf-8").read() for f in LUA_FILES) + "\n" + names_lua()
    subs = {"@VERSION@": VERSION, "@DATE@": time.strftime("%Y-%m-%d"), "@RVA_GMI@": hex(RVA["gmi"]),
            "@RVA_TEXT@": hex(RVA["text"]), "@TEXT_SIZE@": hex(RVA["text_size"]), "@RVA_HOOK@": hex(RVA["hook"]),
            "@HOOK_PATTERN@": HOOK_PATTERN, "@ID_MESSAGES@": str(ID_MESSAGES), "@ID_TARGET@": str(ID_TARGET)}
    for k, v in RVA["vt"].items(): subs[f"@VT_{k}@"] = hex(v)
    for k, v in subs.items(): src = src.replace(k, v)
    left = re.findall(r"@[A-Z_a-z]+@", src)
    if left: raise SystemExit(f"placeholders left in the Lua: {sorted(set(left))}")
    if re.search(r"\[(ENABLE|DISABLE)\]", src, re.I):    # would split the Auto Assembler script in the wrong place
        raise SystemExit("the Lua contains a section marker ([ENABLE] / [DISABLE]), even in a comment: reword it")
    return src


def master_script():
    return ("{$lua}\nif syntaxcheck then return end\n[ENABLE]\n" + core_lua() + f"""
-- ---------------------------------------------------------------------------------------------- the entry ticked
local ok, done, why = pcall(DS2PT.start, memrec)
if not (ok and done) then
  local msg = ok and why or tostring(done)
  DS2PT.stop()
  memrec.Description = "{MASTER_IDLE}  [NOT on: " .. msg .. "]"
  error("DS2 Practice Table: " .. msg, 0)
end

[DISABLE]
if DS2PT and DS2PT.stop then DS2PT.stop() end
memrec.Description = "{MASTER_IDLE}" .. ((DS2PT and DS2PT.stopReason) and ("  [switched off: " .. DS2PT.stopReason .. "]") or "")
""")


def child_script(key, desc):
    if '"' in desc or "\\" in desc: raise SystemExit(f"{key}: description needs escaping: {desc!r}")
    return f"""{{$lua}}
if syntaxcheck then return end
[ENABLE]
-- {MASTER}: {desc}. Built by tools\\ce_practice.py on {time.strftime("%Y-%m-%d")}; the code is in the master entry.
if DS2PT and DS2PT.on and DS2PT.entryOn then
  DS2PT.entryOn(memrec, "{key}", "{desc}")
else
  local m = memrec                             -- Cheat Engine sets memrec only while this script runs
  m.Description = "{desc}  [tick '{MASTER}' first]"
  beep()
  createTimer(100, function() m.Active = false end)
end

[DISABLE]
if DS2PT and DS2PT.entryOff then DS2PT.entryOff(memrec, "{key}", "{desc}") end
"""


def _xml(n, indent):
    p = " " * indent
    s = f"{p}<CheatEntry>\n{p}  <ID>{n['id']}</ID>\n{p}  <Description>\"{escape(n['desc'])}\"</Description>\n"
    if n["kind"] == "master":
        s += f'{p}  <Options moHideChildren="1" moDeactivateChildrenAsWell="1"/>\n'
    elif n["kind"] == "header" and n.get("hide"):
        s += f'{p}  <Options moHideChildren="1"/>\n'
    if n["kind"] == "header":
        s += f"{p}  <GroupHeader>1</GroupHeader>\n"
    elif n["kind"] == "record":
        if n["vt"] == "4 Bytes": s += f"{p}  <ShowAsSigned>1</ShowAsSigned>\n"
        s += f"{p}  <VariableType>{n['vt']}</VariableType>\n{p}  <Address>{n['addr']}</Address>\n"
    else:
        script = master_script() if n["kind"] == "master" else child_script(n["key"], n["desc"])
        s += (f"{p}  <VariableType>Auto Assembler Script</VariableType>\n"
              f"{p}  <AssemblerScript>{escape(script)}</AssemblerScript>\n")
        if n.get("hotkey"):
            s += (f"{p}  <Hotkeys>\n{p}    <Hotkey>\n{p}      <Action>Toggle Activation</Action>\n{p}      <Keys>\n"
                  f"{p}        <Key>{KEYS[n['hotkey']]}</Key>\n{p}      </Keys>\n{p}      <ID>0</ID>\n{p}    </Hotkey>\n"
                  f"{p}  </Hotkeys>\n")
    if n.get("children"):
        s += f"{p}  <CheatEntries>\n" + "".join(_xml(c, indent + 4) for c in n["children"]) + f"{p}  </CheatEntries>\n"
    return s + f"{p}</CheatEntry>\n"


def table_xml():
    ids = [n["id"] for n in walk(TREE)] + [0]
    if len(ids) != len(set(ids)): raise SystemExit(f"duplicate entry ids: {sorted(i for i in ids if ids.count(i) > 1)}")
    master = dict(kind="master", id=0, desc=MASTER_IDLE, children=TREE)
    return ('<?xml version="1.0" encoding="utf-8"?>\n<CheatTable CheatEngineTableVersion="45">\n  <CheatEntries>\n'
            + _xml(master, 4) + "  </CheatEntries>\n</CheatTable>\n")


def build():
    xml = table_xml()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, "w", encoding="utf-8", newline="\r\n").write(xml)
    n = list(walk(TREE))
    print(f"wrote {OUT}: {MASTER} {VERSION}; {sum(x['kind'] == 'script' for x in n)} entries with code, "
          f"{sum(x['kind'] == 'record' for x in n)} value rows, {sum(1 for x in n if x.get('hotkey'))} hotkeys")


def table_entries(path=None):
    """every entry of the built table: id, desc, parent, script / header / record fields, hotkeys, options"""
    out = []
    def go(container, parent):
        for ce in container.findall("CheatEntry"):
            opt = ce.find("Options")
            d = dict(id=int(ce.findtext("ID")), desc=ce.findtext("Description").strip('"'), parent=parent,
                     script=ce.findtext("AssemblerScript"), header=ce.findtext("GroupHeader") == "1",
                     vt=ce.findtext("VariableType"), addr=ce.findtext("Address"),
                     options=dict(opt.attrib) if opt is not None else {},
                     hotkeys=[(hk.findtext("Action"), [int(k.text) for k in hk.find("Keys")])
                              for hk in ce.findall("Hotkeys/Hotkey")])
            m = re.search(r'entryOn\(memrec, "([^"]+)"', d["script"] or "")
            d["key"] = m.group(1) if m else None
            out.append(d)
            kids = ce.find("CheatEntries")
            if kids is not None: go(kids, d["id"])
    go(ET.parse(path or OUT).getroot().find("CheatEntries"), None)
    return out


def sections(script):
    head, rest = script.split("[ENABLE]", 1); enable, disable = rest.split("[DISABLE]", 1)
    assert head.strip().splitlines() == ["{$lua}", "if syntaxcheck then return end"], head
    return enable, disable


# ------------------------------------------------------------------------------------------------------- RVAs
def rvas_from_exe(path=EXE):
    d = open(path, "rb").read()
    pe = struct.unpack_from("<I", d, 0x3C)[0]
    nsec, opt = struct.unpack_from("<H", d, pe + 6)[0], struct.unpack_from("<H", d, pe + 20)[0]
    image_base = struct.unpack_from("<Q", d, pe + 24 + 24)[0]
    size = struct.unpack_from("<I", d, pe + 24 + 56)[0]
    img = bytearray(size); secs = {}
    for i in range(nsec):
        o = pe + 24 + opt + 40 * i
        name = d[o:o + 8].rstrip(b"\0").decode()
        vsize, va, rsize, raw = struct.unpack_from("<IIII", d, o + 8)
        img[va:va + min(vsize, rsize)] = d[raw:raw + min(vsize, rsize)]
        secs.setdefault(name, (va, vsize))                       # the first .text = the game's code
    ra, rs = secs[".rdata"]

    def find_all(needle, lo, hi, align=1):
        k = img.find(needle, lo, hi)
        while k >= 0:
            if k % align == 0: yield k
            k = img.find(needle, k + 1, hi)

    def vtable(cls):
        da, ds = secs[".data"]
        k = img.find(f".?AV{cls}@@\0".encode(), da, da + ds)
        if k < 0: return None
        td = k - 0x10
        for i in find_all(struct.pack("<I", td), ra + 12, ra + rs):
            col = i - 12
            if col % 4: continue
            sig, off, _cd, _td, _h, self_rva = struct.unpack_from("<iiiIII", img, col)
            if sig != 1 or off != 0 or self_rva != col: continue
            for j in find_all(struct.pack("<Q", image_base + col), ra, ra + rs, 8):
                return j + 8
        return None

    def pattern(p):
        rx = re.compile(b"".join(b"." if t == "??" else re.escape(bytes([int(t, 16)])) for t in p.split()), re.S)
        ta, ts = secs[".text"]
        return [m.start() for m in rx.finditer(img, ta, ta + ts)]

    g = pattern(GMI_PATTERN); h = pattern(HOOK_PATTERN)
    ta, ts = secs[".text"]
    return dict(size=size, gmi=[x + 7 + struct.unpack_from("<i", img, x + 3)[0] for x in g], text=ta, text_size=ts,
                hook=[x + 0x27 for x in h], vt={c: vtable(c) for c in RVA["vt"]})


def rva(path=None):
    r = rvas_from_exe(path or EXE)
    print(f"image size {r['size']:#x}; GameManagerImp static {[hex(x) for x in r['gmi']]}; .text {r['text']:#x} + "
          f"{r['text_size']:#x}; hook site {[hex(x) for x in r['hook']]}")
    for c, v in r["vt"].items(): print(f"  vtable {c:15} {v and hex(v)}")
    return r


# ------------------------------------------------------------------------------------------------------- check
def lua_runtime():
    try:
        import lupa.lua53 as lupa                                 # Cheat Engine 7.4 runs Lua 5.3
    except ImportError:
        import lupa
    return lupa


def check():
    fails = 0
    def expect(name, cond, detail=""):
        nonlocal fails
        print(f"  {'PASS' if cond else 'FAIL'}  {name}" + ("" if cond else f"\n        {detail}"))
        fails += not cond
    r = rvas_from_exe()
    expect("exe image size 0x1D76000", r["size"] == 0x1D76000, hex(r["size"]))
    expect("GameManagerImp static pointer", r["gmi"] == [RVA["gmi"]], r["gmi"])
    expect("hook site: one match, at the built-in address", r["hook"] == [RVA["hook"]], r["hook"])
    expect(".text range", (r["text"], r["text_size"]) == (RVA["text"], RVA["text_size"]), (r["text"], r["text_size"]))
    for c, v in RVA["vt"].items(): expect(f"vtable {c}", r["vt"][c] == v, r["vt"][c])
    built = open(OUT, encoding="utf-8").read()
    expect("built table == a fresh build (dates aside)", re.sub(r"\d{4}-\d\d-\d\d", "D", built.replace("\r\n", "\n"))
           == re.sub(r"\d{4}-\d\d-\d\d", "D", table_xml()), "run: ce_practice.py build")
    root = ET.parse(OUT).getroot()
    top = root.find("CheatEntries").findall("CheatEntry")
    E = table_entries()
    ids = [e["id"] for e in E]
    expect("one master entry, everything else under it", len(top) == 1 and all(e["parent"] is not None for e in E[1:]), len(top))
    expect("entry ids unique", len(ids) == len(set(ids)), ids)
    expect("master hides its children and switches them off with it",
           E[0]["options"].get("moHideChildren") == "1" and E[0]["options"].get("moDeactivateChildrenAsWell") == "1")
    keys = [k for e in E for _, ks in e["hotkeys"] for k in ks]
    expect("hotkeys: one key each, none used twice, all numpad", len(keys) == len(set(keys)) and
           all(0x60 <= k <= 0x6F for k in keys) and all(len(ks) == 1 for e in E for _, ks in e["hotkeys"]), keys)
    expect("hotkeys toggle their entry", all(a == "Toggle Activation" for e in E for a, _ in e["hotkeys"]))
    expect("every value row reads through the target symbols", all(re.fullmatch(r"ds2pt_target(_ai|_net)?\+[0-9A-F]+", e["addr"])
           for e in E if e["addr"]), [e["addr"] for e in E if e["addr"]])
    L = lua_runtime().LuaRuntime()
    load = L.eval("function(s, n) local f, e = load(s, n) return e end")
    for e in E:
        if not e["script"]: continue
        en, dis = sections(e["script"])
        for part, code in (("ENABLE", en), ("DISABLE", dis)):
            err = load(code, e["desc"][:30])
            if err is not None or e["id"] in (0, 11, 82): expect(f"Lua compiles: {e['desc'][:50]} [{part}]", err is None, err)
    print("check: all passed" if not fails else f"check: {fails} FAILED")
    return fails


# -------------------------------------------------------------------------------------------- offline test world
BASE = 0x140000000
IMAGE = 0x1D76000
GMI, HEAP, OTHER = 0x200000000, 0x250000000, 0x260000000
PID = 4242
EXTRA_CLASSES = ["EnemyOperator", "CharacterBase", "hkpRigidBody", "MorphemeChrCtrl"]


class World:
    """a sparse fake of the game's memory: the exe's RTTI for the classes used, GameManagerImp, the player, enemies,
    the AI chain, both lock-on routes, the map chain, the player's body / facing and the hook site"""

    def __init__(self, in_game=True, lock="A", player_class="PlayerCtrl", vt_ok=True, size=IMAGE):
        self.m = {}; self.size = size; self.pid = PID; self.attached = True
        self.regions = []
        k = 0
        self.vt = {}
        for name in list(RVA["vt"]) + EXTRA_CLASSES:
            vt = BASE + RVA["vt"][name] if name in RVA["vt"] else BASE + 0x10F0000 + 0x100 * k
            if name == "ChrAi" and not vt_ok: vt = BASE + 0x10F8000           # the class lives elsewhere
            col, td = BASE + 0x1600000 + 0x40 * k, 0x1700000 + 0x100 * k
            self.q(vt - 8, col); self.d(col, 1); self.d(col + 0xC, td)
            self.put(BASE + td + 0x10, f".?AV{name}@@\0".encode())
            self.vt[name] = vt; k += 1
        self.regions.append(dict(BaseAddress=BASE, AllocationBase=BASE, RegionSize=IMAGE))
        self.q(BASE + RVA["gmi"], GMI); self.q(GMI, self.vt["GameManagerImp"])
        self.regions += [dict(BaseAddress=HEAP, AllocationBase=HEAP, RegionSize=0x80000),
                         dict(BaseAddress=HEAP + 0x80000, AllocationBase=HEAP, RegionSize=0x80000),
                         dict(BaseAddress=OTHER, AllocationBase=OTHER, RegionSize=0x10000)]
        self.pc = HEAP + 0x1000
        self.chr(self.pc, player_class, 0, 500, 600, (10.0, 0.0, 20.0), minhp=-99999)
        self.e1, self.e2, self.e3 = HEAP + 0x3000, HEAP + 0x84000, HEAP + 0x7000
        self.chr(self.e1, "CharacterCtrl", 101000, 300, 300, (13.0, 0.0, 24.0))       # 5 m away
        self.f(self.e1 + 0x218, 45.5); self.f(self.e1 + 0x220, 60.0)                  # poise
        self.chr(self.e2, "PlayerCtrl", 862000, 900, 900, (40.0, 0.0, 20.0))           # 30 m, human-type boss
        self.chr(HEAP + 0x5000, "CharacterBase", 102000, 0, 300, (11.0, 0.0, 20.0))    # destroyed: base vtable
        self.chr(HEAP + 0x6000, "CharacterCtrl", 103000, 0, 0, (12.0, 0.0, 20.0))      # not a character: max HP 0
        self.chr(OTHER + 0x100, "CharacterCtrl", 104000, 50, 50, (10.0, 0.0, 21.0))    # in another memory block
        if in_game: self.q(GMI + 0xD0, self.pc)
        # AI chain of e1: [[[e1 + E8] + 18] + 20] = ChrAi, attack 7 requested
        op, o18, self.ai = 0x270000000, 0x270001000, 0x270002000
        self.q(self.e1 + 0xE8, op); self.q(op, self.vt["EnemyOperator"]); self.q(op + 0x18, o18)
        self.q(o18 + 0x20, self.ai); self.q(self.ai, self.vt["ChrAi"]); self.d(self.ai + 0x35C, -1); self.d(self.ai + 0x350, 0)
        self.net = 0x270004000                                                          # live 10 Nov: +35C reads -1
        self.q(self.ai + 0x40, self.net); self.d(self.net + 0x50, 7); self.d(self.net + 0x54, 0)
        # lock-on route A -> e1, route B -> e2
        if lock == "A":
            a = [0x280000000 + 0x1000 * i for i in range(4)]
            self.q(GMI + 0x20, a[0]); self.q(a[0] + 0x28, a[1]); self.q(a[1] + 0xB0, a[2]); self.q(a[2] + 0x18, a[3])
            self.q(a[3] + 0xC0, self.e1)
        b = [0x290000000 + 0x1000 * i for i in range(4)]
        self.q(self.pc + 0xE8, b[0]); self.q(b[0] + 0x18, b[1]); self.q(b[1] + 0x28, b[2]); self.q(b[2] + 0x90, b[3])
        self.q(b[3] + 0x38, self.e2 if lock in ("A", "B") else 0)
        # map: [[GMI + 38] + 8] = w, slot [w + 38 + 8 * [w + 30]], id at +8
        w0, w, self.slot = 0x2A0000000, 0x2A0001000, 0x2A0002000
        self.q(GMI + 0x38, w0); self.q(w0 + 8, w); self.d(w + 0x30, 2); self.q(w + 0x38 + 16, self.slot)
        self.d(self.slot + 8, 0x0A0A0000)
        # body and morpheme chains of the player
        b1, b2, self.body, m1, self.morph = 0x2B0000000, 0x2B0001000, 0x2B0002000, 0x2B0003000, 0x2B0004000
        self.q(self.pc + 0x100, b1); self.q(b1 + 0x320, b2); self.q(b2 + 0x20, self.body)
        self.q(self.body, self.vt["hkpRigidBody"])
        for o in (0x1A0, 0x1B0, 0x1C0): self.fs(self.body + o, (10.0, 0.0, 20.0))
        self.fs(self.body + 0x230, (0.0, 0.0, 0.0))
        self.q(self.pc + 0xF8, m1); self.q(m1 + 0xF0, self.morph); self.q(self.morph, self.vt["MorphemeChrCtrl"])
        self.face = (0.0, 0.70710677, 0.0, 0.70710677)                                 # yaw 90 degrees
        self.fs(self.morph + 0x30, self.face); self.fs(self.morph + 0x50, self.face)
        # the hook site's bytes in the code
        site = bytes(0 if t == "??" else int(t, 16) for t in HOOK_PATTERN.split())
        self.put(BASE + RVA["hook"] - 0x27, site)

    def chr(self, a, cls, param, hp, mx, pos, minhp=-99999):   # live: enemies' floor is -99999 too
        self.q(a, self.vt[cls]); self.d(a + 0x28, param)
        for o, v in ((0x168, hp), (0x16C, minhp), (0x170, mx), (0x174, mx)): self.d(a + o, v)
        self.fs(a + 0x90, pos)

    def put(self, a, data):
        for i, b in enumerate(data): self.m[a + i] = b
    def q(self, a, v): self.put(a, (v & (2 ** 64 - 1)).to_bytes(8, "little"))
    def d(self, a, v): self.put(a, (v & 0xFFFFFFFF).to_bytes(4, "little"))
    def f(self, a, v): self.put(a, struct.pack("<f", v))
    def fs(self, a, vals):
        for i, v in enumerate(vals): self.f(a + 4 * i, v)
    def rd(self, a, n):
        if any(a + i not in self.m for i in range(n)): return None
        return bytes(self.m[a + i] for i in range(n))
    def i32(self, a): b = self.rd(a, 4); return None if b is None else struct.unpack("<i", b)[0]
    def f32(self, a): b = self.rd(a, 4); return None if b is None else struct.unpack("<f", b)[0]
    def f32s(self, a, n): return tuple(round(self.f32(a + 4 * i), 3) for i in range(n))


NET_OK = ("\nActive Connections\n\n  Proto  Local Address  Foreign Address  State  PID\n"
          "  TCP    0.0.0.0:135   0.0.0.0:0    LISTENING   1000\n"
          f"  TCP    0.0.0.0:50000   0.0.0.0:0    LISTENING   {PID}\n"
          f"  TCP    127.0.0.1:50001   127.0.0.1:50002    ESTABLISHED   {PID}\n"
          f"  TCP    [::1]:50003   [::1]:50004    ESTABLISHED   {PID}\n"
          f"  TCP    [::]:50005   [::]:0    LISTENING   {PID}\n"
          "  TCP    192.168.1.5:50123   52.1.2.3:443    ESTABLISHED   9999\n"
          f"  UDP    0.0.0.0:500   *:*      {PID}\n")
NET_ONLINE = NET_OK + f"  TCP    192.168.1.5:50124   52.1.2.3:50031    HERGESTELLT   {PID}\n"
NET_ONLINE6 = NET_OK + f"  TCP    [2a00:1:2::5]:50125   [2600:1f18::9]:50031    ESTABLISHED   {PID}\n"
NET_GARBAGE = "'netstat' is not recognized as an internal or external command\n"


def vdf(offline_recent, offline_other="0"):
    return ('"users"\n{\n\t"76561190000000001"\n\t{\n\t\t"AccountName"\t\t"other"\n\t\t"WantsOfflineMode"\t\t"'
            + offline_other + '"\n\t\t"MostRecent"\t\t"0"\n\t}\n\t"76561190000000002"\n\t{\n\t\t"AccountName"\t\t"me"\n'
            '\t\t"WantsOfflineMode"\t\t"' + offline_recent + '"\n\t\t"MostRecent"\t\t"1"\n\t}\n}\n')


class Harness:
    """the table's Lua in one Lua state, with Cheat Engine's functions stubbed on a World. Memory records are proxies:
    setting .Active from Lua runs the entry's [ENABLE] / [DISABLE] as Cheat Engine does (and deactivates the master's
    children with it); one-shot timers wait for oneshots(); background scans finish at the next tick()"""

    def __init__(self, world=None, net=NET_OK, steam="1", answer=6, mkdir_works=True):
        self.lupa = lua_runtime()
        self.w = world or World()
        self.net, self.steam, self.answer, self.mkdir_works = net, steam, answer, mkdir_works
        self.input, self.select, self.jitter = None, 0, False
        self.tmp = tempfile.mkdtemp(prefix="ce_practice_test_")
        self.docs = os.path.join(self.tmp, "Documents"); os.makedirs(self.docs)
        self.steam_dir = os.path.join(self.tmp, "Steam"); os.makedirs(os.path.join(self.steam_dir, "config"))
        self.set_steam(steam)
        self.writes, self.dialogs, self.shown, self.shell, self.scans = [], [], [], [], []
        self.spoken, self.beeps, self.symbols, self.selections = [], 0, {}, []
        self.clock = 1000
        self.L = L = self.lupa.LuaRuntime(unpack_returned_tuples=True)
        w = self.w
        def readQword(a): b = w.rd(a, 8); return None if b is None else struct.unpack("<q", b)[0]   # signed, as CE
        def readInteger(a, signed=False):
            b = w.rd(a, 4)
            if b is None: return None
            return struct.unpack("<i" if signed else "<I", b)[0]
        def readFloat(a): b = w.rd(a, 4); return None if b is None else struct.unpack("<f", b)[0]
        def readString(a, mx, wide=False):
            if a not in w.m: return None
            out = b""
            while len(out) < mx and w.m.get(a + len(out), 0): out += bytes([w.m[a + len(out)]])
            return out.decode()
        def readBytes(a, n, as_table=False):
            b = w.rd(a, n)
            if b is None: return None
            return L.table_from(list(b)) if as_table else (b[0] if n == 1 else tuple(b))
        def writeInteger(a, v): w.d(a, int(v)); self.writes.append(("i32", a, int(v))); return True
        def writeFloat(a, v):
            moved = 0.05 if (self.jitter and w.body <= a < w.body + 0x240) else 0.0       # physics runs meanwhile
            w.f(a, float(v) + moved); self.writes.append(("f32", a, float(v))); return True
        def shellExecute(cmd, params=None, folder=None, show=None):
            self.shell.append((cmd, params, show))
            if cmd != "cmd.exe": return
            m = re.match(r'/c mkdir "([^"]+)"$', params or "")
            if m:
                if self.mkdir_works: os.makedirs(m.group(1), exist_ok=True)
                return
            m = re.search(r'move /y "([^"]+)" "([^"]+)"', params); assert m and show == 0, (params, show)
            if self.net is None: return                          # netstat never answers
            reg = (f"\nHKEY_CURRENT_USER\\Software\\Valve\\Steam\n    SteamPath    REG_SZ    "
                   f"{self.steam_dir.replace(os.sep, '/')}\n\n")
            open(m.group(2), "w").write(self.net + "::steam:: \n" + reg)
        def sleep(ms): self.clock += int(ms)
        def tick(): self.clock += 1; return self.clock
        def messageDialog(*a): self.dialogs.append(a); return self.answer
        def scan(vartype, value, lo, hi, align_type, align_param):
            self.scans.append((vartype, value, lo, hi))
            out = []
            if vartype == 3:                                       # vtQword, aligned
                v = int(value, 16); al = int(align_param) if align_type == 1 else 1
                for a in sorted(x for x in w.m if lo <= x < hi and x % al == 0):
                    b = w.rd(a, 8)
                    if b is not None and int.from_bytes(b, "little") == v: out.append(a)
            elif vartype == 8:                                     # vtByteArray, ?? = any byte
                toks = value.split()
                for a in sorted(x for x in w.m if lo <= x < hi):
                    if all(t == "??" or w.m.get(a + i) == int(t, 16) for i, t in enumerate(toks)): out.append(a)
            return L.table_from(out)
        def registerSymbol(name, addr, donotsave=False):
            if name in self.symbols: raise RuntimeError(f"symbol {name} already registered")
            self.symbols[name] = int(addr)
        def unregisterSymbol(name): self.symbols.pop(name, None)
        def speak(text, wait=False): self.spoken.append(text)
        def beep(): self.beeps += 1
        def inputQuery(caption, prompt, initial): return self.input
        def showSelectionList(title, caption, sl):
            items = [sl["items"][k + 1] for k in range(len(sl["items"]))]
            self.selections.append(items)
            if self.select is None or self.select >= len(items): return -1, ""
            return self.select, items[self.select]
        g = L.globals()
        for k, v in dict(readQword=readQword, readInteger=readInteger, readFloat=readFloat, readString=readString,
                         readBytes=readBytes, writeInteger=writeInteger, writeFloat=writeFloat,
                         getAddressSafe=lambda n, *a: BASE if (n == "DarkSoulsII.exe" and w.attached) else None,
                         getModuleSize=lambda n: w.size, getOpenedProcessID=lambda: w.pid if w.attached else 0,
                         shellExecute=shellExecute, sleep=sleep, getTickCount=tick, messageDialog=messageDialog,
                         showMessage=lambda m: self.shown.append(m), getCheatEngineDir=lambda: self.tmp,
                         getUserDocumentsPath=lambda: self.docs + "\\", getCEVersion=lambda: 7.4, py_scan=scan,
                         enumMemoryRegions=lambda: L.table_from([L.table_from(r) for r in w.regions]),
                         registerSymbol=registerSymbol, unregisterSymbol=unregisterSymbol, speak=speak, beep=beep,
                         inputQuery=inputQuery, showSelectionList=showSelectionList, PY_ACTIVATE=self._activate,
                         mtWarning=1, mtConfirmation=3, mbYes=2, mbNo=3, mrYes=6, soExactValue=1, vtQword=3,
                         vtByteArray=8, rtRounded=0, fsmNotAligned=0, fsmAligned=1).items():
            g[k] = v
        L.execute(f"""
            os.getenv = function(k) if k == "TEMP" then return [[{self.tmp}]] end return nil end
            syntaxcheck = false
            TIMERS, ONESHOTS, PENDING, RAW, RECS = {{}}, {{}}, {{}}, {{}}, {{}}
            createTimer = function(a, b)
              if type(a) == "number" and type(b) == "function" then ONESHOTS[#ONESHOTS + 1] = b; return {{}} end
              local t = {{Enabled = b, destroyed = false, Interval = 1000}}
              t.destroy = function() t.destroyed = true; t.Enabled = false end
              TIMERS[#TIMERS + 1] = t
              return t
            end
            -- Cheat Engine's scanner as far as the table uses it. Like the real one (live 10 Nov: "Access violation"),
            -- a scanner used again after its found list was destroyed, or after it was destroyed, crashes.
            SCANNERS = {{made = 0, destroyed = 0}}
            createMemScan = function()
              local ms = {{res = {{}}}}
              SCANNERS.made = SCANNERS.made + 1
              local function alive() if ms.dead or ms.flGone then error("Access violation (scanner reused)") end end
              ms.newScan = function() alive(); ms.res = {{}} end
              ms.firstScan = function(so, vt, rt, v1, v2, lo, hi, prot, at, ap)
                alive()
                ms.res = py_scan(vt, v1, lo, hi, at, ap)
                if ms.OnScanDone then PENDING[#PENDING + 1] = ms end   -- finishes later, in Cheat Engine's main thread
              end
              ms.waitTillDone = function() alive() end
              ms.destroy = function()                               -- after its found list: Cheat Engine's own order
                if ms.dead then error("Access violation (scanner destroyed twice)") end
                ms.dead = true; SCANNERS.destroyed = SCANNERS.destroyed + 1
              end
              return ms
            end
            createFoundList = function(ms)
              local fl = setmetatable({{Count = #ms.res}}, {{__index = function(_, i)
                if type(i) == "number" then return string.format("%X", ms.res[i + 1]) end end}})
              fl.initialize = function() end
              fl.deinitialize = function() end
              fl.destroy = function() ms.flGone = true end
              fl.getAddress = function(i) return string.format("%X", ms.res[i + 1]) end
              return fl
            end
            createStringlist = function()
              local s = {{items = {{}}}}
              s.add = function(x) s.items[#s.items + 1] = x end
              s.destroy = function() end
              return s
            end
            getAddressList = function() return {{getMemoryRecordByID = function(id) return RECS[id] end}} end
            function makeRec(id, desc)
              local raw = {{Description = desc, ID = id, Active = false}}
              RAW[id] = raw
              RECS[id] = setmetatable({{}}, {{
                __index = raw,
                __newindex = function(_, k, v)
                  if k == "Active" then
                    if v ~= raw.Active then PY_ACTIVATE(id, v) end
                  else raw[k] = v end
                end}})
            end
        """)
        self.E = {e["id"]: e for e in table_entries()}
        self.children = {}
        for e in self.E.values():
            self.L.globals().makeRec(e["id"], e["desc"])
            if e["parent"] is not None: self.children.setdefault(e["parent"], []).append(e["id"])
        self.errors = []

    # ---- Cheat Engine's side of ticking / unticking an entry
    def descendants(self, i):
        for c in self.children.get(i, []):
            yield c
            yield from self.descendants(c)

    def _run(self, i, part):
        e = self.E[i]
        raw = self.L.eval(f"RAW[{i}]")
        err = None
        if e["script"]:
            en, dis = sections(e["script"])
            g = self.L.globals(); prev = g.memrec
            g.memrec = self.L.eval(f"RECS[{i}]")
            try: self.L.execute(en if part == "enable" else dis)
            except self.lupa.LuaError as ex: err = str(ex)
            finally: g.memrec = prev
        raw.Active = (err is None) if part == "enable" else False
        if part == "disable" and e["options"].get("moDeactivateChildrenAsWell") == "1":
            for c in self.descendants(i):
                if self.L.eval(f"RAW[{c}]").Active: self._run(c, "disable")
        if err: self.errors.append((i, part, err))
        return err

    def _activate(self, i, v): self._run(i, "enable" if v else "disable")

    def enable(self, i=0): return self._run(i, "enable")
    def disable(self, i=0): return self._run(i, "disable")
    def active(self, i): return bool(self.L.eval(f"RAW[{i}]").Active)
    def desc(self, i=0): return self.L.eval(f"RAW[{i}]").Description
    def lua(self, expr): return self.L.eval(expr)
    def entry_id(self, key): return next(i for i, e in self.E.items() if e["key"] == key)
    def press(self, key):
        """an entry with code ticked (its hotkey or a click), then Cheat Engine's 0.1 s timers: returns its text"""
        i = self.entry_id(key); err = self.enable(i); self.oneshots()
        if err: raise AssertionError(err)
        return self.desc(i)

    def value(self, i):
        """what Cheat Engine would show in a value row (None = ??)"""
        sym, off = re.fullmatch(r"(\w+)\+([0-9A-F]+)", self.E[i]["addr"]).groups()
        base = self.symbols.get(sym)
        if not base: return None
        a = base + int(off, 16)
        return self.w.i32(a) if self.E[i]["vt"] == "4 Bytes" else self.w.f32(a)

    def set_steam(self, steam):
        p = os.path.join(self.steam_dir, "config", "loginusers.vdf")
        if steam is None:
            if os.path.exists(p): os.remove(p)
        else:
            open(p, "w").write(vdf(steam))

    def timers(self): return [self.L.eval(f"TIMERS[{k + 1}]") for k in range(int(self.L.eval("#TIMERS")))]
    def live_timer(self):
        t = [t for t in self.timers() if t.Enabled and not t.destroyed]
        return t[-1] if t else None

    def tick(self, n=1):
        for _ in range(n):
            self.clock += 250
            self.L.execute("local p = PENDING; PENDING = {}; for _, m in ipairs(p) do m.OnScanDone(m) end")
            t = self.live_timer()
            if t is not None: t.OnTimer(t)

    def oneshots(self):
        """run the delayed one-shot timers (Cheat Engine runs them 0.1 s later)"""
        n = 0
        while int(self.L.eval("#ONESHOTS")):
            fs = [self.L.eval(f"ONESHOTS[{k + 1}]") for k in range(int(self.L.eval("#ONESHOTS")))]
            self.L.execute("ONESHOTS = {}")
            for f in fs: f(); n += 1
        return n

    def logs(self):
        d = os.path.join(self.docs, "DS2 Practice Table")
        out = ""
        if os.path.isdir(d):
            for f in sorted(os.listdir(d)):
                if f.startswith("log-"): out += open(os.path.join(d, f)).read()
        return out

    def files(self, prefix):
        d = os.path.join(self.docs, "DS2 Practice Table")
        return sorted(os.path.join(d, f) for f in os.listdir(d) if f.startswith(prefix)) if os.path.isdir(d) else []

    def close(self): shutil.rmtree(self.tmp, ignore_errors=True)


# a test-only entry: a feature registered by hand, to test the core's write / undo / event plumbing on its own
FEATURE = """
TESTLOG = {}
DS2PT.register("test", {
  tick = function(pc) TESTLOG[#TESTLOG + 1] = "tick"; DS2PT.write("i32", pc + 0x170, 777, "test: max HP") end,
  release = function()
    TESTLOG[#TESTLOG + 1] = "release"
    local pc = DS2PT.player
    if pc then DS2PT.write("i32", pc + 0x170, 600, "test: max HP back") end
  end,
  load = function(st, pc) TESTLOG[#TESTLOG + 1] = "load " .. tostring(st) end,
  process = function() TESTLOG[#TESTLOG + 1] = "process" end,
})
"""


def test():
    if open(OUT, encoding="utf-8").read().replace("\r\n", "\n").split("<CheatEntries>", 1)[1] != table_xml().split("<CheatEntries>", 1)[1]:
        print("NOTE: the built table differs from a fresh build (sources changed?): testing the BUILT one; run build")
    fails = 0
    def expect(name, cond, detail=""):
        nonlocal fails
        print(f"  {'PASS' if cond else 'FAIL'}  {name}" + ("" if cond else f"\n        {detail}"))
        fails += not cond
    def testlog(h): return [h.lua(f"TESTLOG[{k + 1}]") for k in range(int(h.lua("#TESTLOG")))]
    w0 = World()
    PC, MAXHP, MIN, HPA = w0.pc, w0.pc + 0x170, w0.pc + 0x16C, w0.pc + 0x168
    E1, E2, AI = w0.e1, w0.e2, w0.ai

    print("master entry")
    h = Harness()
    err = h.enable()
    expect("offline, in game: on, no game writes", err is None and not h.writes and h.live_timer() is not None, (err, h.writes))
    expect("description: ON | in game | offline", "ON | in game | offline, checked" in h.desc(), h.desc())
    expect("change log started in Documents\\DS2 Practice Table (made by mkdir)", "table on (version" in h.logs(), h.logs())
    expect("the check ran hidden (one cmd, show 0)", sum(1 for c in h.shell if "netstat" in (c[1] or "")) == 1
           and all(c[2] == 0 for c in h.shell if c[0] == "cmd.exe"), h.shell)
    keys = {e["key"] for e in h.E.values() if e["key"]}
    missing = [k for k in keys if h.lua(f'DS2PT.entries["{k}"]') is None]
    expect(f"every entry's key has code ({len(keys)} entries)", not missing, missing)
    h.L.execute(FEATURE); h.tick()
    expect("a feature's tick writes through DS2PT.write", h.w.i32(MAXHP) == 777 and h.writes[-1][1] == MAXHP, h.writes)
    expect("the write is logged with the old value", "test: max HP: %X 600 -> 777" % MAXHP in h.logs(), h.logs()[-300:])
    n = len(h.writes); h.tick()
    expect("an unchanged value is not written again", len(h.writes) == n, h.writes[n:])
    err = h.disable()
    expect("untick: feature released (value back), timer destroyed, idle description", err is None
           and h.w.i32(MAXHP) == 600 and h.live_timer() is None and h.desc() == MASTER_IDLE, (err, h.desc()))
    h.L.execute("TESTLOG = {}"); h.tick()
    expect("after untick: the timer does nothing", testlog(h) == [], testlog(h))
    r = h.lua('(DS2PT.write("i32", %d, 5, "late"))' % MAXHP)
    expect("after untick: writes refused", r is None and h.w.i32(MAXHP) == 600, r)
    h.close()

    for name, net, steam, want in (("online IPv4 (translated state)", NET_ONLINE, "1", "network connection"),
                                   ("online IPv6", NET_ONLINE6, "1", "network connection"),
                                   ("Steam not in Offline Mode", NET_OK, "0", "Steam is not in Offline Mode")):
        h = Harness(net=net, steam=steam); err = h.enable()
        expect(f"{name}: refused, no timer, nothing written", err and want in err and h.live_timer() is None
               and not h.writes and "NOT on" in h.desc(), (err, h.desc()))
        h.close()
    for name, kw, kind in (("Steam setting not found", dict(steam=None), "Steam's Offline Mode"),
                           ("netstat never answers", dict(net=None), "network connections"),
                           ("netstat output without TCP lines", dict(net=NET_GARBAGE), "network connections")):
        h = Harness(answer=7, **kw); err = h.enable()
        expect(f"{name} + No: refused after one question", err and "cancelled" in err and len(h.dialogs) == 1
               and kind in h.dialogs[0][1] and h.live_timer() is None, (err, h.dialogs))
        h.close()
        h = Harness(answer=6, **kw); err = h.enable()
        expect(f"{name} + Yes: on", err is None and h.live_timer() is not None and "carrying on" in h.desc(), (err, h.desc()))
        h.close()
    w = World(); w.size = 0x1D77000; h = Harness(w); err = h.enable()
    expect("other exe version: refused", err and "1.0.3.0" in err and not h.writes, err); h.close()
    w = World(); w.attached = False; h = Harness(w); err = h.enable()
    expect("no game attached: refused", err and "Open Process" in err, err); h.close()
    h = Harness(World(in_game=False)); err = h.enable(); h.L.execute(FEATURE); h.tick(3)
    expect("title screen: on, 'title screen or loading', features not ticked", err is None and "title screen" in h.desc()
           and "tick" not in testlog(h), (err, h.desc(), testlog(h)))
    h.close()
    h = Harness(World(player_class="CharacterCtrl")); h.enable()
    expect("player pointer of the wrong class: not in game", "title screen or loading" in h.desc(), h.desc()); h.close()

    print("re-checks every 10 s")
    h = Harness(); h.enable(); h.L.execute(FEATURE); h.tick()
    h.net = NET_ONLINE; h.tick(41)
    expect("goes online: feature released at once (value back)", h.w.i32(MAXHP) == 600 and "release" in testlog(h), testlog(h))
    expect("goes online: description says NO CHANGES", "NO CHANGES" in h.desc() and "network connection" in h.desc(), h.desc())
    n = len(h.writes); h.tick(3)
    expect("goes online: no more writes", len(h.writes) == n, h.writes[n:])
    r = h.lua('(DS2PT.write("i32", %d, 1, "while online"))' % MAXHP)
    expect("goes online: a direct write is refused", r is None and h.w.i32(MAXHP) == 600, r)
    ran = h.oneshots()
    expect("goes online: the table unticks itself and says why", ran == 1 and not h.active(0)
           and h.shown and "switched itself off" in h.shown[-1] and "switched off: not offline" in h.desc(), (h.shown, h.desc()))
    expect("goes online: logged", "offline check failed" in h.logs() and "table off (not offline" in h.logs(), h.logs()[-400:])
    h.close()
    h = Harness(); h.enable(); h.L.execute(FEATURE); h.tick()
    h.steam = "0"; h.set_steam("0"); h.tick(41)
    expect("Steam goes online: released + NO CHANGES", h.w.i32(MAXHP) == 600 and "Steam is not in Offline Mode" in h.desc(), h.desc())
    h.close()
    h = Harness(); h.enable(); h.L.execute(FEATURE); h.tick()
    h.net = None; h.tick(41 + 61)
    expect("one re-check without an answer: last result kept", "offline, checked" in h.desc() and "no answer (1 in a row)" in h.logs(),
           (h.desc(), h.logs()[-300:]))
    h.tick(250)
    expect("three in a row: switched off", "NO CHANGES" in h.desc() and h.w.i32(MAXHP) == 600, h.desc())
    h.close()

    print("loads and processes")
    h = Harness(); h.enable(); h.L.execute(FEATURE); h.tick()
    h.w.q(GMI + 0xD0, 0); h.tick(); h.w.q(GMI + 0xD0, h.w.pc); h.tick()
    expect("a load (player gone, back): load events", testlog(h).count("load loading") == 1
           and testlog(h).count("load ingame") == 1, testlog(h))
    h.w.pid = PID + 1; h.L.execute("TESTLOG = {}"); n = len(h.writes); h.tick()
    expect("a new game process: process event, changes stop until the next check", "process" in testlog(h)
           and "tick" not in testlog(h) and len(h.writes) == n and "NO CHANGES" in h.desc(), (testlog(h), h.desc()))
    h.L.execute("TESTLOG = {}"); h.tick(3)
    expect("a new game process: the check passes again, changes resume", "tick" in testlog(h) and "offline, checked" in h.desc(),
           (testlog(h), h.desc()))
    h.close()

    print("pieces")
    h = Harness(); h.enable()
    expect("Steam: the most recent account's setting wins", h.lua(f"DS2PT.parseLoginUsers([[{vdf('1', '0')}]])") is True
           and h.lua(f"DS2PT.parseLoginUsers([[{vdf('0', '1')}]])") is False)
    expect("Steam: no MostRecent -> the first account", h.lua('DS2PT.parseLoginUsers([["users" { "76561190000000001" { "WantsOfflineMode" "1" } }]])') is True)
    expect("Steam: no setting -> unknown", h.lua('DS2PT.parseLoginUsers([["users" { "76561190000000001" { "AccountName" "x" } }]])') is None)
    expect("class of an object: the RTTI name", h.lua(f"DS2PT.className({E1})") == "CharacterCtrl")
    expect("class check ignores a vtable outside the exe", h.lua(f"DS2PT.classOfVtable({HEAP})") is None)
    expect("vtables at the built-in places", h.lua("(DS2PT.checkVtables())") is True)
    expect("enemy names in the table", h.lua(f"DS2PT.nameOf({E1})").startswith("Kobold"), h.lua(f"DS2PT.nameOf({E1})"))
    h.close()
    h = Harness(mkdir_works=False); h.enable()
    expect("no folder could be made: the log goes to Documents itself",
           any(f.startswith("log-") for f in os.listdir(h.docs)), os.listdir(h.docs)); h.close()

    print("Cheat Engine errors (live 10 Nov: 'Access violation')")
    h = Harness(); h.enable(); h.tick(4)
    expect("the enemy search is off by default (no scanner made)", int(h.lua("SCANNERS.made")) == 0
           and h.desc(ID_TARGET).startswith("Target: Kobold"), (h.lua("SCANNERS.made"), h.desc(ID_TARGET)))
    h.press("enemySearch"); h.tick(32)
    made, gone = int(h.lua("SCANNERS.made")), int(h.lua("SCANNERS.destroyed"))
    expect("character search: a new scanner per scan, each destroyed after reading, none reused",
           made >= 4 and gone == made and "Access violation" not in h.logs() and int(h.lua("#DS2PT.chars")) == 2,
           (made, gone, h.logs()[-300:]))
    h.close()
    h = Harness(); h.enable(); h.tick(2)
    h.L.execute('DS2PT.busy, DS2PT.busyAt, DS2PT.step, DS2PT.stepFeature = true, -100000, "track: character search", "track"')
    h.tick()
    expect("a timer run stopped by a Cheat Engine error: the next run logs the step and carries on",
           "stopped part-way (a Cheat Engine error; last step: track: character search; 1 time(s))" in h.logs()
           and h.lua("DS2PT.busy") is False and h.lua("DS2PT.step") == "idle", h.logs()[-300:])
    for _ in range(2):
        h.L.execute('DS2PT.busy, DS2PT.busyAt, DS2PT.step, DS2PT.stepFeature = true, -100000, "track: character search", "track"')
        h.tick()
    expect("the same step stopped 3 times: that feature's timer work off, said in Messages, table still on",
           h.lua("DS2PT.broken.track") is True and "switched off after repeated errors: track" in h.desc(ID_MESSAGES)
           and h.lua("DS2PT.on") is True and "ON | in game" in h.desc(), (h.desc(ID_MESSAGES), h.desc()))
    h.close()
    h = Harness(); h.enable(); h.tick(2)
    h.L.execute("createMemScan = function() local ms = {}; ms.firstScan = function() end; return ms end")   # never answers
    h.L.execute("DS2PT.scanJob, DS2PT.scanAt, DS2PT.msBusy = nil, nil, false"); h.press("enemySearch"); h.tick(3 * 80)
    expect("a search that never answers: dropped after 15 s, switched off after 3 (lock-on still works)",
           h.lua("DS2PT.scanOff") is True and h.logs().count("character search gave no result in 15 s") == 3
           and "enemy search switched off" in h.desc(ID_MESSAGES) and h.desc(ID_TARGET).startswith("Target: Kobold"),
           (h.logs()[-400:], h.desc(ID_MESSAGES), h.desc(ID_TARGET)))
    h.close()

    print("player")
    h = Harness(); h.enable()
    h.press("playerNoDeath")
    expect("can't die: on at once (floor 1), entry stays ticked, Messages row", h.w.i32(MIN) == 1 and h.active(11)
           and "[ON]" in h.desc(11) and "player can't die: on" in h.desc(ID_MESSAGES), (h.w.i32(MIN), h.desc(11), h.desc(ID_MESSAGES)))
    h.w.d(MIN, -99999); h.tick()
    expect("can't die: a load's new floor is set back to 1 by the timer", h.w.i32(MIN) == 1)
    h.disable(11)
    expect("can't die off: floor -99999 again, label back", h.w.i32(MIN) == -99999 and h.desc(11) == h.E[11]["desc"], h.desc(11))
    t = h.press("playerFullHp")
    expect("full HP: HP = cap, the entry unticks itself", h.w.i32(HPA) == 600 and not h.active(12) and "player HP 600" in t, t)
    h.press("playerOneHp")
    expect("1 HP", h.w.i32(HPA) == 1)
    t = h.press("playerRedTearstone")
    expect("Red Tearstone: 29 % of 600 = 174, the entry unticks itself", h.w.i32(HPA) == 174 and not h.active(15)
           and "174" in t, (h.w.i32(HPA), t))
    h.w.d(PC + 0x174, 450); h.press("playerRedTearstone")
    expect("Red Tearstone: a lower cap wins, 29 % of 450 = 130", h.w.i32(HPA) == 130, h.w.i32(HPA))
    h.w.d(PC + 0x174, 600); h.w.d(MAXHP, 300); h.press("playerRedTearstone")
    expect("Red Tearstone: a lower max wins, 29 % of 300 = 87", h.w.i32(HPA) == 87, h.w.i32(HPA))
    h.w.d(MAXHP, 600)
    h.press("playerNoDeath"); h.press("playerDie")
    expect("die: switches can't die off (entry unticked), floor -99999, HP 0", not h.active(11) and h.w.i32(MIN) == -99999
           and h.w.i32(HPA) == 0, (h.active(11), h.w.i32(MIN), h.w.i32(HPA)))
    h.close()
    h = Harness(); n0 = h.beeps; h.enable(12); h.oneshots()
    expect("an entry without the master: refused with a beep, unticks itself", not h.active(12) and "first" in h.desc(12)
           and h.beeps == n0 + 1 and not h.writes, h.desc(12)); h.close()
    h = Harness(); h.enable(); h.press("playerNoDeath"); h.press("enemiesNoDeath"); h.tick(4)
    h.disable(0)
    expect("master unticked: can't die undone, its entries unticked with it", h.w.i32(MIN) == -99999 and not h.active(11)
           and not h.active(71) and h.w.i32(E1 + 0x16C) == -99999, (h.w.i32(MIN), h.active(11), h.w.i32(E1 + 0x16C)))
    h.close()

    print("positions")
    h = Harness(); h.enable()
    t = h.press("save1")
    lines = open(h.files("positions")[0]).read().splitlines() if h.files("positions") else []
    expect("save position 1: written to positions.txt with map and facing", t and "position 1 saved" in t and len(lines) == 1
           and lines[0].startswith("slot\t1\t0A0A0000\t10.0000\t0.0000\t20.0000\t0.00000\t0.70711"), (t, lines))
    for o in (0x1A0, 0x1B0, 0x1C0): h.w.fs(h.w.body + o, (50.0, 5.0, 60.0))
    h.w.fs(h.w.morph + 0x30, (0.0, 0.0, 0.0, 1.0))
    t = h.press("load1")
    expect("restore position 1: all three position copies, velocity kick, facing (both copies)",
           all(h.w.f32s(h.w.body + o, 3) == (10.0, 0.0, 20.0) for o in (0x1A0, 0x1B0, 0x1C0))
           and h.w.f32s(h.w.body + 0x230, 3) == (0.0, -2.0, 0.0) and h.w.f32s(h.w.morph + 0x30, 4) == (0.0, 0.707, 0.0, 0.707)
           and h.w.f32s(h.w.morph + 0x50, 4) == (0.0, 0.707, 0.0, 0.707) and "restored" in t, t)
    expect("teleport logged once", h.logs().count("restore position 1: player to 10.00, 0.00, 20.00") == 1, h.logs()[-500:])
    h.w.d(h.w.slot + 8, 0x0A0B0000); n = len(h.writes)
    t = h.press("load1")
    expect("restore in another map: first press refused (press again)", "another map" in t and len(h.writes) == n, t)
    t = h.press("load1")
    expect("restore in another map: second press within 3 s goes", "restored" in t, t)
    h.w.d(h.w.slot + 8, 0x0A0A0000)
    t = h.press("load2")
    expect("restore an empty slot: refused", "nothing saved" in t, t)
    n0 = len(h.writes)
    for d, want in (("nudge_forward", (11.0, 0.2, 20.0)), ("nudge_right", (11.0, 0.4, 19.0)), ("nudge_up", (11.0, 1.4, 19.0)),
                    ("nudge_back", (10.0, 1.6, 19.0)), ("nudge_left", (10.0, 1.8, 20.0)), ("nudge_down", (10.0, 0.8, 20.0))):
        h.press(d)
        expect(f"{d} (facing yaw 90: forward = +x, right = -z; sideways lifts 0.2 m)", h.w.f32s(h.w.body + 0x1A0, 3) == want,
               h.w.f32s(h.w.body + 0x1A0, 3))
    expect("nudges: velocity 0, no downward kick (the kick sank the author through the floor, 11 Nov)",
           h.w.f32s(h.w.body + 0x230, 3) == (0.0, 0.0, 0.0)
           and not any(a == h.w.body + 0x234 and v == -2.0 for k, a, v in h.writes[n0:]), h.w.f32s(h.w.body + 0x230, 3))
    h.press("flipForward"); h.press("nudge_forward")
    expect("flip forward / back: forward goes -x", h.w.f32s(h.w.body + 0x1A0, 3) == (9.0, 1.0, 20.0), h.w.f32s(h.w.body + 0x1A0, 3))
    h.disable(36)
    t = h.press("undoMove")
    expect("undo last move: back to before the last nudge", h.w.f32s(h.w.body + 0x1A0, 3) == (10.0, 0.8, 20.0)
           and "back to before nudge forward" in t and h.w.f32s(h.w.body + 0x230, 3) == (0.0, 0.0, 0.0), t)
    for _ in range(6): h.press("undoMove")
    expect("undo six more: back through the nudges to where restore 1 found the player",
           h.w.f32s(h.w.body + 0x1A0, 3) == (10.0, 0.0, 20.0), h.w.f32s(h.w.body + 0x1A0, 3))
    t = h.press("undoMove")
    expect("undo again: back to before the first restore (another map's restore included)",
           "back to before restore position 1" in t, t)
    while "nothing to undo" not in h.press("undoMove"): pass
    expect("undo with nothing left: refused", "nothing to undo" in h.desc(38), h.desc(38))
    for o in (0x1A0, 0x1B0, 0x1C0): h.w.fs(h.w.body + o, (10.0, 0.0, 20.0))
    h.press("nudge_forward"); h.w.fs(h.w.body + 0x1A0, (11.0, -4.0, 20.0)); h.tick()
    expect("fall catch: a drop of 4 m after a nudge is left alone", h.w.f32s(h.w.body + 0x1A0, 3) == (11.0, -4.0, 20.0))
    h.w.fs(h.w.body + 0x1A0, (11.0, -6.0, 20.0)); h.tick()
    expect("fall catch: over 5 m below where the nudge put you, within 5 s: back where you stood, with a message",
           h.w.f32s(h.w.body + 0x1A0, 3) == (10.0, 0.0, 20.0) and "fell through the map" in h.desc(ID_MESSAGES)
           and h.w.f32s(h.w.body + 0x230, 3) == (0.0, 0.0, 0.0), (h.w.f32s(h.w.body + 0x1A0, 3), h.desc(ID_MESSAGES)))
    h.w.fs(h.w.body + 0x1A0, (10.0, -20.0, 20.0)); h.tick()
    expect("fall catch: only once per move", h.w.f32s(h.w.body + 0x1A0, 3) == (10.0, -20.0, 20.0))
    for o in (0x1A0, 0x1B0, 0x1C0): h.w.fs(h.w.body + o, (10.0, 0.0, 20.0))
    h.press("nudge_forward"); h.tick(21); h.w.fs(h.w.body + 0x1A0, (11.0, -30.0, 20.0)); h.tick()
    expect("fall catch: not after 5 s (a drop then is the player's own)", h.w.f32s(h.w.body + 0x1A0, 3) == (11.0, -30.0, 20.0))
    for o in (0x1A0, 0x1B0, 0x1C0): h.w.fs(h.w.body + o, (10.0, 0.0, 20.0))
    h.press("noFallCatch"); h.press("nudge_forward"); h.w.fs(h.w.body + 0x1A0, (11.0, -30.0, 20.0)); h.tick()
    expect("fall catch switched off: the drop is left alone", h.w.f32s(h.w.body + 0x1A0, 3) == (11.0, -30.0, 20.0))
    h.disable(39)
    for o in (0x1A0, 0x1B0, 0x1C0): h.w.fs(h.w.body + o, (10.0, 0.0, 20.0))
    h.press("nudge_forward"); h.w.q(GMI + 0xD0, 0); h.tick(); h.w.q(GMI + 0xD0, h.w.pc); h.tick()
    t = h.press("undoMove")
    expect("a loading screen forgets the moves (their places belong to the map before)", "nothing to undo" in t, t)
    for o in (0x1A0, 0x1B0, 0x1C0): h.w.fs(h.w.body + o, (9.0, 0.0, 20.0))
    h.input = "Boss door"; t = h.press("saveSpot")
    expect("save a named spot (name asked)", "spot 'Boss door' saved" in t and any("spot\tBoss door\t" in l for l in
           open(h.files("positions")[0]).read().splitlines()), t)
    h.input = None; t = h.press("saveSpot")
    expect("save a named spot, cancelled: nothing saved", "cancelled" in t, t)
    for o in (0x1A0, 0x1B0, 0x1C0): h.w.fs(h.w.body + o, (0.0, 0.0, 0.0))
    h.select = 0; t = h.press("goSpot")
    expect("go to a named spot (picked from a list)", "restored" in t and h.w.f32s(h.w.body + 0x1A0, 3) == (9.0, 0.0, 20.0)
           and h.selections and h.selections[-1][0].startswith("Boss door"), (t, h.selections))
    h.answer = 6; t = h.press("deleteSpot")
    expect("delete a named spot", "deleted" in t and not any(l.startswith("spot\t") for l in open(h.files("positions")[0]).read().splitlines()), t)
    t = h.press("goSpot")
    expect("go to a named spot with none saved: refused", "no named spots" in t, t)
    h.L.execute("DS2PT.positions = nil")
    expect("positions read back from the file", h.lua('DS2PT.loadPositions().slot["1"].pos[1]') == 10.0)
    h.w.q(h.w.body, h.w.vt["EnemyOperator"]); n = len(h.writes)
    t = h.press("load1")
    expect("player body of the wrong class: refused, nothing written", "body was not found" in t and len(h.writes) == n, t)
    h.close()

    print("target")
    h = Harness(); h.enable(); h.tick(4)
    expect("lock-on target in the Target row (name, route, distance, HP)", h.desc(ID_TARGET).startswith(
           "Target: Kobold - Things Betwixt (101000) | lock-on, 5.0 m | HP 300 / 300"), h.desc(ID_TARGET))
    expect("value rows read the target: HP 300, poise 45.5, attack id 7, EnemyParam",
           (h.value(101), h.value(104), h.value(110), h.value(111)) == (300, 45.5, 7, 101000),
           (h.value(101), h.value(104), h.value(110), h.value(111), h.symbols))
    NET = h.w.net
    h.w.d(NET + 0x50, 12); h.tick(); h.w.d(NET + 0x50, 7); h.tick(); h.w.d(NET + 0x54, 3); h.tick()
    expect("attack history from the animation object (+50, and +54 as 50-56)", h.desc(ID_TARGET).endswith("attacks: 12, 7, 53"),
           h.desc(ID_TARGET))
    expect("value rows: last attack +50 and +54", (h.value(110), h.value(115)) == (7, 3), (h.value(110), h.value(115)))
    t = h.press("targetFreeze")
    expect("freeze HP: floor = its HP", h.w.i32(E1 + 0x16C) == 300 and "frozen at 300" in t and "HP frozen at 300"
           in (h.tick() or h.desc(ID_TARGET)), (t, h.desc(ID_TARGET)))
    h.press("targetFreeze")
    expect("freeze HP again: floor back", h.w.i32(E1 + 0x16C) == -99999)
    h.press("targetNoDeath")
    expect("target can't die: floor 1", h.w.i32(E1 + 0x16C) == 1)
    h.press("targetNoDeath")
    expect("target can't die again: floor back", h.w.i32(E1 + 0x16C) == -99999)
    h.press("targetOneHp"); a = h.w.i32(E1 + 0x168); h.press("targetFullHp")
    expect("target 1 HP, full HP", a == 1 and h.w.i32(E1 + 0x168) == 300, a)
    t = h.press("targetKill")
    expect("kill target: HP 0", h.w.i32(E1 + 0x168) == 0 and "killed Kobold" in t, t)
    h.close()
    h = Harness(World(lock=None)); h.enable(); h.tick(2)
    expect("not locked on, search off: the Target row says how to get one", "needs Find enemies on" in h.desc(ID_TARGET),
           h.desc(ID_TARGET))
    h.press("enemySearch"); h.tick(4)
    n, b = len(h.writes), h.beeps
    t = h.press("targetKill")
    expect("no target: refused with a beep, nothing written", "no target" in t and len(h.writes) == n and h.beeps == b + 1, t)
    expect("no target: value rows show ??", h.value(101) is None and "none" in h.desc(ID_TARGET), h.desc(ID_TARGET))
    h.w.d(E2 + 0x168, 800); h.tick()
    expect("not locked on: the last enemy hit becomes the target", "| last hit," in h.desc(ID_TARGET) and h.value(101) == 800,
           h.desc(ID_TARGET))
    h.close()
    h = Harness(); h.enable(); h.tick(4); h.press("targetFreeze"); n = len(h.writes)
    h.w.q(GMI + 0xD0, 0); h.tick(); h.w.q(GMI + 0xD0, h.w.pc); h.tick()
    expect("a load drops per-enemy settings without writing", len(h.writes) == n and h.lua("next(DS2PT.mh.frozen)") is None)
    h.close()

    print("all enemies")
    h = Harness(); h.enable(); h.tick(4)
    h.press("enemiesNoDeath"); h.tick(5)
    expect("on (it starts the search itself): every enemy's floor 1; the player, dead objects and other blocks untouched",
           h.w.i32(E1 + 0x16C) == 1 and h.w.i32(E2 + 0x16C) == 1 and h.w.i32(MIN) == -99999
           and h.w.i32(HEAP + 0x6000 + 0x16C) == -99999 and h.w.i32(OTHER + 0x100 + 0x16C) == -99999)
    expect("the Target row says can't die", "can't die" in h.desc(ID_TARGET), h.desc(ID_TARGET))
    h.w.chr(h.w.e3, "CharacterCtrl", 105000, 100, 100, (15.0, 0.0, 20.0)); h.tick(26)
    expect("an enemy that appears later gets it after the next search", h.w.i32(h.w.e3 + 0x16C) == 1)
    h.disable(71)
    expect("off: every floor back", h.w.i32(E1 + 0x16C) == -99999 and h.w.i32(E2 + 0x16C) == -99999 and h.w.i32(h.w.e3 + 0x16C) == -99999)
    h.close()
    h = Harness(); h.enable(); h.tick(4); h.press("enemiesNoDeath"); h.press("playerNoDeath"); h.tick(5)
    was = (h.w.i32(E1 + 0x16C), h.w.i32(MIN))
    h.net = NET_ONLINE; h.tick(41); h.oneshots()
    expect("going online: enemies' and player's floors back, table and entries off", was == (1, 1) and h.w.i32(E1 + 0x16C) == -99999
           and h.w.i32(MIN) == -99999 and not h.active(0) and not h.active(71) and not h.active(11))
    h.close()

    print("messages and speech")
    h = Harness(); h.enable(); h.tick(4)
    h.press("speech"); h.press("playerFullHp")
    expect("spoken feedback on: actions are spoken", "player HP 600" in h.spoken, h.spoken)
    b = h.beeps; h.L.execute("DS2PT.target = nil"); h.press("targetKill")
    expect("spoken feedback on: 'not done' is spoken, no beep", any("not done" in s for s in h.spoken) and h.beeps == b, h.spoken)
    expect("Messages row shows the last message", "not done: no target" in h.desc(ID_MESSAGES), h.desc(ID_MESSAGES))
    h.close()

    print("diagnostics entry")
    h = Harness(); h.enable()
    err = h.enable(82); ran = h.oneshots()
    files = h.files("diag-"); text = open(files[0]).read() if files else ""
    expect("written, entry unticks itself, path in its description", err is None and len(files) == 1 and ran == 1
           and not h.active(82) and "written" in h.desc(82), (err, files, h.desc(82)))
    expect("diagnostics write nothing to the game", not h.writes, h.writes)
    expect("diagnostics: no section failed", "(error:" not in text, [l for l in text.splitlines() if "(error:" in l])
    for label, want in (("lock-on route A to the enemy", f"lock-on target now: {E1:X} [CharacterCtrl] via lock-on\n"),
                        ("its ChrAi: request slot -1, attack 7 in the animation object", "request slot (+35C) -1"),
                        ("animation object fields", "last attack (+50) 7, last attack 50-56 (+54, add 50) 0"),
                        ("classes check ok", "check: ok"),
                        ("2 characters found (not the dead one, the bad HP one, the far block)", "2 found in "),
                        ("hook site: one match at the built-in place", f"pattern matches: 1 (exe+{RVA['hook']:X})"),
                        ("hook site bytes = original", "bytes there now: 8B 8F 5C 03 00 00 41 B0 01"),
                        ("map id", "map id 0A0A0000"),
                        ("GameManagerImp members listed", "+D0: %X [PlayerCtrl]" % PC),
                        ("player body and facing classes", "[hkpRigidBody]"),
                        ("facing class", "[MorphemeChrCtrl]")):
        expect(f"diagnostics: {label}", want in text, want)
    lines = text.splitlines()
    i1 = next((k for k, l in enumerate(lines) if l.startswith(f"  {E1:X} [CharacterCtrl] EnemyParam 101000")), None)
    i2 = next((k for k, l in enumerate(lines) if l.startswith(f"  {E2:X} [PlayerCtrl] EnemyParam 862000")), None)
    expect("diagnostics: characters nearest first, with their AI chain", i1 is not None and i2 is not None and i1 < i2
           and "last attack +50 7 / +54 0" in lines[i1], (i1, i2))
    h.close()
    h = Harness(World(lock="B")); h.enable(); h.enable(82); h.tick(2); text = open(h.files("diag-")[0]).read()
    expect("route B (never worked live) is not used: no lock-on target from it", "lock-on target now: null via none" in text
           and "route B" not in text and h.desc(ID_TARGET).startswith("Target: none"), h.desc(ID_TARGET)); h.close()
    h = Harness(); h.enable(); h.tick(2); h.press("save1"); h.jitter = True
    for o in (0x1A0, 0x1B0, 0x1C0): h.w.fs(h.w.body + o, (50.0, 5.0, 60.0))
    t = h.press("load1"); v = h.w.f32s(h.w.body + 0x230, 3); t2 = h.press("nudge_up")
    expect("teleports while the game's physics moves the body: all copies, kick (restore) / velocity 0 (nudge) and "
           "facing written, no FAILED", "restored" in t and "nudged up" in t2 and "FAILED" not in h.logs()
           and h.w.f32s(h.w.body + 0x1C0, 3) == (10.1, 1.1, 20.1) and v == (0.05, -1.95, 0.05)
           and h.w.f32s(h.w.body + 0x230, 3) == (0.05, 0.05, 0.05), (t, t2, h.w.f32s(h.w.body + 0x1C0, 3), v,
           h.w.f32s(h.w.body + 0x230, 3)))
    h.close()
    h = Harness(World(in_game=False)); h.enable(); h.enable(82); text = open(h.files("diag-")[0]).read()
    expect("diagnostics at the title screen: written, says no player", "(not in game: no player)" in text
           and "not searched: not in game" in text); h.close()
    h = Harness(World(vt_ok=False)); h.enable(); h.enable(82); text = open(h.files("diag-")[0]).read()
    expect("diagnostics: a vtable not where expected is named, no search", "not found where expected: ChrAi" in text
           and "not searched: not found where expected: ChrAi" in text); h.close()
    h = Harness(); h.enable(); h.enable(83)
    expect("folder entry opens Documents\\DS2 Practice Table", any(c[0].endswith("DS2 Practice Table") for c in h.shell)
           and "opened" in h.desc(83), (h.shell, h.desc(83))); h.close()

    print("all passed" if not fails else f"{fails} FAILED")
    return fails


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    if cmd == "rva": rva(sys.argv[2] if len(sys.argv) > 2 else None); sys.exit(0)
    sys.exit(1 if {"build": lambda: build() or 0, "check": check, "test": test}[cmd]() else 0)

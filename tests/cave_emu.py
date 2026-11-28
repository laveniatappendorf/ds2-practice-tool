# cave_emu.py - runs the repeat-attack cave (written by the C# tests to test-logs\cave.bin) in the Unicorn x64 emulator.
# Run after the C# tests: uv run --no-project --python 3.12 --with unicorn python -I tests\cave_emu.py <test-logs folder>
import json, struct, sys
from unicorn import Uc, UC_ARCH_X86, UC_MODE_64
from unicorn.x86_const import *
d = sys.argv[1]
cave = open(d + r"\cave.bin", "rb").read(); J = json.load(open(d + r"\cave.json"))
C, SITE = J["cave"], J["site"]; AI, OTHER = 0x200000000, 0x200001000
fails = 0
def run(table, asked, mask_ids, label, expect_id, expect_hit):
    global fails
    mu = Uc(UC_ARCH_X86, UC_MODE_64)
    mu.mem_map(C, 0x1000); mu.mem_write(C, cave)
    mu.mem_map(SITE & ~0xFFF, 0x2000)
    mu.mem_map(AI, 0x2000); mu.mem_map(0x7000000, 0x10000)
    mu.mem_write(AI + 0x35C, struct.pack("<i", asked))
    mask = 0
    for i in mask_ids: mask |= 1 << i
    mu.mem_write(C + J["offMask"], struct.pack("<Q", mask))
    t = b"".join(struct.pack("<QiI", a, i, 0) for a, i in table)
    mu.mem_write(C + J["offTable"], t); mu.mem_write(C + J["offCount"], struct.pack("<I", len(table)))
    keep = {UC_X86_REG_RBX: 0x1111, UC_X86_REG_RSI: 0x2222, UC_X86_REG_RBP: 0x3333, UC_X86_REG_R9: 0x9999,
            UC_X86_REG_R10: 0xAAAA, UC_X86_REG_R11: 0xBBBB, UC_X86_REG_R12: 0xCCCC, UC_X86_REG_R13: 0xDDDD,
            UC_X86_REG_R14: 0xEEEE, UC_X86_REG_R15: 0xFFFF, UC_X86_REG_RSP: 0x7008000, UC_X86_REG_RDI: AI}
    for r, v in keep.items(): mu.reg_write(r, v)
    mu.reg_write(UC_X86_REG_R8, 0x123400)
    mu.emu_start(C, SITE + 9, count=500)
    rip = mu.reg_read(UC_X86_REG_RIP)
    ecx = struct.unpack("<i", struct.pack("<I", mu.reg_read(UC_X86_REG_RCX) & 0xFFFFFFFF))[0]
    mem = struct.unpack("<i", mu.mem_read(AI + 0x35C, 4))[0]
    hits = struct.unpack("<I", mu.mem_read(C + J["offHits"], 4))[0]
    last = struct.unpack("<i", mu.mem_read(C + J["offLastAsked"], 4))[0]
    r8b = mu.reg_read(UC_X86_REG_R8) & 0xFF
    kept = all(mu.reg_read(r) == v for r, v in keep.items())
    ok = (rip == SITE + 9 and ecx == expect_id and mem == expect_id and hits == (1 if expect_hit else 0) and r8b == 1
          and kept and (last == asked if expect_hit else last == -1) and (mu.reg_read(UC_X86_REG_R8) >> 8) == 0x1234)
    print(("PASS " if ok else "FAIL ") + f"{label}: asked {asked} -> ecx {ecx}, [ai+35C] {mem}, hits {hits}, last asked {last}, r8b {r8b}, "
          f"rip {'site+9' if rip == SITE + 9 else hex(rip)}, other registers kept {kept}")
    fails += not ok
run([], 7, [30, 31], "empty table", 7, False)
run([(AI, 12)], 7, [30, 31], "target in table", 12, True)
run([(AI, 12)], 30, [30, 31], "excluded side step 30", 30, False)
run([(AI, 12)], 31, [30, 31], "excluded side step 31", 31, False)
run([(OTHER, 12)], 7, [30, 31], "another enemy in table", 7, False)
run([(OTHER, 9), (AI, 12)], 70, [30, 31], "second entry, id above 63", 12, True)
run([(OTHER, 9), (OTHER + 8, 3), (AI, 0)], -1, [30, 31], "third entry, latched 0, asked -1", 0, True)
run([(AI, 12)], 0, [0], "id 0 excluded", 0, False)
run([(AI, 12)], 63, [63], "id 63 excluded", 63, False)
print("all pass" if not fails else f"{fails} FAILED")

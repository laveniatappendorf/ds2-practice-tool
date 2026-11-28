"""Make dll\\view\\src\\font.rs: the single-stroke letters the view DLL draws labels with.

The font is Hershey Simplex (A. V. Hershey, U.S. National Bureau of Standards, 1967; public domain), the plotter
font the author picked from the mock-ups on 28 Nov 2026 (tools\\mock_move_label.py, style C). This script takes it from
OpenCV 4's own copy (cv2.pyd): its Simplex table maps ASCII 32-126 to glyph numbers, and its glyph strings are in
Hershey's encoding (two bound letters, then x / y letter pairs, one space between strokes; 'R' = 0).

It is checked before anything is written: every character, and a whole label, is drawn twice, once by OpenCV's
putText and once from the extracted strokes with OpenCV's own placement rules, and the two images must match pixel
for pixel at several sizes. A failed check writes nothing.

Run (OpenCV 5 dropped these fonts, so pin 4.x):
  uv run --no-project --python 3.12 --with "opencv-python-headless>=4.10,<5" --with "numpy<2.3" --with pefile ^
      python -I tools/make_stroke_font.py
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

import cv2
import numpy as np
import pefile

OUT = Path(__file__).resolve().parent.parent / "dll" / "view" / "src" / "font.rs"
FIRST, LAST = 32, 126
SIMPLEX_HEAD = struct.pack("<3i", 4297, 2199, 714)  # flags word, space, '!' (OpenCV's HersheySimplex table)
GLYPH_ONE = b"MWRMNV RMVV PSTS\x00"  # glyph 1, used to find the pointer array
PEN_UP = 127
BASELINE = 9  # OpenCV's base_line for Simplex: (flags & 15)


def extract() -> dict[int, tuple[int, int, list[list[tuple[int, int]]]]]:
    if int(cv2.__version__.split(".")[0]) >= 5:
        sys.exit(f"OpenCV {cv2.__version__} has no Hershey fonts; pin opencv-python-headless<5")
    pyd = next(Path(cv2.__file__).parent.glob("cv2*.pyd"))
    data = pyd.read_bytes()
    pe = pefile.PE(str(pyd), fast_load=True)
    base = pe.OPTIONAL_HEADER.ImageBase

    t = data.find(SIMPLEX_HEAD)
    if t < 0 or data.find(SIMPLEX_HEAD, t + 1) >= 0:
        sys.exit("the Simplex table was not found exactly once")
    table = struct.unpack(f"<{LAST - FIRST + 2}i", data[t:t + 4 * (LAST - FIRST + 2)])

    s = data.find(GLYPH_ONE)
    if s < 0:
        sys.exit("glyph 1 was not found")
    va = base + pe.get_rva_from_offset(s)

    def string_at(ptr: int) -> bytes:
        off = pe.get_offset_from_rva(ptr - base)
        return data[off:data.index(b"\x00", off)]

    # the pointer to glyph 1's string appears once per glyph that has those strokes (identical strings are merged:
    # glyph 27 is the same), so the array is the place where the entry before it points to the empty glyph 0
    starts, p = [], -1
    while (p := data.find(struct.pack("<Q", va), p + 1)) >= 0:
        prev = struct.unpack("<Q", data[p - 8:p])[0]
        try:
            if string_at(prev) == b"":
                starts.append(p - 8)
        except Exception:
            pass
    if len(starts) != 1:
        sys.exit(f"the glyph pointer array was not found exactly once ({len(starts)} candidates)")
    array = starts[0]

    def glyph(n: int) -> bytes:
        return string_at(struct.unpack("<Q", data[array + 8 * n:array + 8 * n + 8])[0])

    out = {}
    for c in range(FIRST, LAST + 1):
        g = glyph(table[c - FIRST + 1])
        left, right = g[0] - ord("R"), g[1] - ord("R")
        strokes, cur = [], []
        i = 2
        while i <= len(g):
            if i == len(g) or g[i] == ord(" "):
                if cur:
                    strokes.append(cur)
                cur = []
                i += 1
            else:
                cur.append((g[i] - ord("R"), g[i + 1] - ord("R")))
                i += 2
        out[c] = (left, right, strokes)
    return out


def draw_ours(img, font, text, org, scale) -> None:
    """OpenCV 4's putText placement (drawing.cpp), with our strokes: 16.16 fixed point, polylines with shift 16."""
    one = 1 << 16
    h = int(round(scale * one))
    vx = org[0] << 16
    vy = (org[1] << 16) - BASELINE * h
    for ch in text:
        left, right, strokes = font[ord(ch)]
        vx -= left * h
        for st in strokes:
            if len(st) > 1:
                pts = np.array([[x * h + vx, y * h + vy] for x, y in st], np.int64).astype(np.int32)
                cv2.polylines(img, [pts.reshape(-1, 1, 2)], False, 255, 1, cv2.LINE_8, 16)
        vx += right * h


def check(font) -> None:
    texts = ["".join(chr(c) for c in range(FIRST, LAST + 1)), "Move 9 - Hop away and lunge", "Move 13 - Beam Attack"]
    texts += [chr(c) for c in range(FIRST, LAST + 1)]
    bad = 0
    for scale in (0.6, 1.0, 1.25, 2.5):
        for text in texts:
            w = int(30 * scale * len(text)) + 40
            hgt = int(40 * scale) + 20
            a = np.zeros((hgt, w), np.uint8)
            b = np.zeros((hgt, w), np.uint8)
            org = (10, int(30 * scale) + 5)
            cv2.putText(a, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, 255, 1, cv2.LINE_8)
            draw_ours(b, font, text, org, scale)
            if not np.array_equal(a, b):
                bad += 1
                if bad <= 5:
                    print(f"MISMATCH scale {scale} text {text[:20]!r}: {int((a != b).sum())} pixels")
    if bad:
        sys.exit(f"{bad} checks failed: font.rs not written")
    print(f"check: {4 * len(texts)} drawings match OpenCV's own pixel for pixel")


def write(font) -> None:
    points: list[int] = []
    rows = []
    for c in range(FIRST, LAST + 1):
        left, right, strokes = font[c]
        start = len(points) // 2
        for k, st in enumerate(strokes):
            if k:
                points += [PEN_UP, PEN_UP]
            for x, y in st:
                points += [x - left, BASELINE - y]  # x from the glyph's left edge, y up from the baseline
        rows.append((c, right - left, start, len(points) // 2 - start))
    cap = BASELINE - min(y for _, _, ss in [font[ord("H")]] for st in ss for _, y in st)
    lines = [
        "//! The view DLL's label font: Hershey Simplex (A. V. Hershey, U.S. National Bureau of Standards, 1967; public",
        "//! domain), single-stroke letters for ASCII 32-126.",
        "//! GENERATED by tools\\make_stroke_font.py from OpenCV 4's copy, checked pixel for pixel against OpenCV's own",
        "//! drawing. Do not edit; run the script again.",
        "//! Units: x from the glyph's left edge, y up from the baseline; capitals are CAP units tall. POINTS holds x, y",
        "//! pairs; a pair (PEN_UP, PEN_UP) ends one stroke and starts the next.",
        "",
        f"pub const CAP: f32 = {cap}.0;",
        f"pub const PEN_UP: i8 = {PEN_UP};",
        f"pub const FIRST: u8 = {FIRST};",
        f"pub const LAST: u8 = {LAST};",
        "",
        "/// advance (units), first point, point count (pen-up pairs included)",
        "#[derive(Clone, Copy)]",
        "pub struct Glyph {",
        "    pub advance: u8,",
        "    pub start: u16,",
        "    pub count: u16,",
        "}",
        "",
        f"pub const GLYPHS: [Glyph; {LAST - FIRST + 1}] = [",
    ]
    for c, adv, start, count in rows:
        name = repr(chr(c))
        lines.append(f"    Glyph {{ advance: {adv}, start: {start}, count: {count} }}, // {name}")
    lines.append("];")
    lines.append("")
    lines.append(f"pub const POINTS: [i8; {len(points)}] = [")
    for i in range(0, len(points), 24):
        lines.append("    " + ", ".join(str(v) for v in points[i:i + 24]) + ",")
    lines.append("];")
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {OUT} ({LAST - FIRST + 1} glyphs, {len(points) // 2} points, cap {cap} units)")


def main() -> None:
    font = extract()
    check(font)
    write(font)


if __name__ == "__main__":
    main()

"""Mock-ups of an on-screen move label ("Move 9 - Hop away and lunge") drawn the ways the view DLL could draw it.

Nothing here talks to the game. It takes one frame of a recorded boss clip (2560 x 1440, the game's own size in
the author's recordings) and draws the label on it, so the label is the size it would be on screen when the image is
viewed at 100 %.

Styles (A-C use only line drawing, the call the view DLL already uses live; D needs filled triangles, a call the
game's draw context has (vtable +58, triangle list) but the DLL has never used):
  A  stroke letters, one line (the DLL's "thin")
  B  stroke letters, 9 one-pixel offset copies (the DLL's "thick" is 9 copies)
  C  B with a black edge drawn first (more offset copies in black), still lines only
  D  filled letters on a dark panel (a font baked into triangles)
The stroke font is OpenCV 4's Hershey Simplex, the classic single-stroke plotter font; lines are drawn without
anti-aliasing, as the game's debug lines may well be (not checked). OpenCV 5 swapped the Hershey fonts for filled
TrueType ones under the same names, so the script refuses to run on it (the first run, 28 Nov, used 5.0 by mistake
and drew filled letters).

Run:
  uv run --no-project --with "opencv-python-headless<5" --with numpy --with pillow python -I tools/mock_move_label.py
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

CLIPS = Path(r"E:\DS2\DS2 Boss Move Renders\DS2 Boss Move Clips\Sir Alonne (c6800)\Live fight 2026-11-24")
CLIP = CLIPS / "c6800_09_hop_away_and_lunge.mp4"
FRAME_AT = 0.5  # seconds into the clip (clip time)
OUT = Path(__file__).resolve().parent.parent / "mockups" / "move-label"
LABEL = "Move 9 - Hop away and lunge"

# where the label goes on the 2560 x 1440 frame: above Alonne's head, and a fixed screen spot (top centre)
HEAD = (840, 262)        # centre of the label, just above the head in this frame
SCREEN = (1280, 96)      # top centre

WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
FONT = cv2.FONT_HERSHEY_SIMPLEX
SCALE = 1.25             # cap height about 28 px, a little bigger than the game's own boss-name text


def grab_frame() -> np.ndarray:
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", str(FRAME_AT), "-i", str(CLIP), "-frames:v", "1",
         "-f", "image2pipe", "-vcodec", "png", "-"],
        check=True, capture_output=True).stdout
    img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
    if img is None or img.shape[:2] != (1440, 2560):
        sys.exit(f"unexpected frame from {CLIP}")
    return img


def origin(centre: tuple[int, int], text: str) -> tuple[int, int]:
    (w, h), _ = cv2.getTextSize(text, FONT, SCALE, 1)
    return centre[0] - w // 2, centre[1] + h // 2


def stroke(img: np.ndarray, centre, offsets, colour) -> None:
    x, y = origin(centre, LABEL)
    for dx, dy in offsets:
        cv2.putText(img, LABEL, (x + dx, y + dy), FONT, SCALE, colour, 1, cv2.LINE_8)


ONE = [(0, 0)]
NINE = [(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)]                 # the DLL's "thick"
EDGE = [(dx, dy) for dx in range(-3, 4) for dy in range(-3, 4) if max(abs(dx), abs(dy)) >= 2]


def style_a(img, c): stroke(img, c, ONE, WHITE)
def style_b(img, c): stroke(img, c, NINE, WHITE)


def style_c(img, c):
    stroke(img, c, EDGE, BLACK)
    stroke(img, c, NINE, WHITE)


def style_d(img, c):
    pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    font = ImageFont.truetype(r"C:\Windows\Fonts\segoeuib.ttf", 38) if Path(
        r"C:\Windows\Fonts\segoeuib.ttf").exists() else ImageFont.truetype(r"C:\Windows\Fonts\arialbd.ttf", 38)
    d = ImageDraw.Draw(pil)
    d.fontmode = "1"  # no anti-aliasing: filled triangles would have hard edges too
    l, t, r, b = d.textbbox((0, 0), LABEL, font=font)
    w, h = r - l, b - t
    x, y = c[0] - w // 2, c[1] - h // 2
    pad = 14
    panel = Image.new("RGBA", pil.size, (0, 0, 0, 0))
    ImageDraw.Draw(panel).rectangle((x - pad, y - pad, x + w + pad, y + h + pad), fill=(0, 0, 0, 190))
    pil = Image.alpha_composite(pil.convert("RGBA"), panel)
    d = ImageDraw.Draw(pil)
    d.fontmode = "1"
    d.text((x - l, y - t), LABEL, font=font, fill=(255, 255, 255, 255))
    img[:] = cv2.cvtColor(np.array(pil.convert("RGB")), cv2.COLOR_RGB2BGR)


STYLES = [
    ("A", "thin lines", style_a),
    ("B", "thick lines (9 copies)", style_b),
    ("C", "thick lines + black edge", style_c),
    ("D", "filled letters on a dark panel", style_d),
]


def caption(img: np.ndarray, text: str) -> None:
    """a small grey tag in the corner so the files can't be mixed up; not part of the mock-up."""
    cv2.rectangle(img, (0, 1400), (900, 1440), (40, 40, 40), -1)
    cv2.putText(img, text, (12, 1430), cv2.FONT_HERSHEY_PLAIN, 1.6, (200, 200, 200), 1, cv2.LINE_AA)


def main() -> None:
    if int(cv2.__version__.split(".")[0]) >= 5:
        sys.exit(f"OpenCV {cv2.__version__} has no Hershey stroke fonts; run with opencv-python-headless<5")
    OUT.mkdir(parents=True, exist_ok=True)
    base = grab_frame()
    cv2.imwrite(str(OUT / "0_no_label.png"), base)
    crops = []
    for key, name, fn in STYLES:
        for where, centre in (("head", HEAD), ("screen", SCREEN)):
            img = base.copy()
            fn(img, centre)
            if where == "head":
                x0, y0 = HEAD[0] - 460, HEAD[1] - 90
                crops.append((f"{key}  {name}", img[y0:y0 + 230, x0:x0 + 920].copy()))
            caption(img, f"mock-up {key}: {name}, {'above the boss' if where == 'head' else 'fixed screen spot'}")
            cv2.imwrite(str(OUT / f"{key}_{where}.png"), img)
    # one sheet of the four above-head crops at 1:1, for a quick side-by-side
    rows = []
    for title, crop in crops:
        bar = np.full((44, crop.shape[1], 3), 32, np.uint8)
        cv2.putText(bar, title, (10, 31), cv2.FONT_HERSHEY_DUPLEX, 0.9, (230, 230, 230), 1, cv2.LINE_AA)
        rows += [bar, crop]
    cv2.imwrite(str(OUT / "compare_1to1.png"), np.vstack(rows))
    print(f"wrote {len(list(OUT.glob('*.png')))} images to {OUT}")


if __name__ == "__main__":
    main()

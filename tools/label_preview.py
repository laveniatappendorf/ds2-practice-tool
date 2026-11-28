"""Draw the view DLL's own label output onto a real game frame, to compare with the mock-ups.

tools\\view_test.py, run with DS2PT_LABEL_PREVIEW=<file>, writes the label lines the DLL drew in its first label check
(projected to screen pixels through the test's camera at 2560 x 1440). This script draws those lines, 1 pixel wide
and not smoothed, onto the Alonne frame the mock-ups used, with the boss's head at the same place. It shows the DLL's
geometry, not the game's rendering (smoothing, colour grading and depth are only known from a live run).

  set DS2PT_LABEL_PREVIEW=%TEMP%\\label_lines.txt && uv run --python 3.12 --no-project python tools\\view_test.py
  uv run --no-project --python 3.12 --with "opencv-python-headless>=4.10,<5" --with "numpy<2.3" python -I ^
      tools\\label_preview.py %TEMP%\\label_lines.txt
"""
import ast
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
FRAME = ROOT / "mockups" / "move-label" / "0_no_label.png"
OUT = ROOT / "mockups" / "move-label"
HEAD_AT = (840, 300)  # Alonne's head in that frame (2560 x 1440)


def main() -> None:
    data = ast.literal_eval(Path(sys.argv[1]).read_text())
    frame = cv2.imread(str(FRAME))
    hx, hy = data["head"]
    lines = data["lines"]
    img = frame.copy()
    for i in range(0, len(lines) - 1, 2):
        (x0, y0, c), (x1, y1, _) = lines[i], lines[i + 1]
        # screen pixels: x right / y up from the head -> image: x right / y down
        a = (int(round((HEAD_AT[0] + x0 - hx) * 16)), int(round((HEAD_AT[1] - (y0 - hy)) * 16)))
        b = (int(round((HEAD_AT[0] + x1 - hx) * 16)), int(round((HEAD_AT[1] - (y1 - hy)) * 16)))
        cv2.line(img, a, b, tuple(int(255 * v) for v in c[2::-1]), 1, cv2.LINE_8, 4)
    cv2.imwrite(str(OUT / "dll_output_full.png"), img)
    x0, y0 = HEAD_AT[0] - 460, HEAD_AT[1] - 130
    crop = img[y0:y0 + 230, x0:x0 + 920]
    zoom = cv2.resize(img[HEAD_AT[1] - 52:HEAD_AT[1] - 2, HEAD_AT[0] - 330:HEAD_AT[0] - 30], None, fx=3, fy=3, interpolation=cv2.INTER_NEAREST)
    bar = np.full((44, crop.shape[1], 3), 32, np.uint8)
    cv2.putText(bar, f"view DLL 0.12 output (offline test), {len(lines)} vertices", (10, 31), cv2.FONT_HERSHEY_DUPLEX, 0.8, (230, 230, 230), 1, cv2.LINE_AA)
    zoom = cv2.copyMakeBorder(zoom, 0, 0, 0, crop.shape[1] - zoom.shape[1], cv2.BORDER_CONSTANT, value=(32, 32, 32))
    cv2.imwrite(str(OUT / "dll_output.png"), np.vstack([bar, crop, zoom]))
    print(f"wrote {OUT / 'dll_output.png'} and dll_output_full.png ({len(lines)} vertices)")


if __name__ == "__main__":
    main()

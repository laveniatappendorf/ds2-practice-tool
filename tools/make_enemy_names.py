r"""make_enemy_names.py - builds ..\enemy-names.json (EnemyParam id -> name) for the target panel (2026-11-06).
Names: the community enemy-defences sheet (EnemyDefenses tab: name, EnemyParam id), then the Boss Arena's
bosses.json boss names on top (they name the fight's EnemyParam rows).
Run: uv run --no-project --python 3.12 --with openpyxl python -I tools\make_enemy_names.py"""
import json, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
src = open(r"E:\DS2\Research\DS2 Scholar PC\tools\placements_pc.py", encoding="utf-8").read()
SHEET = eval(re.search(r"^SHEET\s*=\s*(.+)$", src, re.M).group(1))
import openpyxl
names = {}
ws = openpyxl.load_workbook(SHEET, read_only=True, data_only=True)["EnemyDefenses"]
for row in list(ws.iter_rows(values_only=True))[1:]:
    if row[0] and row[1]:
        try: names[int(row[1])] = str(row[0]).strip()
        except (TypeError, ValueError): pass
n_sheet = len(names)
for b in json.load(open(r"E:\DS2\DS2 Boss Arena\bosses.json", encoding="utf-8")):
    for e in b.get("enemies", []): names[int(e)] = b["name"]
out = os.path.join(os.path.dirname(HERE), "enemy-names.json")
json.dump({str(k): v for k, v in sorted(names.items())}, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
print(f"{len(names)} names ({n_sheet} from the sheet) -> {out}")

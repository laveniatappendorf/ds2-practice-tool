r"""make_moves.py - builds ..\moves.json: for every enemy, the attack ids the "force an attack" picker offers,
with what we know about each one (2026-11-20, for the move picker in the target panel).

Sources, both already built:
  * E:\DS2\Research\DS2 Scholar PC\findings\unused_attacks_pc.tsv (tools\unused_attacks_pc.py, PC rows): per spawn kind,
    every attack set up in the enemy's behaviour rows, whether the AI ever requests it, whether the animation
    network routes it, its animation name, and the ids the scripts request (combos included).
  * E:\DS2\DS2 Boss Move Renders\DS2 Boss Move Clips\DS2 boss moves.xlsx (Moves tab): the draft move names
    written while reviewing the 626 rendered boss clips. 37 bosses only; everything else gets no draft name.

An attack is offered when the behaviour rows set it up, OR the AI scripts request it (the Rotten's 1, 2 and 3 are
requested but have no damage row: they are its arm routines), OR it is a combo id 50-56 the scripts request.

Names: this file's "draft" is the clip sheet's draft name, which has NOT been reviewed yet. Names the author types go in
move-names.json, which this script never writes - it only reports what is in it. move-names.json wins in the tool.

Run: uv run --no-project --python 3.12 --with openpyxl python -I -X utf8 tools\make_moves.py
"""
import csv, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TSV = r"E:\DS2\Research\DS2 Scholar PC\findings\unused_attacks_pc.tsv"
XLSX = r"E:\DS2\DS2 Boss Move Renders\DS2 Boss Move Clips\DS2 boss moves.xlsx"
OUT = os.path.join(ROOT, "moves.json")
NAMES = os.path.join(ROOT, "move-names.json")
REMIXED = r"E:\DS2\DS2 Boss Arena\remixed\remixed.json"   # the Boss Arena's copied bosses (clones + alphas)

# clip-sheet rows that are not a move of their own: the second blended animation, and the grab's follow-up
SKIP_TYPES = ("Other version", "Grab follow-up")


def short_anim(text):
    """'a65_15_1020_Attack_15_2_1 a65_15_1010_Attack_15_1_1' -> 'Attack_15_1_1': the first piece of the move (the
    lowest a65_<id>_<nnnn>), with the hash the animation dump puts on unused names (_un_1a400e0d) taken off."""
    for part in sorted(text.split()):
        m = re.search(r"(Attack_\w+)", part)
        if m:
            return re.sub(r"_un_[0-9a-f]{8}$", "", m.group(1))
    return ""


def drafts_from_clips():
    """{model ref: {attack id: draft name}} from the clip sheet, best row per id."""
    if not os.path.exists(XLSX):
        print(f"note: {XLSX} not found; no draft names")
        return {}
    import openpyxl
    ws = openpyxl.load_workbook(XLSX, read_only=True, data_only=True)["Moves"]
    rows = list(ws.iter_rows(values_only=True))
    hdr = {str(h): i for i, h in enumerate(rows[0])}
    out = {}
    for r in rows[1:]:
        ref, aid, kind, name = r[hdr["Ref"]], r[hdr["Attack id"]], r[hdr["Type"]] or "", r[hdr["Move name (draft)"]]
        if not ref or aid is None or not name:
            continue
        if any(kind.startswith(s) for s in SKIP_TYPES):
            continue
        out.setdefault(str(ref), {}).setdefault(int(aid), str(name).strip())
    return out


def main():
    if not os.path.exists(TSV):
        sys.exit(f"{TSV} not found (run unused_attacks_pc.py in DS2 Scholar PC first)")
    drafts = drafts_from_clips()

    enemies = {}        # enemy id -> {"name", "model", moves: {id: {...}}}
    for row in csv.DictReader(open(TSV, encoding="utf-8"), delimiter="\t"):
        if row["build"] != "PC":
            continue
        eid = int(row["enemy"])
        e = enemies.setdefault(eid, {"name": row["name"], "model": "", "moves": {}})
        behaviour = row["behaviour"].strip()
        if behaviour.isdigit() and not e["model"]:
            e["model"] = "c%04d" % (int(behaviour) // 100)   # the animation network, as unused_attacks_pc.py reads it

        # the attack this line is about: set up in a behaviour row
        aid = int(row["attack"])
        anim = short_anim(row["animations (PC)"])
        m = e["moves"].setdefault(aid, {})
        m["group"] = m.get("group") or row["param group"]
        m["anim"] = m.get("anim") or anim
        m["routed"] = m.get("routed", False) or row["network (PC)"].strip() == "routed"
        m["shot"] = m.get("shot", False) or bool(row["bullet ids"].strip()) or "Shot" in anim
        m["used"] = m.get("used", False) or row["requested"].strip() == "yes"

        # every id the scripts ask for, including ones no behaviour row sets up, and the combos
        for part in row["ids the scripts request"].split():
            if part.isdigit():
                e["moves"].setdefault(int(part), {})["used"] = True
        for part in row["combos requested (id=action)"].split():
            if "=" in part:
                cid, action = part.split("=", 1)
                if cid.isdigit() and action.isdigit():
                    c = e["moves"].setdefault(int(cid), {})
                    c["used"] = True
                    c["combo"] = int(action)

    # enemies the table misses because their attacks come through weapon slots, not EnemyParam's behaviour row:
    # the blue Smelter Demon (305200, generator 905 in m50_36) points at behaviour row 305020, which sets up no attacks;
    # its rows are 305001 / 305011 (Research\DS2 Scholar PC\findings\blue-smelter-attack11-pause.md). It shares the red
    # Smelter's model (c3050), so it takes the red's list until unused_attacks_pc.py follows weapon slots (19 Dec 2026,
    # found when the picker showed nothing for him in L11).
    ALIASES = {305200: (305000, "Smelter Demon (Boss, blue, DLC; list copied from 305000)")}
    for eid, (src, name) in ALIASES.items():
        if eid not in enemies and src in enemies:
            enemies[eid] = {"name": name, "model": enemies[src]["model"],
                            "moves": {k: dict(v) for k, v in enemies[src]["moves"].items()}}

    # draft names from the clip sheet, matched by the enemy's animation network
    named = 0
    for e in enemies.values():
        d = drafts.get(e["model"], {})
        for aid, m in e["moves"].items():
            name = d.get(aid) or (d.get(m["combo"]) if m.get("combo") in d else None)
            if name:
                m["draft"] = name
                named += 1

    # the Boss Arena's remixed bosses (copies of a boss with other games' moves on a new enemy id): each takes its
    # original's list, without the original's draft names or animation names, since the moves are different ones.
    # This used to be a patch on app\moves.json only (anim_port\practice_moves.py), so every run of this script
    # dropped them: the 19 Dec 2026 Smelter rebuild did, and the picker showed nothing for Crucible Dragonslayer
    # (20 Dec 2026). Names typed in the tool for a copy are kept under the copy's own model (c6251 ...).
    copies = 0
    if os.path.exists(REMIXED):
        spec = json.load(open(REMIXED, encoding="utf-8"))
        clones = {c["to_enemy"]: c for c in spec.get("clones", [])}
        for a in spec.get("alphas", []):
            c = clones.get(a["to_enemy"])
            src = enemies.get(a["from_enemy"])
            if not c or not src or a["to_enemy"] in enemies:
                print(f"note: remixed {a.get('name')} ({a['to_enemy']}) not added")
                continue
            moves = {k: {f: v for f, v in m.items() if f not in ("draft", "anim")} for k, m in src["moves"].items()}
            enemies[a["to_enemy"]] = {"name": f"{a['name']} (Boss Arena remix; list copied from {a['from_enemy']})",
                                      "model": "c%04d" % c["to_chr"], "moves": moves}
            copies += 1
    else:
        print(f"note: {REMIXED} not found; no Boss Arena remixed bosses")
    print(f"{copies} Boss Arena remixed bosses added")

    out = {
        "_note": "Generated by tools/make_moves.py - do not hand-edit. Your own move names go in move-names.json, "
                 "which the tool uses in place of the drafts here. The drafts come from the boss clip sheet and "
                 "have not been reviewed yet.",
        "enemies": {
            str(eid): {
                "name": e["name"],
                "model": e["model"],
                "moves": [
                    # false flags and empty strings are left out: the tool reads a missing key as false
                    dict(id=aid, **{k: v for k, v in sorted(m.items()) if v not in (False, "")})
                    for aid, m in sorted(e["moves"].items())
                ],
            }
            for eid, e in sorted(enemies.items())
        },
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)

    moves = sum(len(e["moves"]) for e in enemies.values())
    print(f"{len(enemies)} enemies, {moves} attacks ({named} with a draft name from the clip sheet) -> {OUT}")
    if os.path.exists(NAMES):
        try:
            have = json.load(open(NAMES, encoding="utf-8"))
            n = sum(len(v) for k, v in have.items() if not k.startswith("_") and isinstance(v, dict))
            print(f"move-names.json: {n} names of your own (left alone)")
        except Exception as ex:
            print(f"move-names.json: could not read it ({ex})")
    else:
        print("move-names.json: not there yet; the tool writes one when you rename a move")


if __name__ == "__main__":
    main()

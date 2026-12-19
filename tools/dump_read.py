"""dump_read.py - read the view DLL's F10 shape dumps from its log and put them side by side.

The view DLL (dll\\view, F10 or the window's "Write this frame's shapes") writes every hitbox, every nearby character's
hit model (the hurtbox) and the gap from each hitbox to each character to its log. One dump is a page of numbers; P1
(DLL-PLAN.md section 6: bombs, F1, then F2 + F10 a frame at a time) gives a dozen of them. This puts them in one
place:

  per dump      the characters (HP, the player's roll i-frame counter), each hitbox (damage id, normal / phantom,
                whose it is, shape) and its gaps; a hitbox touching its own attacker is marked "own" (it can't hit them)
  timeline      for two or more dumps from one game session: the game step of each (view DLL 0.11.1 on; older ones
                have none, so dumps are taken as one frame apart), HP per character and the gaps, then for each
                character whose HP dropped: the first frame a hitbox touched it and the frame the HP dropped
  params        (with --params) each damage id against its DAMAGE_PARAM row (Enemy / Player / SystemDamageParam in
                the Scholar PC regulation): shape, radius and length, and normal / phantom (phantom = cycle_period > 0
                or hitbox_expand_speed > 0, found in the exe 2 Nov); V1 "by numbers" without DebugManager

  uv run --python 3.12 python tools\\dump_read.py [log] [--session N] [--params] [--last N]
      log       default app\\run\\ds2pt_view.log (the window's copy), else dll\\run\\ds2pt_view.log (the injector's)
      --session N   only game session N (1 = the first "ds2pt_view ... loaded" in the log; default: all with dumps)
      --last N      only the last N dumps of each session
  uv run --python 3.12 python tools\\dump_read.py selftest

Reads the log only; never touches the game. Written 11 Nov 2026 (night) for P1 and V1."""
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LOGS = [os.path.join(ROOT, "app", "run", "ds2pt_view.log"), os.path.join(ROOT, "dll", "run", "ds2pt_view.log")]
PARAMDEF = r"E:\DS2\Research\DS2 Network Test\tools"          # paramdef.py (SmithBox DS2S defs)
REGULATION = r"E:\DS2\Research\DS2 Scholar PC\regulation"     # SOTFS 1.0.3.0's params
DAMAGE_TABLES = ("EnemyDamageParam", "PlayerDamageParam", "SystemDamageParam")

NUM = r"-?\d+(?:\.\d+)?"
V3 = rf"\(({NUM}) ({NUM}) ({NUM})\)"
RX = dict(
    banner=re.compile(r"^---- ds2pt_view (\S+) .*loaded at ([0-9A-F]+)"),
    head=re.compile(r"^==== shape dump (\d+): display frame (\d+)(?:, game step (\d+|unknown))?, time (PAUSED|running), "
                    r"speed (\d+) %; (\d+) hitboxes, (\d+) characters within 50 m, (\d+) bodies"),
    empty=re.compile(r"^==== shape dump (\d+): no game manager"),
    end=re.compile(r"^==== end of shape dump (\d+)"),
    hitbox=re.compile(r"^hitbox H(\d+): damage id (\d+), (phantom|normal), layer (\d+) group (\d+)"),
    place=re.compile(r"^  (contact|drawn)(?: \(unreadable[^)]*\))?\s+(.*)$"),
    char=re.compile(r"^character C(\d+): (?:(the player)|param (-?\d+)) at ([0-9A-F]+), HP (-?\d+) / (-?\d+) \(min (-?\d+)\)"
                    r"(?:, roll i-frame counter (-?\d+))?"),
    part=re.compile(r"^  C(\d+) (part|ragdoll) (\d+): layer (\d+) group (\d+), (.*)$"),
    gaps=re.compile(r"^  H(\d+) \((\d+)\):(.*)$"),
    gap=re.compile(rf"C(\d+) part (\d+) ({NUM}) m( TOUCH)?"),
)
SHAPES = [("sphere", re.compile(rf"^sphere r ({NUM}) at {V3}")),
          ("capsule", re.compile(rf"^capsule r ({NUM}) a {V3} b {V3}")),
          ("box", re.compile(rf"^box half {V3} at {V3}")),
          ("other", re.compile(rf"^shape type (\d+) at {V3}"))]


def shape(text):
    for kind, rx in SHAPES:
        m = rx.match(text.strip())
        if not m:
            continue
        v = [float(x) for x in m.groups()]
        if kind == "sphere":
            return dict(kind=kind, r=v[0], a=v[1:4], b=v[1:4], length=0.0)
        if kind == "capsule":
            return dict(kind=kind, r=v[0], a=v[1:4], b=v[4:7], length=math.dist(v[1:4], v[4:7]))
        if kind == "box":
            return dict(kind=kind, half=v[0:3], a=v[3:6], b=v[3:6])
        return dict(kind=f"type {int(v[0])}", a=v[1:4], b=v[1:4])
    return dict(kind="?", text=text.strip())


# ------------------------------------------------------------------------------------------------------------ parsing
def parse(lines):
    """[session] with session = {version, at, dumps: [dump]}; a dump = {n, frame, step, paused, speed, hits, chars,
    gaps, complete}"""
    sessions, cur, d, last = [], None, None, None
    for raw in lines:
        line = raw.rstrip("\r\n")
        m = RX["banner"].match(line)
        if m:
            cur = dict(version=m.group(1), at=m.group(2), dumps=[])
            sessions.append(cur); d = None
            continue
        if cur is None:                                   # a log that starts mid-way
            cur = dict(version="?", at="?", dumps=[]); sessions.append(cur)
        m = RX["head"].match(line)
        if m:
            step = m.group(3)
            d = dict(n=int(m.group(1)), frame=int(m.group(2)), step=int(step) if step and step != "unknown" else None,
                     paused=m.group(4) == "PAUSED", speed=int(m.group(5)), counts=tuple(int(x) for x in m.groups()[5:8]),
                     hits=[], chars=[], gaps={}, complete=False)
            cur["dumps"].append(d); last = None
            continue
        if RX["empty"].match(line):
            d = None
            continue
        if d is None:
            continue
        m = RX["end"].match(line)
        if m:
            d["complete"] = True; d = None
            continue
        m = RX["hitbox"].match(line)
        if m:
            last = dict(h=int(m.group(1)), id=int(m.group(2)), phantom=m.group(3) == "phantom", layer=int(m.group(4)),
                        group=int(m.group(5)), contact=None, drawn=None)
            d["hits"].append(last)
            continue
        m = RX["place"].match(line)
        if m and last is not None and "hits" in d:
            last[m.group(1)] = shape(m.group(2))
            continue
        m = RX["char"].match(line)
        if m:
            d["chars"].append(dict(c=int(m.group(1)), player=bool(m.group(2)), param=int(m.group(3)) if m.group(3) else None,
                                   addr=m.group(4), hp=int(m.group(5)), max=int(m.group(6)), min=int(m.group(7)),
                                   iframes=int(m.group(8)) if m.group(8) is not None else None, groups=set(), parts=0))
            last = None
            continue
        m = RX["part"].match(line)
        if m:
            c = next((x for x in d["chars"] if x["c"] == int(m.group(1))), None)
            if c is not None and m.group(2) == "part":
                c["parts"] += 1
                if int(m.group(4)) == 3:
                    c["groups"].add(int(m.group(5)))
            continue
        m = RX["gaps"].match(line)
        if m:
            d["gaps"][int(m.group(1))] = {int(g.group(1)): (float(g.group(3)), int(g.group(2)))
                                          for g in RX["gap"].finditer(m.group(3))}
    return sessions


# ------------------------------------------------------------------------------------------------------------- params
def load_params():
    """{damage id: (table, row)} from the Scholar PC regulation, or None (and why) if it can't be read here"""
    try:
        sys.path.insert(0, PARAMDEF)
        import paramdef as pd
    except Exception as e:                                # noqa: BLE001 - any failure just means no param column
        return None, f"paramdef.py not found in {PARAMDEF} ({e})"
    out = {}
    for t in DAMAGE_TABLES:
        p = os.path.join(REGULATION, t + ".param")
        try:
            P = pd.load(p)
        except Exception as e:                            # noqa: BLE001
            return None, f"can't read {p} ({e})"
        for i, r in P.rows.items():
            out.setdefault(i, []).append((t, pd.decode(P, r)))
    return out, None


def param_check(h, rows):
    """one line: the hitbox against its DAMAGE_PARAM row"""
    found = rows.get(h["id"]) if rows else None
    if not found:
        return "no row in Enemy / Player / SystemDamageParam"
    t, r = found[0]
    s = h["contact"] or h["drawn"] or {}
    want = {0: "sphere", 1: "capsule"}.get(r["hitbox_shape"], f"shape {r['hitbox_shape']}")
    expand = r["hitbox_expand_speed"] > 0
    phantom = r["cycle_period"] > 0 or expand
    bits = [f"{t}: {want} r {r['hitbox_radius_mult']:g}" + (f" length {r['hitbox_length_mult']:g}" if want == "capsule" else "")]
    if r["cycle_period"] > 0:
        bits.append(f"hits every {r['cycle_period']:g} s")
    if expand:
        bits.append(f"expands (speed {r['hitbox_expand_speed']:g}, max {r['hitbox_max_size']:g})")
    verdict = []
    if s.get("kind") in ("sphere", "capsule"):
        verdict.append("shape " + ("same" if s["kind"] == want else f"DIFFERENT (drawn {s['kind']})"))
        if expand:
            verdict.append(f"radius {s['r']:.3f} (growing)")
        elif abs(s["r"] - r["hitbox_radius_mult"]) <= 0.002:
            verdict.append("radius same")
        else:
            verdict.append(f"radius {s['r']:.3f} = x{s['r'] / r['hitbox_radius_mult']:.3f}" if r["hitbox_radius_mult"] else
                           f"radius {s['r']:.3f}")
        if want == "capsule" and s["kind"] == "capsule":
            L = r["hitbox_length_mult"]
            verdict.append("length same" if abs(s["length"] - L) <= 0.002 else
                           (f"length {s['length']:.3f} = x{s['length'] / L:.3f}" if L else f"length {s['length']:.3f}"))
    verdict.append(("phantom" if h["phantom"] else "normal") + (" as the param says" if h["phantom"] == phantom else
                   f" but the param says {'phantom' if phantom else 'normal'}"))
    if len(found) > 1:
        verdict.append("also in " + ", ".join(t for t, _ in found[1:]))
    return "; ".join(bits) + " -> " + ", ".join(verdict)


# ------------------------------------------------------------------------------------------------------------- report
def names_for(session):
    """a stable short name per character address across the session's dumps: "player", "103010", "103010#2" """
    names, seen = {}, {}
    for d in session["dumps"]:
        for c in d["chars"]:
            if c["addr"] in names:
                continue
            base = "player" if c["player"] else (str(c["param"]) if c["param"] is not None else "?")
            seen[base] = seen.get(base, 0) + 1
            names[c["addr"]] = base if seen[base] == 1 else f"{base}#{seen[base]}"
    return names


def owner_of(h, d):
    """the character whose hit model has the hitbox's collision group (the attacker), or None"""
    return next((c for c in d["chars"] if h["group"] in c["groups"]), None)


def place_text(s):
    if not s:
        return "?"
    if s["kind"] == "sphere":
        return f"sphere r {s['r']:.3f}"
    if s["kind"] == "capsule":
        return f"capsule r {s['r']:.3f} length {s['length']:.3f}"
    if s["kind"] == "box":
        return "box half (" + " ".join(f"{x:.3f}" for x in s["half"]) + ")"
    return s["kind"]


def step_text(d):
    return f"game step {d['step']}" if d["step"] is not None else "game step not logged (DLL before 0.11.1)"


def report_dump(d, names, rows, out):
    by_c = {c["c"]: c for c in d["chars"]}
    out.append(f"  dump {d['n']}: {step_text(d)}, display frame {d['frame']}, {'PAUSED' if d['paused'] else 'running'}, "
               f"speed {d['speed']} %" + ("" if d["complete"] else "  (INCOMPLETE: the log ends inside it)"))
    for c in d["chars"]:
        extra = f", roll i-frame counter {c['iframes']}" + (" (protected)" if c["iframes"] else "") if c["player"] else ""
        out.append(f"    {names[c['addr']]:<12} HP {c['hp']} / {c['max']}{extra}  [{c['parts']} parts, group "
                   f"{'/'.join(str(g) for g in sorted(c['groups'])) or '?'}]")
    if not d["hits"]:
        out.append("    no hitboxes")
    for h in d["hits"]:
        who = owner_of(h, d)
        line = (f"    hitbox {h['id']} {'phantom' if h['phantom'] else 'normal '} by {names[who['addr']] if who else 'group ' + str(h['group'])}: "
                f"{place_text(h['contact'])}")
        if h["drawn"] and h["contact"] and h["drawn"].get("a") and h["contact"].get("a"):
            line += f"; drawn place {math.dist(h['drawn']['a'], h['contact']['a']):.3f} m from contact"
        out.append(line)
        g = d["gaps"].get(h["h"], {})
        if g:
            parts = []
            for ck, (gap, part) in sorted(g.items(), key=lambda kv: kv[1][0]):
                c = by_c.get(ck)
                own = c is not None and who is not None and c["addr"] == who["addr"]
                parts.append(f"{names[c['addr']] if c else 'C' + str(ck)} {gap:+.3f} m (part {part})"
                             + (" TOUCH" if gap <= 0 else "") + (" own" if own else ""))
            out.append("      gaps: " + "; ".join(parts))
        if rows is not None:
            out.append("      param: " + param_check(h, rows))


def same_picture(a, b):
    """every hitbox in the same place and every HP the same: nothing ran between the two dumps"""
    key = lambda d: ([(h["id"], tuple((h["contact"] or {}).get("a") or ()), tuple((h["contact"] or {}).get("b") or ()))
                      for h in d["hits"]], sorted((c["addr"], c["hp"]) for c in d["chars"]))
    return key(a) == key(b)


def timeline(s, names, out):
    dumps = [d for d in s["dumps"] if d["complete"]]
    if len(dumps) < 2:
        return
    known = all(d["step"] is not None for d in dumps)
    out.append("")
    out.append("  timeline" + ("" if known else " (no step counts in this DLL's dumps: taken as one game frame apart, "
                                              "which only holds if every F2 had its F10)"))
    hp_all = {}
    for d in dumps:
        for c in d["chars"]:
            hp_all.setdefault(c["addr"], []).append(c["hp"])
    touched = set()
    for d in dumps:
        by_c = {c["c"]: c for c in d["chars"]}
        for h in d["hits"]:
            who = owner_of(h, d)
            for ck, (gap, _) in d["gaps"].get(h["h"], {}).items():
                c = by_c.get(ck)
                if c and gap <= 0.5 and not (who and who["addr"] == c["addr"]):
                    touched.add(c["addr"])
    keep = [a for a, hps in hp_all.items() if len(set(hps)) > 1 or a in touched]
    player = next((c["addr"] for d in dumps for c in d["chars"] if c["player"]), None)
    if player and player not in keep:
        keep.insert(0, player)
    prev, prev_d = None, None
    for k, d in enumerate(dumps):
        step = d["step"] if known else k
        delta = "" if prev is None else (f" (+{step - prev})" if step - prev != 1 else "")
        if prev is not None and step == prev:
            delta = " (SAME frame as the last dump)"
        elif not known and prev_d is not None and d["hits"] and same_picture(prev_d, d):
            delta = " (nothing moved since the last dump: probably the same frame)"
        prev, prev_d = step, d
        by_addr = {c["addr"]: c for c in d["chars"]}
        hp = []
        for a in keep:
            c = by_addr.get(a)
            if c is None:
                hp.append(f"{names[a]} -")
            else:
                hp.append(f"{names[a]} {c['hp']}" + (f" i-frames {c['iframes']}" if c["player"] and c["iframes"] else ""))
        gaps = []
        by_c = {c["c"]: c for c in d["chars"]}
        for h in d["hits"]:
            who = owner_of(h, d)
            for ck, (gap, _) in d["gaps"].get(h["h"], {}).items():
                c = by_c.get(ck)
                if c is None or c["addr"] not in keep or (who and who["addr"] == c["addr"]):
                    continue
                gaps.append(f"{h['id']}{' (ph)' if h['phantom'] else ''} -> {names[c['addr']]} {gap:+.3f}" + (" TOUCH" if gap <= 0 else ""))
        label = f"step {step}" if known else f"frame {k}"
        out.append(f"    dump {d['n']:>3}  {label}{delta}:  HP " + ", ".join(hp) + ("  |  " + "; ".join(gaps) if gaps else ""))
    # for each character whose HP dropped: the first frame a hitbox (not its own) touched it, and the drop
    out.append("")
    for a in keep:
        series = [(d, next((c for c in d["chars"] if c["addr"] == a), None)) for d in dumps]
        series = [(k, d, c) for k, (d, c) in enumerate(series) if c is not None]
        drop = next(((k, d, c, pc) for (pk, pd_, pc), (k, d, c) in zip(series, series[1:]) if c["hp"] < pc["hp"]), None)
        if drop is None:
            continue
        k, d, c, pc = drop
        first = None
        for kk, dd, cc in series:
            if kk > k:
                break
            by_c = {x["c"]: x for x in dd["chars"]}
            for h in dd["hits"]:
                who = owner_of(h, dd)
                for ck, (gap, part) in dd["gaps"].get(h["h"], {}).items():
                    x = by_c.get(ck)
                    if x and x["addr"] == a and gap <= 0 and not (who and who["addr"] == a):
                        first = first or (kk, dd, h, gap, part)
        st = lambda kk, dd: dd["step"] if known else kk
        line = f"  {names[a]}: HP {pc['hp']} -> {c['hp']} first seen in dump {d['n']} ({'step' if known else 'frame'} {st(k, d)})"
        if first is None:
            line += "; no hitbox was seen touching it before that (missed frames, or the touch was outside 2 m / a box)"
        else:
            kk, dd, h, gap, part = first
            lag = st(k, d) - st(kk, dd)
            line += (f"; first TOUCH in dump {dd['n']} ({'step' if known else 'frame'} {st(kk, dd)}) by {h['id']} "
                     f"({'phantom' if h['phantom'] else 'normal'}, gap {gap:+.3f} m, part {part}) -> "
                     + ("HP dropped on the TOUCH frame" if lag == 0 else f"HP dropped {lag} frame{'s' if lag != 1 else ''} after the first TOUCH"))
            if not known:
                line += " (frames counted by dumps: unsure)"
        out.append(line)


def report(sessions, only=None, last=None, rows=None, why=None):
    out = []
    with_dumps = [(i, s) for i, s in enumerate(sessions, 1) if s["dumps"] and (only is None or i == only)]
    if not with_dumps:
        return ["no shape dumps in this log" + (f" for session {only}" if only else "")]
    if rows is None and why:
        out.append(f"(params: {why})")
    for i, s in with_dumps:
        dumps = s["dumps"][-last:] if last else s["dumps"]
        names = names_for(dict(dumps=dumps))
        out.append(f"session {i}: ds2pt_view {s['version']} loaded at {s['at']}, {len(s['dumps'])} dump(s)"
                   + (f", the last {len(dumps)} shown" if len(dumps) != len(s["dumps"]) else ""))
        for d in dumps:
            report_dump(d, names, rows, out)
        timeline(dict(dumps=dumps), names, out)
        out.append("")
    return out


# ----------------------------------------------------------------------------------------------------------- selftest
def synthetic():
    """a P1-shaped log in the DLL's own words: a bomb (60570000 normal, then 60570010 phantom) on a hollow, one frame
    per dump; the phantom touches on step 1003 and the HP drops on step 1003"""
    L = ["---- ds2pt_view 0.11.1 (hitboxes, ...) loaded at 7FFF00000000, thread 1"]

    def dump(n, step, hits, hp, gaps, iframes=0):
        L.append(f"==== shape dump {n}: display frame {5000 + 7 * n}, game step {step}, time PAUSED, speed 100 %; "
                 f"{len(hits)} hitboxes, 2 characters within 50 m, 22 bodies")
        L.append("contact = where the physics has it this frame; drawn = ...")
        for k, (did, ph, r) in enumerate(hits, 1):
            L.append(f"hitbox H{k}: damage id {did}, {'phantom' if ph else 'normal'}, layer 26 group 33, record {k - 1}")
            L.append(f"  contact sphere r {r:.3f} at (1.000 2.000 3.000)")
            if not ph:
                L.append(f"  drawn   sphere r {r:.3f} at (1.100 2.000 3.000)")
        L.append(f"character C1: the player at 7FF47F149A40, HP 1875 / 2505 (min -99999), roll i-frame counter {iframes}")
        L.append("  C1 part 0: layer 3 group 33, sphere r 0.125 at (0.000 1.000 0.000)")
        L.append(f"character C2: param 103010 at 7FF47C092310, HP {hp} / 200 (min -99999)")
        L.append("  C2 part 0: layer 3 group 35, sphere r 0.125 at (1.000 2.000 3.000)")
        L.append("  C2 ragdoll 0: layer 5 group 35, sphere r 0.125 at (1.000 2.000 3.000)")
        L.append("gaps from each hitbox (contact place) to each character's nearest hit-model part, within 2 m:")
        for k, g in enumerate(gaps, 1):
            L.append(f"  H{k} ({hits[k - 1][0]}):" + "".join(f" C{c} part {p} {v:.3f} m" + (" TOUCH;" if v <= 0 else ";") for c, p, v in g)
                     if g else f"  H{k} ({hits[k - 1][0]}): nobody within 2 m")
        L.append(f"==== end of shape dump {n}")
    dump(1, 1000, [(60570000, False, 0.25)], 200, [[(2, 0, 0.6)]])
    L.append("window: shape dump asked for (written on the next drawn frame)")
    dump(2, 1001, [(60570000, False, 0.25)], 200, [[(2, 0, 0.2), (1, 0, -0.1)]])
    dump(3, 1002, [(60570010, True, 0.5)], 200, [[(2, 0, 0.05)]])
    dump(4, 1003, [(60570010, True, 0.7)], 200 - 0, [[(2, 0, -0.15)]])
    dump(5, 1004, [(60570010, True, 0.9)], 120, [[(2, 0, -0.35)]])
    return L


def selftest():
    fails = 0

    def check(name, ok, got=None):
        nonlocal fails
        print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else f"\n      {got!r}"))
        fails += not ok
    S = parse(synthetic())
    check("one session, five dumps, all complete", len(S) == 1 and len(S[0]["dumps"]) == 5 and all(d["complete"] for d in S[0]["dumps"]),
          [(len(s["dumps"])) for s in S])
    d4 = S[0]["dumps"][3]
    check("dump 4: game step 1003, a phantom, the hollow's gap -0.150 (part 0), group 35",
          d4["step"] == 1003 and d4["hits"][0]["phantom"] and d4["gaps"][1][2] == (-0.15, 0) and d4["chars"][1]["groups"] == {35}, d4)
    out = "\n".join(report(S))
    check("the bomb's own thrower is marked, not counted as a touch", "player -0.100 m (part 0) TOUCH own" in out, out)
    check("timeline line per dump with step and HP", "dump   4  step 1003:  HP player 1875, 103010 200  |  60570010 (ph) -> 103010 -0.150 TOUCH" in out, out)
    # the drop is in dump 5 (step 1004), the first touch in dump 4 (step 1003): one frame after
    check("conclusion: first TOUCH step 1003 by the phantom, HP drop seen at step 1004, one frame after",
          "103010: HP 200 -> 120 first seen in dump 5 (step 1004); first TOUCH in dump 4 (step 1003) by 60570010 (phantom, gap -0.150 m, part 0) -> HP dropped 1 frame after the first TOUCH" in out, out)
    L = synthetic()
    L = [l.replace("HP 120 / 200", "HP 200 / 200") if "dump 5" in l or "HP 120" in l else l for l in L]
    L = [l.replace("game step 1004", "game step 1003") for l in L]
    out2 = "\n".join(report(parse(L)))
    check("two dumps of the same game step are flagged", "(SAME frame as the last dump)" in out2, out2)
    L = [l.replace(", game step 1000", "").replace(", game step 1001", "").replace(", game step 1002", "")
         .replace(", game step 1003", "").replace(", game step 1004", "") for l in synthetic()]
    out3 = "\n".join(report(parse(L)))
    check("an older DLL without step counts: dumps taken as frames, with the caveat",
          "taken as one game frame apart" in out3 and "(frames counted by dumps: unsure)" in out3, out3)
    L = [l for l in L if not l.startswith("==== shape dump 5") and "dump 5" not in l]
    k = next(i for i, l in enumerate(L) if l.startswith("==== shape dump 4"))
    e = next(i for i, l in enumerate(L) if l.startswith("==== end of shape dump 4"))
    L += [l.replace("shape dump 4", "shape dump 6") for l in L[k:e + 1]]
    out4 = "\n".join(report(parse(L)))
    check("an older DLL, two dumps with nothing moved: called probably the same frame",
          "dump   6  frame 4 (nothing moved since the last dump: probably the same frame)" in out4, out4)
    cut = synthetic()[:-3]
    check("a log that ends inside a dump: shown as incomplete, left out of the timeline",
          "INCOMPLETE" in "\n".join(report(parse(cut))))
    h = dict(id=110301010, phantom=False, contact=dict(kind="capsule", r=0.4, length=0.6, a=[0, 0, 0], b=[0.6, 0, 0]), drawn=None)
    rows = {110301010: [("EnemyDamageParam", dict(hitbox_shape=1, hitbox_radius_mult=0.4, hitbox_length_mult=0.6, cycle_period=0.0,
                                                  hitbox_expand_speed=0.0, hitbox_max_size=0.0))]}
    check("param check: the 11 Nov hollow swing matches its row", param_check(h, rows) ==
          "EnemyDamageParam: capsule r 0.4 length 0.6 -> shape same, radius same, length same, normal as the param says",
          param_check(h, rows))
    h2 = dict(h, id=60570010, phantom=False, contact=dict(kind="sphere", r=0.7, length=0, a=[0, 0, 0], b=[0, 0, 0]))
    rows[60570010] = [("PlayerDamageParam", dict(hitbox_shape=0, hitbox_radius_mult=0.5, hitbox_length_mult=0.0, cycle_period=0.0,
                                                 hitbox_expand_speed=0.25, hitbox_max_size=1.3))]
    check("param check: an expanding row seen as normal is called out", "but the param says phantom" in param_check(h2, rows)
          and "growing" in param_check(h2, rows), param_check(h2, rows))
    print("all passed" if not fails else f"{fails} FAILED")
    return fails


def main(argv):
    if argv[:1] == ["selftest"]:
        return 1 if selftest() else 0
    args, only, last, want_params = [], None, None, False
    it = iter(argv)
    for a in it:
        if a == "--session":
            only = int(next(it))
        elif a == "--last":
            last = int(next(it))
        elif a == "--params":
            want_params = True
        else:
            args.append(a)
    path = args[0] if args else next((p for p in LOGS if os.path.exists(p)), LOGS[0])
    if not os.path.exists(path):
        print(f"no log at {path}")
        return 1
    with open(path, encoding="utf-8", errors="replace") as f:
        sessions = parse(f)
    rows, why = load_params() if want_params else (None, None)
    print(f"view log: {path}")
    print("\n".join(report(sessions, only, last, rows, why)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

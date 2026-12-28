"""The finished-model check: python tests/test_measure.py  (or: python -m pytest tests/test_measure.py)

1. Good parts pass: every example, and variants that cover the lid styles, countersinks and mounts.
2. Planted faults are caught: a part is built from a spec with one deliberate error and measured against the
   right spec, the way a fault in the geometry code would look. Every one must fail.
Takes about a minute: each case is a real CAD build.
"""
import copy, json, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from build123d import export_stl   # noqa: E402
import checks, families, measure   # noqa: E402

EX = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted((ROOT / "examples").glob("*.json"))}


def built(spec, design_ok=True):
    """Build the parts and export them the way run.py does."""
    checks.validate_spec(spec)
    fam = families.get(spec)
    d, parts = fam.build(copy.deepcopy(spec))
    errs = fam.design_checks(d)[0]
    assert design_ok is False or not errs, f"bad test spec: {errs}"
    out = Path(tempfile.mkdtemp(prefix="partgen-measure-"))
    stls = {}
    for name, part in parts.items():
        stls[name] = out / f"{name}.stl"
        export_stl(part, str(stls[name]), tolerance=0.01, angular_tolerance=0.1)
    return stls


def changed(name, fn):
    s = copy.deepcopy(EX[name])
    fn(s["params"])
    return s


def first(p, face, shape=None):
    return next(c for c in p["cutouts"] if (c["face"] == "lid") == (face == "lid") and shape in (None, c["shape"]))


def variants():
    yield from EX.items()
    yield "on_top lid, countersunk", changed("esp32_devkit_box", lambda p: p["lid"].update(countersink=True, thickness=3))
    yield "plug lid", changed("esp32_devkit_box", lambda p: (p.update(lid={"style": "plug"}), p["inner"].update(z=30)))
    snap = "snap_lid_fit_test"
    yield "snap on all sides, on its defaults, longer front to back", changed(snap, lambda p: p.update(
        inner={"x": 27, "y": 60, "z": 10}, lid={"style": "plug", "snap": True, "snap_sides": 4, "pry_slot": "left"}))
    for face in ("front", "right"):
        yield f"snap on all sides, pry slot at the {face}", changed(snap, lambda p: p["lid"].update(pry_slot=face))
    yield "snug box, snap on the sides without an opening", changed("esp32_devkit_snug_box", lambda p: p["lid"].update(
        snap_sides=4, pry_slot="right"))
    yield "flush lid, posts only", changed("esp32_devkit_box_flush", lambda p: p["lid"].update(ledge=0, countersink=False))
    yield "header box, countersunk and turned over", changed(
        "esp32_s3_headers_box", lambda p: p["lid"].update(countersink=True, thickness=3))
    yield "plate, both mounts, M3", changed("relay_pir_plate_din", lambda p: p["mount"].update(type="both", screw="M3"))
    yield "plate, plain holes", changed("relay_pir_plate", lambda p: p["mount"].update(countersink=False))
    yield "plate on a bar", changed("relay_pir_plate_din", lambda p: p.update(
        mount={"type": "bar_clip", "bar": {"thickness": 6.4, "height": 40.2}}))
    yield "bar clip, small bar", changed("bar_clip_fit_test", lambda p: p.update(bar={"thickness": 4, "height": 25}))
    yield "bar clip, big bar", changed("bar_clip_fit_test", lambda p: p.update(bar={"thickness": 12, "height": 80}, width=20))
    yield "bar clip, board on its defaults", changed("gy521_bar_clip", lambda p: p.update(
        {"board": {"holes_apart": 20, "hole_screw": "M2.5"}, "width": 27.5}))
    for face in ("front", "back", "left", "right"):
        yield f"off-center hole in the {face} wall", changed("esp32_devkit_box", lambda p: p.update(
            cutouts=[{"face": face, "shape": "circle", "center": [18, 12], "diameter": 5}]))


def move(c, du=0, dv=0):
    c["center"] = [c["center"][0] + du, c["center"][1] + dv]


def faults():
    box, hdr, peg, plt, snug = ("esp32_devkit_box", "esp32_s3_headers_box", "esp32_devkit_headers_box",
                                "relay_pir_plate", "esp32_devkit_snug_box")
    side = changed(box, lambda p: p.update(cutouts=[{"face": "left", "shape": "circle", "center": [15, 12], "diameter": 6}]))

    def bad(spec, fn):
        s = copy.deepcopy(spec)
        fn(s["params"])
        return spec, s

    yield ("left wall hole mirrored", *bad(side, lambda p: p["cutouts"][0].update(center=[p["inner"]["y"] - 15, 12])))
    yield ("wall hole on the wrong side", *bad(side, lambda p: p["cutouts"][0].update(face="right")))
    yield ("wall hole 0.2 mm too high", *bad(side, lambda p: move(p["cutouts"][0], dv=0.2)))
    yield ("radius used as diameter", *bad(side, lambda p: p["cutouts"][0].update(diameter=3)))
    yield ("wall hole missing", *bad(side, lambda p: p.update(cutouts=[])))
    yield ("one hole too many", *bad(side, lambda p: p["cutouts"].append(
        {"face": "right", "shape": "circle", "center": [20, 12], "diameter": 3})))
    yield ("wall opening 1 mm too wide", *bad(EX[box], lambda p: first(p, "wall", "rect").update(
        size=[first(p, "wall", "rect")["size"][0] + 1, first(p, "wall", "rect")["size"][1]])))
    yield ("board hole 0.3 mm off", *bad(EX[box], lambda p: p["pcb"]["holes"][0].__setitem__(0, p["pcb"]["holes"][0][0] + 0.3)))
    yield ("standoffs 1 mm short", *bad(EX[box], lambda p: p["pcb"].update(standoff_height=p["pcb"].get("standoff_height", 5) - 1)))
    yield ("inside 0.3 mm short, outside right", *bad(EX[box], lambda p: (
        p["inner"].update(x=p["inner"]["x"] - 0.3), p.update(wall=p.get("wall", 2) + 0.15))))
    yield ("lid screw holes for M4", *bad(EX[box], lambda p: p["lid"].update(screw="M4")))
    yield ("jumper slots 1 mm along", *bad(EX[hdr], lambda p: p["pcb"]["headers"].update(
        first_pin=p["pcb"]["headers"].get("first_pin", 2) + 1)))
    yield ("open-top notch 0.5 mm along", *bad(EX[hdr], lambda p: move(next(c for c in p["cutouts"] if c.get("open_top")), du=0.5)))
    yield ("open-top notch 0.5 mm deep", *bad(EX[hdr], lambda p: move(next(c for c in p["cutouts"] if c.get("open_top")), dv=-0.5)))
    yield ("pegs too thick", *bad(EX[peg], lambda p: p["pcb"].update(hole_screw="M3")))
    yield ("press peg off the button", *bad(EX[snug], lambda p: move(first(p, "lid", "button"), du=0.5)))
    yield ("press peg too long", *bad(EX[snug], lambda p: first(p, "lid", "button").update(
        press_height=first(p, "lid", "button")["press_height"] - 0.5)))
    yield ("plate standoff 0.3 mm off", *bad(EX[plt], lambda p: p["boards"][0]["offset"].__setitem__(1, p["boards"][0]["offset"][1] + 0.3)))
    clip, gy = "bar_clip_fit_test", "gy521_bar_clip"
    yield ("bar clip 0.2 mm too tall", *bad(EX[clip], lambda p: p["bar"].update(height=p["bar"]["height"] + 0.2)))
    yield ("bar clip 0.2 mm too thin", *bad(EX[clip], lambda p: p["bar"].update(thickness=p["bar"]["thickness"] - 0.2)))
    yield ("clip's board holes 0.3 mm too far apart", *bad(EX[gy], lambda p: p["board"].update(
        holes_apart=p["board"]["holes_apart"] + 0.3)))
    yield ("clip's board screws too deep", *bad(EX[gy], lambda p: p["board"].update(screw_depth=6.1)))
    snap = "snap_lid_fit_test"
    yield ("snap on two sides, not four", *bad(EX[snap], lambda p: p["lid"].update(snap_sides=2)))
    yield ("short snap ridges 0.5 mm too long", *bad(EX[snap], lambda p: p["lid"].update(snap_short_length=9.5)))
    yield ("short snap ridges too low", *bad(EX[snap], lambda p: p["lid"].update(snap_short_catch=0.15)))
    yield ("pry slot missing", *bad(EX[snap], lambda p: p["lid"].update(pry_slot="none")))
    yield ("pry slot on the opposite side", *bad(EX[snap], lambda p: p["lid"].update(pry_slot="front")))
    yield ("plate corner holes too far in", *bad(EX[plt], lambda p: p["mount"].update(inset=7)))


def test_good_parts_pass():
    for name, spec in variants():
        parts, errors, _ = measure.report(spec, built(spec))
        assert not errors, f"{name}: {errors}"
        print(f"  pass    {name} ({sum(p['checks'] for p in parts.values())} measurements)")


def test_planted_faults_are_caught():
    missed = []
    for name, right, wrong in faults():
        _, errors, _ = measure.report(right, built(wrong, design_ok=False))
        print(f"  {'caught' if errors else 'MISSED'}  {name}")
        if not errors:
            missed.append(name)
    assert not missed, missed


def test_parts_that_cannot_go_together():
    spec = changed("esp32_devkit_box", lambda p: (p.update(lid={"style": "plug"}), p["inner"].update(z=30)))
    good = built(spec)
    tight = copy.deepcopy(spec)
    tight["params"]["inner"]["x"] -= 2
    exp = measure_expected(spec)
    assert measure.fit(exp, good) == ([], False)
    deep = max(d for _, d, _ in measure.fit(exp, {**good, "base": built(tight, design_ok=False)["base"]})[0])
    assert deep > measure.OVERLAP, deep
    print(f"  caught  lid too big for its box ({deep:.2f} mm)")


def test_faults_found_on_the_printed_snug_box():
    """24 Dec 2026: its lid tubes touched the board and held the lid open, and one snap ridge was 16 mm off."""
    import enclosure
    spec = EX["esp32_devkit_snug_box"]
    _, errors, warnings = measure.report(spec, built(spec))
    assert not errors and not warnings, (errors, warnings)
    gap, enclosure.TUBE_GAP = enclosure.TUBE_GAP, 0.0
    try:
        assert measure.fit(measure_expected(spec), built(spec))[1], "a lid that touches the board was missed"
    finally:
        enclosure.TUBE_GAP = gap
    print("  caught  lid tubes that touch the board")
    prism = enclosure._snap_prism
    enclosure._snap_prism = lambda L, y, out, z, e: enclosure.Pos(-L if out < 0 else 0, 0, 0) * prism(L, y, out, z, e)
    try:
        _, errors, _ = measure.report(spec, built(spec))
    finally:
        enclosure._snap_prism = prism
    assert any("snap ridge" in e for e in errors) and any("snap groove" in e for e in errors), errors
    print("  caught  snap ridge and groove off center")


def test_faults_in_the_four_sided_snap():
    import enclosure
    spec = EX["snap_lid_fit_test"]
    for name, field, wrong in (("pry slot 1 mm too long", "PRY_LEN", 11.0), ("pry slot 0.3 mm too shallow", "PRY_H", 0.6),
                               ("pry slot stops short of the wall's inside", "PRY_LEDGE", 1.0),
                               ("snap ridges 0.2 mm too low", "SNAP_SLOPE", 0.7)):
        good = getattr(enclosure, field)
        setattr(enclosure, field, wrong)
        try:
            _, errors, _ = measure.report(spec, built(spec))
        finally:
            setattr(enclosure, field, good)
        assert errors, f"{name} was missed"
        print(f"  caught  {name}")


def test_snap_design_checks():
    def run(name, fn):
        fam = families.get(EX[name])
        d = fam.build(changed(name, fn))[0]
        return d, *fam.design_checks(d)[:2]
    d, errs, warns = run("esp32_devkit_snug_box", lambda p: p["lid"].update(snap_sides=4))
    assert not errs and d["snap_blocked"] == ["left"] and [t["side"] for t in d["snap_tabs"]] == ["back", "front", "right"]
    assert any("No snap on the left" in w for w in warns) and any("pry_slot" in w for w in warns), warns
    snap = "snap_lid_fit_test"
    assert run(snap, lambda p: p["lid"].update(snap_short_length=24))[1], "a tab longer than its side"
    assert run(snap, lambda p: p["lid"].update(snap_catch=1.0, lip_depth=2.0))[1], "a ridge taller than the lip"
    assert run(snap, lambda p: p.update(wall=1.2))[1], "a groove that goes nearly through the wall"
    notch = {"face": "back", "shape": "rect", "center": [25.4, 6], "size": [8, 6], "open_top": True}
    assert run(snap, lambda p: p.update(cutouts=[notch]))[1], "a pry slot over a notch"
    assert any("only work with lid style plug" in w for w in run(snap, lambda p: p["lid"].update(style="on_top"))[2])
    print("  caught  snap lid specs that can't work")


def test_faults_in_the_bar_clip():
    """Faults in the clip's own numbers: they aren't in any spec, so they are planted in the geometry code."""
    import bar_clip
    spec = EX["bar_clip_fit_test"]
    for name, field, wrong in (("no pad on the bar", "SQUEEZE", -0.15), ("snap catch too low", "CATCH", 0.5),
                               ("tail too short", "TAIL", 4.0), ("screw pad too far back", "PAD_UP", 6.0)):
        good, use = getattr(bar_clip, field), EX["esp32_devkit_box_bar"] if field == "PAD_UP" else spec
        setattr(bar_clip, field, wrong)
        try:
            _, errors, _ = measure.report(use, built(use))
        finally:
            setattr(bar_clip, field, good)
        assert errors, f"{name} was missed"
        print(f"  caught  {name}")
    box, bar_clip.Box = bar_clip.Box, lambda *a, **k: bar_clip.Pos(500, 500, 0) * box(*a, **k)
    try:
        _, errors, _ = measure.report(spec, built(spec))
    finally:
        bar_clip.Box = box
    assert any("clear of the brim" in e for e in errors), errors
    print("  caught  brim that fills the bar's slot")


def test_bar_clip_design_checks():
    def errors(name, fn):
        fam = families.get(EX[name])
        return fam.design_checks(fam.build(changed(name, fn))[0])[0]
    assert errors("bar_clip_fit_test", lambda p: p.update(bar={"thickness": 3, "height": 20})) == []
    assert errors("gy521_bar_clip", lambda p: p.update(width=17)), "a clip too narrow for its board"
    assert errors("gy521_bar_clip", lambda p: p["board"].update(screw_depth=6.5)), "screws that reach the bar"
    assert errors("esp32_devkit_box_bar", lambda p: p["inner"].update(x=34)), "a box smaller than its clip"
    for bad in ({"type": "bar_clip"}, {"type": "din", "bar": {"thickness": 6.4, "height": 40.2}}):
        try:
            checks.validate_spec(changed("esp32_devkit_box_bar", lambda p: p.update(mount=bad)))
        except checks.jsonschema.ValidationError:
            continue
        raise AssertionError(f"the schema let this mount through: {bad}")
    print("  caught  bar clip specs that can't work")


def measure_expected(spec):
    import expect
    return expect.expected(spec)


if __name__ == "__main__":
    test_good_parts_pass()
    test_planted_faults_are_caught()
    test_parts_that_cannot_go_together()
    test_faults_found_on_the_printed_snug_box()
    test_faults_in_the_four_sided_snap()
    test_snap_design_checks()
    test_faults_in_the_bar_clip()
    test_bar_clip_design_checks()
    print("all ok")

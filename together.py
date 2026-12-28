"""Put the parts of one job on the same print: one STL and one G-code, with the same slicing settings.

    python together.py jobs/<job>            slice only
    python together.py jobs/<job> --queue    slice, then upload to OctoPrint (it never starts the print)
    python together.py jobs/<job> --gap 10   leave 10 mm of clear bed between the brims (default 5)

The parts lie the way they do in their own STLs. The DIN clip and the bar clip are left out: they
must be sliced without a brim, so they need a print of their own.
"""
import argparse, json, sys
from pathlib import Path

import trimesh
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

import slice as slicer   # noqa: E402  (after .env: it reads the slicer path and profiles from there)
from checks import BED   # noqa: E402

GAP = 5.0     # mm of clear bed between the brims


def layout(meshes, gap=GAP, brim=slicer.BRIM_MM):
    """All parts in one row, along whichever bed direction leaves the shorter plate. None if they don't fit."""
    options = []
    for axis in (1, 0):
        at, placed = 0.0, []
        for m in meshes:
            m = m.copy()
            m.apply_translation(-m.bounds[0])
            move = [0.0, 0.0, 0.0]
            move[axis] = at
            m.apply_translation(move)
            at += m.extents[axis] + 2 * brim + gap
            placed.append(m)
        plate = trimesh.util.concatenate(placed)
        if all(plate.extents[i] + 2 * brim <= BED[i] for i in (0, 1)) and plate.extents[2] <= BED[2]:
            options.append(plate)
    return min(options, key=lambda p: max(p.extents[:2]), default=None)


def together(folder, gap=GAP):
    """Returns the slicer's result, with the parts and the files it made."""
    d = Path(folder).resolve()
    spec, report = (json.loads((d / f).read_text(encoding="utf-8")) for f in ("spec.json", "report.json"))
    if not report.get("ok"):
        return {"ok": False, "error": "this job didn't pass its checks, so there's nothing to print"}
    parts = [p for p in report["parts"] if p not in slicer.NO_BRIM_PARTS]
    left_out = [p for p in report["parts"] if p in slicer.NO_BRIM_PARTS]
    plate = layout([trimesh.load(d / f"{spec['name']}_{p}.stl", force="mesh") for p in parts],
                   gap, slicer.brim_mm(spec))
    if plate is None:
        return {"ok": False, "error": f"{' + '.join(parts)} don't fit on the bed together with {gap:g} mm between "
                                     f"the brims: use a smaller --gap or print them separately"}
    # the job number is in the name, so it can't be mistaken for an older version on OctoPrint
    stl = d / f"{spec['name']}_{'_'.join(parts)}_{d.name[:15]}.stl"
    plate.export(stl)
    r = slicer.slice_part(spec, stl, stl.with_suffix(".gcode"))
    return {**r, "parts": parts, "left_out": left_out, "path": str(stl.with_suffix(".gcode")),
            "size_mm": [round(float(v), 1) for v in plate.extents]}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("job")
    ap.add_argument("--queue", action="store_true")
    ap.add_argument("--gap", type=float, default=GAP)
    args = ap.parse_args()
    if not 0 <= args.gap <= 200:
        ap.error("--gap must be from 0 to 200 mm")
    r = together(args.job, args.gap)
    if not r["ok"]:
        sys.exit("Not sliced: " + r["error"])
    print(f"Sliced {' + '.join(r['parts'])} on one plate ({r['size_mm'][0]} x {r['size_mm'][1]} mm), "
          f"{args.gap:g} mm between brims")
    print(f"  {r.get('print_time')}, {r.get('filament_g')} g, brim {r['brim_mm']} mm")
    print(f"  {r['path']}")
    for p in r["left_out"]:
        print(f"  left out: {p} (it needs a print of its own, without a slicer brim)")
    if args.queue:
        import send
        q = send.upload(r["path"], start=False)
        print(f"Queued on OctoPrint, not started: {q['file']}" if q["ok"] else f"NOT queued: {q['error']}")
        sys.exit(0 if q["ok"] else 1)

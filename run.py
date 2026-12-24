"""spec -> validate -> geometry -> STL/STEP -> checks -> measure the STL -> previews.  Slicing and printing are separate steps.

CLI:     python run.py examples/esp32_devkit_box.json [outdir]
Library: run_spec(spec_dict, outdir) -> report dict with ok / stage / errors / warnings
"""
import json, sys
from pathlib import Path
import jsonschema
from build123d import export_stl, export_step

import checks, families, measure, slice as slicer
from render import render
from preview_html import write_preview


def run_spec(spec: dict, outdir) -> dict:
    out = Path(outdir); out.mkdir(parents=True, exist_ok=True)
    (out / "spec.json").write_text(json.dumps(spec, indent=2))

    # 1. Shape of the LLM's JSON. The message is written to be fed straight back to the LLM.
    try:
        checks.validate_spec(spec)
    except jsonschema.ValidationError as e:
        where = "/".join(str(p) for p in e.absolute_path) or "(top level)"
        return _done(out, {"ok": False, "stage": "schema", "errors": [f"{where}: {e.message}"], "warnings": []})

    name = spec["name"]
    # 2. B-rep geometry.  3. Design rules on the numbers.
    fam = families.get(spec)
    try:
        d, parts = fam.build(spec)
    except Exception as e:  # kernel failures (bad boolean, zero-size feature) go back as errors, not 500s
        return _done(out, {"ok": False, "stage": "geometry", "errors": [f"CAD kernel: {e}"], "warnings": []})
    errs, warns = fam.design_checks(d)
    if errs:
        return _done(out, {"ok": False, "stage": "design", "errors": errs, "warnings": warns})

    # 4. Export + check the mesh the slicer will actually see.
    report = {"ok": True, "stage": "built", "errors": [], "warnings": warns, "parts": {}}
    stls = {}
    for part_name, part in parts.items():
        stl = out / f"{name}_{part_name}.stl"
        export_stl(part, str(stl), tolerance=0.01, angular_tolerance=0.1)
        export_step(part, str(out / f"{name}_{part_name}.step"))
        m = checks.mesh_checks(stl)
        if not m["watertight"]:
            report["ok"] = False; report["stage"] = "mesh"
            report["errors"].append(f"{part_name}: mesh is not watertight")
        bed = checks.bed_check(m["bbox_mm"])
        if bed:
            report["ok"] = False; report["stage"] = "mesh"
            report["errors"].append(f"{part_name}: {bed}")
        report["parts"][part_name] = {**m, "brim_mm": slicer.brim_mm(spec, m["bbox_mm"], part_name),
                                      "slice_cmd": slicer.command_str(spec, stl.name, stl.with_suffix('.gcode').name, m["bbox_mm"])}
        stls[part_name] = stl

    # 5. Measure the finished STLs against the spec, without using any number from the geometry code.
    try:
        measured, errs, warns = measure.report(spec, stls)
    except Exception as e:  # a fault in the measuring must not look like a pass, or stop a good part
        report["warnings"].append(f"The finished parts were NOT measured against the spec: {type(e).__name__}: {e}")
    else:
        for part_name, m in measured.items():
            report["parts"][part_name]["measured"] = m
        report["warnings"] += warns
        if errs:
            report["ok"] = False
            report["stage"] = "mesh" if report["errors"] else "measure"
            report["errors"] += errs

    report["material"], report["overrides"] = slicer.overrides(spec)
    report["family"] = spec["family"]
    report["assembly"] = fam.assembly(d)
    report["preview_png"] = Path(render(stls, fam.views(d), out / f"{name}_preview.png")).name
    report["viewer_html"] = Path(write_preview(name, stls, report, out / f"{name}_preview.html")).name
    return _done(out, report)


def _done(out, report):
    (out / "report.json").write_text(json.dumps(report, indent=2))
    return report


if __name__ == "__main__":
    spec_path = sys.argv[1]
    spec = json.loads(Path(spec_path).read_text())
    outdir = Path(sys.argv[2] if len(sys.argv) > 2 else "out") / spec.get("name", "unnamed")
    print(json.dumps(run_spec(spec, outdir), indent=2))

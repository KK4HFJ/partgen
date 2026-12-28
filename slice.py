"""PrusaSlicer CLI wrapper.

Intent -> a whitelisted set of overrides on top of YOUR calibrated profiles. Temperatures, speeds,
retraction, first layer etc. come only from the .ini files -- the LLM can't touch them.

Config (environment / .env):
  PRUSASLICER   path to the CLI. Windows: C:\\Program Files\\Prusa3D\\PrusaSlicer\\prusa-slicer-console.exe
  PROFILE_DIR   folder holding the exported .ini files
  PRINTER_INI, PRINT_INI, FILAMENT_PLA_INI, FILAMENT_PETG_INI, FILAMENT_ASA_INI   file names in PROFILE_DIR
"""
import os, re, shlex, subprocess
from pathlib import Path

STRENGTH = {
    "light":  {"perimeters": 2, "top_solid_layers": 4, "bottom_solid_layers": 3, "fill_density": "10%", "fill_pattern": "gyroid"},
    "normal": {"perimeters": 3, "top_solid_layers": 5, "bottom_solid_layers": 4, "fill_density": "20%", "fill_pattern": "gyroid"},
    "strong": {"perimeters": 5, "top_solid_layers": 6, "bottom_solid_layers": 5, "fill_density": "40%", "fill_pattern": "cubic"},
}


BOOL_KEYS = {"support_material"}


def _env(k, default):
    return os.environ.get(k, default)


def profiles(material):
    pdir = Path(_env("PROFILE_DIR", "profiles"))
    return [pdir / _env("PRINTER_INI", "printer_mk3s.ini"),
            pdir / _env("PRINT_INI", "print_0.20mm_quality.ini"),
            pdir / _env(f"FILAMENT_{material}_INI", f"filament_{material.lower()}.ini")]


BRIM_MM = 5


def part_extents(stl):
    """[x, y, z] size of an STL in mm, or None if the file isn't there."""
    if not stl or not Path(stl).exists():
        return None
    import trimesh
    return [float(v) for v in trimesh.load(stl).extents]


# Parts that must never get a slicer brim, because it would fill a slot that opens to the outside: the DIN clip's
# spring slot, and the bar clip's slot for the bar. Both clips have their own brim in the model.
NO_BRIM_PARTS = {"din_clip", "bar_clip"}


def part_of(spec, stl):
    """Part name from an STL path named <spec name>_<part>.stl."""
    stem = Path(stl).stem
    return stem[len(spec["name"]) + 1:] if stem.startswith(spec["name"] + "_") else stem


def brim_mm(spec, extents=None, part=None):
    """Brim width for one part: always on. This printer's smooth PEI sheet is worn and parts without a brim
    have come loose mid-print (the rule here: a brim on every print). Only an explicit print.brim = "off",
    which the user has to ask for, turns it off."""
    pr = spec.get("print", {})
    if part in NO_BRIM_PARTS:
        return 0
    return 0 if pr.get("brim", "auto") == "off" else BRIM_MM


def overrides(spec, extents=None, part=None):
    pr = spec.get("print", {})
    material = pr.get("material", "PLA")
    if pr.get("outdoor") and material == "PLA":
        material = "PETG"  # PLA creeps in sun and heat
    o = dict(STRENGTH[pr.get("strength", "normal")])
    o["support_material"] = 0  # both parts are designed support-free
    if extents is not None:   # per part: the brim depends on the part's shape
        o["brim_width"] = brim_mm(spec, extents, part)
        o["brim_type"] = "outer_only"
        # The Prusa profile leaves a 0.1 mm gap so the brim peels off easily; then the brim only holds itself
        # down and the part's corners still lift (seen on the MK3S+). Join it to the part.
        o["brim_separation"] = 0
    return material, o


def build_cmd(spec, stl, gcode, extents=None):
    material, o = overrides(spec, extents if extents is not None else (part_extents(stl) or []), part_of(spec, stl))
    cmd = [_env("PRUSASLICER", "prusa-slicer"), "--export-gcode"]
    for ini in profiles(material):
        cmd += ["--load", str(ini)]
    for k, v in o.items():
        flag = k.replace('_', '-')
        if k in BOOL_KEYS:  # PrusaSlicer CLI booleans are flags: --x / --no-x (a value would be read as a file)
            cmd.append(f"--{flag}" if v else f"--no-{flag}")
        else:
            cmd += [f"--{flag}", str(v)]
    return cmd + ["--output", str(gcode), str(stl)]


def command_str(spec, stl, gcode, extents=None):
    return " ".join(shlex.quote(c) for c in build_cmd(spec, stl, gcode, extents))


STAT_KEYS = {
    "estimated printing time (normal mode)": "print_time",
    "filament used [g]": "filament_g",
    "filament used [mm]": "filament_mm",
    "filament_type": "filament_type",
}


def gcode_stats(path):
    """PrusaSlicer writes its summary as '; key = value' comments at the end of the file."""
    with open(path, "rb") as f:
        f.seek(0, 2); f.seek(max(0, f.tell() - 200_000))
        tail = f.read().decode("utf-8", "replace")
    stats = {}
    for line in tail.splitlines():
        m = re.match(r";\s*(.+?)\s*=\s*(.+)$", line)
        if m and m.group(1) in STAT_KEYS:
            stats[STAT_KEYS[m.group(1)]] = m.group(2).strip()
    return stats


def slice_part(spec, stl, gcode, timeout=600):
    material, _ = overrides(spec)
    missing = [str(p) for p in profiles(material) if not p.exists()]
    if missing:
        return {"ok": False, "error": "missing profile file(s): " + ", ".join(missing)}
    try:
        extents = part_extents(stl)
        r = subprocess.run(build_cmd(spec, stl, gcode, extents), capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        return {"ok": False, "error": f"PrusaSlicer not found at {_env('PRUSASLICER', 'prusa-slicer')}"}
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"slicing took over {timeout} s"}
    if r.returncode != 0 or not Path(gcode).exists():
        tail = (r.stderr or r.stdout or "").strip().splitlines()[-8:]
        return {"ok": False, "error": "PrusaSlicer failed: " + " | ".join(tail)}
    return {"ok": True, "gcode": Path(gcode).name, "bytes": Path(gcode).stat().st_size,
            "brim_mm": brim_mm(spec, extents, part_of(spec, stl)), **gcode_stats(gcode)}

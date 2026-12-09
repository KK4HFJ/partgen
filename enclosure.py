"""Parametric two-part enclosure: base with corner screw bosses + PCB standoffs, flat screw-down lid.

The lid either sits on top of the walls (style on_top) or drops in between them, flush with the wall tops
(style flush): then the bosses stop one lid thickness down and an optional ledge runs round the inside.

Origin: center of the base, bottom face at z=0. Base prints opening-up, lid prints flat -- no supports.
"""
from build123d import (Align, Box, Cylinder, Cone, Part, Plane, Pos, Rot, RectangleRounded, extrude, loft)

C, MIN, MAX = Align.CENTER, Align.MIN, Align.MAX

# Self-tapping pilot / through-clearance / head diameter (mm), tuned for FDM plastic
SCREWS = {
    "M2":   {"pilot": 1.6, "clear": 2.4, "head": 4.0},
    "M2.5": {"pilot": 2.0, "clear": 2.9, "head": 5.0},
    "M3":   {"pilot": 2.5, "clear": 3.4, "head": 6.0},
    "M4":   {"pilot": 3.3, "clear": 4.5, "head": 8.0},
}
BOSS_WALL = 2.4      # plastic around a pilot hole
LID_MEAT = 2.0       # flush lid: plastic left between the screw head (or clearance hole) and the lid's edge
PILOT_DEPTH = 10.0   # max depth of lid-screw holes


def resolve(spec: dict) -> dict:
    """Fill defaults and derive every dimension the geometry and the checks need."""
    p = spec["params"]
    d = {
        "ix": p["inner"]["x"], "iy": p["inner"]["y"], "iz": p["inner"]["z"],
        "wall": p.get("wall", 2.0), "floor": p.get("floor", 2.0),
        "r": p.get("corner_radius", 3.0), "clr": p.get("clearance", 0.2),
        "lid_t": p.get("lid", {}).get("thickness", 2.0),
        "lid_screw": SCREWS[p.get("lid", {}).get("screw", "M3")],
        "csk": p.get("lid", {}).get("countersink", False),
        "flush": p.get("lid", {}).get("style", "on_top") == "flush",
        "pcb": p.get("pcb"), "cutouts": p.get("cutouts", []),
        "din": p.get("mount", {}).get("type", "none") == "din",
    }
    d["ox"], d["oy"] = d["ix"] + 2 * d["wall"], d["iy"] + 2 * d["wall"]
    d["oz"] = d["floor"] + d["iz"]
    d["ri"] = max(d["r"] - d["wall"], 0.5)
    # Flush lid: it sits lid_t below the wall tops, on the bosses and the ledge
    d["ledge"] = p.get("lid", {}).get("ledge", 1.5) if d["flush"] else 0
    d["lid_seat"] = d["oz"] - d["lid_t"] if d["flush"] else d["oz"]   # z of the lid's underside
    d["usable_z"] = d["lid_seat"] - d["floor"]                        # floor to lid underside
    d["boss_r"] = d["lid_screw"]["pilot"] / 2 + BOSS_WALL
    # Boss centers sink BOSS_SINK into both inner walls of each corner. Exactly tangent
    # cylinders give the mesher edges shared by >2 triangles -> non-manifold STL.
    BOSS_SINK = 0.6
    bx, by = d["ix"] / 2 - d["boss_r"] + BOSS_SINK, d["iy"] / 2 - d["boss_r"] + BOSS_SINK
    if d["flush"]:
        # The flush lid stops `clr` short of the walls: pull the screws in until the head (or the clearance hole)
        # has LID_MEAT of lid round it. The boss is then tied back into the corner by a fill block.
        s = d["lid_screw"]
        feat = s["head"] / 2 if d["csk"] else s["clear"] / 2
        bx = min(bx, d["ix"] / 2 - d["clr"] - feat - LID_MEAT)
        by = min(by, d["iy"] / 2 - d["clr"] - feat - LID_MEAT)
    d["bosses"] = [(sx * bx, sy * by) for sx in (-1, 1) for sy in (-1, 1)]
    d["boss_reach"] = max(d["ix"] / 2 - bx, d["iy"] / 2 - by) + d["boss_r"]   # wall to the boss's far side
    import din   # here, not at the top: din imports SCREWS from this module
    # DIN clip screws through the floor, world XY (box center = 0,0); cavity coords for the checks
    d["din_holes"] = din.plate_holes() if d["din"] else []
    d["din_screw"] = SCREWS[din.SCREW]
    if d["pcb"]:
        pcb = d["pcb"]
        pcb.setdefault("thickness", 1.6); pcb.setdefault("standoff_height", 5)
        pcb.setdefault("component_height", 10); pcb.setdefault("hole_screw", "M2.5")
    return d


def cav(d, u, v):
    """Cavity-corner (u, v) -> world XY."""
    return -d["ix"] / 2 + u, -d["iy"] / 2 + v


def _cutout_tool(d, c):
    face, (u, v) = c["face"], c["center"]
    depth = d["wall"] * 3 if face != "lid" else d["lid_t"] * 3
    if c["shape"] == "rect":
        w, h = c["size"]
    else:
        w = h = c["diameter"]

    if face == "lid":
        x, y = cav(d, u, v)
        tool = (Box(w, h, depth) if c["shape"] == "rect" else Cylinder(w / 2, depth))
        return Pos(x, y, d["lid_t"] / 2) * tool

    z = d["floor"] + v
    if face in ("front", "back"):
        x = -d["ix"] / 2 + u
        y = (-1 if face == "front" else 1) * (d["iy"] / 2 + d["wall"] / 2)
        tool = Box(w, depth, h) if c["shape"] == "rect" else Rot(90, 0, 0) * Cylinder(w / 2, depth)
    else:
        y = -d["iy"] / 2 + u
        x = (-1 if face == "left" else 1) * (d["ix"] / 2 + d["wall"] / 2)
        tool = Box(depth, w, h) if c["shape"] == "rect" else Rot(0, 90, 0) * Cylinder(w / 2, depth)
    return Pos(x, y, z) * tool


def _ledge(d) -> Part:
    """Ring round the inside of the walls, top at the lid seat, 45-degree underside (prints without support)."""
    L, top = d["ledge"], d["lid_seat"]
    H = 1.2 * (L + 0.2)          # rise > run, so the underside is a bit steeper than 45 degrees
    outer = Pos(0, 0, top - H) * extrude(RectangleRounded(d["ix"] + 0.2, d["iy"] + 0.2, d["ri"] + 0.1), H)
    lo = Plane.XY.offset(top - H - 0.01) * RectangleRounded(d["ix"] + 0.4, d["iy"] + 0.4, d["ri"] + 0.2)
    hi = Plane.XY.offset(top + 0.01) * RectangleRounded(d["ix"] - 2 * L, d["iy"] - 2 * L, max(d["ri"] - L, 0.5))
    return outer - loft([lo, hi])


def build_base(d) -> Part:
    shell = extrude(RectangleRounded(d["ox"], d["oy"], d["r"]), d["oz"])
    cavity = Pos(0, 0, d["floor"]) * extrude(RectangleRounded(d["ix"], d["iy"], d["ri"]), d["iz"] + 1)
    base = shell - cavity

    # Corner bosses up to the lid's underside, with pilot holes for the lid screws
    boss_h = d["usable_z"]
    for x, y in d["bosses"]:
        base += Pos(x, y, d["floor"]) * Cylinder(d["boss_r"], boss_h, align=(C, C, MIN))
        if d["flush"]:   # tie the (inboard) boss into its corner: a block from the boss out to both walls
            sx, sy = (1 if x > 0 else -1), (1 if y > 0 else -1)
            wx, wy = d["ix"] / 2 + 0.5, d["iy"] / 2 + 0.5            # 0.5 mm into the walls
            bw, bh = wx - abs(x), wy - abs(y)
            base += Pos(sx * (abs(x) + bw / 2), y, d["floor"]) * Box(bw, 2 * d["boss_r"], boss_h, align=(C, C, MIN))
            base += Pos(x, sy * (abs(y) + bh / 2), d["floor"]) * Box(2 * d["boss_r"], bh, boss_h, align=(C, C, MIN))
        base += _ledge(d)
    for x, y in d["bosses"]:
        depth = min(PILOT_DEPTH, boss_h)
        base -= Pos(x, y, d["lid_seat"]) * Cylinder(d["lid_screw"]["pilot"] / 2, depth, align=(C, C, MAX))

    # PCB standoffs
    pcb = d["pcb"]
    if pcb:
        s = SCREWS[pcb["hole_screw"]]
        so_r = s["pilot"] / 2 + 1.6
        ox, oy = pcb["offset"]
        for hx, hy in pcb["holes"]:
            x, y = cav(d, ox + hx, oy + hy)
            base += Pos(x, y, d["floor"]) * Cylinder(so_r, pcb["standoff_height"], align=(C, C, MIN))
            base -= Pos(x, y, d["floor"] + pcb["standoff_height"]) * Cylinder(
                s["pilot"] / 2, pcb["standoff_height"], align=(C, C, MAX))

    # DIN clip screws: through the floor, countersunk from the inside so the heads sit flush with the floor
    ds = d["din_screw"]
    for x, y in d["din_holes"]:
        base -= Pos(x, y, 0) * Cylinder(ds["clear"] / 2, d["floor"], align=(C, C, MIN))
        depth = min((ds["head"] - ds["clear"]) / 2, d["floor"] - 0.6)
        base -= Pos(x, y, d["floor"]) * Cone(ds["clear"] / 2, ds["clear"] / 2 + depth, depth, align=(C, C, MAX))

    for c in d["cutouts"]:
        if c["face"] != "lid":
            base -= _cutout_tool(d, c)
    return base


def build_lid(d) -> Part:
    if d["flush"]:   # drops in between the walls, with the clearance all round
        lid = extrude(RectangleRounded(d["ix"] - 2 * d["clr"], d["iy"] - 2 * d["clr"], max(d["ri"] - d["clr"], 0.5)),
                      d["lid_t"])
    else:
        lid = extrude(RectangleRounded(d["ox"], d["oy"], d["r"]), d["lid_t"])
    s = d["lid_screw"]
    for x, y in d["bosses"]:
        lid -= Pos(x, y, 0) * Cylinder(s["clear"] / 2, d["lid_t"], align=(C, C, MIN))
        if d["csk"]:  # 90-degree countersink from the top (the outside face)
            depth = (s["head"] - s["clear"]) / 2
            lid -= Pos(x, y, d["lid_t"]) * Cone(s["clear"] / 2, s["head"] / 2, depth, align=(C, C, MAX))
    for c in d["cutouts"]:
        if c["face"] == "lid":
            lid -= _cutout_tool(d, c)
    return lid


def build(spec: dict):
    d = resolve(spec)
    parts = {"base": build_base(d), "lid": build_lid(d)}
    if d["din"]:
        import din
        parts["din_clip"] = din.build_clip()
    return d, parts


VIEWS = [("Base - iso", 30, -60, "base"), ("Base - from left", 15, 180, "base"),
         ("Base - top", 89, -90, "base"), ("Lid - iso", 35, -60, "lid")]


def views(d):
    if not d["din"]:
        return VIEWS
    return [VIEWS[0], VIEWS[2], VIEWS[3], ("DIN clip - end (rail profile)", 0, 0, "din_clip")]


def assembly(d):
    """Where each part sits in the viewer's assembled and exploded views (the lid is printed as it's fitted)."""
    return {"base": {"assembled": [0, 0, 0], "exploded": [0, 0, 0]},
            "lid": {"assembled": [0, 0, d["lid_seat"]], "exploded": [0, 0, d["oz"] + 30]},
            **({"din_clip": {"assembled": [0, 0, 0], "exploded": [0, 0, -25], "rot": [0, 180, 0]}} if d["din"] else {})}

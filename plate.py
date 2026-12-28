"""Flat mounting plate: the enclosure's floor without walls or lid, with screw standoffs for one or more boards.

Origin: center of the plate, underside at z=0. Prints top-up, no supports, and the underside stays flat
(standoff pilot holes are blind), so the plate can sit on a wall, a panel, a DIN-rail clip or a bar clip.
"""
from build123d import Box, Cone, Cylinder, Part, Pos, RectangleRounded, extrude, Align

from enclosure import SCREWS
import bar_clip, din

C, MIN, MAX = Align.CENTER, Align.MIN, Align.MAX
STANDOFF_WALL = 1.6      # plastic around a board-screw pilot hole, as in the enclosure
FLOOR_UNDER_PILOT = 1.0  # keep the underside closed below each standoff
MOUNT_SCREWS = {"M3": {**SCREWS["M3"]}, "M4": {**SCREWS["M4"]}}

VIEWS = [("Plate - iso", 35, -60, "plate"), ("Plate - top", 89, -90, "plate"),
         ("Plate - from front", 4, -90, "plate"), ("Plate - underside", -55, -60, "plate")]


def resolve(spec: dict) -> dict:
    p = spec["params"]
    pl = p["plate"]
    d = {"x": pl["x"], "y": pl["y"], "t": pl.get("thickness", 3.0), "r": pl.get("corner_radius", 3.0),
         "boards": [], "cutouts": p.get("cutouts", [])}
    for i, b in enumerate(p["boards"]):
        b = dict(b)
        b.setdefault("label", f"board {i + 1}")
        b.setdefault("thickness", 1.6); b.setdefault("standoff_height", 5)
        b.setdefault("component_height", 10); b.setdefault("hole_screw", "M2.5")
        s = SCREWS[b["hole_screw"]]
        b["so_r"] = s["pilot"] / 2 + STANDOFF_WALL
        b["pilot"] = s["pilot"]
        ox, oy = b["offset"]
        b["standoffs"] = [(ox + hx, oy + hy) for hx, hy in b["holes"]]   # plate-corner coords
        d["boards"].append(b)

    m = p.get("mount", {})
    d["mount"] = {"type": m.get("type", "holes"), "screw": m.get("screw", "M4"),
                  "countersink": m.get("countersink", True)}
    s = MOUNT_SCREWS[d["mount"]["screw"]]
    d["mount"]["spec"] = s
    inset = m.get("inset", s["head"] / 2 + 2)
    d["mount"]["inset"] = inset
    t_ = d["mount"]["type"]
    d["mount"]["holes"] = ([(u, v) for u in (inset, d["x"] - inset) for v in (inset, d["y"] - inset)]
                           if t_ in ("holes", "both") else [])
    # DIN-rail clip: two countersunk M3 screws through the plate's center, along X (the rail runs along X)
    d["din"] = t_ in ("din", "both")
    # bar clip: the same two screws
    d["bar"] = bar_clip.mount_clip(m["bar"]) if t_ == "bar_clip" else None
    at = din.plate_holes() if d["din"] else bar_clip.plate_holes() if d["bar"] else []
    d["din_holes"] = [(d["x"] / 2 + hx, d["y"] / 2 + hy) for hx, hy in at]
    d["din_screw"] = SCREWS[din.SCREW]
    return d


def world(d, u, v):
    """Plate-corner (u, v) -> world XY."""
    return -d["x"] / 2 + u, -d["y"] / 2 + v


def build_plate(d) -> Part:
    t = d["t"]
    plate = extrude(RectangleRounded(d["x"], d["y"], d["r"]), t)

    for b in d["boards"]:
        h = b["standoff_height"]
        for u, v in b["standoffs"]:
            x, y = world(d, u, v)
            plate += Pos(x, y, t) * Cylinder(b["so_r"], h, align=(C, C, MIN))
        for u, v in b["standoffs"]:
            x, y = world(d, u, v)
            depth = h + t - FLOOR_UNDER_PILOT
            plate -= Pos(x, y, t + h) * Cylinder(b["pilot"] / 2, depth, align=(C, C, MAX))

    s = d["mount"]["spec"]
    for u, v in d["mount"]["holes"]:
        x, y = world(d, u, v)
        plate -= Pos(x, y, 0) * Cylinder(s["clear"] / 2, t, align=(C, C, MIN))
        if d["mount"]["countersink"]:
            depth = min((s["head"] - s["clear"]) / 2, t - 0.6)
            top_r = s["clear"] / 2 + depth
            plate -= Pos(x, y, t) * Cone(s["clear"] / 2, top_r, depth, align=(C, C, MAX))

    ds = d["din_screw"]
    for u, v in d["din_holes"]:
        x, y = world(d, u, v)
        plate -= Pos(x, y, 0) * Cylinder(ds["clear"] / 2, t, align=(C, C, MIN))
        depth = min((ds["head"] - ds["clear"]) / 2, t - 0.6)
        plate -= Pos(x, y, t) * Cone(ds["clear"] / 2, ds["clear"] / 2 + depth, depth, align=(C, C, MAX))

    for c in d["cutouts"]:
        x, y = world(d, *c["center"])
        tool = (Box(c["size"][0], c["size"][1], t * 3) if c["shape"] == "rect"
                else Cylinder(c["diameter"] / 2, t * 3))
        plate -= Pos(x, y, t / 2) * tool
    return plate


def build(spec: dict):
    d = resolve(spec)
    parts = {"plate": build_plate(d)}
    if d["din"]:
        parts["din_clip"] = din.build_clip()
    if d["bar"]:
        parts["bar_clip"] = bar_clip.build_clip(d["bar"])
    return d, parts


def views(d):
    if d["bar"]:
        return VIEWS[:3] + [bar_clip.END_VIEW]
    if not d["din"]:
        return VIEWS
    return VIEWS[:3] + [("DIN clip - end (rail profile)", 0, 0, "din_clip")]


def assembly(d):
    """Where each part sits in the viewer's assembled and exploded views. The clip is printed plate-face
    down, so it's turned over (180 degrees about Y) to sit under the plate."""
    a = {"plate": {"assembled": [0, 0, 0], "exploded": [0, 0, 0]}}
    if d["din"]:
        a["din_clip"] = {"assembled": [0, 0, 0], "exploded": [0, 0, -25], "rot": [0, 180, 0]}
    if d["bar"]:
        a["bar_clip"] = bar_clip.under(d["bar"])
    return a


def _rect(b):
    ox, oy = b["offset"]
    return ox, oy, ox + b["x"], oy + b["y"]


def _overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _circle_hits_rect(cx, cy, r, rect, margin=0.0):
    x0, y0, x1, y1 = rect
    nx, ny = min(max(cx, x0), x1), min(max(cy, y0), y1)
    return (nx - cx) ** 2 + (ny - cy) ** 2 < (r + margin) ** 2


def design_checks(d):
    errs, warns = [], []
    X, Y, t = d["x"], d["y"], d["t"]
    rects = []
    for b in d["boards"]:
        lab = b["label"]
        r = _rect(b)
        rects.append((lab, r))
        if r[0] < 0 or r[1] < 0 or r[2] > X or r[3] > Y:
            errs.append(f"{lab}: footprint ({r[0]:.1f},{r[1]:.1f})-({r[2]:.1f},{r[3]:.1f}) runs off the {X}x{Y} plate")
        elif min(r[0], r[1], X - r[2], Y - r[3]) < 1:
            warns.append(f"{lab}: less than 1 mm from the plate edge")
        for hx, hy in b["holes"]:
            if not (0 < hx < b["x"] and 0 < hy < b["y"]):
                errs.append(f"{lab}: hole ({hx},{hy}) is outside the board outline")
        for (u, v) in b["standoffs"]:
            if u - b["so_r"] < 0 or u + b["so_r"] > X or v - b["so_r"] < 0 or v + b["so_r"] > Y:
                errs.append(f"{lab}: standoff at ({u:.1f},{v:.1f}) hangs over the plate edge")
        if b["standoff_height"] < 3:
            warns.append(f"{lab}: standoffs under 3 mm leave little room for solder joints under the board")

    for i in range(len(rects)):
        for j in range(i + 1, len(rects)):
            if _overlap(rects[i][1], rects[j][1]):
                errs.append(f"{rects[i][0]} and {rects[j][0]} overlap - move one of them")

    s = d["mount"]["spec"]
    for u, v in d["mount"]["holes"]:
        for lab, r in rects:
            if _circle_hits_rect(u, v, s["head"] / 2, r, margin=1.0):
                errs.append(f"Mounting hole at ({u:.1f},{v:.1f}) is under or next to {lab}: the screw head "
                            f"wouldn't clear it. Make the plate bigger or move the board")
    if d["mount"]["countersink"] and d["mount"]["holes"] and t < (s["head"] - s["clear"]) / 2 + 0.6:
        warns.append(f"Plate is too thin ({t} mm) for a full {d['mount']['screw']} countersink; "
                     f"the screw head will stand {(s['head'] - s['clear']) / 2 + 0.6 - t:.1f} mm proud")

    for c in d["cutouts"]:
        lab = c.get("label", "cutout")
        w, h = c["size"] if c["shape"] == "rect" else (c["diameter"],) * 2
        u, v = c["center"]
        cr = (u - w / 2, v - h / 2, u + w / 2, v + h / 2)
        if cr[0] < 2 or cr[1] < 2 or cr[2] > X - 2 or cr[3] > Y - 2:
            errs.append(f"Cutout '{lab}' is within 2 mm of the plate edge or runs off it")
        for b in d["boards"]:
            for su, sv in b["standoffs"]:
                if _circle_hits_rect(su, sv, b["so_r"], cr, margin=0.8):
                    errs.append(f"Cutout '{lab}' cuts into a standoff of {b['label']}")
        for mu, mv in d["mount"]["holes"]:
            if _circle_hits_rect(mu, mv, s["head"] / 2, cr, margin=1.0):
                errs.append(f"Cutout '{lab}' is too close to the mounting hole at ({mu:.1f},{mv:.1f})")

    if d["din"] or d["bar"]:
        what = "DIN clip" if d["din"] else "bar clip"
        long, (y0, y1) = (din.LENGTH, din.outline_y()) if d["din"] else (d["bar"]["w"], bar_clip.outline_y(d["bar"]))
        cx0, cx1 = X / 2 - long / 2, X / 2 + long / 2
        cy0, cy1 = Y / 2 + y0, Y / 2 + y1
        if d["bar"]:
            e, w = bar_clip.bar_checks(d["bar"])
            errs, warns = errs + e, warns + w
            if X < long or Y < bar_clip.MIN_ACROSS:
                errs.append(f"The plate is too small for the bar clip: make it at least {long:.0f} x "
                            f"{bar_clip.MIN_ACROSS:.0f} mm")
        elif cx0 < 0 or cy0 < 0:
            errs.append(f"The plate is smaller than the DIN clip ({din.LENGTH:.0f} x {y1 - y0:.0f} mm); "
                        f"make it at least that big")
        hr = d["din_screw"]["head"] / 2
        for u, v in d["din_holes"]:
            for b in d["boards"]:
                for su, sv in b["standoffs"]:
                    if (su - u) ** 2 + (sv - v) ** 2 < (hr + b["so_r"] + 0.5) ** 2:
                        errs.append(f"{what[0].upper() + what[1:]} screw at ({u:.1f},{v:.1f}) hits a standoff of {b['label']}; "
                                    f"move the board")
            for lab, r in rects:
                if _circle_hits_rect(u, v, hr, r):
                    warns.append(f"{lab} covers a {what} screw: screw the clip on before fitting {lab}")
                    break
        for u, v in d["mount"]["holes"]:
            if cx0 - 3 < u < cx1 + 3 and cy0 - 3 < v < cy1 + 3:
                errs.append(f"Corner mounting hole at ({u:.1f},{v:.1f}) is under the DIN clip; make the plate "
                            f"bigger or use mount type 'din' only")
        for c in d["cutouts"]:
            w, h = c["size"] if c["shape"] == "rect" else (c["diameter"],) * 2
            u, v = c["center"]
            if _overlap((u - w / 2, v - h / 2, u + w / 2, v + h / 2), (cx0, cy0, cx1, cy1)):
                errs.append(f"Cutout '{c.get('label', 'cutout')}' is under the {what}")

    for b in d["boards"]:
        if b.get("headers"):
            errs.append(f"{b['label']}: header-mounted boards are only supported in enclosures for now")
    if t < 2.5 and max(X, Y) > 120:
        warns.append(f"A {t} mm plate this long may bend or warp; 3 mm or more is safer")
    return errs, warns

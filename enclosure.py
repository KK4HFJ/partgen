"""Parametric two-part enclosure: base with corner screw bosses + PCB standoffs, flat screw-down lid.

The lid either sits on top of the walls (style on_top) or drops in between them, flush with the wall tops
(style flush): then the bosses stop one lid thickness down and an optional ledge runs round the inside.
Style plug: no screws and no corner bosses; a lip under the lid friction-fits inside the four walls.

Origin: center of the base, bottom face at z=0. Base prints opening-up, lid prints flat -- no supports.
"""
from build123d import (Align, Box, Cylinder, Cone, Part, Plane, Polygon, Pos, Rot, Rectangle, RectangleRounded, extrude,
                       loft)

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
        "plug": p.get("lid", {}).get("style", "on_top") == "plug",
        "pcb": p.get("pcb"), "cutouts": p.get("cutouts", []),
        "din": p.get("mount", {}).get("type", "none") == "din",
        "bar": None,
        "snap_asked": p.get("lid", {}).get("snap", False), "pry_asked": p.get("lid", {}).get("pry_slot", "none") != "none",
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
    if d["plug"]:   # held by the lip's friction fit in the walls: no screws, so no bosses
        lid = p.get("lid", {})
        d["bosses"], d["boss_reach"] = [], 0
        d["lip_depth"], d["lip_fit"], d["lip_wall"] = lid.get("lip_depth", 1.9), lid.get("lip_fit", 0.1), lid.get("lip_wall", 1.2)
        d["lip_band"] = d["lip_fit"] + d["lip_wall"]        # inside the walls, the lip takes this much room
        # snap: on each long side two slits free the middle third of the lip; a ridge on its outside face
        # catches in a groove inside the wall
        d["snap"] = lid.get("snap", False)
        d["snap_len"] = lid.get("snap_length", round(max(d["ix"], d["iy"]) / 3, 1))
        d["snap_catch"] = lid.get("snap_catch", 0.4)
        d["snap_along_x"] = d["ix"] >= d["iy"]
        # snap_sides 4: the short sides click too. Their walls are stiffer, so their ridges stick out less
        d["snap_sides"] = lid.get("snap_sides", 2)
        d["snap_short_len"] = lid.get("snap_short_length", round(max(min(d["ix"], d["iy"]) / 3, 5), 1))
        d["snap_short_catch"] = lid.get("snap_short_catch", round(0.75 * d["snap_catch"], 2))
        d["pry"] = lid.get("pry_slot", "none")
        d["pry_len"] = round(min(PRY_LEN, (d["ix"] if d["pry"] in ("front", "back") else d["iy"]) / 2), 1)
        d["pry_in"], d["pry_h"] = d["wall"] - PRY_LEDGE, min(PRY_H, d["lid_t"] / 2)
        d["snap_tabs"], d["snap_blocked"] = _snap_tabs(d) if d["snap"] else ([], [])
    import bar_clip, din   # here, not at the top: they import SCREWS from this module
    if p.get("mount", {}).get("type", "none") == "bar_clip":
        d["bar"] = bar_clip.mount_clip(p["mount"]["bar"])
    # DIN clip or bar clip screws through the floor, world XY (box center = 0,0); cavity coords for the checks
    d["din_holes"] = din.plate_holes() if d["din"] else bar_clip.plate_holes() if d["bar"] else []
    d["din_screw"] = SCREWS[din.SCREW]
    d["hdr"] = None
    if d["pcb"]:
        pcb = d["pcb"]
        pcb.setdefault("thickness", 1.6); pcb.setdefault("component_height", 10)
        pcb.setdefault("hole_screw", "M2.5"); pcb.setdefault("overhang", [0, 0])
        if pcb.get("headers"):
            d["hdr"] = _resolve_headers(d, pcb)
        pcb.setdefault("standoff_height", 5)
    # The lid carries keeper ribs over the pin rows: it then prints inside-face-up (outside face on the bed)
    # (not needed when the board is also screwed down through its own holes)
    d["lid_ribs"] = _lid_ribs(d) if d["hdr"] and not d["hdr"]["screwed"] else []
    # Board on pegs: tubes hang from the lid over the board round each hole (the peg tip goes up inside)
    d["lid_tubes"] = _lid_tubes(d) if d["hdr"] and d["hdr"]["pegs"] else []
    return d


HDR_JUMPER = 3.0       # jumper slots through the floor, under each pin row (Dupont housings are 2.54 mm square)
HDR_TIP_COVER = 1.0    # pin tips stay this far inside the bottom face (0.4 printed through where the floor lifted)
PAD_W, PAD_INSET = 6.0, 5.0   # the two pads under the board: width (X) and inset from the board ends
KEEPER_GAP = 0.4       # lid rib to pin tips
KEEPER_W = 2.0
PEG_FIT = 0.3          # peg diameter = the board's hole screw size minus this (the holes take that screw)
PEG_ABOVE = 1.0        # peg stands this far above the board's top face
PEG_POST_R = 3.0       # post under each peg, before it is trimmed clear of the jumper housings
TUBE_R = 2.6           # lid tube over the board round a hole (trimmed clear of the pin rows like the posts)
TUBE_GAP = 0.4         # tube end to the board's top: with none, a printed lid stood 0.2 mm open (24 Dec 2026)
SNAP_SLIT = 1.0        # slits each side of a snap tab
SNAP_GROOVE_CLR = 0.15 # groove in the wall: this much bigger than the ridge all round
SNAP_SLOPE = 1.25      # ridge/groove faces rise 1.25 per 1 out: about 51 degrees, clearly printable
PRY_LEN, PRY_H = 10.0, 0.9   # slot under the lid's edge for a fingernail or a small screwdriver: length and height
PRY_LEDGE = 0.6        # wall top left between the pry slot and the inside of the box
BTN_SLOT = 0.8         # lid button: slot cut round the tongue
BTN_NUB_R = 1.0        # peg under the pad that pushes the button
BTN_GAP = 0.5          # peg end to the button's top at rest
TUBE_BORE_FIT = 0.3    # bore = peg diameter + 2 x this, PEG_ABOVE + 0.5 deep
SLOT_KEEPOUT = 0.3     # posts stay this far outside the jumper slots


def peg_d(pcb):
    return float(pcb["hole_screw"][1:]) - PEG_FIT


def slot_keepout(d):
    """Per pin row (cavity coords): the slot outline grown by SLOT_KEEPOUT. Nothing may stand inside it up to
    the board, because the Dupont housings come up through the slot to the header spacer."""
    h = d["hdr"]
    um = (h["u0"] + h["u1"]) / 2
    return [(um - h["jumper_len"] / 2 - SLOT_KEEPOUT, um + h["jumper_len"] / 2 + SLOT_KEEPOUT,
             v - HDR_JUMPER / 2 - SLOT_KEEPOUT, v + HDR_JUMPER / 2 + SLOT_KEEPOUT) for v in h["rows_v"]]


def _resolve_headers(d, pcb):
    """Board held by its pins-down headers: it sits on two pads between the pin rows, the pins hang over two
    slots through the floor, and Dupont jumpers push up through the slots onto the pins (cavity coords, mm)."""
    h = dict(pcb["headers"])
    h.setdefault("row_spacing", 25.4); h.setdefault("pitch", 2.54); h.setdefault("spacer_height", 2.5)
    h.setdefault("pin_below", 6.0); h.setdefault("pin_above", 1.1)
    h.setdefault("tip_cover", HDR_TIP_COVER)
    h["screwed"] = bool(pcb.get("holes"))   # board has mounting holes: standoffs (raised for the pins), no pads
    # hold "pegs": the board drops onto thin pegs through its holes and the lid ribs keep it down. No screw, so no
    # plastic wall round a pilot hole: a peg fits where a screw standoff would run into the end jumper housing.
    h["pegs"] = h["screwed"] and h.get("hold", "screws") == "pegs"
    n, pitch = h["pins"], h["pitch"]
    h.setdefault("first_pin", (pcb["x"] - (n - 1) * pitch) / 2)
    h.setdefault("rows_center", pcb["y"] / 2)
    ox, oy = pcb["offset"]
    h["rows_v"] = [oy + h["rows_center"] - h["row_spacing"] / 2, oy + h["rows_center"] + h["row_spacing"] / 2]
    h["u0"], h["u1"] = ox + h["first_pin"], ox + h["first_pin"] + (n - 1) * pitch      # first / last pin
    # Lowest board that keeps the pin tips tip_cover inside the bottom face
    h["min_standoff"] = round(h["pin_below"] + h["tip_cover"] + h["spacer_height"] - d["floor"], 2)
    if "standoff_height" not in pcb:
        pcb["standoff_height"] = max(h["min_standoff"], 2)
    h["board_z"] = d["floor"] + pcb["standoff_height"]                                # board underside, world z
    h["tip_z"] = h["board_z"] - h["spacer_height"] - h["pin_below"]
    h["board_top"] = h["board_z"] + pcb["thickness"]
    h["engage"] = h["pin_below"]                       # the housings come up to the spacer: the whole pin
    h["jumper_len"] = h.get("slot_length") or round(n * pitch + 0.62, 2)   # default: housings side by side + 0.6 mm
    # two pads between the rows, clear of the jumper housings (2.54 mm square, centered on each row)
    h["pad_h"] = max(h["row_spacing"] - 2 * (HDR_JUMPER / 2 + 1.5), 2.0)
    h["pads"] = [(ox + PAD_INSET + PAD_W / 2, oy + h["rows_center"]),
                 (ox + pcb["x"] - PAD_INSET - PAD_W / 2, oy + h["rows_center"])]
    return h


def _lid_ribs(d):
    h = d["hdr"]
    bottom = h["board_top"] + h["pin_above"] + KEEPER_GAP
    if bottom >= d["lid_seat"] - 0.4:
        return []
    return [{"u0": h["u0"] - 1, "u1": h["u1"] + 1, "v": v, "z0": bottom} for v in h["rows_v"]]


def _snap_prism(length, y_face, out, z_mid, e):
    """Ridge (or groove tool) with a sloped face above and below: triangle e deep, 2.5e tall, on a face at
    y = y_face, pointing out (+1/-1) across it, centered at z_mid, `length` long along X. (A box that is
    longer in Y gets everything rotated by 90 degrees by the caller.)"""
    h = e * SNAP_SLOPE
    pts = [(y_face - out * 0.02, z_mid - h), (y_face + out * e, z_mid), (y_face - out * 0.02, z_mid + h)]
    if out < 0:     # mirrored points run the other way round, and then extrude() goes toward -X: keep one direction
        pts.reverse()
    return extrude(Plane.YZ.offset(-length / 2) * Polygon(*pts, align=None), length)


def _along(along_x, p):
    return p if along_x else Rot(0, 0, 90) * p


def _lip_cuts(d, side):
    """Where the lid's lip is cut away on one side: (from, to) along the wall, cavity coords."""
    out = []
    for c in d["cutouts"]:
        w, h = cutout_wh(c)
        u, v = c["center"]
        if c["face"] == side and (c.get("open_top") or v + h / 2 > d["usable_z"] - d["lip_depth"]):
            out.append((u - w / 2, u + w / 2))
        elif c["shape"] == "button":
            u0, u1, v0, v1 = btn_box(c)
            near = {"left": u0, "right": d["ix"] - u1, "front": v0, "back": d["iy"] - v1}[side]
            if near - 0.3 < d["lip_band"]:
                out.append((u0 - 0.3, u1 + 0.3) if side in ("front", "back") else (v0 - 0.3, v1 + 0.3))
    return out


def _snap_tabs(d):
    """(tabs, sides left out). The two long sides, and with snap_sides 4 the two short ones as well. A side whose lip
    is cut away at its middle (an open-top notch, a button's tongue) gets no tab: its ridge would hang in the air."""
    tabs, blocked = [], []
    for along_x in (d["snap_along_x"], not d["snap_along_x"])[:2 if d["snap_sides"] == 4 else 1]:
        long = along_x == d["snap_along_x"]
        length, catch = (d["snap_len"], d["snap_catch"]) if long else (d["snap_short_len"], d["snap_short_catch"])
        run, half = (d["ix"], d["iy"] / 2) if along_x else (d["iy"], d["ix"] / 2)
        for out in (1, -1):          # in the along-X frame; _along() turns +Y into -X
            side = ("back" if out > 0 else "front") if along_x else ("left" if out > 0 else "right")
            a, b = run / 2 - length / 2 - SNAP_SLIT, run / 2 + length / 2 + SNAP_SLIT
            if any(x0 < b and x1 > a for x0, x1 in _lip_cuts(d, side)):
                blocked.append(side)
            else:
                tabs.append({"side": side, "along_x": along_x, "face": out * half, "out": out, "len": length,
                             "catch": catch, "run": run})
    return tabs, blocked


def _snap_zmid_lid(d, catch):
    """Ridge center in lid coords (lid underside z=0, lip below): its lower 45-degree face ends 0.2 mm above
    the lip's tip, so the tip leads it in."""
    return -d["lip_depth"] + catch * SNAP_SLOPE + 0.2


def _lid_tubes(d):
    """One tube per board hole, except where a lid button's tongue needs the room (the checks report it)."""
    pcb, ox, oy = d["pcb"], *d["pcb"]["offset"]
    out = []
    for hx, hy in pcb["holes"]:
        u, v = ox + hx, oy + hy
        hit = any(_btn_box_hit(c, u, v, TUBE_R + 0.5) for c in d["cutouts"] if c["shape"] == "button")
        if not hit:
            out.append({"u": u, "v": v, "z0": d["hdr"]["board_top"] + TUBE_GAP})
    return out


def btn_geom(c):
    """Lid button: pad center (u, v), pad radius, and the tongue's far (hinge) end along its direction."""
    rp = c.get("diameter", 3.0) / 2
    L = c.get("tongue_length", 7.5)
    du, dv = {"+u": (1, 0), "-u": (-1, 0), "+v": (0, 1), "-v": (0, -1)}[c.get("tongue", "+v")]
    return rp, L, du, dv


def btn_box(c):
    """Bounding box (u0, u1, v0, v1) of the whole cut round a lid button's tongue."""
    (u, v), (rp, L, du, dv) = c["center"], btn_geom(c)
    R = rp + BTN_SLOT
    ue, ve = u + du * L, v + dv * L      # the joined end: the slot stops there
    if du:
        return min(u - R, ue) if du > 0 else min(u - R, ue), max(u + R, ue), v - R, v + R
    return u - R, u + R, min(v - R, ve), max(v + R, ve)


def _btn_box_hit(c, u, v, r):
    u0, u1, v0, v1 = btn_box(c)
    return u0 - r < u < u1 + r and v0 - r < v < v1 + r


def _btn_cut(d, c, depth, z):
    """U-shaped slot round a tongue that ends in a round pad (a keyhole): the tongue stays joined at its far end."""
    (u, v), (rp, L, du, dv) = c["center"], btn_geom(c)
    x, y = cav(d, u, v)
    R = rp + BTN_SLOT
    ang = 0 if du else 90
    mid = Pos(x + du * L / 2, y + dv * L / 2, z)
    outer = Pos(x, y, z) * Cylinder(R, depth) + mid * Rot(0, 0, ang) * Box(L, 2 * R, depth)
    inner = Pos(x, y, z) * Cylinder(rp, depth) + mid * Rot(0, 0, ang) * Box(L + 0.02, 2 * rp, depth + 1)
    return outer - inner


def _btn_nub(d, c):
    """Peg under the pad, from the lid's inside face down to BTN_GAP above the button."""
    (u, v) = c["center"]
    x, y = cav(d, u, v)
    length = d["lid_seat"] - (_board_top(d) + c["press_height"] + BTN_GAP)
    return Pos(x, y, 0.01) * Cylinder(BTN_NUB_R, length + 0.01, align=(C, C, MAX)), length


def _board_top(d):
    pcb = d["pcb"]
    return d["hdr"]["board_top"] if d["hdr"] else d["floor"] + pcb["standoff_height"] + pcb["thickness"]


def _keepout_prisms(d, z0, height) -> Part:
    keep = None
    for u0, u1, v0, v1 in slot_keepout(d):
        (x0, y0), (x1, y1) = cav(d, u0, v0), cav(d, u1, v1)
        k = Pos((x0 + x1) / 2, (y0 + y1) / 2, z0) * Box(x1 - x0, y1 - y0, height, align=(C, C, MIN))
        keep = k if keep is None else keep + k
    return keep


def _header_cradle(d) -> Part:
    """The two pads the board sits on."""
    h = d["hdr"]
    height = h["board_z"] - d["floor"] + 0.01
    out = None
    for u, v in h["pads"]:
        x, y = cav(d, u, v)
        p = Pos(x, y, d["floor"] - 0.01) * Box(PAD_W, h["pad_h"], height, align=(C, C, MIN))
        out = p if out is None else out + p
    return out


def _peg_posts(d) -> Part:
    """A post under each board hole, trimmed flat where it would meet a jumper housing, with a peg on top that
    goes up through the hole. Trimmed faces are vertical, so nothing overhangs."""
    pcb, ox, oy = d["pcb"], *d["pcb"]["offset"]
    height = pcb["standoff_height"]
    keep = _keepout_prisms(d, d["floor"] - 0.5, height + 1)
    out = None
    for hx, hy in pcb["holes"]:
        x, y = cav(d, ox + hx, oy + hy)
        p = Pos(x, y, d["floor"]) * Cylinder(PEG_POST_R, height, align=(C, C, MIN))
        p -= keep
        p += Pos(x, y, d["floor"] + height - 0.01) * Cylinder(peg_d(pcb) / 2, pcb["thickness"] + PEG_ABOVE + 0.01,
                                                              align=(C, C, MIN))
        out = p if out is None else out + p
    return out


def _header_slots(d) -> Part:
    """Straight jumper slots through the floor under each pin row."""
    h = d["hdr"]
    xm = (cav(d, h["u0"], 0)[0] + cav(d, h["u1"], 0)[0]) / 2
    tools = None
    for v in h["rows_v"]:
        y = cav(d, 0, v)[1]
        t = Pos(xm, y, -0.5) * Box(h["jumper_len"], HDR_JUMPER, d["floor"] + 1.0, align=(C, C, MIN))
        tools = t if tools is None else tools + t
    return tools


def cav(d, u, v):
    """Cavity-corner (u, v) -> world XY."""
    return -d["ix"] / 2 + u, -d["iy"] / 2 + v


def cutout_wh(c):
    """Footprint (width along u, height along v) of a cut-out."""
    if c["shape"] == "rect":
        return tuple(c["size"])
    if c["shape"] == "button":
        u0, u1, v0, v1 = btn_box(c)
        return u1 - u0, v1 - v0
    if c["shape"] == "radio_tower":
        import icons
        w, h = icons.radio_tower_footprint(c["width"])
        return (h, w) if c.get("rotation", 0) in (90, 270) else (w, h)
    return c["diameter"], c["diameter"]


def _cutout_tool(d, c):
    face, (u, v) = c["face"], c["center"]
    depth = d["wall"] * 3 if face != "lid" else d["lid_t"] * 3
    w, h = cutout_wh(c)

    if face == "lid":
        x, y = cav(d, u, v)
        if c["shape"] == "button":
            return _btn_cut(d, c, depth, d["lid_t"] / 2)
        if c["shape"] == "radio_tower":
            import icons
            return Pos(x, y, d["lid_t"] / 2) * icons.rotated(icons.radio_tower(c["width"], depth), c.get("rotation", 0))
        tool = (Box(w, h, depth) if c["shape"] == "rect" else Cylinder(w / 2, depth))
        return Pos(x, y, d["lid_t"] / 2) * tool

    z = d["floor"] + v
    if c.get("open_top"):   # notch: from its bottom edge up through the top of the wall
        bottom = z - h / 2
        h = d["oz"] + 1 - bottom
        z = bottom + h / 2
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
            # and the corner between them, or a sealed hollow is left there (kept inside the box's round corner)
            base += (Pos(sx * (abs(x) + bw / 2), sy * (abs(y) + bh / 2), d["floor"]) * Box(bw, bh, boss_h, align=(C, C, MIN))
                     & extrude(RectangleRounded(d["ox"], d["oy"], d["r"]), d["oz"]))
        base += _ledge(d)
    for x, y in d["bosses"]:
        depth = min(PILOT_DEPTH, boss_h)
        base -= Pos(x, y, d["lid_seat"]) * Cylinder(d["lid_screw"]["pilot"] / 2, depth, align=(C, C, MAX))

    # Pins-down headers: jumper slots through the floor. Board without holes sits on two pads; a board with
    # holes gets its usual standoffs, raised so the pins clear the floor.
    pcb = d["pcb"]
    if d["hdr"] and not d["hdr"]["screwed"]:
        base += _header_cradle(d)
    if pcb and d["hdr"] and d["hdr"]["pegs"]:
        base += _peg_posts(d)
    elif pcb and (not d["hdr"] or d["hdr"]["screwed"]):
        s = SCREWS[pcb["hole_screw"]]
        so_r = s["pilot"] / 2 + 1.6
        ox, oy = pcb["offset"]
        for hx, hy in pcb["holes"]:
            x, y = cav(d, ox + hx, oy + hy)
            base += Pos(x, y, d["floor"]) * Cylinder(so_r, pcb["standoff_height"], align=(C, C, MIN))
            base -= Pos(x, y, d["floor"] + pcb["standoff_height"]) * Cylinder(
                s["pilot"] / 2, pcb["standoff_height"], align=(C, C, MAX))

    # DIN clip or bar clip screws: through the floor, countersunk from the inside so the heads sit flush with the floor
    ds = d["din_screw"]
    for x, y in d["din_holes"]:
        base -= Pos(x, y, 0) * Cylinder(ds["clear"] / 2, d["floor"], align=(C, C, MIN))
        depth = min((ds["head"] - ds["clear"]) / 2, d["floor"] - 0.6)
        base -= Pos(x, y, d["floor"]) * Cone(ds["clear"] / 2, ds["clear"] / 2 + depth, depth, align=(C, C, MAX))

    if d["hdr"]:
        base -= _header_slots(d)

    for t in d.get("snap_tabs", []):   # grooves inside the walls for the lid's snap ridges
        z = d["lid_seat"] + _snap_zmid_lid(d, t["catch"])
        base -= _along(t["along_x"], _snap_prism(t["len"], t["face"], t["out"], z, t["catch"] + SNAP_GROOVE_CLR))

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
    if d["lid_ribs"]:
        # keeper ribs hang from the lid's inside face (z=0) down to just above the pin tips
        for r in d["lid_ribs"]:
            (x0, y), (x1, _) = cav(d, r["u0"], r["v"]), cav(d, r["u1"], r["v"])
            depth = d["lid_seat"] - r["z0"]
            lid += Pos((x0 + x1) / 2, y, 0.01) * Box(x1 - x0, KEEPER_W, depth + 0.01, align=(C, C, MAX))
    if d["plug"]:
        # lip hanging from the lid's inside face, lip_fit inside the walls all round, cut where a wall cutout
        # (e.g. an open-top notch) reaches up into it
        f, w = d["lip_fit"], d["lip_wall"]
        ring = (extrude(RectangleRounded(d["ix"] - 2 * f, d["iy"] - 2 * f, max(d["ri"] - f, 0.3)), d["lip_depth"])
                - extrude(RectangleRounded(d["ix"] - 2 * (f + w), d["iy"] - 2 * (f + w), max(d["ri"] - f - w, 0.3)),
                          d["lip_depth"]))
        ring = Pos(0, 0, -d["lip_depth"] + 0.01) * ring
        for c in d["cutouts"]:
            if c["face"] != "lid":
                ring -= Pos(0, 0, -d["lid_seat"]) * _cutout_tool(d, c)
            elif c["shape"] == "button":   # no lip under a tongue, or it would rub on the wall
                u0, u1, v0, v1 = btn_box(c)
                (x0, y0), (x1, y1) = cav(d, u0 - 0.3, v0 - 0.3), cav(d, u1 + 0.3, v1 + 0.3)
                ring -= Pos((x0 + x1) / 2, (y0 + y1) / 2, -d["lip_depth"] - 1) * Box(x1 - x0, y1 - y0, d["lip_depth"] + 1.5,
                                                                                    align=(C, C, MIN))
        for t in d["snap_tabs"]:
            L, out = t["len"], t["out"]
            y_out = t["face"] - out * f                         # the lip's outside face
            for end in (-1, 1):                                 # slits through the lip at each end of the tab
                slit = Pos(end * (L / 2 + SNAP_SLIT / 2), y_out - out * w / 2, -d["lip_depth"] / 2 - 0.5) * Box(
                    SNAP_SLIT, w + 0.4, d["lip_depth"] + 1)
                ring -= _along(t["along_x"], slit)
            ring += _along(t["along_x"], _snap_prism(L - 1.0, y_out, out, _snap_zmid_lid(d, t["catch"]), t["catch"]))
        lid += ring
        if d["pry"] != "none":   # a slot in the lid's edge, on the side that rests on the wall: open to the outside
            along_x, out = d["pry"] in ("front", "back"), 1 if d["pry"] in ("back", "left") else -1
            edge = (d["oy"] if along_x else d["ox"]) / 2
            lid -= _along(along_x, Pos(0, out * (edge - d["pry_in"] / 2 + 0.5), -0.5) * Box(
                d["pry_len"], d["pry_in"] + 1, d["pry_h"] + 0.5, align=(C, C, MIN)))
    for c in d["cutouts"]:
        if c["face"] == "lid" and c["shape"] == "button" and d["pcb"]:
            nub, length = _btn_nub(d, c)
            if length > 0:
                lid += nub
    if d["lid_tubes"]:
        # tubes from the lid's inside face (z=0) down to TUBE_GAP above the board, bored for the peg tips, and
        # trimmed flat where they would come over the pin rows (same keep-out as the posts under the board)
        # or closer to the walls than the lid's lip (or the clearance)
        depth = d["lid_seat"] - d["lid_tubes"][0]["z0"]
        bore = peg_d(d["pcb"]) / 2 + TUBE_BORE_FIT
        tubes = None
        for t in d["lid_tubes"]:
            x, y = cav(d, t["u"], t["v"])
            tb = Pos(x, y, 0.01) * Cylinder(TUBE_R, depth + 0.01, align=(C, C, MAX))
            tb -= Pos(x, y, -depth - 0.01) * Cylinder(bore, PEG_ABOVE + 0.5 + 0.01, align=(C, C, MIN))
            tubes = tb if tubes is None else tubes + tb
        tubes -= _keepout_prisms(d, -depth - 1, depth + 1)
        c = d["lip_fit"] if d["plug"] else d["clr"]
        tubes &= Pos(0, 0, -depth - 1) * extrude(
            RectangleRounded(d["ix"] - 2 * c, d["iy"] - 2 * c, max(d["ri"] - c, 0.3)), depth + 2)
        lid += tubes
    if d["lid_ribs"] or d["lid_tubes"] or d["plug"] or any(c["shape"] == "button" for c in d["cutouts"]):
        # print it outside face down so the ribs / tubes stand up: flip about X and lift onto the bed
        lid = Pos(0, 0, d["lid_t"]) * Rot(180, 0, 0) * lid
    return lid


def build(spec: dict):
    d = resolve(spec)
    parts = {"base": build_base(d), "lid": build_lid(d)}
    if d["din"]:
        import din
        parts["din_clip"] = din.build_clip()
    if d["bar"]:
        import bar_clip
        parts["bar_clip"] = bar_clip.build_clip(d["bar"])
    return d, parts


VIEWS = [("Base - iso", 30, -60, "base"), ("Base - from left", 15, 180, "base"),
         ("Base - top", 89, -90, "base"), ("Lid - iso", 35, -60, "lid")]


def views(d):
    if d["bar"]:
        import bar_clip
        return [VIEWS[0], VIEWS[2], VIEWS[3], bar_clip.END_VIEW]
    if not d["din"]:
        return VIEWS
    return [VIEWS[0], VIEWS[2], VIEWS[3], ("DIN clip - end (rail profile)", 0, 0, "din_clip")]


def assembly(d):
    """Where each part sits in the viewer's assembled and exploded views (the lid is printed as it's fitted)."""
    import bar_clip
    return {"base": {"assembled": [0, 0, 0], "exploded": [0, 0, 0]},
            "lid": ({"assembled": [0, 0, d["lid_seat"] + d["lid_t"]], "exploded": [0, 0, d["oz"] + 30 + d["lid_t"]],
                     "rot": [180, 0, 0]} if d["lid_ribs"] or d["lid_tubes"] or d["plug"] or any(
                         c["shape"] == "button" for c in d["cutouts"]) else
                    {"assembled": [0, 0, d["lid_seat"]], "exploded": [0, 0, d["oz"] + 30]}),
            **({"din_clip": {"assembled": [0, 0, 0], "exploded": [0, 0, -25], "rot": [0, 180, 0]}} if d["din"] else {}),
            **({"bar_clip": bar_clip.under(d["bar"])} if d["bar"] else {})}

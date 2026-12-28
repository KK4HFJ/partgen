"""What each finished part should measure, worked out from the spec alone. measure.py compares it with the STL.

This is a second, separate reading of the spec, on purpose: like double-entry bookkeeping, it only catches a
mistake in the geometry code if it doesn't share that code. So don't import resolve() or anything else derived
in enclosure.py, plate.py, din.py or bar_clip.py. If you change one of the numbers below in the geometry code, change it here
too; until you do, the check fails and says so.

One exception: the screw table SCREWS comes from enclosure.py, because it's a setting you tune for your printer.

All positions are from the finished part's own -X/-Y/bottom corner, the way it lies in the STL.
"""

# Design rules of the parts (mm)
POST_WALL, POST_SINK, POST_DEPTH = 2.4, 0.6, 10.0    # lid posts: plastic round the pilot, sunk into the walls, pilot depth
FLUSH_EDGE = 2.0                                      # flush lid: plastic outside the screw head
SLOT_W = 3.0                                          # jumper slots
PAD_W, PAD_IN = 6.0, 5.0                              # pads under a header board
PEG_LESS, PEG_UP = 0.3, 1.0                           # peg: thinner than the screw, and above the board
RIB_GAP, PRESS_GAP, PRESS_D = 0.4, 0.5, 2.0           # lid ribs to pin tips; button peg to button, and its diameter
TUBE_GAP = 0.4                                        # lid tubes to the board's top
SNAP_SHORT, SNAP_ROOM, SNAP_UP = 1.0, 0.15, 0.2       # ridge shorter than its tab; groove deeper than the ridge; tip to ridge
SNAP_LESS, SNAP_SLIT, SNAP_MIN = 0.75, 1.0, 5.0       # short sides: ridge height x this; slit each side of a tab; shortest tab
PRY_LEN, PRY_HIGH, PRY_LEAVES = 10.0, 0.9, 0.6        # pry slot: length, height, and the wall top left inside it
SNAP_SLOPE = 1.25                                     # ridge half height per mm it sticks out
BUTTON_SLOT = 0.8                                     # slot round a lid button's tongue
DIN_APART = 24.0                                      # DIN clip screws
UNDER_PILOT = 1.0                                     # plate: closed underside below a standoff
TOWER_CUTS = 5                                        # separate openings in the radio tower vent
BAR_WALL, BAR_PLAY, BAR_GAP = 2.2, 0.15, 0.5          # bar clip: thickness, free height on the bar, room behind it
BAR_FRONT, BAR_TAIL, BAR_PAD = 2.5, 5.0, 5.5          # reach in front of the bar; lever and screw pad behind the clip
BAR_BRIM, BAR_BRIM_FRONT = 5.0, 4.5                   # its own brim: all round, and in front


def _screws():
    from enclosure import SCREWS
    return SCREWS


def _hole(name, at, span, dia=None, size=None, axis="z"):
    f = {"name": name, "axis": axis, "at": at, "span": span}
    f.update({"size": list(size)} if size else {"dia": dia})
    return f


def _wh(c):
    return tuple(c["size"]) if c["shape"] == "rect" else (c["diameter"],) * 2


def _overlapping(cuts):
    """Indexes of cut-outs that run into another one on the same face: they make one odd-shaped opening."""
    bad = set()
    for i, a in enumerate(cuts):
        for j, b in enumerate(cuts[:i]):
            if a.get("face") == b.get("face") and all(
                    abs(a["center"][k] - b["center"][k]) < (_wh(a)[k] + _wh(b)[k]) / 2 for k in (0, 1)):
                bad |= {i, j}
    return bad


def _label(c, i):
    return c.get("label") or f"{c.get('face', 'plate')} cut-out {i + 1}"


def _sunk(name, at, thick, s, skin=0.0, up=True):
    """The straight part of a countersunk screw hole. up: the countersink is on the top face."""
    cone = (s["head"] - s["clear"]) / 2
    if skin:
        cone = min(cone, thick - skin)
    if thick - cone < 0.3:
        return None
    return _hole(name, at, (0, thick - cone) if up else (cone, thick), s["clear"])


def _lip_open(p, side, mid, reach, low, band):
    """Is the plug lid's lip cut away near the middle of this side? By a wall opening that comes up past `low` (above
    the inside floor), or by the slot round a lid button. Positions from the box's inside corner."""
    ix, iy = p["inner"]["x"], p["inner"]["y"]
    for c in p.get("cutouts", []):
        u, v = c["center"]
        if c["face"] == side:
            w, h = _wh(c)
            if (c.get("open_top") or v + h / 2 > low) and abs(u - mid) < w / 2 + reach:
                return True
        elif c["shape"] == "button":
            r, far, way = c.get("diameter", 3.0) / 2 + BUTTON_SLOT, c.get("tongue_length", 7.5), c.get("tongue", "+v")
            ends = {"+": (-r, max(r, far)), "-": (min(-r, -far), r)}[way[0]]
            (u0, u1), (v0, v1) = ((ends, (-r, r)) if way[1] == "u" else ((-r, r), ends))
            u0, u1, v0, v1 = u + u0 - 0.3, u + u1 + 0.3, v + v0 - 0.3, v + v1 + 0.3
            if {"left": u0 < band, "right": u1 > ix - band, "front": v0 < band, "back": v1 > iy - band}[side]:
                a, b = (u0, u1) if side in ("front", "back") else (v0, v1)
                if a < mid + reach and b > mid - reach:
                    return True
    return False


def din_clip():
    """The DIN clip is the same for every spec: 40 mm long, with 5 mm brim ears at the corners."""
    s = _screws()["M3"]
    return {"size": [50.0, 53.3, 8.9],
            "holes": [_hole(f"DIN clip screw {i + 1}", (25 + dx, 28.5), (0, 5.0), s["pilot"])
                      for i, dx in enumerate((-DIN_APART / 2, DIN_APART / 2))],
            "not_measured": ["the hooks and the latch"]}


def bar_clip(bar, width=8.0, board=None, pad=False):
    """The bar clip, lying on its side as printed: X up the bar, Y from its front to its back, Z along it."""
    t, h = bar["thickness"], bar["height"]
    x0, y0 = BAR_PLAY + BAR_WALL + BAR_BRIM, BAR_FRONT + BAR_BRIM_FRONT      # the bar's lower front corner, in the STL
    behind = t + BAR_GAP + BAR_WALL                                         # the clip's outside, back from the bar's front
    z, holes, missed = width / 2, [], ["the rounded corners", "the brim's outline"]
    far = max(behind + BAR_TAIL, behind + BAR_PAD if pad else 0)
    top = far                                                               # how far back it reaches at mid width
    if pad:
        s, seat = _screws()["M3"], behind + BAR_PAD
        holes = [_hole(f"clip screw {i + 1}", (x0 + h / 2, z + dx), (y0 + seat - 5.0, y0 + seat), s["pilot"], axis="y")
                 for i, dx in enumerate((-DIN_APART / 2, DIN_APART / 2))]
    if board:
        s, up = _screws()[board.get("hole_screw", "M3")], board.get("standoff_height", 4.0)
        width = width or round(board["holes_apart"] + s["pilot"] + 6.0, 1)
        z, seat = width / 2, behind + up
        far = max(far, seat)
        holes = [_hole(f"board screw {i + 1}", (x0 + h / 2, z + dx),
                       (y0 + seat - board.get("screw_depth", up + 1.5), y0 + seat), s["pilot"], axis="y")
                 for i, dx in enumerate((-board["holes_apart"] / 2, board["holes_apart"] / 2))]
        missed.append("the shape of the board's seats")

    def across(name, axis, value, start, length, solid=False):
        """A cut along X at depth `value` (axis 1), or along Y at height `value` up the bar (axis 0)."""
        a, b = (y0, x0) if axis == 1 else (x0, y0)
        return {"name": name, "height": z, "across": axis, "value": a + value, "center": b + start + length / 2,
                "length": length, "solid": solid}

    pad_half = 3.5 + 2.5 * 0.25 / 0.65                                      # 0.25 mm up its 2.5 x 0.65 mm slope
    return {"size": [h + BAR_PLAY + 2 * BAR_WALL + 2 * BAR_BRIM, y0 + far + BAR_BRIM, width],
            "outlines": [{"name": "clip", "height": z, "solid": True,
                          "size": [h + BAR_PLAY + 2 * BAR_WALL, BAR_FRONT + top]}],
            "strips": [across("room for the bar's height", 1, t / 2, -BAR_PLAY, h + BAR_PLAY),
                       {**across("the bar's slot, clear of the brim", 1, t / 2, -BAR_PLAY, h + BAR_PLAY), "height": 0.1},
                       across("room for the bar's thickness", 0, h - 1.4, 0, t + BAR_GAP),
                       across("the pad that presses on the bar", 1, t + 0.1, h / 2 - pad_half, 2 * pad_half, True),
                       across("the mouth, from catch to lip", 1, -0.7, 0.8, h - 4.47)],
            "holes": holes, "not_measured": missed}


def enclosure(p):
    S = _screws()
    ix, iy, iz = (p["inner"][k] for k in "xyz")
    wall, floor, clr = p.get("wall", 2.0), p.get("floor", 2.0), p.get("clearance", 0.2)
    lid, pcb, cuts = p.get("lid", {}), p.get("pcb"), p.get("cutouts", [])
    style, lt, s = lid.get("style", "on_top"), lid.get("thickness", 2.0), S[lid.get("screw", "M3")]
    csk, mount = lid.get("countersink", False), p.get("mount", {})
    din, on_bar = (mount.get("type", "none") == k for k in ("din", "bar_clip"))
    OX, OY, OZ = ix + 2 * wall, iy + 2 * wall, floor + iz
    room = iz - (lt if style == "flush" else 0)                  # inside floor to the lid's underside
    base = {"size": [OX, OY, OZ], "holes": [], "pegs": [], "notches": [], "outlines": [], "not_measured": []}
    top = {"holes": [], "pegs": [], "outlines": [], "notches": [], "not_measured": []}
    odd = _overlapping([c if c["shape"] in ("rect", "circle") else {**c, "shape": "circle", "diameter": 0}
                        for c in cuts])

    # lid screw posts, in cavity coordinates
    posts, inset = [], 0
    if style != "plug":
        inset = s["pilot"] / 2 + POST_WALL - POST_SINK
        if style == "flush":
            inset = max(inset, clr + s["head" if csk else "clear"] / 2 + FLUSH_EDGE)
        posts = [(u, v) for u in (inset, ix - inset) for v in (inset, iy - inset)]
    for i, (u, v) in enumerate(posts):
        base["holes"].append(_hole(f"lid screw post {i + 1}", (wall + u, wall + v),
                                   (floor + room - min(POST_DEPTH, room), floor + room), s["pilot"]))

    # the board and what holds it
    h = (pcb or {}).get("headers")
    ribs = pegs = False
    board_top = up = 0
    if pcb:
        ou, ov = pcb["offset"]
        pts = [(ou + x, ov + y) for x, y in pcb.get("holes", [])]
        up = pcb.get("standoff_height")
        if h:
            below, tip = h.get("pin_below", 6.0), h.get("tip_cover", 1.0)
            if up is None:
                up = max(round(below + tip + h.get("spacer_height", 2.5) - floor, 2), 2)
            pegs = bool(pts) and h.get("hold", "screws") == "pegs"
        up = 5 if up is None else up
        thick = pcb.get("thickness", 1.6)
        board_top = up + thick
        bs = pcb.get("hole_screw", "M2.5")
        for i, (u, v) in enumerate(pts):
            at = (wall + u, wall + v)
            if pegs:
                base["pegs"].append(_hole(f"board peg {i + 1}", at, (floor + up, floor + board_top + PEG_UP),
                                          float(bs[1:]) - PEG_LESS))
            else:
                base["holes"].append(_hole(f"board standoff {i + 1}", at, (floor, floor + up), S[bs]["pilot"]))
        if h:
            n, pitch, apart = h["pins"], h.get("pitch", 2.54), h.get("row_spacing", 25.4)
            run = (n - 1) * pitch
            mid = ou + h.get("first_pin", (pcb["x"] - run) / 2) + run / 2
            rows = ov + h.get("rows_center", pcb["y"] / 2)
            length = h.get("slot_length") or round(n * pitch + 0.62, 2)
            for i, v in enumerate((rows - apart / 2, rows + apart / 2)):
                base["holes"].append(_hole(f"jumper slot {i + 1}", (wall + mid, wall + v), (0, floor),
                                           size=(length, SLOT_W)))
            if not pts:
                deep = max(apart - 2 * SLOT_W, 2.0)
                for i, u in enumerate((ou + PAD_IN + PAD_W / 2, ou + pcb["x"] - PAD_IN - PAD_W / 2)):
                    base["pegs"].append(_hole(f"board pad {i + 1}", (wall + u, wall + rows), (floor, floor + up),
                                              size=(PAD_W, deep)))
                rib = room - (board_top + h.get("pin_above", 1.1) + RIB_GAP)
                ribs = rib if rib > 0.4 else False

    if din or on_bar:
        for i, dx in enumerate((-DIN_APART / 2, DIN_APART / 2)):
            base["holes"].append(_sunk(f"{'DIN' if din else 'bar'} clip screw {i + 1}", (OX / 2 + dx, OY / 2), floor, S["M3"], skin=0.6))

    # wall openings. u runs along +X (front, back) or +Y (left, right), always from the -X or -Y inner wall
    through, risky = (2 if din or on_bar else 0) + (2 if h else 0), False
    for i, c in enumerate(cuts):
        if c["face"] == "lid":
            continue
        name, (u, v), (w, ht) = _label(c, i), c["center"], _wh(c)
        long = ix if c["face"] in ("front", "back") else iy
        axis, far = ("y", OY) if c["face"] in ("front", "back") else ("x", OX)
        span = (0, wall) if c["face"] in ("front", "left") else (far - wall, far)
        # an opening beside a post may break into its screw hole, and then the count of openings means nothing
        risky |= i in odd or (bool(posts) and min(u, long - u) - w / 2 < 2 * inset + 1)
        if i in odd or (c.get("open_top") and c["shape"] != "rect"):
            risky = True
            base["not_measured"].append(f"{name}: odd-shaped opening")
        elif c.get("open_top"):
            base["notches"].append({"name": name, "axis": axis, "center": wall + u, "width": w,
                                    "bottom": floor + v - ht / 2, "span": span})
        else:
            base["holes"].append(_hole(name, (wall + u, floor + v), span, c.get("diameter"), c.get("size"), axis))
            through += 1
    base["through"] = None if risky else through

    # inside size, at a height that no wall opening breaks through
    walls = [(c["center"][1] - _wh(c)[1] / 2, 1e9 if c.get("open_top") else c["center"][1] + _wh(c)[1] / 2)
             for c in cuts if c["face"] != "lid"]
    at = next((z for z in (0.15, room * 0.15, room * 0.3, room * 0.5) if not any(a - 0.1 < z < b + 0.1 for a, b in walls)),
              None)
    if at is None:
        base["not_measured"].append("inside length and width")
    else:
        base["outlines"].append({"name": "inside", "height": floor + at, "size": [ix, iy], "solid": False})

    # ---- lid ----
    buttons = [c for c in cuts if c["shape"] == "button"]
    flip = bool(ribs or pegs or buttons) or style == "plug"      # then it lies outside face down, turned over about X
    LX, LY = (ix - 2 * clr, iy - 2 * clr) if style == "flush" else (OX, OY)
    edge = -clr if style == "flush" else wall

    def on_lid(u, v):
        return edge + u, (LY - edge - v if flip else edge + v)

    for i, (u, v) in enumerate(posts):
        name = f"lid screw hole {i + 1}"
        f = _sunk(name, on_lid(u, v), lt, s, up=not flip) if csk else _hole(name, on_lid(u, v), (0, lt), s["clear"])
        if f:
            top["holes"].append(f)
        else:
            top["not_measured"].append(f"{name}: all countersink")
    hang = [ribs or 0]
    through, risky = len(posts), False
    for i, c in enumerate(cuts):
        if c["face"] != "lid":
            continue
        name, at = _label(c, i), on_lid(*c["center"])
        if c["shape"] == "button":
            length = room - (board_top + c["press_height"] + PRESS_GAP)
            hang.append(length)
            top["pegs"].append(_hole(f"{name}: press peg", at, (lt, lt + length), PRESS_D))
            top["not_measured"].append(f"{name}: the slot round the tongue")
            through += 1
        elif c["shape"] == "radio_tower":
            top["not_measured"].append(f"{name}: the tower's shape and position")
            through += TOWER_CUTS
        elif i in odd:
            top["not_measured"].append(f"{name}: odd-shaped opening")
            risky = True
        else:
            top["holes"].append(_hole(name, at, (0, lt), c.get("diameter"), c.get("size")))
            through += 1
    if ribs and any(c["face"] == "lid" for c in cuts):
        risky = True                                             # a rib across an opening splits it in two
    if pegs:
        hang.append(room - board_top - TUBE_GAP)
        top["not_measured"].append("the tubes over the board holes (only how far they reach down)")
    if style == "plug":
        depth, fit = lid.get("lip_depth", 1.9), lid.get("lip_fit", 0.1)
        hang.append(depth)
        if pegs:
            top["not_measured"].append("the lip's size, because the tubes stand in line with it (the fit check covers it)")
        else:
            top["outlines"].append({"name": "lip", "height": lt + 0.1, "size": [ix - 2 * fit, iy - 2 * fit], "solid": True})
        risky |= any(b > room - depth for _, b in walls)
        if lid.get("snap"):
            long_x = ix >= iy
            catch, length = lid.get("snap_catch", 0.4), lid.get("snap_length", round(max(ix, iy) / 3, 1))
            kinds = [(long_x, length, catch)]
            if lid.get("snap_sides", 2) == 4:
                kinds.append((not long_x, lid.get("snap_short_length", round(max(min(ix, iy) / 3, SNAP_MIN), 1)),
                              lid.get("snap_short_catch", round(SNAP_LESS * catch, 2))))
            top["strips"], base["strips"] = [], []
            for along_x, length, catch in kinds:
                down = depth - catch * SNAP_SLOPE - SNAP_UP        # ridge's sharp edge, below the lid's underside
                mid, across = (OX / 2, OY) if along_x else (OY / 2, OX)
                for side in (("front", "back") if along_x else ("left", "right")):
                    if _lip_open(p, side, mid - wall, length / 2 + SNAP_SLIT, room - depth, fit + lid.get("lip_wall", 1.2)):
                        for part in (top, base):
                            part["not_measured"].append(f"the {side} side has no snap: the lid's lip is cut away there")
                        continue
                    if any(c["face"] == side for c in cuts):
                        top["not_measured"].append(f"the {side} snap ridge (a wall opening is on its side)")
                        base["not_measured"].append(f"the {side} snap groove (a wall opening is on its side)")
                        continue
                    for part, what, z, at, run, solid in (
                            (top, "snap ridge", lt + down, wall + fit - catch / 2, length - SNAP_SHORT, True),
                            (base, "snap groove", floor + room - down, wall - (catch + SNAP_ROOM) / 2, length, False)):
                        # the plug lid lies turned over about X, so its back edge is at the front of the STL
                        far = side == "right" or side == ("front" if part is top else "back")
                        part["strips"].append({"name": f"{side} {what}", "height": z, "across": 1 if along_x else 0,
                                               "value": across - at if far else at, "center": mid, "length": run,
                                               "solid": solid})
        pry = lid.get("pry_slot", "none")
        if pry != "none":
            along_x = pry in ("front", "back")
            mid, across, into = (OX / 2, OY, wall - PRY_LEAVES) if along_x else (OY / 2, OX, wall - PRY_LEAVES)
            top["notches"].append({"name": f"{pry} pry slot", "axis": "y" if along_x else "x", "center": mid, "top": lt,
                                   "width": round(min(PRY_LEN, (ix if along_x else iy) / 2), 1),
                                   "bottom": lt - min(PRY_HIGH, lt / 2),
                                   "span": (across - into, across) if pry in ("front", "right") else (0, into)})
    if style == "flush" and lid.get("ledge", 1.5):
        base["not_measured"].append("the ledge under the lid")
    top["size"] = [LX, LY, lt + max(hang)]
    top["through"] = None if risky else through

    # how the parts go together, for the fit check: the lid's corner and underside, and the bare board
    lid_corner = wall + clr if style == "flush" else 0
    top["fitted"] = {"at": [lid_corner, lid_corner, floor + room], "turned": flip, "thick": lt, "width": LY}
    if pcb:
        base["board"] = {"size": [pcb["x"], pcb["y"], thick], "at": [wall + ou, wall + ov, floor + up],
                         "holes": pcb.get("holes", []), "hole_dia": float(bs[1:])}
    return {"base": base, "lid": top, **({"din_clip": din_clip()} if din else {}),
            **({"bar_clip": bar_clip(mount["bar"], 40.0, pad=True)} if on_bar else {})}


def plate(p):
    S = _screws()
    X, Y, t = p["plate"]["x"], p["plate"]["y"], p["plate"].get("thickness", 3.0)
    m, cuts = p.get("mount", {}), p.get("cutouts", [])
    kind = m.get("type", "holes")
    out = {"holes": [], "not_measured": []}
    high = 0
    for n, b in enumerate(p["boards"]):
        up, s = b.get("standoff_height", 5), S[b.get("hole_screw", "M2.5")]
        for i, (x, y) in enumerate(b["holes"]):
            high = max(high, up)
            out["holes"].append(_hole(f"{b.get('label', f'board {n + 1}')} standoff {i + 1}",
                                      (b["offset"][0] + x, b["offset"][1] + y), (UNDER_PILOT, t + up), s["pilot"]))
    through = 0
    if kind in ("holes", "both"):
        s = S[m.get("screw", "M4")]
        d = m.get("inset", s["head"] / 2 + 2)
        for i, at in enumerate((u, v) for u in (d, X - d) for v in (d, Y - d)):
            name = f"corner screw {i + 1}"
            out["holes"].append(_sunk(name, at, t, s, skin=0.6) if m.get("countersink", True)
                                else _hole(name, at, (0, t), s["clear"]))
            through += 1
    if kind in ("din", "both", "bar_clip"):
        for i, dx in enumerate((-DIN_APART / 2, DIN_APART / 2)):
            out["holes"].append(_sunk(f"{'bar' if kind == 'bar_clip' else 'DIN'} clip screw {i + 1}", (X / 2 + dx, Y / 2), t, S["M3"], skin=0.6))
            through += 1
    odd = _overlapping(cuts)
    for i, c in enumerate(cuts):
        if i in odd:
            out["not_measured"].append(f"{_label(c, i)}: odd-shaped opening")
        else:
            out["holes"].append(_hole(_label(c, i), tuple(c["center"]), (0, t), c.get("diameter"), c.get("size")))
            through += 1
    out["size"] = [X, Y, t + high]
    out["through"] = None if odd else through
    return {"plate": out, **({"din_clip": din_clip()} if kind in ("din", "both") else {}),
            **({"bar_clip": bar_clip(m["bar"], 40.0, pad=True)} if kind == "bar_clip" else {})}


def clip_alone(p):
    board = p.get("board")
    return {"bar_clip": bar_clip(p["bar"], p.get("width", 0 if board else 8.0), board)}


FAMILIES = {"enclosure": enclosure, "plate": plate, "bar_clip": clip_alone}


def expected(spec):
    """{part name: what it should measure}"""
    return FAMILIES[spec["family"]](spec["params"])

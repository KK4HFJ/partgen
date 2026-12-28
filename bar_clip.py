"""Snap-on clip for a flat bar, such as the top crossbar of a Prusa MK3S+ frame. No screws into the bar.

Used three ways:
- family "bar_clip" on its own: a plain clip (8 mm wide makes a good fit test before a bigger print);
- family "bar_clip" with params.board: the clip carries a small two-hole board, such as a vibration sensor;
- mount.type "bar_clip" on an enclosure or a plate: a clip that screws to the underside like the DIN clip does.

As printed it lies on its side: X runs up the bar, Y from the front of the bar to the back, Z along the bar.
The layers then run round the clip, so it bends along them and doesn't snap off.
Fit: hook the long lip over the top of the bar and push the bottom in until it clicks. Release: push the tail up.

Bed grip: a slicer brim would fill the slot the bar goes into. So the clip carries its own brim, one layer thick,
round the outside only. Trim it off after printing. The slicer brim stays off (slice.NO_BRIM_PARTS).
"""
import math

from build123d import (Align, Axis, Box, Cylinder, Edge, Face, Kind, Part, Plane, Pos, Rot, Vector, Wire, extrude,
                       offset)

from enclosure import SCREWS

C, MIN, MAX = Align.CENTER, Align.MIN, Align.MAX

# The snap. Printed in PLA for a 6.4 x 40.2 mm bar and fits it with no play (28 Dec 2026).
WALL = 2.2              # clip thickness, the same all the way round
GAP = 0.5               # behind the bar, so only the pad touches and the back can bow a little
SQUEEZE = 0.15          # how far the pad reaches into the bar's space
PLAY = 0.15             # free height on the bar
CATCH = 0.8             # height of the snap catch
LIP = 4.0               # how far the top lip comes down the front of the bar
CATCH_REACH = 2.5       # how far the bottom arm sticks out in front of the bar
TAIL = 5.0              # the release lever behind the clip
WIDTH = 8.0             # along the bar

SEAT_H = 8.0            # height of a board seat or screw pad, up the bar, centered
STEP = 1.4              # board seats: how deep the relief under the board's small parts is
SCREW = "M3"            # screw pad for a box or plate: the same two screws as the DIN clip
SCREW_SPACING = 24.0
SCREW_DEPTH = 5.0
PAD_WIDTH = 40.0        # clip width when it carries a box or plate
PAD_UP = TAIL + 0.5     # the pad stands this far behind the clip, so the box clears the tail
MIN_ACROSS = 20.0       # the smallest box or plate the pad holds steady, up the bar
BRIM, BRIM_T = 5.0, 0.2
BRIM_FRONT = 4.5        # the brim stops this far in front of the clip


def resolve(p: dict) -> dict:
    """p: bar_clip params, or a mount's {"bar": {...}}"""
    b = p.get("board")
    d = {"bt": p["bar"]["thickness"], "bh": p["bar"]["height"], "w": p.get("width", WIDTH), "board": None,
         "pad": False}
    d["back"] = d["bt"] + GAP                 # inside of the clip's back
    d["root"] = d["back"] + WALL              # outside of it
    d["mid"] = d["bh"] / 2
    if b:
        s = SCREWS[b.get("hole_screw", "M3")]
        up = b.get("standoff_height", 4.0)
        d["board"] = {"apart": b["holes_apart"], "pilot": s["pilot"], "seat": d["root"] + up, "up": up,
                      "clear": b.get("parts_from_hole"), "depth": b.get("screw_depth", up + 1.5)}
        d["w"] = p.get("width", round(b["holes_apart"] + s["pilot"] + 2 * BOARD_EDGE, 1))
    return d


BOARD_EDGE = 3.0        # plastic outside a board screw's pilot hole, along the bar


def mount_clip(bar: dict) -> dict:
    """The clip that carries a box or plate."""
    d = resolve({"bar": bar, "width": PAD_WIDTH})
    d["pad"] = True
    return d


def profile(d):
    """Corner points of the side view, each with its rounding radius. (up the bar, back from its front face)"""
    bh, bt, back, root, m = d["bh"], d["bt"], d["back"], d["root"], d["mid"]
    return [(-PLAY - WALL, -CATCH_REACH, 1), (-PLAY - WALL, root + TAIL, 1), (-PLAY, root + TAIL, 1),
            (-PLAY, root, 1), (bh + WALL, root, 1.5), (bh + WALL, -WALL, 1.5), (bh - LIP, -WALL, 0.5),
            (bh - LIP, -1, 0.4), (bh - LIP + 1.1, 0, 0.6), (bh, 0, 0.3), (bh, back, 0.6),
            (m + 6, back, 1), (m + 3.5, bt - SQUEEZE, 1), (m - 3.5, bt - SQUEEZE, 1), (m - 6, back, 1),
            (-PLAY, back, 0.6), (-PLAY, 0, 0.2), (CATCH, -0.2, 0.25), (CATCH, -1.2, 0.6),
            (-PLAY - 0.4, -CATCH_REACH, 0.6)]


def _rounded(points) -> Face:
    """A closed outline with every corner rounded."""
    n, cuts = len(points), []
    for i, (x, y, r) in enumerate(points):
        p = Vector(x, y)
        a = (Vector(*points[i - 1][:2]) - p).normalized()
        b = (Vector(*points[(i + 1) % n][:2]) - p).normalized()
        half = math.acos(max(-1, min(1, a.dot(b)))) / 2
        t = r / math.tan(half)
        mid = p + (a + b).normalized() * (r / math.sin(half) - r)
        cuts.append((p + a * t, mid, p + b * t))
    edges = []
    for i, (start, mid, end) in enumerate(cuts):
        edges += [Edge.make_three_point_arc(start, mid, end), Edge.make_line(end, cuts[(i + 1) % n][0])]
    return Face(Wire(edges))


def _brim(d, foot: Face) -> Part:
    """5 mm round the outside. Never in the slot, in front of its mouth, or between the clip and a box pad's sides."""
    ring = extrude(offset(foot, amount=BRIM, kind=Kind.ARC), BRIM_T, dir=(0, 0, 1))
    lo, hi = -PLAY - WALL, d["bh"] + WALL
    big = 10 * BRIM_T
    ring -= Pos(-PLAY, -100, 0) * Box(d["bh"] + PLAY, 100 + d["back"], big, align=(MIN, MIN, C))     # slot and mouth
    ring -= Pos((lo + hi) / 2, -CATCH_REACH - BRIM_FRONT, 0) * Box(hi - lo + 50, 50, big, align=(C, MAX, C))
    return ring


def build_clip(d) -> Part:
    w, root, m = d["w"], d["root"], d["mid"]
    side = _rounded(profile(d))
    clip = extrude(side, w, dir=(0, 0, 1))
    if d["pad"]:
        pad = Pos(m, root - 0.8, 0) * Box(SEAT_H, PAD_UP + 0.8, w, align=(C, MIN, MIN))
        clip += pad
        for z in (w / 2 - SCREW_SPACING / 2, w / 2 + SCREW_SPACING / 2):
            clip -= Pos(m, root + PAD_UP, z) * Rot(90, 0, 0) * Cylinder(
                SCREWS[SCREW]["pilot"] / 2, SCREW_DEPTH, align=(C, C, MIN))
    b = d["board"]
    if b:
        clip += _seats(d)
        for z in (w / 2 - b["apart"] / 2, w / 2 + b["apart"] / 2):
            clip -= Pos(m, b["seat"], z) * Rot(90, 0, 0) * Cylinder(b["pilot"] / 2, b["depth"], align=(C, C, MIN))
    foot = clip.faces().sort_by(Axis.Z)[0]
    outer = Face(foot.outer_wire())
    if outer.normal_at().Z < 0:
        outer = -outer
    return clip + _brim(d, outer)


def _seats(d) -> Part:
    """Two raised seats, one at each end of the clip's width, with room between them for the board's parts.
    The upper one starts on a 45-degree slope, so it prints without support."""
    b, w, root, m = d["board"], d["w"], d["root"], d["mid"]
    inner = b["apart"] / 2 - b["pilot"] / 2 - 1.95          # half the open width between the seats
    relief = STEP if b["clear"] is not None else 0.0
    land = b["seat"] - relief
    skin = min(1.2, land - root)
    slope = min(land - root - skin, 2 * inner - 0.5)
    zc = w / 2

    def across(points, x0, x1):          # points: (depth Y, along the bar Z)
        f = Face(Wire.make_polygon([Vector(x0, y, z) for y, z in points], close=True))
        return extrude(f, x1 - x0, dir=(1, 0, 0))

    seats = across([(root - 0.8, 0), (root - 0.8, w), (land, w), (land, zc + inner),
                    (land - slope, zc + inner - slope), (root + skin, zc + inner - slope), (root + skin, zc - inner),
                    (land, zc - inner), (land, 0)], m - SEAT_H / 2, m + SEAT_H / 2)
    if relief:                           # only the strip above the board's small parts touches the board
        x0 = m - (b["clear"] - 0.25)
        seats += across([(land - 0.5, 0), (land - 0.5, zc - inner), (b["seat"], zc - inner), (b["seat"], 0)],
                        x0, m + SEAT_H / 2)
        seats += across([(land - 0.5, zc + inner), (land, zc + inner), (b["seat"], zc + inner + relief),
                         (b["seat"], w), (land - 0.5, w)], x0, m + SEAT_H / 2)
    return seats


# ---------- the family ----------
def build(spec: dict):
    d = resolve(spec["params"])
    return d, {"bar_clip": build_clip(d)}


VIEWS = [("Clip - iso", 35, -60, "bar_clip"), ("Clip - side view", 89, -90, "bar_clip"),
         ("Clip - back", 10, 90, "bar_clip"), ("Clip - front, bar side", 10, -90, "bar_clip")]
END_VIEW = ("Bar clip - side view", 89, -90, "bar_clip")


def views(d):
    return VIEWS


def assembly(d):
    return {"bar_clip": {"assembled": [0, 0, 0], "exploded": [0, 0, 0]}}


def plate_holes():
    """Where a box or plate needs its two clip screws, from its center (X along the bar)."""
    return [(-SCREW_SPACING / 2, 0.0), (SCREW_SPACING / 2, 0.0)]


def under(d):
    """How the viewer turns the printed clip to sit under a box or plate: back up, bar along X."""
    # printed X (up the bar) -> Y, printed Y (back) -> Z, printed Z (along the bar) -> X
    x, y, z = -d["w"] / 2, -d["mid"], -(d["root"] + PAD_UP)
    return {"assembled": [x, y, z], "exploded": [x, y, z - 25], "rot": [90, 90, 0]}


def outline_y(d):
    """The clip's extent up and down the bar (Y), from the center of the box or plate."""
    return -PLAY - WALL - d["mid"], d["mid"] + WALL


def snap_strain(d):
    """Peak bending strain (%) while the catch passes the bar, treating the back and the bottom arm as beams."""
    arm, leg = d["back"] + WALL / 2, d["bh"]
    return 100 * (CATCH + PLAY) * WALL / (2 * (arm * leg + arm * arm / 3))


def bar_checks(d):
    errs, warns = [], []
    s = snap_strain(d)
    if s > 1.5:
        errs.append(f"The bar is too small for this clip: snapping it on would bend the plastic about {s:.1f}%, "
                    f"which can crack it")
    elif s > 0.8:
        warns.append(f"Snapping the clip on bends the plastic about {s:.1f}%: PLA may crack if it goes on and off a lot")
    if (round(d["bt"], 2), round(d["bh"], 2)) != (6.4, 40.2):
        warns.append("This clip has only been printed for a 6.4 x 40.2 mm bar. Print one 8 mm wide, with nothing on "
                     "it, as a fit test first")
    return errs, warns


def design_checks(d):
    errs, warns = bar_checks(d)
    b = d["board"]
    if b:
        edge = (d["w"] - b["apart"] - b["pilot"]) / 2
        if edge < 1.5:
            errs.append(f"The clip is too narrow for the board: width must be at least "
                        f"{b['apart'] + b['pilot'] + 3:.1f} mm for holes {b['apart']} mm apart")
        if b["apart"] / 2 - b["pilot"] / 2 - 1.95 < 1.5:
            errs.append(f"The board's holes are too close together ({b['apart']} mm) for two seats")
        if b["depth"] > b["up"] + WALL - 0.6:
            errs.append(f"The board screws would come out on the bar side: screw_depth can be at most "
                        f"{b['up'] + WALL - 0.6:.1f} mm")
        if b["clear"] is not None and b["clear"] - 0.25 < b["pilot"] / 2:
            errs.append(f"parts_from_hole {b['clear']} mm leaves no seat round the screws")
        warns.append(f"Use screws that reach no more than {b['depth']:.1f} mm into the clip")
    return errs, warns

"""DIN-rail clip for TS35 x 7.5 rail, screwed to the underside of a plate with two M3 screws.

As printed: the face that meets the plate is on the bed (z=0), the rail side is up. The rail runs along X.
A fixed hook catches the upper rail lip (+Y); a latch on two flexible arms catches the lower lip (-Y).
Fit: hook the top over the rail, press the bottom until it clicks. Release: lever the bottom arm down
(-Y) with a screwdriver. The arms bend in the print plane, along the layers, so they don't snap off.
"""
from build123d import Box, Cylinder, Pos, Rot, Part, Align

from enclosure import SCREWS

C, MIN, MAX = Align.CENTER, Align.MIN, Align.MAX

RAIL_HALF = 17.5        # TS35: lip edges at +-17.5 mm from the rail center
LIP_T = 1.0             # rail lip thickness
LIP_INNER = 13.5        # lips run from 13.5 to 17.5 mm off center
FIT = 0.3               # play around the lips
CATCH = 1.6             # how far the hooks reach behind the lip, toward the center
CATCH_T = 1.6           # hook thickness (Z)
WALL = 2.0              # hook wall / latch arm thickness (Y)
SLOT = 1.0              # gap that frees the latch arms from the body
ANCHOR = 3.0            # half-width of the bridge that holds the latch arms (X)

LENGTH = 40.0           # along the rail
BODY_T = 6.0            # body thickness under the rail
SCREW = "M3"
SCREW_SPACING = 24.0    # the two screws, along the rail, centered
PILOT_DEPTH = 5.0

VIEWS = [("Clip - iso", 30, -60, "din_clip"), ("Clip - end (rail profile)", 0, 0, "din_clip"),
         ("Clip - rail side", 89, -90, "din_clip"), ("Clip - plate side", -89, -90, "din_clip")]


def plate_holes():
    """Where the plate needs its two clip screws, relative to the plate center (X along the rail)."""
    return [(-SCREW_SPACING / 2, 0.0), (SCREW_SPACING / 2, 0.0)]


def build_clip() -> Part:
    T, L = BODY_T, LENGTH
    hook_z = T + LIP_T + FIT                      # underside of the catches
    top = hook_z + CATCH_T                         # top of hooks and latch
    y_top_wall = RAIL_HALF + FIT                   # inner face of the fixed hook wall
    y_bot_wall = -(RAIL_HALF + FIT)                # inner face of the latch wall

    # body: from the latch slot to the outside of the fixed hook
    body_lo = y_bot_wall + SLOT
    body_hi = y_top_wall + WALL
    clip = Pos(0, (body_lo + body_hi) / 2, 0) * Box(L, body_hi - body_lo, T, align=(C, C, MIN))

    # fixed hook (+Y): wall up past the lip, then a catch reaching back toward the center
    clip += Pos(0, y_top_wall + WALL / 2, T) * Box(L, WALL, top - T, align=(C, C, MIN))
    clip += Pos(0, y_top_wall - CATCH / 2, hook_z) * Box(L, CATCH, CATCH_T, align=(C, C, MIN))

    # latch (-Y): one bar the full length and full height, with its catch on top...
    clip += Pos(0, y_bot_wall - WALL / 2, 0) * Box(L, WALL, top, align=(C, C, MIN))
    catch = Pos(0, y_bot_wall + CATCH / 2, hook_z) * Box(L, CATCH, CATCH_T, align=(C, C, MIN))
    # ...a 45-degree lead-in on the catch so the lip pushes the latch out as the clip is pressed on
    ramp = Pos(0, y_bot_wall + CATCH, top) * Rot(45, 0, 0) * Box(L + 2, CATCH * 1.5, CATCH * 1.5)
    clip += catch - ramp
    # ...held to the body only by a short bridge in the middle, so both halves of the bar can flex
    clip += Pos(0, y_bot_wall + SLOT / 2, 0) * Box(2 * ANCHOR, SLOT, T, align=(C, C, MIN))

    # screw pilots from the plate side
    pilot = SCREWS[SCREW]["pilot"]
    for x, y in plate_holes():
        clip -= Pos(x, y, 0) * Cylinder(pilot / 2, PILOT_DEPTH, align=(C, C, MIN))
    return clip


def outline_y():
    """The clip's extent across the rail (Y), for the plate checks."""
    return -(RAIL_HALF + FIT + WALL), RAIL_HALF + FIT + WALL

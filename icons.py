"""Vent shapes cut through a lid: decorative, but every stroke is open (none encloses an area), so no loose
piece is left to drop out of the part.

radio_tower: the KK4HFJ radio tower (kk4hfj.com icon), a mast with a dot on top, a base bar and two pairs
of radio waves. Proportions measured from the 180 px site icon, in icon pixels; the tool is scaled so its
overall width is `width` mm, centered on its bounding box, tower pointing to +Y before rotation.
"""
import math

from build123d import Align, Box, Cylinder, Part, Polygon, Pos, Rot, extrude

C = Align.CENTER

# icon pixels (y down in the image, flipped below)
DOT = (89.5, 47.5)
DOT_R = 12.0
MAST_W, MAST_BOTTOM = 14.0, 155.5
BASE_Y, BASE_W, BASE_T = 155.5, 76.0, 10.0
WAVES = [(23.5, 12.5), (47.0, 12.0)]        # (radius to the stroke's center line, stroke width)
WAVE_HALF_ANGLE = 48.0                       # each wave spans +-this about the horizontal

# bounding box of the shape (icon px), for centring and for the checks
_X0 = DOT[0] - WAVES[-1][0] - WAVES[-1][1] / 2
_X1 = DOT[0] + WAVES[-1][0] + WAVES[-1][1] / 2
_Y0 = DOT[1] - (WAVES[-1][0] + WAVES[-1][1] / 2) * math.sin(math.radians(WAVE_HALF_ANGLE)) - WAVES[-1][1] / 2
_Y1 = BASE_Y + BASE_T / 2
ASPECT = (_Y1 - _Y0) / (_X1 - _X0)           # height / width
MIN_WEB_PX = (WAVES[0][0] - WAVES[0][1] / 2) - DOT_R   # thinnest plastic left between two cuts


def radio_tower_footprint(width):
    return width, width * ASPECT


def min_web(width):
    return MIN_WEB_PX * width / (_X1 - _X0)


def _p(x, y, s):
    """icon px -> mm, centered on the bounding box, y up"""
    return (x - (_X0 + _X1) / 2) * s, ((_Y0 + _Y1) / 2 - y) * s


def radio_tower(width, depth) -> Part:
    s = width / (_X1 - _X0)
    cx, cy = _p(*DOT, s)
    parts = [Pos(cx, cy, 0) * Cylinder(DOT_R * s, depth)]
    _, ym = _p(0, MAST_BOTTOM, s)
    parts.append(Pos(cx, (cy + ym) / 2, 0) * Box(MAST_W * s, cy - ym, depth))
    bx, by = _p(DOT[0], BASE_Y, s)
    bar = BASE_W * s - BASE_T * s
    parts.append(Pos(bx, by, 0) * Box(bar, BASE_T * s, depth))
    for sx in (-1, 1):
        parts.append(Pos(bx + sx * bar / 2, by, 0) * Cylinder(BASE_T * s / 2, depth))
    for r, w in WAVES:
        r, w = r * s, w * s
        for side in (0, 180):
            a0, a1 = side - WAVE_HALF_ANGLE, side + WAVE_HALF_ANGLE
            outer, inner = r + w / 2, r - w / 2
            pts = ([(cx + outer * math.cos(math.radians(a)), cy + outer * math.sin(math.radians(a)))
                    for a in [a0 + (a1 - a0) * i / 24 for i in range(25)]] +
                   [(cx + inner * math.cos(math.radians(a)), cy + inner * math.sin(math.radians(a)))
                    for a in [a1 - (a1 - a0) * i / 24 for i in range(25)]])
            parts.append(Pos(0, 0, -depth / 2) * extrude(Polygon(*pts, align=None), depth))
            for a in (a0, a1):   # round ends
                parts.append(Pos(cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a)), 0)
                             * Cylinder(w / 2, depth))
    out = parts[0]
    for p in parts[1:]:
        out += p
    return out


def rotated(tool, rotation):
    return Rot(0, 0, rotation) * tool if rotation else tool

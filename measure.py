"""Measure a finished STL against the numbers expect.py works out from the spec.

The design checks in checks.py test the numbers the geometry code computed. This one slices the exported mesh
and measures what's really there, so a hole that ended up in the wrong place, or the wrong size, stops the job
before slicing. It never looks at the CAD model. Then it puts the lid on the box, with the bare board inside, and
looks for plastic that would have to be in two places at once (this part needs manifold3d).

CLI:     python measure.py jobs/<job> [--show]      (or an out/<name> folder; --show prints every measurement)
Library: check(expected, stl_path) -> (results, notes). results: (check name, passed, what was measured) for
         everything the spec sets. notes: things worth a look that the spec says nothing about.
"""
import json, math, sys
from pathlib import Path

import numpy as np
import trimesh

AXIS = {"x": 0, "y": 1, "z": 2}
EPS = 0.05        # mm: how far inside each end of a feature it is sliced
BEYOND = 0.3      # mm: a feature must have stopped (or changed size) this far past its end
TOL = 0.05        # mm: position and size. The STL export is good to 0.01
ROOM = 0.25       # mm: the lid needs at least this much above the board, or a normal print error holds it open
OVERLAP = 0.2     # mm: parts that overlap by more than this can't go together; less is a warning (a tight fit)


# ---------- slicing ----------
def slice_loops(mesh, axis, height):
    """Closed outlines where the plane cuts the mesh: a list of Nx2 arrays (the other two axes, in order).
    Neighboring triangles are joined by the mesh edge they share, so no distance tolerance is involved."""
    v, f = mesh.vertices, mesh.faces
    above = v[:, axis] > height
    f = f[(above[f].sum(axis=1) % 3) != 0]
    if not len(f):
        return []
    e = np.stack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]], axis=1)          # triangle, edge, end
    e = np.sort(e[above[e[:, :, 0]] != above[e[:, :, 1]]], axis=1)            # two cut edges per triangle
    edges, node = np.unique(e, axis=0, return_inverse=True)
    a, b = v[edges[:, 0]], v[edges[:, 1]]
    t = (height - a[:, axis]) / (b[:, axis] - a[:, axis])
    pts = (a + t[:, None] * (b - a))[:, [i for i in range(3) if i != axis]]
    links = [[] for _ in range(len(edges))]
    for p, q in node.reshape(-1, 2):
        links[p].append(q)
        links[q].append(p)
    loops, seen = [], np.zeros(len(edges), bool)
    for start in range(len(edges)):
        path, here = [], start
        while here is not None and not seen[here]:
            seen[here] = True
            path.append(here)
            here = next((n for n in links[here] if not seen[n]), None)
        if len(path) > 2 and start in links[path[-1]]:
            loops.append(pts[path])
    return loops


def _inside(p, loop):
    x, y = loop[:, 0], loop[:, 1]
    x2, y2 = np.roll(x, -1), np.roll(y, -1)
    cut = (y > p[1]) != (y2 > p[1])
    return bool(np.sum(p[0] < x[cut] + (p[1] - y[cut]) * (x2[cut] - x[cut]) / (y2[cut] - y[cut])) % 2)


def _centroid(loop):
    o = loop[0]
    x, y = (loop - o).T
    x2, y2 = np.roll(x, -1), np.roll(y, -1)
    c = x * y2 - x2 * y
    return o + np.array([((x + x2) * c).sum(), ((y + y2) * c).sum()]) / (3 * c.sum())


def outlines(loops, solid):
    """The outlines round solid plastic (solid=True), or round openings (False)."""
    return [a for i, a in enumerate(loops)
            if (sum(_inside(a[0], b) for j, b in enumerate(loops) if j != i) % 2 == 0) == solid]


def _box(loop):
    return tuple(loop.max(axis=0) - loop.min(axis=0))


def _clear(c, loop):
    """Shortest distance from c to the outline."""
    d = np.roll(loop, -1, axis=0) - loop
    t = np.clip(((c - loop) * d).sum(axis=1) / (d * d).sum(axis=1), 0, 1)
    return float(np.linalg.norm(loop + t[:, None] * d - c, axis=1).min())


# ---------- features ----------
def _want(f):
    return tuple(f["size"]) if "size" in f else (f["dia"],)


def _err(f, got):
    return max(abs(g - w) for g, w in zip(got, _want(f)))


def _nearest(mesh, f, height, solid):
    """The outline nearest to where the feature should be: (distance off, measured size)."""
    found = outlines(slice_loops(mesh, AXIS[f["axis"]], height), solid)
    if not found:
        return None
    at = np.array(f["at"], float)
    off, c, loop = min(((float(np.linalg.norm(_centroid(p) - at)), tuple(_centroid(p)), p) for p in found),
                       key=lambda m: m[0])
    if "size" in f:
        return off, _box(loop)
    c = np.array(c)
    # the pin that really goes into a hole, or the hole that a peg really goes into
    return off, (2 * (float(np.linalg.norm(loop - c, axis=1).max()) if solid else _clear(c, loop)),)


def _fmt(v):
    return " x ".join(f"{x:.2f}" for x in v)


def _feature(mesh, f, solid, extent):
    out, name, (a, b) = [], f["name"], f["span"]
    reach = max(min(_want(f)) / 2, 2 * TOL)
    near = [m for m in (_nearest(mesh, f, z, solid) for z in (a + EPS, (a + b) / 2, b - EPS)) if m and m[0] <= reach]
    out.append((f"{name}: there from {a:g} to {b:g} mm", len(near) == 3, f"found in {len(near)} of 3 slices"))
    if near:
        off = max(m[0] for m in near)
        got = max((m[1] for m in near), key=lambda g: _err(f, g))
        out.append((f"{name}: position", off <= TOL, f"{off:.2f} mm off"))
        out.append((f"{name}: size", _err(f, got) <= TOL, f"{_fmt(got)}, spec {_fmt(_want(f))}"))
    for end, z in ((a, a - BEYOND), (b, b + BEYOND)):
        if 0 < z < extent[AXIS[f["axis"]]]:
            m = _nearest(mesh, f, z, solid)
            on = bool(m and m[0] <= TOL and _err(f, m[1]) <= TOL)
            out.append((f"{name}: ends at {end:g} mm", not on, "goes on past it" if on else "ends"))
    return out


def _gaps(loops, coord, value):
    """Where the line (coordinate `coord` = value) crosses the outlines, along the other coordinate."""
    hits = []
    for p in loops:
        q = np.roll(p, -1, axis=0)
        cut = (p[:, coord] > value) != (q[:, coord] > value)
        p, q = p[cut], q[cut]
        hits += list(p[:, 1 - coord] + (value - p[:, coord]) * (q[:, 1 - coord] - p[:, 1 - coord])
                     / (q[:, coord] - p[:, coord]))
    return sorted(hits)


def _notch(mesh, f, extent):
    """An opening in a wall that is open at the top edge."""
    a, b = f["span"]
    top, out = f.get("top", extent[2]), []          # top: for a slot in a lid's edge, which has a lip above it
    for h in (a + EPS, (a + b) / 2, b - EPS):
        loops = slice_loops(mesh, AXIS[f["axis"]], h)
        across = _gaps(loops, 1, (f["bottom"] + top) / 2)
        left = max((x for x in across if x < f["center"]), default=None)
        right = min((x for x in across if x > f["center"]), default=None)
        up = _gaps(loops, 0, f["center"])
        if left is None or right is None or not up or across.index(left) % 2 == 0:
            return [(f"{f['name']}: open at the top", False, "no notch there")]
        out.append((abs((left + right) / 2 - f["center"]), right - left, up[-1]))
    off = max(o[0] for o in out)
    w = max((o[1] for o in out), key=lambda x: abs(x - f["width"]))
    z = max((o[2] for o in out), key=lambda x: abs(x - f["bottom"]))
    return [(f"{f['name']}: position", off <= TOL, f"{off:.2f} mm off"),
            (f"{f['name']}: width", abs(w - f["width"]) <= TOL, f"{w:.2f}, spec {f['width']:.2f}"),
            (f"{f['name']}: bottom edge", abs(z - f["bottom"]) <= TOL, f"{z:.2f}, spec {f['bottom']:.2f}")]


def _strip(mesh, f):
    """A straight ridge or groove: cut along it with one line and see where it begins and ends."""
    cuts = _gaps(slice_loops(mesh, 2, f["height"] + 0.01), f["across"], f["value"])
    left = [i for i, x in enumerate(cuts) if x < f["center"]]
    if not left or left[-1] + 1 >= len(cuts) or (left[-1] % 2 == 0) != f["solid"]:
        return [(f"{f['name']}: there", False, "nothing at the middle of its side")]
    a, b = cuts[left[-1]], cuts[left[-1] + 1]
    off = abs((a + b) / 2 - f["center"])
    return [(f"{f['name']}: position", off <= TOL, f"{off:.2f} mm off"),
            (f"{f['name']}: length", abs(b - a - f["length"]) <= TOL, f"{b - a:.2f}, spec {f['length']:.2f}")]


def _pieces(mesh):
    """Signed volume of each closed surface: positive for a piece of plastic, negative for a sealed hollow."""
    label = trimesh.graph.connected_component_labels(mesh.face_adjacency, node_count=len(mesh.faces))
    a, b, c = (mesh.vertices[mesh.faces[:, i]] for i in range(3))
    return np.bincount(label, weights=np.einsum("ij,ij->i", a, np.cross(b, c)) / 6)


def check(expected, stl):
    """Measure one part. `expected` is one entry of expect.expected(spec)."""
    mesh = trimesh.load(stl, force="mesh")
    mesh.apply_translation(-mesh.bounds[0])        # positions are from the part's -X/-Y/bottom corner
    ext, out, notes = mesh.extents, [], []
    vols = _pieces(mesh)
    out.append(("in one piece", int((vols > 0).sum()) == 1, f"{int((vols > 0).sum())} piece(s)"))
    if (vols < 0).any():
        notes.append(f"{int((vols < 0).sum())} sealed hollow(s) inside the plastic, {-vols[vols < 0].sum():.0f} mm3 "
                     f"in all, that the spec doesn't ask for")
    for ax, want, got in zip("XYZ", expected["size"], ext):
        if want is not None:
            out.append((f"overall {ax}", abs(got - want) <= TOL, f"{got:.2f}, spec {want:.2f}"))
    if expected.get("through") is not None and mesh.is_watertight:
        n = len(vols) - mesh.euler_number / 2
        out.append(("number of through openings", n == expected["through"], f"{n:g}, spec {expected['through']}"))
    for o in expected.get("outlines", []):         # overall size at one height: the inside of a box, a lid's lip
        found = outlines(slice_loops(mesh, 2, o["height"]), o["solid"])
        if o["solid"] and found:                   # a lip may be cut into several pieces: take them together
            found = [np.vstack(found)]
        got = max((_box(p) for p in found), key=lambda s: s[0] * s[1], default=(0.0, 0.0))
        out.append((f"{o['name']}: size", _err(o, got) <= TOL, f"{_fmt(got)}, spec {_fmt(o['size'])}"))
    for f in expected.get("holes", []):
        out += _feature(mesh, f, False, ext)
    for f in expected.get("pegs", []):
        out += _feature(mesh, f, True, ext)
    for f in expected.get("notches", []):
        out += _notch(mesh, f, ext)
    for f in expected.get("strips", []):
        out += _strip(mesh, f)
    return out, notes


def fit(expected, stls):
    """Put the parts of a box together. Returns (overlaps, pressed): overlaps is a list of (which parts, depth in
    mm, where); pressed is True if the lid has less than ROOM above the bare board."""
    from trimesh.boolean import difference, intersection
    solids = {}
    for name in ("base", "lid"):
        m = trimesh.load(stls[name], force="mesh")
        m.apply_translation(-m.bounds[0])
        solids[name] = m
    f = expected["lid"]["fitted"]
    if f["turned"]:                                # it was printed outside face down: turn it over about X
        solids["lid"].apply_transform(np.diag([1.0, -1.0, -1.0, 1.0]))
        solids["lid"].apply_translation([0, f["width"], f["thick"]])
    solids["lid"].apply_translation(f["at"])
    b = expected["base"].get("board")
    if b:
        board = trimesh.creation.box(b["size"])
        board.apply_translation(np.array(b["size"]) / 2)
        if b["holes"]:
            drills = [trimesh.creation.cylinder(radius=b["hole_dia"] / 2, height=20, sections=96) for _ in b["holes"]]
            for d, (x, y) in zip(drills, b["holes"]):
                d.apply_translation([x, y, 0])
            board = difference([board] + drills, engine="manifold")
        board.apply_translation(b["at"])
        solids["board"] = board
    names, found = list(solids), []
    for i, p in enumerate(names):
        for q in names[i + 1:]:
            both = intersection([solids[p], solids[q]], engine="manifold")
            if not len(both.faces):
                continue
            label = trimesh.graph.connected_component_labels(both.face_adjacency, node_count=len(both.faces))
            tri, area = both.triangles, both.area_faces
            vol = np.bincount(label, weights=np.einsum("ij,ij->i", tri[:, 0], np.cross(tri[:, 1], tri[:, 2])) / 6)
            for k in range(len(vol)):
                depth = 2 * vol[k] / area[label == k].sum()       # a thin sliver: volume over one face
                if depth > 0.01:
                    c = tri[label == k].reshape(-1, 3)
                    x, y, z = (c.min(axis=0) + c.max(axis=0)) / 2
                    found.append((f"{p} and {q}", float(depth), f"x {x:.0f}, y {y:.0f}, z {z:.0f}"))
    pressed = False
    if b:
        solids["lid"].apply_translation([0, 0, -ROOM])
        pressed = len(intersection([solids["lid"], solids["board"]], engine="manifold").faces) > 0
    return found, pressed


def report(spec, stls):
    """For run.py: ({part: summary for the report}, errors, warnings). stls: {part: path}."""
    import expect
    parts, errors, warnings = {}, [], []
    every = expect.expected(spec)
    for part, exp in every.items():
        res, notes = check(exp, stls[part])
        failed = [f"{name} ({got})" for name, ok, got in res if not ok]
        parts[part] = {"checks": len(res), "failed": failed, "notes": notes,
                       "not_measured": exp.get("not_measured", [])}
        warnings += [f"{part}: {n}" for n in notes]
        if failed:
            errors.append(f"{part}: the finished model doesn't match the spec: {'; '.join(failed)}. This is a fault in "
                          f"partgen's geometry code, not in the spec. Don't change the spec to get round it: tell the "
                          f"user, and don't print this part")
    if "fitted" in every.get("lid", {}) and not errors:
        try:
            clashes, pressed = fit(every, stls)
        except Exception as e:                     # e.g. manifold3d isn't installed
            warnings.append(f"The lid's fit in the box was NOT checked: {type(e).__name__}: {e}")
        else:
            if pressed:
                warnings.append(f"The lid has less than {ROOM} mm of room above the board, so it may not close")
            by_pair = {}
            for pair, depth, where in clashes:
                by_pair.setdefault(pair, []).append((depth, where))
            for pair, spots in by_pair.items():
                worst = max(d for d, _ in spots)
                text = (f"{pair} overlap by up to {worst:.2f} mm when put together, in {len(spots)} place(s) "
                        f"(mm from the box's -X/-Y/bottom corner): " + "; ".join(w for _, w in spots))
                if worst > OVERLAP:
                    errors.append(text + ". They can't go together: tell the user, and don't print this part")
                else:
                    warnings.append(text + ". That's a tight fit: they may bind")
    return parts, errors, warnings


def main(folder, show=False):
    import expect
    d = Path(folder)
    spec = json.loads((d / "spec.json").read_text(encoding="utf-8"))
    bad, every = 0, expect.expected(spec)
    stls = {part: d / f"{spec['name']}_{part}.stl" for part in every}
    for part, exp in every.items():
        res, notes = check(exp, stls[part])
        failed = [r for r in res if not r[1]]
        bad += len(failed)
        print(f"{part}: {len(res) - len(failed)} of {len(res)} measurements match the spec")
        for name, ok, got in (res if show else failed):
            print(f"  {'ok  ' if ok else 'FAIL'} {name} ({got})")
        for n in notes:
            print(f"  note: {n}")
        for n in exp.get("not_measured", []):
            print(f"  not measured: {n}")
    if "fitted" in every.get("lid", {}):
        clashes, pressed = fit(every, stls)
        bad += any(depth > OVERLAP for _, depth, _ in clashes)
        print(f"put together: {len(clashes)} overlap(s)" + (", and the lid presses on the board" if pressed else ""))
        for pair, depth, where in clashes:
            print(f"  {pair}: {depth:.2f} mm at {where}")
    return 1 if bad else 0


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--show"]
    if len(args) != 1:
        sys.exit(__doc__)
    sys.exit(main(args[0], "--show" in sys.argv))

"""Deterministic design-rule checks. Errors block slicing; warnings go back to the LLM/user."""
import json, math
from pathlib import Path
import jsonschema, trimesh

SCHEMA = json.loads((Path(__file__).parent / "spec_schema.json").read_text())
from enclosure import SCREWS, cutout_wh


def validate_spec(spec):
    jsonschema.validate(spec, SCHEMA)


BED = (250, 210, 210)   # Prusa MK3S+ print volume, X x Y x Z in mm


def bed_check(bbox):
    """None if the part fits the printer, either way round on the bed; otherwise an error message."""
    x, y, z = bbox
    fits = z <= BED[2] and ((x <= BED[0] and y <= BED[1]) or (y <= BED[0] and x <= BED[1]))
    return None if fits else (f"{x:.0f} x {y:.0f} x {z:.0f} mm doesn't fit the {BED[0]} x {BED[1]} x {BED[2]} mm "
                              f"print volume")


def design_checks(d):
    errs, warns = [], []
    ix, iy, iz = d["ix"], d["iy"], d["iz"]
    br = d["boss_r"]

    def hits_boss(x0, y0, x1, y1, margin=0.5):
        """Does a cavity-coords rectangle come within `margin` of any corner boss?"""
        for bx, by in d["bosses"]:
            bx, by = bx + ix / 2, by + iy / 2          # world -> cavity coords
            cx, cy = min(max(bx, x0), x1), min(max(by, y0), y1)
            if math.hypot(bx - cx, by - cy) < br + margin:
                return True
            if d["flush"]:   # the corner fill between the boss and the walls
                fx0, fx1 = (0, bx) if bx < ix / 2 else (bx, ix)
                fy0, fy1 = (0, by) if by < iy / 2 else (by, iy)
                for rx0, rx1, ry0, ry1 in ((fx0, fx1, by - br, by + br), (bx - br, bx + br, fy0, fy1)):
                    if x0 < rx1 + margin and x1 > rx0 - margin and y0 < ry1 + margin and y1 > ry0 - margin:
                        return True
        return False

    pcb = d["pcb"]
    if pcb:
        ox, oy = pcb["offset"]
        x1, y1 = ox + pcb["x"], oy + pcb["y"]
        ovl, ovr = pcb.get("overhang", [0, 0])
        if ox - ovl < d["clr"] or oy < d["clr"] or x1 + ovr > ix - d["clr"] or y1 > iy - d["clr"]:
            errs.append(f"PCB footprint ({ox - ovl:.1f},{oy:.1f})-({x1 + ovr:.1f},{y1:.1f}), with its overhanging parts, "
                        f"doesn't fit the {ix}x{iy} cavity with clearance")
        if hits_boss(ox - ovl, oy, x1 + ovr, y1):
            errs.append("PCB overlaps a corner screw boss - widen the box or move the PCB")
        h = d.get("hdr")
        if h:
            if pcb["standoff_height"] < h["min_standoff"] - 1e-6:
                errs.append(f"Board too low for its header pins: they would stick out of the bottom. "
                            f"standoff_height must be at least {h['min_standoff']:.1f} mm")
            if not h["screwed"] and h["pad_h"] < 4:
                warns.append("Little room between the pin rows for the pads the board sits on")
            for v in h["rows_v"]:
                if v - 1.5 < 0 or v + 1.5 > iy:
                    errs.append("A pin row is off the board area or against a wall: check rows_center and row_spacing")
            if "first_pin" not in pcb["headers"]:
                warns.append("first_pin not given, so the pin rows are assumed centered along the board. Many boards "
                             "(the ESP32 DevKit among them) have them off-center, and then the end pins sit past the "
                             "jumper slots. Measure the first pin's center from the board's -X edge and set first_pin")
            if h["jumper_len"] < h["pins"] * h["pitch"]:
                errs.append(f"slot_length {h['jumper_len']} mm is shorter than the row of jumper housings "
                            f"({h['pins'] * h['pitch']:.1f} mm): the end pins can't be reached")
            if h["u0"] < ox or h["u1"] > x1:
                errs.append("The pin rows run past the board's ends: check pins, pitch and first_pin")
            if d["din"] or d["bar"]:
                errs.append(f"The {'DIN' if d['din'] else 'bar'} clip would cover the jumper slots under a header-mounted board; "
                            "use one or the other")
            if not h["screwed"] and not d["lid_ribs"]:
                warns.append("No room for the lid keeper ribs above the pins: the board can lift off its pins; "
                             "make the box taller")
        if h and h["pegs"]:      # pegs must stand clear of the jumper housings; their posts are trimmed to fit
            from enclosure import peg_d, slot_keepout, PEG_POST_R
            pr = peg_d(pcb) / 2
            for hx, hy in pcb["holes"]:
                x, y = ox + hx, oy + hy
                for u0, u1, v0, v1 in slot_keepout(d):
                    if u0 - pr < x < u1 + pr and v0 - pr < y < v1 + pr:
                        errs.append(f"The peg at PCB hole ({hx},{hy}) would stand in a jumper slot")
                    elif u0 - PEG_POST_R < x < u1 + PEG_POST_R and v0 - PEG_POST_R < y < v1 + PEG_POST_R:
                        gap = max(u0 - x, x - u1, v0 - y, y - v1)
                        if gap + PEG_POST_R < 2 * pr + 1.6:
                            warns.append(f"The post under the peg at PCB hole ({hx},{hy}) is trimmed to "
                                         f"{gap + PEG_POST_R:.1f} mm wide beside a jumper slot: check it in the viewer")
        elif h and h["screwed"]:   # standoffs must not reach into the jumper slots
            so_r = SCREWS[pcb["hole_screw"]]["pilot"] / 2 + 1.6
            xa, xb = (h["u0"] + h["u1"]) / 2 - h["jumper_len"] / 2, (h["u0"] + h["u1"]) / 2 + h["jumper_len"] / 2
            for hx, hy in pcb["holes"]:
                x, y = ox + hx, oy + hy
                for v in h["rows_v"]:
                    if xa - so_r - 0.8 < x < xb + so_r + 0.8 and abs(y - v) < so_r + 1.5 + 0.8:
                        errs.append(f"Standoff at PCB hole ({hx},{hy}) runs into a jumper slot. A screw "
                                    f"standoff needs plastic round its pilot hole; set headers.hold to \"pegs\" "
                                    f"(the board drops onto thin pegs through its holes and the lid holds it down)")
        for hx, hy in pcb["holes"]:
            if not (0 < hx < pcb["x"] and 0 < hy < pcb["y"]):
                errs.append(f"PCB hole ({hx},{hy}) is outside the board outline")
        top = pcb["standoff_height"] + pcb["thickness"] + pcb["component_height"]
        uz = d["usable_z"]
        under = "the flush lid's underside" if d["flush"] else "the lid"
        if top > uz:
            errs.append(f"Tallest component reaches {top:.1f} mm, {under} is only {uz:.1f} mm above the floor")
        elif uz - top < 2:
            warns.append(f"Only {uz - top:.1f} mm between tallest component and {under}")
        band = d.get("lip_band", 0)
        edge_top = pcb["standoff_height"] + pcb["thickness"] + pcb.get("edge_height", pcb["component_height"])
        if d["plug"] and (ox < band or oy < band or x1 > ix - band or y1 > iy - band) and edge_top > uz - d["lip_depth"]:
            errs.append(f"The lid's lip ({d['lip_depth']} mm deep, {band:.1f} mm in from the walls) would land on "
                        f"the board's edge or a part on it: make the box at least "
                        f"{edge_top + d['lip_depth'] - uz:.1f} mm taller (or give pcb.edge_height, if the parts "
                        f"near the board's edges are lower than component_height)")
        # a square board corner must clear the cavity's rounded inside corner
        ri = d["ri"]
        for cx, cy in ((ox, oy), (x1, oy), (ox, y1), (x1, y1)):
            ex, ey = min(cx, ix - cx), min(cy, iy - cy)
            if ex < ri and ey < ri and ((ri - ex) ** 2 + (ri - ey) ** 2) ** 0.5 > ri - 0.05:
                errs.append(f"A board corner hits the box's rounded inside corner ({ri:.1f} mm radius): make "
                            f"corner_radius at most wall + {max(min(ex, ey) * 3.4, 0.3):.1f} mm, or give the board more room")
                break
        L = d["ledge"]
        if L and top > uz - 1.2 * (L + 0.2) and (ox < L + 0.5 or oy < L + 0.5 or x1 > ix - L - 0.5 or y1 > iy - L - 0.5):
            warns.append(f"The board's edge is under the lid ledge ({L} mm wide, {1.2 * (L + 0.2):.1f} mm deep): "
                         "check no tall part near the board edge hits it")

    for c in d["cutouts"]:
        lab = c.get("label", c["face"])
        w, h = cutout_wh(c)
        if c["shape"] == "radio_tower":
            import icons
            if c["face"] != "lid":
                errs.append(f"Cutout '{lab}': the radio tower vent is for the lid only")
            if icons.min_web(c["width"]) < 1.0:
                errs.append(f"Cutout '{lab}': at {c['width']} mm wide the plastic between the tower's dot and its "
                            f"inner waves is only {icons.min_web(c['width']):.1f} mm; make it at least "
                            f"{c['width'] / icons.min_web(c['width']):.0f} mm wide")
        if c["shape"] == "button":
            from enclosure import btn_box, _btn_nub, BTN_GAP
            u0, u1, v0, v1 = btn_box(c)
            if c["face"] != "lid":
                errs.append(f"Cutout '{lab}': a button press is for the lid only")
            elif not pcb:
                errs.append(f"Cutout '{lab}': a button press needs the board (pcb) to know how far down the button is")
            elif "press_height" not in c:
                errs.append(f"Cutout '{lab}': give press_height, the button top above the board's top face (measure it)")
            else:
                _, length = _btn_nub(d, c)
                if length < 0.5:
                    errs.append(f"Cutout '{lab}': the button top is too close to the lid for a press peg")
                elif length > 15:
                    warns.append(f"Cutout '{lab}': the press peg is {length:.0f} mm long and may snap: a lower box "
                                 "brings the lid closer to the button")
                if u0 < 0.3 or u1 > ix - 0.3 or v0 < 0.3 or v1 > iy - 0.3:
                    errs.append(f"Cutout '{lab}': the button tongue runs into the wall; point it the other way "
                                f"(tongue) or shorten it (tongue_length)")
                warns.append(f"Cutout '{lab}': its peg stops {BTN_GAP} mm above the button. Make sure a taller "
                             "part (e.g. a module shield) meets the lid first if the board lifts, or the button "
                             "will be pressed")
            for o in d["cutouts"]:
                if o is not c and o["face"] == "lid":
                    ow, oh = cutout_wh(o)
                    if o["shape"] == "button":
                        a0, a1, b0, b1 = btn_box(o)
                    else:
                        a0, a1, b0, b1 = (o["center"][0] - ow / 2, o["center"][0] + ow / 2,
                                          o["center"][1] - oh / 2, o["center"][1] + oh / 2)
                    if a0 < u1 + 1 and u0 < a1 + 1 and b0 < v1 + 1 and v0 < b1 + 1:
                        errs.append(f"Cutout '{lab}': its tongue runs into lid cut-out "
                                    f"'{o.get('label', o['face'])}' (keep 1 mm apart)")
            if d.get("hdr") and d["hdr"]["pegs"]:
                ox_, oy_ = pcb["offset"]
                from enclosure import TUBE_R, _btn_box_hit
                for hx, hy in pcb["holes"]:
                    if _btn_box_hit(c, ox_ + hx, oy_ + hy, TUBE_R + 0.5):
                        warns.append(f"No lid tube over PCB hole ({hx},{hy}): button '{lab}' needs the room. "
                                     "That end of the board is held by its pegs and the walls")
            continue
        u, v = c["center"]
        if c["face"] == "lid":
            span_u, span_v = ix, iy
        else:
            span_u = ix if c["face"] in ("front", "back") else iy
            span_v = iz
        notch = c.get("open_top") and c["face"] != "lid"
        if notch and d["flush"]:
            errs.append(f"Cutout '{lab}' is open at the top, but a flush lid can't close it: use lid style on_top")
        if u - w / 2 < 1 or u + w / 2 > span_u - 1 or v - h / 2 < 0 or (v + h / 2 > span_v and not notch):
            errs.append(f"Cutout '{lab}' runs off its face")
        elif c["face"] != "lid" and d["flush"] and v + h / 2 > d["usable_z"] - (1.2 * (d["ledge"] + 0.2) if d["ledge"] else 0):
            errs.append(f"Cutout '{lab}' reaches up into the flush lid or its ledge: keep its top below "
                        f"{d['usable_z'] - (1.2 * (d['ledge'] + 0.2) if d['ledge'] else 0):.1f} mm")
        elif c["face"] == "lid" and d["flush"] and (u - w / 2 < d["clr"] + 1 or u + w / 2 > ix - d["clr"] - 1
                                                    or v - h / 2 < d["clr"] + 1 or v + h / 2 > iy - d["clr"] - 1):
            errs.append(f"Cutout '{lab}' runs off the edge of the flush lid")
        if c["face"] == "lid":
            band = d.get("lip_band", 0) if d["plug"] else 0
            if band and (u - w / 2 < band + 0.8 or u + w / 2 > ix - band - 0.8
                         or v - h / 2 < band + 0.8 or v + h / 2 > iy - band - 0.8):
                errs.append(f"Cutout '{lab}' cuts into the lid's lip: keep it {band + 0.8:.1f} mm in from the walls")
            from enclosure import TUBE_R
            for t in d.get("lid_tubes", []):
                if (u - w / 2 - TUBE_R - 0.8 < t["u"] < u + w / 2 + TUBE_R + 0.8
                        and v - h / 2 - TUBE_R - 0.8 < t["v"] < v + h / 2 + TUBE_R + 0.8):
                    errs.append(f"Cutout '{lab}' runs into the lid tube over a board hole")
                    break
        # side cutouts that land within a boss's footprint along the wall
        reach = d["boss_reach"]
        if c["face"] != "lid" and (u - w / 2 < reach or u + w / 2 > span_u - reach):
            warns.append(f"Cutout '{lab}' is next to a corner boss - check it doesn't cut into it")
        if c["face"] != "lid" and w > 10 and v + h / 2 > 0 and not notch:
            # bridge over a side opening: FDM bridges well up to ~10-15 mm
            if w > 15:
                warns.append(f"Cutout '{lab}' is {w} mm wide - top edge is a long bridge, may sag")

    if d["csk"] and d["lid_t"] < (d["lid_screw"]["head"] - d["lid_screw"]["clear"]) / 2 + 0.6:
        warns.append("Lid is thin for a countersunk screw head: make it thicker or use a smaller screw")
    if d["plug"]:
        if d["snap_tabs"]:
            warns.append(f"Snap lid: it clicks in on {len(d['snap_tabs'])} side(s) ({', '.join(t['side'] for t in d['snap_tabs'])}). "
                         "If it's too tight or loose after a test print, change lid.lip_fit or lid.snap_catch")
        else:
            warns.append(f"Plug lid: held only by friction, the lip {d['lip_fit']} mm inside the walls all round. "
                         "If it's too tight or loose after a test print, change lid.lip_fit")
        if d["snap"]:
            for t in d["snap_tabs"]:
                most = t["run"] - 2 * d["lip_band"] - 2 * 1.0 - 1        # 1.0: the slit at each end of the tab
                if t["len"] > most:
                    errs.append(f"The snap tab on the {t['side']} side is {t['len']} mm long, but that side only has room "
                                f"for {most:.1f} mm: change lid.{'snap_length' if t['along_x'] == d['snap_along_x'] else 'snap_short_length'}")
                if d["wall"] - t["catch"] - 0.15 < 0.8:
                    errs.append(f"The snap groove leaves less than 0.8 mm of the {t['side']} wall: make the wall thicker "
                                "or the catch smaller")
                if t["catch"] * 2.5 + 0.2 > d["lip_depth"]:
                    errs.append(f"The snap ridge on the {t['side']} side is taller than the lip: make lid.lip_depth at least "
                                f"{t['catch'] * 2.5 + 0.2:.1f} mm, or the catch smaller")
            if d["snap_blocked"]:
                (warns if d["snap_tabs"] else errs).append(
                    f"No snap on the {' and '.join(d['snap_blocked'])} side: an opening or a button cuts the lid's lip away there")
            if d["snap_sides"] == 4 and d["pry"] == "none":
                warns.append("A lid that snaps in on all sides is hard to open by hand: add lid.pry_slot")
        if d["pry"] != "none":
            if d["pry_in"] < 0.6:
                errs.append("The wall is too thin for a pry slot: make it at least 1.2 mm")
            side = d["ix"] if d["pry"] in ("front", "back") else d["iy"]
            if any(c["face"] == d["pry"] and c.get("open_top") and abs(c["center"][0] - side / 2) < (cutout_wh(c)[0] + d["pry_len"]) / 2
                   for c in d["cutouts"]):
                errs.append(f"The pry slot is over an open-top notch on the {d['pry']} side, so there's no wall to pry "
                            "against: put lid.pry_slot on another side")
        if any(c.get("open_top") for c in d["cutouts"] if c["face"] != "lid"):
            warns.append("The lid's lip is cut away where an open-top notch is, so the notch stays open there")
    elif d["pry_asked"] or d["snap_asked"]:
        warns.append("lid.snap and lid.pry_slot only work with lid style plug, so they were left out")
    if d["flush"]:
        if not d["ledge"] and max(ix, iy) > 60:
            warns.append(f"Flush lid {max(ix, iy):.0f} mm long rests only on the corner posts and may flex: add a ledge")
        warns.append("Flush lid has no edge to grip: take out the screws and lift it with a screw in one hole or a "
                     "thin blade in the gap")
    if d["din"] or d["bar"]:
        import bar_clip, din
        what = "DIN clip" if d["din"] else "bar clip"
        y0, y1 = din.outline_y()
        if d["bar"]:
            e, w = bar_clip.bar_checks(d["bar"])
            errs, warns = errs + e, warns + w
            if d["ox"] < d["bar"]["w"] or d["oy"] < bar_clip.MIN_ACROSS:
                errs.append(f"The box ({d['ox']:.0f} x {d['oy']:.0f} mm outside) is too small for the bar clip; make it "
                            f"at least {d['bar']['w']:.0f} x {bar_clip.MIN_ACROSS:.0f} mm")
        elif d["ox"] < din.LENGTH or d["oy"] < y1 - y0:
            errs.append(f"The box ({d['ox']:.0f} x {d['oy']:.0f} mm outside) is smaller than the DIN clip "
                        f"({din.LENGTH:.0f} x {y1 - y0:.0f} mm); make it at least that big")
        if d["floor"] < 2:
            warns.append(f"Floor under 2 mm: the {what} screw heads won't sink fully flush")
        hr = d["din_screw"]["head"] / 2
        for x, y in d["din_holes"]:
            u, v = x + ix / 2, y + iy / 2                       # world -> cavity coords
            if hits_boss(u - hr, v - hr, u + hr, v + hr, margin=0.3):
                errs.append(f"{what[0].upper() + what[1:]} screw at ({u:.1f},{v:.1f}) hits a corner screw post; make the box bigger")
            if pcb:
                s_ = SCREWS[pcb["hole_screw"]]
                so_r = s_["pilot"] / 2 + 1.6
                ox, oy = pcb["offset"]
                for hx, hy in pcb["holes"]:
                    if math.hypot(ox + hx - u, oy + hy - v) < hr + so_r + 0.5:
                        errs.append(f"{what[0].upper() + what[1:]} screw at ({u:.1f},{v:.1f}) hits a PCB standoff; move the board")
                msg = f"The board covers a {what} screw: screw the clip on before fitting the board"
                if ox - hr < u < ox + pcb["x"] + hr and oy - hr < v < oy + pcb["y"] + hr and msg not in warns:
                    warns.append(msg)
    if d["wall"] < 1.6:
        warns.append("Wall under 1.6 mm = fewer than 4 perimeters at 0.4 mm nozzle; weak")
    return errs, warns


def mesh_checks(stl_path):
    m = trimesh.load(stl_path)
    res = {"file": Path(stl_path).name, "watertight": bool(m.is_watertight),
           "winding_ok": bool(m.is_winding_consistent), "triangles": int(len(m.faces)),
           "volume_cm3": round(m.volume / 1000, 2),
           "bbox_mm": [round(v, 2) for v in m.extents]}
    # overhang check in print orientation: faces pointing down steeper than 45 deg, above the bed
    down = m.face_normals[:, 2] < -math.cos(math.radians(45))
    above_bed = m.triangles_center[:, 2] > 0.3
    res["overhang_area_mm2"] = round(float(m.area_faces[down & above_bed].sum()), 1)
    return res

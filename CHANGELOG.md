# Changelog

All notable changes to partgen. Dates are when the version was tagged.

## Unreleased

### Changed

- The example of a bar clip that carries a board (`examples/board_bar_clip.json`) is now an illustration with made-up
  sizes. It replaces `gy521_bar_clip.json`. The feature itself hasn't changed.
- The chat page's agent knows push-in lids, the four-sided snap and the pry slot.

## 1.3.0 (2026-12-28)

Lids that snap in on all four sides, and a slot to open them. There are no new packages. After you update, restart the
service. Specs you already have build the same parts as before.

### New

- **Plug lids can snap in on all four sides.** `lid.snap_sides: 4` adds ridges and grooves on the short sides. The short
  walls are stiffer, so their ridges are a little smaller (`snap_short_length`, `snap_short_catch`).
- **Pry slot.** `lid.pry_slot` puts a shallow slot in one edge of a plug lid, to open it with a fingernail or a small
  screwdriver.
- `examples/snap_lid_fit_test.json`: a small box and lid to test the fit before you print a big one. The closure is
  copied from a one-off case that was printed in PLA and fits.
- The finished-model check measures the new ridges, grooves and slot, and the tests plant faults in them.

### Fixed

- A snap tab in the same place as an open-top notch or a button used to leave a ridge hanging in the opening. That side
  now gets no snap, and the report says so.

## 1.2.0 (2026-12-28)

A third kind of part: a clip that snaps onto a flat bar. There are no new packages. After you update, restart the
service.

### New

- **Bar clip family.** A clip that snaps onto a flat bar, such as the top crossbar of a Prusa MK3S+ frame, without
  screws into the bar. Plain, or carrying a small two-hole board such as a vibration sensor. Give it the bar's measured
  thickness and height. The snap is test-printed in PLA on a 6.4 x 40.2 mm bar.
- **Boxes and plates can hang on a bar.** `mount.type: "bar_clip"` adds the clip as a separate part, held by the same two
  M3 screws as the DIN clip.
- The bar clip carries its own one-layer brim, clear of the slot. Trim it off before you fit the clip.
- `tests/test_measure.py` also builds good bar clips, and faulty ones that must be caught.

### Changed

- The chat page always asks which material to print in, and asks what is loaded in the printer before every slice. It no
  longer picks the material itself. If you already use the page, import it again or copy the new instructions over.

## 1.1.0 (2026-12-24)

partgen now measures the finished part before it slices it.

### New

- **Finished parts are measured against the spec.** `expect.py` works out every size from the spec on its own,
  and `measure.py` slices up the exported STL and measures it. For a box, it also puts the lid on with the board
  inside and looks for parts that overlap. A part that doesn't match never reaches the slicer.
- **`together.py` puts a job's parts on one plate.** `--gap` sets the space between the brims, and `--queue`
  uploads the result to OctoPrint. It never starts a print.
- `tests/test_measure.py` builds 18 good parts that must pass and 22 with a planted mistake that must be caught.
- New package: manifold3d. Run `pip install -r requirements.txt` again after you update, and restart the service.

### Fixed

- **The snug box lid closes flat.** Two tubes in the lid touched the board and held it about 0.2 mm open at the
  antenna end.
- **Both sides of the snug box snap.** One snap ridge was 16 mm off center, so its tab couldn't bend.
- Flush boxes no longer have sealed hollow pockets in their corners.
- The spec's description now says which way positions run on the left and back walls.

If you printed the snug DevKit box with 1.0.0, print the base and the lid again. Old and new parts don't fit each
other. The new box has been printed and fitted.

## 1.0.0 (2026-12-09)

First release. Describe a part in chat, and get a checked, sliced print queued on OctoPrint.

- **Enclosures:** the board on standoffs or pegs, wall and lid cut-outs, and a lid that screws on top, sits flush or
  plugs in with snap tabs. Boards with pins-down headers get jumper slots through the floor. Optional DIN rail clip.
- **Mounting plates:** any number of boards on standoffs, with corner holes, the DIN clip or both.
- **Lid extras:** button presses and a radio tower vent.
- **Chat:** photos and PDF datasheets are kept with the chat. The agent asks for measurements instead of guessing.
- **Checks:** schema, design rules, watertight mesh, overhangs and print volume.

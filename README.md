# partgen

**Describe a part, get a printed part.** partgen turns a description of a part for your electronics into a
checked 3D model, lets you turn it around in your browser, slices it with PrusaSlicer and queues it on
OctoPrint. An AI agent (Claude, running in n8n) does the talking: it reads your photos and PDF datasheets,
writes the spec, fixes it when a check fails, and compares the rendered part with what you asked for.

It makes three kinds of part so far:

- **Enclosures**: a box with the board on standoffs, openings for connectors, buttons, LEDs and vents, and a
  lid that screws on top of the walls or flush with them, or plugs in with a friction-fit lip. Boards with pins-down headers get slots
  in the floor so Dupont jumpers plug in from underneath, even boards with no mounting holes at all.
  Optionally the box snaps onto TS35 DIN rail with the same printed clip as the plates, screwed through the
  floor.
- **Mounting plates**: a flat plate carrying one or more boards (a relay module, a PIR sensor, an ESP32...)
  on the same screw standoffs, fixed to a wall with countersunk screws or snapped onto TS35 DIN rail with a
  printed clip.
- **Bar clips**: a clip that snaps onto a flat bar, such as the top crossbar of a Prusa MK3S+ frame, with no
  screws into the bar. On its own, carrying a small sensor board, or holding up one of the boxes or plates above.

```
description, photos, datasheets
        |   (n8n chat page + Claude)
        v
   spec.json --> build123d model --> checks + measuring  --> 3D viewer + preview PNG
        |                                                          |
        |               (you look, rotate, ask for changes)  <-----+
        v
   PrusaSlicer --> G-code --> OctoPrint (queued; you start the print yourself)
        |
   Past jobs: settings, queue again, refine in chat --> a new spec, built as a new job
```

![The 3D viewer: exploded view of an ESP32 DevKit box, with the check results and print settings](docs/screenshots/viewer-exploded.png)

## Screenshots

| | |
|---|---|
| ![Chat page](docs/screenshots/chat.png) | **The chat page** (n8n + Claude). Here it answers "How is the print going?" from OctoPrint's status, read with a read-only key. The same page takes descriptions, photos and datasheets, and builds, slices and queues parts. |
| ![Refine in chat](docs/screenshots/chat-refine.png) | **Refine in chat**, opened from Past jobs. The agent loads the job's spec, changes only what you ask for, shows a before/after table and waits for your OK. The change is built as a new job; the original stays as it was. |
| ![ESP32-S3 box held by its headers](docs/screenshots/viewer-s3-headers.png) | **A dual USB-C ESP32-S3 box** for a board with no mounting holes, measured with calipers and test-printed. The board sits on two pads, jumpers plug onto its pins through two slots in the floor, and the USB-C sockets and antenna drop into open-top notches that the lid closes. |
| ![DevKit box with jumper slots](docs/screenshots/preview-devkit-headers.png) | **An ESP32 DevKit box** with pins-down headers. It keeps its four screws: the standoffs are raised so the pins clear the floor, and jumper slots run under both pin rows. |
| ![Plate with DIN-rail clip](docs/screenshots/viewer-plate-din.png) | **A mounting plate** for a relay module and a PIR sensor, with its DIN-rail clip shown exploded underneath. The checks flag that the relay covers a clip screw, so the clip goes on first. |
| ![Section cut](docs/screenshots/viewer-section.png) | **Section cut** in the 3D viewer. The red edges show the wall and lid thickness, so you can check fits before printing. |
| ![4-view preview](docs/screenshots/preview-4view.png) | **The preview image** that every build renders. Claude vision compares it with your request and answers MATCH or MISMATCH. |
| ![Past jobs](docs/screenshots/past-jobs.png) | **Past jobs**, linked from the chat page: every build with its status, print times, filament, the slicer settings each part was sliced with (brim, layers, infill, temperatures), whether its file is still on OctoPrint, a **Queue again** button that uploads the same G-code without starting it, a **Refine in chat** link that opens a new chat with that job's spec loaded (the change is built as a new job, marked "refined from" the original), and links to its 3D viewer and preview. |
| ![OctoPrint](docs/screenshots/octoprint-queued-lid.png) | **OctoPrint** printing the lid. partgen uploaded both parts; the person at the printer started the print. |

## Why it's built this way

Language models are good at understanding "a box for an ESP32 DevKit with a USB-C hole on the front and a
vent in the lid", and bad at producing exact, printable geometry. So partgen splits the job:

- **The AI only writes a small JSON spec** that has to validate against [`spec_schema.json`](spec_schema.json):
  inner size, wall and floor, the PCB and its mounting holes, the cut-outs, the screw size and print intent.
  It never writes CAD code or G-code.
- **Ordinary Python turns the spec into geometry** with [build123d](https://github.com/gumyr/build123d), so the
  same spec always gives the same part, and every dimension is derived from rules you can read.
- **Checks sit between every step.** A spec that doesn't validate, a PCB that doesn't fit, a cut-out that runs
  off its face or a mesh that isn't watertight is reported back as an error. The agent then changes the spec
  and tries again, instead of handing you a bad part.
- **A person stays in charge of the printer.** partgen uploads G-code to OctoPrint, but the chat never starts a
  print. You check the bed and press start.

## How it works, step by step

1. **You describe the part** in a chat web page served by n8n. You can attach photos of the board and PDF
   datasheets. The agent (Claude, with chat memory in Postgres so a conversation survives a browser restart)
   asks for whatever is missing, such as board size, hole positions, connector positions or component height.
   Every attachment is stored by the service first (`POST /uploads`): photos are turned upright from their
   EXIF rotation and shrunk to the model's size limit, and PDFs are checked. A separate Claude call writes a
   note about each file (what the photo shows, the dimensions printed in the datasheet, with page numbers),
   and the note is saved with the message. The model sees a file only on the turn it's sent, so on later turns
   the agent works from these notes, and its read-only `view_upload` tool can look at the stored file again.
   It confirms with you anything it read from a photo, such as which edge a connector is on, before using it
   in a spec, and it never takes millimeters from a photo.
2. **The agent writes the spec.** It reads the schema from the service (`GET /schema`), picks a family and
   fills it in. For the `enclosure` family that's: inner dimensions, wall, floor, corner radius, lid thickness and screw (M2.5, M3 or M4,
   optionally countersunk), the PCB outline, standoff height, mounting holes and tallest component, the
   cut-outs (rectangles or circles on the front, back, left, right or lid), and print intent (PLA, PETG or ASA;
   light, normal or strong; outdoor use; brim).
3. **The service builds it** (`POST /build`). `enclosure.py` resolves the dimensions and models a base with
   rounded walls, four corner screw bosses, PCB standoffs sized for the board's screws and the cut-outs, plus
   a flat lid with matching (optionally countersunk) screw holes. Both parts are designed to print without
   supports. They're exported as STL (for slicing) and STEP (for further CAD work).
4. **Design and mesh checks** run on every build ([`checks.py`](checks.py)):
   - errors: the PCB doesn't fit the cavity with clearance, it hits a corner boss, a mounting hole lies outside
     the board, the tallest component reaches the lid, or a cut-out runs off its face;
   - warnings: less than 2 mm above the tallest component, a cut-out next to a boss, a side opening wider than
     15 mm (a long bridge that may sag), or a wall under 1.6 mm;
   - mesh: watertight, consistent winding, volume, bounding box and the area of downward faces steeper than
     45° (overhangs).
   - Then the finished STLs are **measured against the spec** ([`measure.py`](measure.py)): every hole, slot,
     notch, standoff, peg, snap ridge and pry slot, plus the overall and inside size. The expected numbers come from
     [`expect.py`](expect.py), a second reading of the spec that shares no code with the geometry, so a fault in
     the CAD code can't hide itself. Last, the lid is put on the box with the bare board inside, to look for
     parts that overlap or a lid that rests on the board. A mismatch stops the job before slicing; a tight fit
     is a warning; anything it can't measure is listed in `report.json`.
5. **You and the AI look at it.** The build renders a 4-view preview PNG. A separate n8n workflow gives that
   image and your original request to Claude vision, which answers MATCH or MISMATCH with a list of problems.
   You get a link to an interactive three.js viewer (orbit, exploded view, section cut) to check it yourself,
   and you ask for changes in plain words until it's right.
6. **Slicing** (`POST /jobs/{job}/slice`) runs the PrusaSlicer command line with *your* exported printer,
   print and filament profiles. partgen changes only a short whitelist of settings:
   - strength: light = 2 perimeters, 10% gyroid; normal = 3 perimeters, 20% gyroid; strong = 5 perimeters,
     40% cubic;
   - outdoor parts asked for in PLA are printed in PETG, because PLA creeps in sun and heat;
   - supports are always off;
   - every part gets a 5 mm outer brim, whatever the material: this printer's worn PEI sheet needs it.
     Only an explicit `"brim": "off"` removes it. The DIN clip and the bar clip are the exceptions to the slicer brim: a brim
     would fill the slot that lets them spring, so they carry their own: the DIN clip has brim ears at its corners,
     which you snap off, and the bar clip has a thin brim round the outside, which you trim off.
   The report shows the slicer's time and filament estimates and the exact command used.
7. **Queueing** (`POST /jobs/{job}/print`) uploads the G-code to OctoPrint. From the chat it never starts a
   print. The service starts one only when explicitly asked for a single part and OctoPrint reports the printer
   idle and ready.

Every build is a job folder with the spec, the STL and STEP files, the preview, the viewer and `report.json`,
so you can see what was made and why, and rebuild it later from the same spec.

## What it can and can't make (yet)

partgen makes three part families so far:

- **enclosure**: a rectangular box with a screw-down lid, a PCB on standoffs and openings for connectors,
  buttons, LEDs and vents. The lid either sits on top of the walls or drops in **flush** with the wall tops,
  resting on shortened corner posts and a ledge round the inside (its 45° underside prints without support).
  A **plug** lid (`lid.style: "plug"`) has no screws and no corner posts: a lip under it friction-fits inside
  the four walls (`lip_depth`, `lip_fit`, `lip_wall`), and with `snap` the middle of the lip on each long side
  becomes a springy tab whose ridge clicks into a groove inside the wall. It suits small snug boxes sized to the board
  (`examples/esp32_devkit_snug_box.json`). `snap_sides: 4` makes the short sides click in too, and `pry_slot` puts a
  shallow slot in one edge of the lid, so you can open it with a fingernail or a small screwdriver
  (`examples/snap_lid_fit_test.json`, a quick test print). A side where an open-top notch or a button cuts the lip away
  gets no snap, and the report says so. A lid cut-out can also be a vent in the shape of the KK4HFJ radio
  tower icon (`"shape": "radio_tower"`, with `width` and `rotation`), or a **button press** (`"shape": "button"`):
  a U-shaped slot leaves a springy tongue over a button on the board, and a peg under its pad stops 0.5 mm
  above the button (`press_height` is the button top above the board, measured). Keep a taller part (the
  ESP32 module's shield in the snug example) 0.3 mm under the lid, so it meets the lid first if the board
  lifts. With a plug lid, `pcb.edge_height` is the tallest part near the board's edges, which the lip passes over.
  With `mount.type: "din"` the box gets two countersunk M3 holes in the floor and the DIN-rail clip as a
  third part. `"bar_clip"` does the same with a clip for a flat bar (see below).
  Boards **without mounting holes** can be held by their pins-down headers (`pcb.headers`): the board sits
  on two pads on the floor, one near each end, and the pins hang over two 3 mm slots through the floor, so
  Dupont jumpers push up from under the box all the way onto the pins. The pin tips stay 1 mm inside the case (`tip_cover`),
  and ribs under the lid stop just above them so the board can't lift. A board that has pins-down headers **and** mounting
  holes keeps its screws: its standoffs are made tall enough for the pins, and the jumper slots are added
  under the pin rows. Where a hole sits close to the end of a pin row (a 30-pin ESP32 DevKit at its antenna
  end) a screw standoff would block the last jumper; `headers.hold: "pegs"` drops the board onto thin pegs
  through its holes instead, on posts trimmed clear of the slots, and tubes under the lid end just above the board
  round each hole (`examples/esp32_devkit_headers_box.json`). Measure `first_pin` (many boards don't have
  their rows centered, and a build without it warns); `slot_length` makes the slots longer than the row of
  jumper housings. Parts that stick past the
  board's ends (USB sockets, an antenna) go into **open-top notches** in the end walls (`"open_top": true` on
  a wall cut-out), so the board drops straight in from above and the lid closes them.
- **plate**: a flat mounting plate, i.e. the box's floor without walls or lid. Any number of boards (a relay
  module, a PIR sensor, an ESP32...) sit on the same kind of screw standoffs. The plate fastens with
  countersunk holes near the corners (wall or panel), with a **DIN-rail clip** for TS35 rail (a second part
  that screws to the middle of the plate), both, or a **bar clip** (see below). Through-holes for wires are optional. The checks catch
  boards that overlap or run off the plate, standoffs or wire holes in the way of a screw, and boards that
  cover a clip screw (fit the clip first).
- **bar_clip**: a clip that snaps over a flat bar. Give it the bar's thickness and height, measured with calipers to
  0.1 mm. A long lip hooks over the top edge, a low catch clicks under the bottom edge, and a small pad presses on the
  back so it doesn't rattle. Push the tail up to take it off. It's one printed part, and it works three ways:
  - **plain** (`examples/bar_clip_fit_test.json`): 8 mm wide, about 2 g. Print this first for any new bar;
  - **with a `board`** (`examples/board_bar_clip.json`, an illustration): two screws hold a small board, such as a sensor,
    right behind the pad that presses on the bar. `parts_from_hole` keeps the seats off small parts under the board;
  - **under a box or plate** (`mount.type: "bar_clip"`, `examples/esp32_devkit_box_bar.json`): the clip is a separate
    part that takes two M3 screws from inside, like the DIN clip.

  The clip prints on its side with its own one-layer brim, because a slicer brim would fill the slot the bar goes
  into. Trim that brim off before you fit the clip. Only the 6.4 x 40.2 mm bar of one MK3S+ has been printed (in PLA:
  solid, no play, comes off only on purpose), so other sizes come with a reminder to print the fit test.

Apart from the lid's snap tabs and the clips, it doesn't do snap fits. It doesn't do hinges, cable glands, wall-mounting ears, or curved or freeform shapes. New families
are added the same way: a section in the schema, a module that builds the geometry, its checks and preview
views, registered in `families.py`.

## What's in here

| Path | Role |
|---|---|
| `spec_schema.json` | The contract. The agent gets this schema and must return a spec that validates against it. |
| `families.py` | The list of part families. Each provides `build()`, `design_checks()`, preview views and how its parts fit together in the viewer. |
| `enclosure.py` | Family `enclosure`: a base with PCB standoffs and cut-outs, and a screw-down or plug lid. `resolve()` derives dimensions; `build_base()` / `build_lid()` make the geometry. |
| `icons.py` | Vent shapes for lids: `radio_tower`, the KK4HFJ radio tower icon, drawn as open strokes so nothing drops out of the lid. |
| `plate.py`, `din.py` | Family `plate`: a mounting plate with board standoffs, corner holes and an optional TS35 DIN-rail clip, plus its checks. |
| `bar_clip.py` | Family `bar_clip`: the snap-on clip for a flat bar, plain or with a board, its checks, and the version that screws under a box or plate. |
| `checks.py` | Schema validation, design rules (PCB fit, boss collisions, lid clearance, cut-outs on their faces, bridge length) and mesh checks (watertight, overhang area). |
| `measure.py`, `expect.py` | Measures the finished STLs against the spec, and checks that lid, box and board go together. `python measure.py jobs/<job> --show` prints every measurement of a job. |
| `render.py`, `preview_html.py`, `preview_template.html` | The 4-view preview PNG (for the vision check) and the interactive 3D viewer (three.js: orbit, exploded view, section cut). |
| `slice.py` | PrusaSlicer CLI wrapper. Maps intent (strength, outdoor) to a short whitelist of overrides; everything else comes from your exported profiles. |
| `send.py` | OctoPrint upload, with a check that the printer is idle before anything starts. |
| `run.py` | Command line: build one spec and write the results to `out/<name>/`. |
| `together.py` | Command line: put the parts of one job on the same print (`--gap` sets the space between the brims, `--queue` uploads it to OctoPrint without starting it). |
| `service/` | FastAPI service that n8n calls (`/schema`, `/build`, `/jobs/{job}/slice`, `/jobs/{job}/print`, `/uploads`, the viewer). Bearer-token auth. `service/uploads.py` stores the chat's photos (upright, shrunk) and PDFs per chat session. |
| `tests/` | `test_uploads.py`: the chat upload store (EXIF rotation, size, PDFs, one chat can't read another's files). Run `python tests/test_uploads.py`. `test_measure.py`: good parts pass the measuring, and planted faults are caught. |
| `tools/chat_upload_regression.py` | End-to-end check of the chat page: a full-size phone photo (and optionally a PDF), then two text-only turns; fails if the agent denies a file it was sent. |
| `tools/install-service.ps1` | Installs the service as a Windows service with NSSM. |
| `n8n/` | The n8n workflows: the chat web page with the agent, three helpers, and the optional print alerts (Slack or Telegram). See [n8n/README.md](n8n/README.md). |
| `examples/` | A dual USB-C ESP32-S3 box held by its headers (measured and test-printed); 30-pin ESP32 DevKit boxes from a measured board (lid on top, flush, on a DIN clip, with jumper slots under its headers, and a snug one with a plug lid, snap, button presses and a tower vent, test-printed); and an illustration: a relay + PIR plate with corner holes and with a DIN clip. Also a bar clip for a Prusa MK3S+ crossbar (test-printed), the DevKit box hung on it (this box hasn't been printed, but an ESP32-S3 case on the same kind of clip has), an illustration of the clip carrying a small board, and a fit test for a lid that snaps in on all four sides. |
| `AGENTS.md` | Instructions for an AI coding agent: setup steps, ground rules, how to change and verify partgen. |
| `CHANGELOG.md` | What changed in each version. |
| `docs/screenshots/` | The images in this README. |

## Set it up with an AI agent

[AGENTS.md](AGENTS.md) is written for an AI coding agent (Claude Code, Codex, Cursor and similar). It has a
prompt to paste into your agent, the setup steps with a check after each one, the ground rules (it never
starts a print, never commits secrets, never invents dimensions), and how to add features and verify them.

## Quick start (command line only)

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt        # Windows: .venv\Scripts\pip
.venv/bin/python run.py examples/esp32_devkit_box.json
```

Output lands in `out/esp32_devkit_box/`: base and lid as STL and STEP, a preview PNG, the 3D viewer
(`*_preview.html`, open it in a browser) and `report.json` (errors, warnings, mesh stats, slicer commands).

## The full setup

1. **partgen service** on a PC with PrusaSlicer: see [WINDOWS_SETUP.md](WINDOWS_SETUP.md) (Windows 11; the
   Python parts also run on Linux).
2. **Slicer profiles**: export your printer, print and filament presets from PrusaSlicer, see
   [profiles/README.md](profiles/README.md).
3. **OctoPrint**: an API key in `.env`. partgen only uploads; it starts a print only when asked for one part
   and the printer is idle. The chat page never starts prints.
4. **n8n**: import the workflows in [n8n/](n8n/) and add your Anthropic, partgen and Postgres credentials.

Everything is meant for a trusted LAN. The service needs a token, but the chat page has no login, so don't
expose either to the internet.

## Print alerts (optional)

You can get a message on your phone when a print starts, finishes, fails or is canceled, by **Slack** or
**Telegram**. It works on its own, alongside the chat page:

1. **OctoPrint** sends each print event to an n8n webhook. It uses OctoPrint's built-in Events feature (a
   `system` subscription that runs `curl`), with a shared secret in the request header so nothing else on
   the network can post fake events.
2. **n8n** reads the job and printer status with a **read-only** OctoPrint API key, picks up PrusaSlicer's
   time estimate from the end of the G-code, and writes a short message, for example
   `✅ PrintDone: esp32_devkit_box_lid.gcode, 41 m (estimate 35 m). Bed is ready to clear.`
   A failure includes the printer state, the error and the temperatures. Finished jobs (done, failed,
   canceled) also go into a `print_history` table, so you can compare estimates with real print times.
3. **One small "send message" workflow** delivers it, so the channel is a single node:
   - **Slack**: a bot sends you a direct message (what this setup uses);
   - **Telegram**: a bot sends the message to your chat ID instead.

   Messages are plain text (no @mentions or links get through), capped at 4000 characters and limited to
   20 per 10 minutes.

Alerts only report. They never start, stop, pause or change anything on the printer; that stays with you.
The two workflows and the OctoPrint settings are in [n8n/README.md](n8n/README.md#print-alerts-setup).

## Before you trust a print

- What has been measured and printed:
  - The ESP32-S3 box (`examples/esp32_s3_headers_box.json`): measured board, printed and fitted twice.
  - The 30-pin ESP32 DevKit boxes: board, holes, headers, pin positions, button and part heights all
    measured with calipers on one DevKit. The header box was printed and fitted; that print showed the
    off-center pin rows, which this version fixes (`first_pin`, pegs), and the fixed box hasn't been
    reprinted yet.
  - The snug DevKit box (`examples/esp32_devkit_snug_box.json`: plug lid, snap, button presses, tower vent)
    was printed and fitted twice. On the first print the lid stood about 0.2 mm open at the antenna end, because
    its tubes touched the board, and one snap ridge was off its tab. On the second (24 Dec 2026) the lid closes
    flat, both sides snap with the same force, and the EN and BOOT presses click and spring back. A base and a lid
    from before that date don't mate with newer ones.
  - The four-sided snap lid (`examples/snap_lid_fit_test.json`): the same lip, ridges, grooves and pry slot were printed in
    PLA on a one-off case with the same 50.8 x 27.1 mm opening (28 Dec 2026). The fit was perfect, the lid
    sits flush, and it would be hard to take off without the slot. partgen's own version of it hasn't been printed yet, and neither have other sizes, PETG or ASA.
  - The bar clip on a Prusa MK3S+ crossbar: the fit test, a one-off sensor mount and a one-off ESP32-S3 case that hangs on
    the same kind of clip were printed in PLA and are on the printer (29 Dec 2026). They're
    [on Printables](https://www.printables.com/model/1986796-snap-on-vibration-sensor-package-for-the-prusa-mk3), under
    their own license. The DevKit box example on this clip (`examples/esp32_devkit_box_bar.json`) hasn't been printed.
  - The relay + PIR plate and the clip with a board are illustrations: their sizes and hole positions are placeholders.
  DevKit clones differ, so measure your own board before you print (calipers, or its datasheet).
- Print the example once and tune the screw pilot sizes (`SCREWS` in `enclosure.py`) and `clearance` for
  your printer.
- Tested with a Prusa MK3S+ and PrusaSlicer 2.9. Other printers should work with their own profiles, but
  haven't been tried.

## License

MIT, see [LICENSE](LICENSE). What you design with partgen is yours, to sell if you like. Finished designs the author
publishes elsewhere, such as on Printables, have their own licenses.

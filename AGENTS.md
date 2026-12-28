# AGENTS.md: setting up and working on partgen with an AI agent

This file is for an AI coding agent (Claude Code, Codex, Cursor, Copilot or similar) that helps you set up
partgen, adapt it to your printer, or add features. Point your agent at it, or paste the prompt below.

## Kickstart prompt

Copy this into your agent, in a terminal opened in the folder where you cloned partgen:

> Read AGENTS.md and README.md in this repository. Then help me set up partgen on this machine, one step at a
> time, following "Setup, step by step" in AGENTS.md. Before each step, tell me what you're about to do and
> what you need from me. Ask me for values you can't find (printer, OctoPrint address, hosts), and never
> invent board dimensions: ask me to measure. Never start a print, and never commit or print secrets.

## What partgen is

You describe a part for your electronics (a box for a board, a mounting plate), and partgen turns it into a
checked 3D model, a browser 3D viewer, sliced G-code and a file queued on OctoPrint. An AI agent in n8n
writes a small JSON spec. Plain Python (build123d) turns the spec into geometry, and checks run between every
step. The AI never writes CAD code or G-code. README.md explains the design. This file is about working on it.

## Ground rules (follow these on every task)

1. **Never start a print.** partgen queues files on OctoPrint. A person checks the bed and presses start.
   Don't add code paths, workflows or tool calls that start, stop, pause, jog or heat the printer.
   `send.upload(start=True)` exists for a person at the command line. Don't wire it to the chat or to n8n.
2. **No secrets in code, commits, logs or chat output.** Tokens and API keys live in `.env`, which git
   ignores. Use `.env.example` for names and placeholders. Read secrets from the environment, and don't echo
   them.
3. **Never invent dimensions.** Board sizes, hole positions, header heights and connector positions come
   from the user's calipers or a datasheet. If a value is missing, ask. A guessed hole position prints a
   part that doesn't fit.
4. **Parts must print without supports.** The base and the lid are designed support-free, and the mesh
   check reports overhang area. If a change adds overhang, reshape it (45° chamfers, open-top notches) rather
   than turning supports on.
5. **The spec schema is the contract.** Every spec field must be in `spec_schema.json`. When you add a
   feature, add it to the schema with a description, because the chat agent reads those descriptions to
   learn the feature.
6. **LAN only.** The service has bearer-token auth, but the n8n chat page has no login. Don't expose either
   to the internet.

## Setup, step by step

Do these in order and check each one before moving on. WINDOWS_SETUP.md has the Windows details. The Python
parts also run on Linux and macOS.

1. **Python.** Use Python 3.12 (what partgen was tested with). Create the environment:
   `python -m venv .venv`, then `.venv/bin/pip install -r requirements.txt` (on Windows:
   `.venv\Scripts\pip install -r requirements.txt`).
   **Check:** `.venv/bin/python run.py examples/esp32_s3_headers_box.json` prints a JSON report with
   `"ok": true`, and `out/esp32_s3_dual_usb_box/` holds STL, STEP, a preview PNG and `*_preview.html`.
   Open the HTML file in a browser.
2. **PrusaSlicer and profiles.** Install PrusaSlicer, then export the user's printer, print and filament
   presets as `.ini` files into `profiles/`, as described in profiles/README.md. Ask the user which printer
   they have. The examples were tested on a Prusa MK3S+.
3. **`.env`.** Copy `.env.example` to `.env`. Fill in the PrusaSlicer path and profile names, then generate
   `PARTGEN_TOKEN` with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Ask the user for
   `PARTGEN_PUBLIC_BASE` (how their browser and n8n reach this machine), and for `OCTOPRINT_URL` with an
   OctoPrint API key. The user should paste the key into `.env` themselves.
   **Check:** slice an example. In Python, call
   `slice.slice_part(spec, stl, stl.with_suffix(".gcode"))` on one of the STLs from step 1. It returns
   `ok`, a print time and filament grams.
4. **The service.** From the repo folder: `.venv/bin/python -m uvicorn service.app:app --host 0.0.0.0 --port 8000`. On Windows,
   `tools/install-service.ps1` installs it as a service with NSSM.
   **Check:** `GET /health` answers, and `GET /schema` with `Authorization: Bearer <token>` returns the schema.
5. **n8n.** Follow n8n/README.md. Import the workflows, set the credentials (Anthropic, partgen token,
   Postgres for chat memory, a read-only OctoPrint key), replace the `*.example.lan` hosts, and publish.
   **Check:** open `http://<n8n-host>/webhook/partgen` and ask for one of the example parts.
6. **Optional print alerts.** The `send-message` and `octoprint-events` workflows in `n8n/` send a Slack
   DM (or a Telegram message) when a print starts or ends. They only report: they never control the printer.

## Where things are

README.md has the full file table. In short:

- `spec_schema.json`: the spec contract.
- `families.py`: registry of part families (`enclosure`, `plate`, `bar_clip`).
- `enclosure.py`: the enclosure family. `resolve()` turns the spec into derived dimensions (`d`), then
  `build_base()`, `build_lid()`, `views()` and `assembly()` do the rest. The snap lid's numbers (`SNAP_*`, `PRY_*`, and the
  defaults for `lip_fit` and `snap_catch`) are from lids that were printed and fit, so don't change them without a new
  test print.
- `plate.py`, `din.py`: the plate family and the DIN-rail clip.
- `bar_clip.py`: the bar clip family, and the bar clip that boxes and plates use as a mount. Its snap numbers (`CATCH`,
  `SQUEEZE`, `PLAY`, `GAP`) are from a clip that was printed and fits, so don't change them without a new test print.
- `checks.py`: schema validation, design rules and mesh checks.
- `measure.py`, `expect.py`: measure the finished STLs against the spec, and check that the parts go together.
  `expect.py` works out every size from the spec on its own. Never import derived numbers from the geometry
  code into it: it can only catch a fault it doesn't share.
- `slice.py`: PrusaSlicer wrapper. Brim rules (`BRIM_MM`, `NO_BRIM_PARTS`) and the override whitelist live
  here.
- `send.py`: OctoPrint upload and read-only status.
- `run.py`: command line, one spec to `out/<name>/`.
- `service/app.py`: the FastAPI service. Endpoints: build, slice, queue, viewer, Past jobs, job spec, uploads.
- `service/uploads.py`: the chat's photo and PDF store (per chat session). The model sees a file only on the
  turn it's sent and chat memory keeps text only, so the chat page saves a note per file in the message and
  the agent's `view_upload` tool reads the stored file again. Keep it that way when you change the chat.
- `tests/test_uploads.py`, `tools/chat_upload_regression.py`: unit tests for the upload store, and an
  end-to-end chat check (a photo, then two text turns). Run both after any change to uploads or the chat page.
- `n8n/`: sanitized workflow exports.
- `examples/`: specs. `esp32_s3_headers_box.json` is from a measured, test-printed board. The DevKit specs
  are from one measured DevKit (the snug box is test-printed and fits). `bar_clip_fit_test.json` is test-printed on a
  measured MK3S+ crossbar. `snap_lid_fit_test.json` copies the closure of a printed one-off case. The relay + PIR plates are
  illustrations with placeholder dimensions.

## Making a change

Typical order for a new feature in a family:

1. **Schema:** add the field to `spec_schema.json`, with a default and a description.
2. **Resolve:** derive the numbers in the family's `resolve()`, keeping defaults there and not in the
   geometry code.
3. **Geometry:** build it in `build_base()` / `build_lid()` (or the plate equivalents). Work in millimeters.
   Cut-outs use face coordinates: `u` along the face, `v` up from the inside floor.
4. **Checks:** add design checks for the ways it can go wrong. An **error** means the part can't work. A
   **warning** means it might print badly, or needs the user's attention.
5. **Expected sizes:** work the new feature out again in `expect.py`, from the spec, and add a planted fault for
   it to `tests/test_measure.py`. If it can't be measured, add it to `not_measured` so the report says so.
6. **Preview and viewer:** make sure the feature shows in `views()` and `assembly()`.
7. **Example:** add or update a spec in `examples/` that uses the feature.
8. **Docs:** update README.md, and the chat agent's system message in the n8n chat page if the agent must
   know about it.

A new part family means a new module with `build`, `design_checks`, `views` and `assembly`, an entry in
`families.py`, and its own branch in the schema.

## Before you say it's done

Run every example and check the reports:

```bash
for f in examples/*.json; do .venv/bin/python run.py "$f" | .venv/bin/python -c "import json,sys; r=json.load(sys.stdin); print('$f', r['ok'], r['errors'], [(k, p.get('mesh', p).get('watertight'), p.get('mesh', p).get('overhang_area_mm2')) for k, p in r.get('parts', {}).items()])"; done
```

- Every example must report `ok: true`, and every part must be watertight.
- `python tests/test_measure.py` must pass. If a measurement fails, find out which side is wrong: don't change
  `expect.py` just to make it agree with the geometry.
- Overhang area must not grow without a reason you can explain.
- Look at the preview PNG or the 3D viewer for the part you changed. Use the section cut for wall and
  clearance changes.
- Slice at least one changed part and check it still has its brim (`; brim_width` and
  `; brim_separation = 0` in the G-code).
- If the service is running, restart it so it loads the new code. Restarting partgen doesn't affect a print
  that's running on OctoPrint. Restarting OctoPrint does, so don't do that during a print.

## Adapting to another printer

- Export that printer's profiles into `profiles/` and update `.env`.
- `checks.bed_check` compares each part with the print volume in `BED` (`checks.py`). Change it for a different printer.
- The brim is always on (5 mm, joined to the part), because parts lifted at a corner on a worn PEI sheet.
  Change `BRIM_MM` in `slice.py` if your printer doesn't need it.
- Screw pilot holes (`SCREWS` in `enclosure.py`) and the fit clearance depend on the printer. Print an
  example once and tune them.

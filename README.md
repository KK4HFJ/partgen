# partgen

**Describe a box, get a printed box.** partgen turns a description of an electronics enclosure into a
checked 3D model, lets you turn it around in your browser, slices it with PrusaSlicer and queues it on
OctoPrint. An AI agent (Claude, running in n8n) does the talking: it reads your photos and PDF datasheets,
writes the spec, fixes it when a check fails, and compares the rendered part with what you asked for.

```
description, photos, datasheets
        |   (n8n chat page + Claude)
        v
   spec.json --> build123d model --> design + mesh checks --> 3D viewer + preview PNG
        |                                                          |
        |               (you look, rotate, ask for changes)  <-----+
        v
   PrusaSlicer --> G-code --> OctoPrint (queued; you start the print yourself)
```

## What's in here

| Path | Role |
|---|---|
| `spec_schema.json` | The contract. The agent gets this schema and must return a spec that validates against it. |
| `enclosure.py` | Part family #1: a base with PCB standoffs and cut-outs, and a screw-down lid. `resolve()` derives dimensions; `build_base()` / `build_lid()` make the geometry. |
| `checks.py` | Schema validation, design rules (PCB fit, boss collisions, lid clearance, cut-outs on their faces, bridge length) and mesh checks (watertight, overhang area). |
| `render.py`, `preview_html.py`, `preview_template.html` | The 4-view preview PNG (for the vision check) and the interactive 3D viewer (three.js: orbit, exploded view, section cut). |
| `slice.py` | PrusaSlicer CLI wrapper. Maps intent (strength, outdoor) to a short whitelist of overrides; everything else comes from your exported profiles. |
| `send.py` | OctoPrint upload, with a check that the printer is idle before anything starts. |
| `run.py` | Command line: build one spec and write the results to `out/<name>/`. |
| `service/` | FastAPI service that n8n calls (`/schema`, `/build`, `/jobs/{job}/slice`, `/jobs/{job}/print`, the viewer). Bearer-token auth. |
| `tools/install-service.ps1` | Installs the service as a Windows service with NSSM. |
| `n8n/` | The n8n workflows: the chat web page with the agent, and two helpers. See [n8n/README.md](n8n/README.md). |
| `examples/` | An ESP32 DevKit box spec. |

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

## Before you trust a print

- The ESP32 hole positions in the example are placeholders. DevKit clones vary, so measure your board.
- Print the example once and tune the screw pilot sizes (`SCREWS` in `enclosure.py`) and `clearance` for
  your printer.
- Tested with a Prusa MK3S+ and PrusaSlicer 2.9. Other printers should work with their own profiles, but
  haven't been tried.

## License

MIT, see [LICENSE](LICENSE).

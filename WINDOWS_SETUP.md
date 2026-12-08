# partgen service on Windows 11

Everything runs as you, from `C:\partgen`. Commands are PowerShell. Steps 1–8 take about 30 minutes.

## 1. Python
1. Install Python 3.12 from python.org (64-bit). On the first screen tick **Add python.exe to PATH**.
2. Check in a new PowerShell: `python --version` should print `Python 3.12.x`.

## 2. Code and packages
```powershell
mkdir C:\partgen; cd C:\partgen
# unzip partgen.zip here so that C:\partgen\run.py exists
python -m venv .venv                     # private Python for this app only
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python run.py examples\esp32_devkit_box.json   # smoke test: prints "ok": true
```
The first build123d import takes ~10 s while OpenCASCADE loads; later ones are fast.

## 3. PrusaSlicer and your profiles
1. Install PrusaSlicer (Windows x64) from prusa3d.com. The CLI is `prusa-slicer-console.exe` in the same folder.
2. In PrusaSlicer, select your tuned MK3S+ printer, print and filament presets. For each one use
   **File > Export > Export Config…** and save into `C:\partgen\profiles\` with the names in `.env`
   (`printer_mk3s.ini`, `print_0.20mm_quality.ini`, `filament_pla.ini`, `filament_petg.ini`, `filament_asa.ini`).
   Export Config writes the *whole current* config, so each file holds all three sections. Order matters:
   the service loads printer, then print, then filament, so the last file wins on overlaps -- export each
   filament file with your normal printer and print presets selected.

## 4. Settings file
```powershell
copy .env.example .env
.\.venv\Scripts\python -c "import secrets; print(secrets.token_urlsafe(32))"   # paste as PARTGEN_TOKEN
notepad .env
```
Fill in `PARTGEN_TOKEN`, this PC's LAN IP in `PARTGEN_PUBLIC_BASE`, and the OctoPrint URL and API key
(OctoPrint: **Settings > Application Keys**, or the global key under **Settings > API**).

## 5. Fixed LAN IP
Give this PC a fixed IP (a static DHCP lease on your router), so the links the service hands out keep working.
n8n, the viewer links and the Traefik route all use this address.

## 6. Firewall: LAN only
Run PowerShell **as Administrator**:
```powershell
New-NetFirewallRule -DisplayName "partgen (LAN only)" -Direction Inbound -Protocol TCP -LocalPort 8000 `
  -RemoteAddress 192.168.1.0/24 -Action Allow -Profile Private,Public
```
Only LAN devices can connect; the token still guards every call. Nothing changes on the router -- no forwards.

If an n8n outside your LAN will call the service, use a VPN such as Tailscale on this PC and allow its range as well:
`-RemoteAddress 192.168.1.0/24,100.64.0.0/10`. n8n then uses this PC's VPN address or name.

## 7. First run by hand
```powershell
cd C:\partgen; .\service\start.ps1
```
From another machine on the LAN (e.g. where n8n runs): `curl http://192.168.1.XXX:8000/health` should show `prusaslicer_found: true` and all profiles `true`.
Browse `http://localhost:8000/docs` on this PC to try every endpoint (click **Authorize**, paste the token).

## 8. Run as a service (starts at boot, restarts on crash)
1. Download NSSM from nssm.cc, put `nssm.exe` in `C:\partgen\tools\`.
2. In an **Administrator** PowerShell, run `C:\partgen\tools\install-service.ps1`. It installs the `partgen`
   service (auto-start, log in `C:\partgen\service.log`, rotated at 5 MB), starts it and checks `/health`.
   After changing code or `.env`: `Restart-Service partgen` (as Administrator).
3. Power plan: **Settings > System > Power** -- sleep Never when plugged in; lid close: Do nothing.
   Set Windows Update **Active hours** to cover when you print.

## Optional: https://partgen.example.lan
Copy `service/traefik-partgen.yml` to `~/traefik/dynamic/` on your Traefik host with this PC's IP filled in, then set
`PARTGEN_PUBLIC_BASE=https://partgen.example.lan` in `.env` and restart the service.

## API summary (all JSON; `ok` says whether the step worked, `errors` go back to Claude)
| Call | What it does |
|---|---|
| `GET /health` | slicer found? profiles found? OctoPrint configured? (no token) |
| `GET /schema` | the spec JSON Schema, for the Claude prompt |
| `POST /build` (spec JSON) | validate, build, check; returns `job`, `viewer_url`, `preview_png_url` |
| `POST /jobs/{job}/slice` | slice every part; returns print time and filament grams |
| `POST /jobs/{job}/print` `{"parts":["base","lid"],"start":false}` | upload to OctoPrint. `start:true` takes one part and refuses unless the printer is idle |
| `GET /jobs/{job}/viewer?k=…` | the 3D viewer page (link from `/build`) |

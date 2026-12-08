# Starts the partgen service. Run from anywhere; NSSM points at this script for the Windows service.
# Listens on all interfaces; the Windows Firewall rule (see WINDOWS_SETUP.md) limits who can reach it to the lab LAN.
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
& "$root\.venv\Scripts\python.exe" -m uvicorn service.app:app --host 0.0.0.0 --port 8000 --log-level info

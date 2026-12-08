# Slicer profiles

partgen slices with **your** PrusaSlicer presets. The `.ini` files are not in this repository: they are
PrusaSlicer's own configuration, and yours may be tuned to your printer.

In PrusaSlicer, select your printer, print and filament presets, then use **File > Export > Export Config…**
for each file below and save it in this folder (or in `PROFILE_DIR` from `.env`):

| File (default name, see `.env`) | Select before exporting |
|---|---|
| `printer_mk3s.ini` | your printer |
| `print_0.20mm_quality.ini` | your everyday print preset |
| `filament_pla.ini` | your PLA filament |
| `filament_petg.ini` | your PETG filament |
| `filament_asa.ini` | your ASA filament |

Export Config writes the whole current configuration, so each file holds all three sections. partgen loads
printer, then print, then filament, so the last file wins: export each filament file with your normal
printer and print presets selected.

Stock presets are fine: partgen was tested with the stock Prusa MK3S+ "0.20mm QUALITY" and generic PLA presets.
`GET /health` on the service shows which files it found.

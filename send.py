"""Upload G-code to OctoPrint.  Config: OCTOPRINT_URL (e.g. http://octopi.local), OCTOPRINT_API_KEY."""
import os
from pathlib import Path
import httpx


def _cfg():
    url, key = os.environ.get("OCTOPRINT_URL"), os.environ.get("OCTOPRINT_API_KEY")
    if not url or not key:
        raise RuntimeError("OCTOPRINT_URL and OCTOPRINT_API_KEY must be set")
    return url.rstrip("/"), {"X-Api-Key": key}


def printer_state():
    url, h = _cfg()
    r = httpx.get(f"{url}/api/printer", headers=h, timeout=10)
    if r.status_code == 409:  # OctoPrint answers 409 when the printer isn't connected
        return {"operational": False, "printing": False, "text": "printer not connected"}
    r.raise_for_status()
    s = r.json()["state"]
    return {"operational": s["flags"]["operational"], "printing": s["flags"]["printing"] or s["flags"].get("paused", False),
            "text": s["text"]}


def upload(gcode_path, start=False):
    """Queue (default) or queue-and-start. Starting is refused unless the printer is idle and ready."""
    url, h = _cfg()
    if start:
        st = printer_state()
        if not st["operational"] or st["printing"]:
            return {"ok": False, "error": f"won't start a print: printer is '{st['text']}'"}
    p = Path(gcode_path)
    with p.open("rb") as f:
        r = httpx.post(f"{url}/api/files/local", headers=h, timeout=120,
                       files={"file": (p.name, f, "application/octet-stream")},
                       data={"select": "true" if start else "false", "print": "true" if start else "false"})
    if r.status_code >= 400:
        return {"ok": False, "error": f"OctoPrint {r.status_code}: {r.text[:200]}"}
    return {"ok": True, "file": p.name, "started": start, "octoprint": r.json().get("files", {}).get("local", {}).get("name")}


def file_names():
    """Names of the G-code files on OctoPrint's local storage (read-only), or None if OctoPrint can't be reached."""
    try:
        url, h = _cfg()
        r = httpx.get(f"{url}/api/files/local", headers=h, params={"recursive": "false"}, timeout=4)
        r.raise_for_status()
        return {f.get("name") for f in r.json().get("files", []) if f.get("type") == "machinecode"}
    except Exception:
        return None

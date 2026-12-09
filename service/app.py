"""partgen service -- FastAPI wrapper n8n calls.

Every pipeline result is HTTP 200 with {"ok": bool, "stage": ..., "errors": [...]}, so n8n can branch on `ok`
and hand `errors` straight back to Claude. HTTP errors are reserved for auth (401) and unknown jobs (404).

Run:  uvicorn service.app:app --host 127.0.0.1 --port 8000      (from the partgen folder)
"""
import hashlib, hmac, json, os, re, secrets, sys, threading, time
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env")

import run as pipeline          # noqa: E402
import slice as slicer          # noqa: E402
import send                     # noqa: E402

TOKEN = os.environ.get("PARTGEN_TOKEN", "")
VIEW_SECRET = (os.environ.get("PARTGEN_VIEW_SECRET") or TOKEN).encode()
DATA = Path(os.environ.get("PARTGEN_DATA", ROOT / "jobs"))
PUBLIC_BASE = os.environ.get("PARTGEN_PUBLIC_BASE", "").rstrip("/")   # e.g. http://192.168.1.50:8000
JOB_RE = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{6}$")
BUILD_SLOTS = threading.Semaphore(int(os.environ.get("PARTGEN_PARALLEL", "2")))  # OCC is CPU-heavy

if not TOKEN:
    raise SystemExit("PARTGEN_TOKEN is not set (.env). Refusing to start without auth.")

app = FastAPI(title="partgen", version="0.1.0")


# ---------- auth ----------
def require_token(authorization: str = Header(default="")):
    if not hmac.compare_digest(authorization, f"Bearer {TOKEN}"):
        raise HTTPException(401, "bad or missing bearer token")


def view_key(job):
    return hmac.new(VIEW_SECRET, job.encode(), hashlib.sha256).hexdigest()[:24]


def job_dir(job, k=None):
    if not JOB_RE.match(job):
        raise HTTPException(404, "no such job")
    if k is not None and not hmac.compare_digest(k, view_key(job)):
        raise HTTPException(401, "bad view key")
    d = DATA / job
    if not d.is_dir():
        raise HTTPException(404, "no such job")
    return d


def link(path):
    return f"{PUBLIC_BASE}{path}" if PUBLIC_BASE else path


def load(d):
    return json.loads((d / "spec.json").read_text(encoding="utf-8")), json.loads((d / "report.json").read_text(encoding="utf-8"))


# ---------- endpoints ----------
@app.get("/health")
def health():
    exe = os.environ.get("PRUSASLICER", "prusa-slicer")
    profs = {m: all(p.exists() for p in slicer.profiles(m)) for m in ("PLA", "PETG", "ASA")}
    return {"ok": True, "prusaslicer": exe, "prusaslicer_found": Path(exe).exists() or bool(_which(exe)),
            "profiles_found": profs, "octoprint_configured": bool(os.environ.get("OCTOPRINT_URL"))}


def _which(exe):
    from shutil import which
    return which(exe)


@app.get("/schema", dependencies=[Depends(require_token)])
def schema():
    """The spec contract -- n8n hands this to Claude so the schema has one source of truth."""
    return json.loads((ROOT / "spec_schema.json").read_text(encoding="utf-8"))


@app.post("/build", dependencies=[Depends(require_token)])
def build(spec: dict):
    job = time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3)
    d = DATA / job
    with BUILD_SLOTS:
        report = pipeline.run_spec(spec, d)
    k = view_key(job)
    out = {"job": job, **{x: report.get(x) for x in ("ok", "stage", "errors", "warnings")}}
    if report.get("ok"):
        out["parts"] = {p: {kk: v for kk, v in s.items() if kk != "slice_cmd"} for p, s in report["parts"].items()}
        out["material"], out["overrides"] = report["material"], report["overrides"]
        out["viewer_url"] = link(f"/jobs/{job}/viewer?k={k}")
        out["preview_png_url"] = link(f"/jobs/{job}/files/{report['preview_png']}?k={k}")
    return out


@app.get("/jobs/{job}", dependencies=[Depends(require_token)])
def job_report(job: str):
    return load(job_dir(job))[1]


@app.get("/jobs/{job}/viewer", response_class=HTMLResponse)
def viewer(job: str, k: str = Query(...)):
    d = job_dir(job, k)
    html = next(d.glob("*_preview.html"), None)
    if not html:
        raise HTTPException(404, "this job has no viewer (it failed before the build)")
    return HTMLResponse(html.read_text(encoding="utf-8"))


@app.get("/jobs/{job}/files/{name}")
def files(job: str, name: str, k: str = Query(...)):
    d = job_dir(job, k)
    if "/" in name or "\\" in name or name.startswith("."):
        raise HTTPException(404, "no such file")
    f = d / name
    if not f.is_file():
        raise HTTPException(404, "no such file")
    return FileResponse(f)


@app.post("/jobs/{job}/slice", dependencies=[Depends(require_token)])
def slice_job(job: str):
    d = job_dir(job)
    spec, report = load(d)
    if not report.get("ok"):
        return {"job": job, "ok": False, "stage": "slice", "errors": ["job didn't build; nothing to slice"]}
    results = {}
    with BUILD_SLOTS:
        for part in report["parts"]:
            stl = d / f"{spec['name']}_{part}.stl"
            results[part] = slicer.slice_part(spec, stl, stl.with_suffix(".gcode"))
    ok = all(r["ok"] for r in results.values())
    report["sliced"] = results
    (d / "report.json").write_text(json.dumps(report, indent=2))
    return {"job": job, "ok": ok, "stage": "sliced" if ok else "slice",
            "errors": [f"{p}: {r['error']}" for p, r in results.items() if not r["ok"]], "parts": results}


class PrintReq(BaseModel):
    parts: list[str] | None = None   # default: every part of the job (base + lid, or the plate, ...)
    start: bool = False   # default: queue only, so someone checks the bed before anything moves


@app.post("/jobs/{job}/print", dependencies=[Depends(require_token)])
def print_job(job: str, req: PrintReq):
    d = job_dir(job)
    spec, report = load(d)
    sliced = report.get("sliced") or {}
    req.parts = req.parts or list(report.get("parts") or sliced)
    missing = [p for p in req.parts if not sliced.get(p, {}).get("ok")]
    if missing:
        return {"job": job, "ok": False, "stage": "print", "errors": [f"not sliced: {', '.join(missing)}"]}
    if req.start and len(req.parts) > 1:
        return {"job": job, "ok": False, "stage": "print",
                "errors": ["start=true takes one part at a time; queue the rest with start=false"]}
    try:
        results = {p: send.upload(d / sliced[p]["gcode"], start=req.start) for p in req.parts}
    except Exception as e:
        return {"job": job, "ok": False, "stage": "print", "errors": [f"OctoPrint: {e}"]}
    ok = all(r["ok"] for r in results.values())
    return {"job": job, "ok": ok, "stage": "queued" if ok and not req.start else ("printing" if ok else "print"),
            "errors": [f"{p}: {r['error']}" for p, r in results.items() if not r["ok"]], "parts": results}

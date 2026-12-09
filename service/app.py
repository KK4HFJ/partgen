"""partgen service -- FastAPI wrapper n8n calls.

Every pipeline result is HTTP 200 with {"ok": bool, "stage": ..., "errors": [...]}, so n8n can branch on `ok`
and hand `errors` straight back to Claude. HTTP errors are reserved for auth (401) and unknown jobs (404).

Run:  uvicorn service.app:app --host 127.0.0.1 --port 8000      (from the partgen folder)
"""
import hashlib, hmac, html, json, os, re, secrets, sys, threading, time
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env")

import run as pipeline          # noqa: E402
import slice as slicer          # noqa: E402
import send                     # noqa: E402
from service import uploads     # noqa: E402

TOKEN = os.environ.get("PARTGEN_TOKEN", "")
VIEW_SECRET = (os.environ.get("PARTGEN_VIEW_SECRET") or TOKEN).encode()
DATA = Path(os.environ.get("PARTGEN_DATA", ROOT / "jobs"))
PUBLIC_BASE = os.environ.get("PARTGEN_PUBLIC_BASE", "").rstrip("/")   # e.g. http://192.168.1.50:8000
CHAT_URL = os.environ.get("PARTGEN_CHAT_URL", "")                    # optional: link to the n8n chat page
UPLOADS = DATA / "_uploads"       # chat photos and PDFs (not a job: JOB_RE never matches it)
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
def build(spec: dict, refined_from: str = Query("")):
    job = time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3)
    d = DATA / job
    with BUILD_SLOTS:
        report = pipeline.run_spec(spec, d)
    if JOB_RE.match(refined_from or "") and (DATA / refined_from).is_dir():
        report["refined_from"] = refined_from      # shown on Past jobs, so a chain of refinements can be followed
        try:
            (d / "report.json").write_text(json.dumps(report, indent=2))
        except OSError:
            pass
    k = view_key(job)
    out = {"job": job, **{x: report.get(x) for x in ("ok", "stage", "errors", "warnings")}}
    if report.get("ok"):
        out["parts"] = {p: {kk: v for kk, v in s.items() if kk != "slice_cmd"} for p, s in report["parts"].items()}
        out["material"], out["overrides"] = report["material"], report["overrides"]
        out["viewer_url"] = link(f"/jobs/{job}/viewer?k={k}")
        out["preview_png_url"] = link(f"/jobs/{job}/files/{report['preview_png']}?k={k}")
    return out


# ---------- chat uploads (photos, PDF datasheets) ----------
@app.post("/uploads", dependencies=[Depends(require_token)])
async def upload_files(request: Request, session: str = Query(...)):
    """Every file in a multipart body (any field names), stored under an id for this chat session.
    Photos: EXIF rotation applied and shrunk (id ph-...). PDFs: checked and kept as they are (id pd-...).
    Returns {ok, uploads: [...]}, one record per file, in upload order. A file that can't be used is a record
    with ok false and an error to tell the user; the others are still stored."""
    form = await request.form()
    recs = []
    for _field, f in form.multi_items():
        if not hasattr(f, "read"):
            continue
        recs.append(uploads.store(UPLOADS, session, f.filename or "", await f.read(), f.content_type or ""))
    return {"ok": all(r["ok"] for r in recs), "uploads": recs}


@app.get("/uploads/{uid}", dependencies=[Depends(require_token)])
def get_upload(uid: str, session: str = Query(...)):
    """The stored file (an upright, shrunk JPEG, or the PDF). The session must match: a chat only sees its own files."""
    m = uploads.meta(UPLOADS, uid)
    if not m or not hmac.compare_digest(m.get("session", ""), session):
        raise HTTPException(404, "no such file in this chat")
    return FileResponse(uploads.path_of(UPLOADS, uid), media_type=m["media_type"],
                        headers={"X-Upload-Name": re.sub(r"[^\w.() -]", "_", m["name"])[:120],
                                 "Cache-Control": "no-store"})


@app.get("/jobs/{job}", dependencies=[Depends(require_token)])
def job_report(job: str):
    return load(job_dir(job))[1]


@app.get("/jobs/{job}/spec", dependencies=[Depends(require_token)])
def job_spec(job: str):
    """For the chat agent's get_job tool: the spec a job was built from, to refine it without starting over."""
    spec, rep_ = load(job_dir(job))
    k = view_key(job)
    out = {"job": job, "ok": rep_.get("ok"), "stage": rep_.get("stage"), "errors": rep_.get("errors"),
           "warnings": rep_.get("warnings"), "refined_from": rep_.get("refined_from"), "spec": spec,
           "sliced": {p: {x: v.get(x) for x in ("print_time", "filament_g", "brim_mm")}
                      for p, v in (rep_.get("sliced") or {}).items() if v.get("ok")}}
    if rep_.get("ok"):
        out["viewer_url"] = link(f"/jobs/{job}/viewer?k={k}")
    return out


@app.get("/jobs/{job}/viewer", response_class=HTMLResponse)
def viewer(job: str, k: str = Query(...)):
    d = job_dir(job, k)
    page_file = next(d.glob("*_preview.html"), None)
    if not page_file:
        raise HTTPException(404, "this job has no viewer (it failed before the build)")
    page = page_file.read_text(encoding="utf-8")
    back = (f'<a href="{jobs_link()}" style="position:fixed;bottom:14px;right:14px;z-index:9;font:600 14px system-ui;'
            f'color:#0b1433;background:#f7e463;padding:6px 12px;border-radius:8px;text-decoration:none">All jobs</a>')
    return HTMLResponse(page.replace("<body>", "<body>" + back, 1) if "<body>" in page else back + page)


def jobs_link():
    return link(f"/jobs-index?k={view_key('jobs-index')}")


def queue_key(job):
    """Signs a "queue again" button. Separate from the view key, so a shared viewer link can't queue anything."""
    return view_key("queue:" + job)


SETTING_KEYS = ("brim_width", "brim_separation", "layer_height", "perimeters", "fill_density", "fill_pattern",
                "filament_type", "temperature", "bed_temperature", "support_material")


def gcode_settings(path):
    """The slicer settings PrusaSlicer writes as comments at the end of the G-code (reads only the tail)."""
    out = {}
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 300_000))
            for line in f.read().decode("utf-8", "ignore").splitlines():
                if line.startswith("; ") and " = " in line:
                    k, v = line[2:].split(" = ", 1)
                    if k in SETTING_KEYS:
                        out[k] = v.strip()
    except OSError:
        pass
    return out


def _fmt_settings(st):
    if not st:
        return ""
    b = st.get("brim_width", "0")
    try:
        bw, sep = float(b), float(st.get("brim_separation", "0") or 0)
    except ValueError:
        bw, sep = 0, 0
    brim = "no brim" if bw <= 0 else (f"brim {bw:g} mm, joined" if sep <= 0 else f"brim {bw:g} mm, {sep:g} mm gap")
    bits = [brim]
    if st.get("layer_height"):
        bits.append(f"{st['layer_height']} mm layers")
    if st.get("perimeters"):
        bits.append(f"{st['perimeters']} perimeters")
    if st.get("fill_density"):
        bits.append(f"{st['fill_density']} {st.get('fill_pattern', '')}".strip())
    if st.get("filament_type"):
        bits.append(f"{st['filament_type'].split(';')[0]} {st.get('temperature', '').split(',')[0]}/"
                    f"{st.get('bed_temperature', '').split(',')[0]} °C")
    if st.get("support_material") not in (None, "", "0"):
        bits.append("supports")
    return " · ".join(bits)


@app.post("/jobs/{job}/queue-again")
def queue_again(job: str, part: str = Query(...), k: str = Query(...)):
    """From the Past jobs page: upload a part's existing G-code to OctoPrint again. Never starts a print."""
    if not JOB_RE.match(job) or not hmac.compare_digest(k, queue_key(job)):
        raise HTTPException(401, "bad key")
    r = print_job(job, PrintReq(parts=[part], start=False))
    msg = (f"Queued {part} of {job} on OctoPrint (not started)." if r.get("ok")
           else f"Couldn't queue {part} of {job}: {'; '.join(r.get('errors') or ['unknown error'])}")
    sep = "&" if "?" in jobs_link() else "?"
    from urllib.parse import quote
    return RedirectResponse(f"{jobs_link()}{sep}msg={quote(msg)}", status_code=303)


@app.get("/jobs-index-link", dependencies=[Depends(require_token)])
def jobs_index_link():
    """The signed link to the Past jobs page, for n8n or anyone holding the token."""
    return {"url": jobs_link()}


def _fmt_secs(s):
    try:
        s = int(float(s))
    except (TypeError, ValueError):
        return ""
    h, m = divmod(round(s / 60), 60)
    return f"{h} h {m} min" if h else f"{m} min"


@app.get("/jobs-index", response_class=HTMLResponse)
def jobs_index(k: str = Query(...), limit: int = Query(200, ge=1, le=2000), msg: str = Query("")):
    """Past jobs, newest first, with links to each 3D viewer. Same signed-link scheme as the viewer."""
    if not hmac.compare_digest(k, view_key("jobs-index")):
        raise HTTPException(401, "bad view key")
    e = html.escape
    rows = []
    on_octo = send.file_names()        # None: OctoPrint not reachable
    newest = {}                        # G-code file name -> the job that queued it last (names repeat across jobs)
    jobs = []
    for d in sorted((p for p in DATA.iterdir() if p.is_dir() and JOB_RE.match(p.name)), reverse=True)[:limit]:
        try:
            spec, rep_ = load(d)
        except Exception:
            continue
        jobs.append((d, spec, rep_))
        for pn, when_q in (rep_.get("queued") or {}).items():
            g = ((rep_.get("sliced") or {}).get(pn) or {}).get("gcode")
            if g and (g not in newest or when_q > newest[g][1]):
                newest[g] = (d.name, when_q)
    for d, spec, rep_ in jobs:
        job = d.name
        when = f"{job[0:4]}-{job[4:6]}-{job[6:8]} {job[9:11]}:{job[11:13]}"
        vk = view_key(job)
        ok = rep_.get("ok")
        status = "built" if ok else f"failed at {rep_.get('stage', '?')}"
        parts, sets = [], []
        sliced = rep_.get("sliced") or {}
        queued = rep_.get("queued") or {}
        dirty = False
        qk = queue_key(job)
        for pn in (rep_.get("parts") or {}):
            sp = sliced.get(pn) or {}
            bits = [e(pn.replace("_", " "))]
            if sp.get("ok"):
                bits.append(e(f"{sp.get('print_time', '')}, {sp.get('filament_g', '')} g"))
                g = sp.get("gcode")
                if g and newest.get(g, (None,))[0] == job:
                    if on_octo is None:
                        bits.append("queued " + e(queued.get(pn, "")))
                    else:
                        older = (d / g).is_file() and pn in queued and time.strftime(
                            "%Y-%m-%d %H:%M", time.localtime((d / g).stat().st_mtime)) > queued[pn]
                        bits.append("<span class='off'>not on OctoPrint</span>" if g not in on_octo else
                                    "<span class='off' title='Re-sliced after it was queued: OctoPrint has the "
                                    "earlier slice, not the settings shown'>on OctoPrint, earlier slice</span>"
                                    if older else "<span class='on'>on OctoPrint</span>")
                elif pn in queued:
                    bits.append("queued earlier")
                if g and (d / g).is_file():
                    bits.append(f"<form method='post' action='{e(link(f'/jobs/{job}/queue-again?part={pn}&k={qk}'))}'>"
                                f"<button title='Upload this G-code to OctoPrint again. It will not start.'>"
                                f"Queue again</button></form>")
                    if "settings" not in sp:
                        sp["settings"] = gcode_settings(d / g)
                        dirty = True
                sets.append(e(_fmt_settings(sp.get("settings"))))
            else:
                sets.append("")
            parts.append(" · ".join(b for b in bits if b))
        if dirty:   # cache the parsed settings so the 4 MB G-code is read once
            try:
                (d / "report.json").write_text(json.dumps(rep_, indent=2))
            except OSError:
                pass
        links = []
        if ok and next(d.glob("*_preview.html"), None):
            links.append(f'<a href="{e(link(f"/jobs/{job}/viewer?k={vk}"))}">3D viewer</a>')
        png = rep_.get("preview_png")
        if png:
            links.append(f'<a href="{e(link(f"/jobs/{job}/files/{png}?k={vk}"))}">preview</a>')
        if CHAT_URL:
            sep_ = "&" if "?" in CHAT_URL else "?"
            links.append(f'<a href="{e(CHAT_URL + sep_ + "new=1&refine=" + job)}" '
                         f'title="Open a new chat with this job loaded, to change it">Refine in chat</a>')
        intent = spec.get("intent", "")
        rf = rep_.get("refined_from")
        if rf:
            status += f" · refined from {rf}"
        rows.append(
            f"<tr class='{'' if ok else 'bad'}'><td class='w'>{e(when)}</td>"
            f"<td><strong>{e(spec.get('name', ''))}</strong><div class='m'>{e(spec.get('family', ''))} · {e(status)}</div>"
            + (f"<div class='i'>{e(intent[:180])}{'…' if len(intent) > 180 else ''}</div>" if intent else "")
            + f"</td><td>{'<br>'.join(parts)}</td><td class='s'>{'<br>'.join(sets)}</td>"
            f"<td class='l'>{' '.join(links)}</td></tr>")
    octo = os.environ.get("OCTOPRINT_URL", "")
    nav = " ".join(x for x in (
        f'<a href="{e(CHAT_URL)}">Chat</a>' if CHAT_URL else "",
        f'<a href="{e(octo)}" target="_blank" rel="noopener">OctoPrint</a>' if octo else "") if x)
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>partgen: past jobs</title>
<style>
body{{margin:0;background:#0b1433;color:#e8ecff;font:15px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}}
header{{display:flex;flex-wrap:wrap;gap:10px 18px;align-items:baseline;justify-content:space-between;padding:18px max(4vw,14px);border-bottom:1px solid #26336e}}
h1{{margin:0;font-size:24px}} nav a{{margin-left:14px}}
a{{color:#f7e463;font-weight:600}}
main{{padding:8px max(4vw,14px) 30px;overflow-x:auto}}
table{{width:100%;border-collapse:collapse}}
th,td{{text-align:left;vertical-align:top;padding:10px 8px;border-bottom:1px solid #26336e}}
th{{color:#9aa6d8;font-weight:600;font-size:13px}}
td.w{{white-space:nowrap;color:#9aa6d8}} td.l{{white-space:nowrap}} td.l a{{margin-right:12px}}
.m{{color:#4fc1c6;font-size:13px}} td.s{{color:#9aa6d8;font-size:13px}}
form{{display:inline;margin-left:6px}} button{{font:600 12px system-ui;color:#0b1433;background:#f7e463;border:0;border-radius:6px;padding:2px 8px;cursor:pointer}}
.on{{color:#4fc1c6}} .off{{color:#ff9f6b}} .msg{{margin:12px 0 0;padding:8px 12px;border-radius:8px;background:#26336e}} tr.bad .m{{color:#ff9f6b}} .i{{color:#9aa6d8;font-size:13px;max-width:60ch}}
</style></head><body>
<header><h1>partgen: past jobs</h1><nav>{nav}</nav></header>
<main>{f"<p class='msg'>{e(msg)}</p>" if msg else ""}<table><thead><tr><th>When</th><th>Part</th><th>Parts (print time, filament)</th><th>Settings</th><th></th></tr></thead>
<tbody>{''.join(rows) or '<tr><td colspan=5>No jobs yet.</td></tr>'}</tbody></table></main></body></html>"""
    return HTMLResponse(page, headers={"Cache-Control": "no-store"})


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
    report.setdefault("queued", {}).update({p: time.strftime("%Y-%m-%d %H:%M") for p, r in results.items() if r["ok"]})
    (d / "report.json").write_text(json.dumps(report, indent=2))
    return {"job": job, "ok": ok, "stage": "queued" if ok and not req.start else ("printing" if ok else "print"),
            "errors": [f"{p}: {r['error']}" for p, r in results.items() if not r["ok"]], "parts": results}

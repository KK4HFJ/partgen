"""Files the chat users attach (photos and PDF datasheets): stored once, kept with the chat session.

Why: a file reaches the model only on the turn it is uploaded, and the chat memory keeps text only.
So every upload goes through here first. The chat then writes a text note per file into the stored
message, and the agent's read-only view_upload tool can fetch the file again by id on any later turn.

Photos: EXIF rotation applied (phones store portrait shots sideways plus a rotate flag), shrunk to the
model's own limit, saved as JPEG, id ph-.... PDFs: checked and stored as they are, id pd-....
"""
import io, json, re, secrets, time
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_EDGE = 1568            # Claude downsizes anything larger, so sending more only costs upload time
MAX_IMAGE = 25 * 1024 * 1024
MAX_PDF = 32 * 1024 * 1024  # the Claude API's PDF limit (and 100 pages)
MAX_PDF_PAGES = 100
JPEG_QUALITY = 85
ID_RE = re.compile(r"^(ph|pd)-[0-9a-f]{16}$")
SESSION_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
EXT = {"ph": ".jpg", "pd": ".pdf"}
MEDIA = {"ph": "image/jpeg", "pd": "application/pdf"}
Image.MAX_IMAGE_PIXELS = 80_000_000   # a 50 MP phone photo is fine; refuse decompression bombs


class UploadError(ValueError):
    pass


def is_pdf(name: str, ctype: str, raw: bytes):
    return raw[:5] == b"%PDF-" or (ctype or "").lower() == "application/pdf" or (name or "").lower().endswith(".pdf")


def normalize_image(raw: bytes):
    """Bytes of any image Pillow reads -> (jpeg bytes, info). Raises UploadError with a reason a person can act on."""
    if not raw:
        raise UploadError("the file is empty")
    if len(raw) > MAX_IMAGE:
        raise UploadError(f"the file is {len(raw) / 1e6:.1f} MB; the limit is {MAX_IMAGE // (1024 * 1024)} MB")
    try:
        im = Image.open(io.BytesIO(raw))
        im.load()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as e:
        raise UploadError(f"not a readable image ({type(e).__name__})") from None
    orig = im.size
    exif_orientation = (im.getexif() or {}).get(0x0112, 1)
    im = ImageOps.exif_transpose(im)
    if im.mode not in ("RGB", "L"):
        bg = Image.new("RGB", im.size, (255, 255, 255))     # flatten transparency onto white, not black
        rgba = im.convert("RGBA")
        bg.paste(rgba, mask=rgba.getchannel("A"))
        im = bg
    im.thumbnail((MAX_EDGE, MAX_EDGE), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=JPEG_QUALITY, optimize=True)
    return buf.getvalue(), {"orig_size": list(orig), "exif_orientation": exif_orientation,
                            "width": im.width, "height": im.height,
                            "orientation": "landscape" if im.width > im.height else "portrait" if im.height > im.width else "square"}


def check_pdf(raw: bytes):
    """A PDF the model can take: returns (bytes unchanged, info). Page count is a byte-level estimate."""
    if not raw:
        raise UploadError("the file is empty")
    if raw[:5] != b"%PDF-":
        raise UploadError("not a PDF (the file doesn't start with %PDF)")
    if len(raw) > MAX_PDF:
        raise UploadError(f"the PDF is {len(raw) / 1e6:.1f} MB; the limit is {MAX_PDF // (1024 * 1024)} MB")
    if b"/Encrypt" in raw[-4096:] or b"/Encrypt" in raw[:4096]:
        raise UploadError("the PDF is encrypted or password-protected; send an unlocked copy")
    pages = len(re.findall(rb"/Type\s*/Page(?![s\w])", raw)) or None
    if pages and pages > MAX_PDF_PAGES:
        raise UploadError(f"the PDF has about {pages} pages; the limit is {MAX_PDF_PAGES}. Send only the pages with the drawings")
    return raw, {"pages": pages}


def store(root: Path, session: str, name: str, raw: bytes, ctype: str = ""):
    """Check, normalize and save one upload. Returns its record (never raises: a failure is a record with ok false)."""
    pdf = is_pdf(name, ctype, raw)
    rec = {"name": name or ("datasheet.pdf" if pdf else "photo"), "kind": "pdf" if pdf else "photo", "ok": False}
    if not SESSION_RE.match(session or ""):
        rec["error"] = "missing or bad session id"
        return rec
    try:
        data, info = check_pdf(raw) if pdf else normalize_image(raw)
    except UploadError as e:
        rec["error"] = str(e)
        return rec
    prefix = "pd" if pdf else "ph"
    uid = f"{prefix}-{secrets.token_hex(8)}"
    root.mkdir(parents=True, exist_ok=True)
    (root / f"{uid}{EXT[prefix]}").write_bytes(data)
    rec.update(ok=True, id=uid, session=session, media_type=MEDIA[prefix], bytes_in=len(raw), bytes_out=len(data),
               uploaded=time.strftime("%Y-%m-%d %H:%M:%S"), **info)
    (root / f"{uid}.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")
    return rec


def path_of(root: Path, uid: str):
    if not ID_RE.match(uid or ""):
        return None
    p = root / f"{uid}{EXT[uid[:2]]}"
    return p if p.is_file() else None


def meta(root: Path, uid: str):
    p = path_of(root, uid)
    return json.loads((root / f"{uid}.json").read_text(encoding="utf-8")) if p else None

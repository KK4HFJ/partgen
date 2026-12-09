"""Chat uploads (photos and PDFs): python -m pytest tests/test_uploads.py  (or: python tests/test_uploads.py)

Regression for the relay.jpg bug (9 Dec 2026): a full-size phone photo with EXIF rotation must come back
upright, small enough for the model, and readable again by id on a later turn of the same chat only.
PDF datasheets are kept as they are, for the same later-turn look-ups.
"""
import io, os, sys, tempfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = tempfile.mkdtemp(prefix="partgen-uploads-")
os.environ["PARTGEN_TOKEN"] = "test-token"
os.environ["PARTGEN_DATA"] = TMP

from fastapi.testclient import TestClient   # noqa: E402
from service.app import app                 # noqa: E402

AUTH = {"Authorization": "Bearer test-token"}
SID = "pg-abcdefghij0123456789"
client = TestClient(app)


def phone_photo(w=4000, h=3000, orientation=6):
    """A 4000x3000 sensor image stored sideways with EXIF 'rotate 90 CW' (6), like most phone portraits.
    The left half is red, the right half blue, so the rotation can be checked by colour."""
    im = Image.new("RGB", (w, h), (0, 0, 255))
    im.paste((255, 0, 0), (0, 0, w // 2, h))
    exif = Image.Exif()
    exif[0x0112] = orientation
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=95, exif=exif)
    return buf.getvalue()


def a_pdf(pages=2):
    ims = [Image.new("RGB", (200, 280), (255, 255, 255)) for _ in range(pages)]
    buf = io.BytesIO()
    ims[0].save(buf, "PDF", save_all=True, append_images=ims[1:])
    return buf.getvalue()


def post(*files, session=SID):
    return client.post("/uploads", params={"session": session}, headers=AUTH,
                       files=[(f"file{i}", f) for i, f in enumerate(files)]).json()


def get(uid, session=SID, auth=True):
    return client.get(f"/uploads/{uid}", params={"session": session}, headers=AUTH if auth else {})


def test_full_size_rotated_photo_is_upright_and_shrunk():
    r = post(("relay.jpg", phone_photo(), "image/jpeg"))
    assert r["ok"], r
    p = r["uploads"][0]
    assert p["kind"] == "photo" and p["id"].startswith("ph-")
    assert p["exif_orientation"] == 6 and p["orig_size"] == [4000, 3000]
    assert (p["width"], p["height"]) == (1176, 1568) and p["orientation"] == "portrait"
    img = get(p["id"])
    assert img.status_code == 200 and img.headers["content-type"] == "image/jpeg"
    im = Image.open(io.BytesIO(img.content))
    assert im.size == (1176, 1568) and not im.getexif().get(0x0112)
    # EXIF 6 = rotate 90 CW to display: the red left half ends up on top.
    top, bottom = im.getpixel((588, 200)), im.getpixel((588, 1368))
    assert top[0] > 200 and top[2] < 60, top
    assert bottom[2] > 200 and bottom[0] < 60, bottom


def test_pdf_is_kept_as_is():
    raw = a_pdf(3)
    p = post(("datasheet.pdf", raw, "application/pdf"))["uploads"][0]
    assert p["ok"] and p["kind"] == "pdf" and p["id"].startswith("pd-") and p["pages"] == 3
    r = get(p["id"])
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf" and r.content == raw


def test_other_chat_cannot_read_it():
    for f in (("a.jpg", phone_photo(800, 600, 1), "image/jpeg"), ("b.pdf", a_pdf(), "application/pdf")):
        uid = post(f)["uploads"][0]["id"]
        assert get(uid, session="pg-someoneelse000000000").status_code == 404
        assert get(uid, auth=False).status_code == 401


def test_bad_files_are_reported_not_dropped():
    r = post(("broken.jpg", b"not a jpeg", "image/jpeg"), ("ok.png", _png(), "image/png"),
             ("fake.pdf", b"hello", "application/pdf"),
             ("locked.pdf", b"%PDF-1.7\n1 0 obj\n<< /Encrypt 2 0 R >>\nendobj\n%%EOF", "application/pdf"))
    a, b, c, d = r["uploads"]
    assert not r["ok"]
    assert not a["ok"] and "not a readable image" in a["error"]
    assert b["ok"] and b["width"] == 300
    assert not c["ok"] and "not a PDF" in c["error"]
    assert not d["ok"] and "encrypted" in d["error"]


def test_bad_session_and_ids():
    assert not post(("a.jpg", phone_photo(200, 100, 1), "image/jpeg"), session="../etc")["uploads"][0]["ok"]
    assert client.get("/uploads/../../.env", params={"session": SID}, headers=AUTH).status_code == 404
    for uid in ("ph-0000000000000000", "pd-0000000000000000", "xx-0000000000000000"):
        assert get(uid).status_code == 404


def _png():
    im = Image.new("RGBA", (300, 200), (0, 0, 0, 0))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok ", name)

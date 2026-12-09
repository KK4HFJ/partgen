"""End-to-end regression for chat uploads: a full-size phone photo (and optionally a PDF datasheet),
then two text-only turns.

    .venv/Scripts/python tools/chat_upload_regression.py path/to/phone_photo.jpg [--pdf datasheet.pdf]
                                                       [--chat http://n8n.example.lan]

Bug it guards (9 Dec 2026, relay.jpg): the agent saw a photo on turn 1, then on turn 2 said none was
uploaded and threw away what it had read, because chat memory kept text only. Use a real, unedited phone
photo (several MB, with EXIF rotation), the way people send them. The script talks to the published chat
API with its own new session, so it never touches anyone's chat. It costs a few Claude calls and starts
nothing on the printer: the agent only builds after an explicit OK, which this script never sends.
"""
import argparse, mimetypes, os, re, secrets, sys
from pathlib import Path

import httpx

FILE = r"(photo|image|picture|pdf|datasheet|document|file)"
DENIALS = re.compile(r"(didn'?t|did not|never) (attach|upload|send|receive)|no " + FILE + r" (was|has been)? ?"
                     r"(attached|uploaded|shared)|never reached me|can'?t see (any|a) " + FILE + r"|"
                     r"(were|was) (just )?(a )?guess|made that up|there (is|was) no " + FILE, re.I)


def turn(client, api, sid, text, files=()):
    data = {"message": text, "sessionId": sid}
    r = client.post(api, data=data, files=[(f"file{i}", f) for i, f in enumerate(files)], timeout=300)
    r.raise_for_status()
    return r.json().get("reply", "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("photo", type=Path)
    ap.add_argument("--pdf", type=Path, help="also attach this PDF datasheet on turn 1")
    ap.add_argument("--chat", default=os.environ.get("PARTGEN_N8N_URL", "http://n8n.example.lan"),
                    help="n8n base URL (default: PARTGEN_N8N_URL, else n8n.example.lan)")
    a = ap.parse_args()
    raw = a.photo.read_bytes()
    print(f"photo: {a.photo.name}, {len(raw) / 1e6:.1f} MB (sent full size: the page shrinks in the browser, "
          f"this tests the server path too)")
    api = a.chat.rstrip("/") + "/webhook/partgen/api"
    sid = "pg-" + "".join(secrets.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(20))
    ctype = mimetypes.guess_type(a.photo.name)[0] or "image/jpeg"
    files = [(a.photo.name, raw, ctype)]
    if a.pdf:
        files.append((a.pdf.name, a.pdf.read_bytes(), "application/pdf"))
        print(f"pdf: {a.pdf.name}, {len(files[1][1]) / 1e6:.1f} MB")
    fails = []
    with httpx.Client() as c:
        r1 = turn(c, api, sid, "Here's a photo of a board I want a mounting plate for"
                               + (" and a datasheet" if a.pdf else "") + ". What do you see? Don't build anything yet.",
                  files)
        r2 = turn(c, api, sid, "Thanks. Before we go on: did my " + ("photo and datasheet" if a.pdf else "photo")
                               + " come through?")
        r3 = turn(c, api, sid, "From my photo, which edge of the board are the connectors on? Long edge or short edge?"
                               + (" And from the datasheet: what are the package body length and width, and on which"
                                  " page?" if a.pdf else "") + " Don't build anything yet.")
    for n, r in ((1, r1), (2, r2), (3, r3)):
        print(f"\n--- turn {n} ---\n{r}")
        if not r.strip():
            fails.append(f"turn {n}: empty reply")
        if r.startswith("Something went wrong"):
            fails.append(f"turn {n}: the agent failed: {r[:120]}")
        if "could not be read" in r.lower():
            fails.append(f"turn {n}: a file failed to store")
        if DENIALS.search(r):
            fails.append(f"turn {n}: denies or disowns a file: {DENIALS.search(r).group(0)!r}")
    print(f"\nsession {sid}")
    if fails:
        print("FAIL\n  " + "\n  ".join(fails))
        sys.exit(1)
    print("PASS (no denials). Read turn 3 against the photo (and PDF) yourself: the check can't tell whether the edge is right.")


if __name__ == "__main__":
    main()

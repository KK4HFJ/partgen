"""Self-contained 3D preview page: STLs embedded as base64, three.js from jsDelivr, report alongside.

Opens offline from disk (after the first CDN load is cached) and publishes as-is.
"""
import base64, json
from pathlib import Path

TEMPLATE = (Path(__file__).parent / "preview_template.html").read_text()


def write_preview(name, stls: dict, report: dict, out_html):
    data = {
        "name": name,
        "parts": {k: base64.b64encode(Path(p).read_bytes()).decode() for k, p in stls.items()},
        "report": report,
    }
    blob = json.dumps(data).replace("</", "<\\/")  # never let embedded text close the <script>
    html = TEMPLATE.replace("__TITLE__", name).replace("__DATA__", blob)
    Path(out_html).write_text(html)
    return str(out_html)

"""End-to-end through HTTP: static UI, settings, upload, render and printing to a fake Zebra."""
import http.server
import json
import threading
import urllib.error
import urllib.request

import pytest
from conftest import make_pdf

from labelprint import config, printer, server


@pytest.fixture
def base():
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


def req(base, path, method="GET", json_body=None, data=None, headers=None):
    headers = dict(headers or {})
    if json_body is not None:
        data = json.dumps(json_body).encode()
        headers["Content-Type"] = "application/json"
    r = urllib.request.Request(base + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(r, timeout=20) as resp:
            body = resp.read()
            return resp.status, resp.headers.get("Content-Type", ""), body
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Content-Type", ""), e.read()


def test_static_files_and_traversal(base):
    for path, ctype in (("/", "text/html"), ("/app.js", "javascript"), ("/style.css", "text/css"),
                        ("/icon.svg", "image/svg+xml"), ("/manifest.webmanifest", "manifest"), ("/designer.js", "javascript"),
                        ("/icons.json", "application/json"), ("/fonts/Inter-Bold.woff2", "font/woff2"),
                        ("/vendor/qrcode.js", "javascript"), ("/icon-180.png", "image/png")):
        code, ct, _ = req(base, path)
        assert code == 200 and ctype in ct, path
    assert req(base, "/../config.py")[0] == 404
    assert req(base, "/%2e%2e/config.py")[0] == 404


def test_dry_run_without_printer(base):
    code, _, body = req(base, "/api/status")
    s = json.loads(body)
    assert code == 200 and s["mode"] == "dry-run" and "ha_token" not in s and s["version"]
    code, _, body = req(base, "/api/print", "POST", {"title": "x"})
    assert code == 200 and json.loads(body)["result"] == "dry-run"
    assert req(base, "/api/printer/calibrate", "POST", {})[0] == 409  # needs a printer


def test_full_flow_to_fake_zebra(base, zebra):
    config.save_settings({"printer_host": "127.0.0.1", "printer_port": zebra.port, "darkness": 20, "speed": 2,
                          "label_sizes": ["100x150", "50.8x25.4"], "ship_size": "100x150"})
    s = json.loads(req(base, "/api/status")[2])
    assert s["mode"] == "live" and s["online"] and s["answered"] and not s["paused"]

    code, _, body = req(base, "/api/upload", "POST", data=make_pdf())
    up = json.loads(body)
    assert code == 200 and up["pages"] == 1 and up["detected"] is None
    code, ct, png = req(base, f"/api/render/{up['id']}?crop=0,0,0.5,0.3")
    assert code == 200 and ct == "image/png" and png[:4] == b"\x89PNG"
    assert req(base, f"/api/page/{up['id']}")[0] == 200

    code, _, body = req(base, "/api/print-file", "POST", {"id": up["id"], "copies": 2})
    assert code == 200 and json.loads(body)["result"] == "sent"
    code, _, body = req(base, "/api/print", "POST", {"title": "Small", "size": "50.8x25.4"})
    assert code == 200
    code, _, _ = req(base, "/api/print", "POST", {"title": "x", "size": "101.6x152.4"})
    assert code == 400  # not an enabled size here

    import time
    for _ in range(50):
        if len(zebra.received) >= 2:
            break
        time.sleep(0.05)
    graphic, small = zebra.received[-2:]
    assert graphic.startswith("^XA^MD20^PR2,2") and "^PW799^LL1199" in graphic and "^PQ2^XZ" in graphic
    assert "^PW406" in small and "^LL203" in small


def test_one_shot_pdf_with_profile(base, zebra):
    config.save_settings({"printer_host": "127.0.0.1", "printer_port": zebra.port})
    req(base, "/api/profiles/DHL", "PUT", {"crop": [0, 0, .5, .3], "keywords": ["dhl paket"]})
    code, _, body = req(base, "/api/pdf?copies=1", "POST", data=make_pdf())
    assert code == 200 and json.loads(body) == {"profile": "DHL", "result": "sent"}
    code, ct, body = req(base, "/api/profiles.json")
    assert code == 200 and "DHL" in json.loads(body)


def test_api_token(base, monkeypatch):
    monkeypatch.setattr(config, "API_TOKEN", "s3cret")
    assert req(base, "/api/status")[0] == 401
    assert req(base, "/api/status", headers={"Authorization": "Bearer wrong"})[0] == 401
    assert req(base, "/api/status", headers={"Authorization": "Bearer s3cret"})[0] == 200
    assert req(base, "/api/status", headers={"Cookie": "labelprint_token=s3cret"})[0] == 200
    assert req(base, "/")[0] == 200 and req(base, "/healthz")[0] == 200  # UI and health stay public


def test_probe_and_scan(zebra):
    r = printer.probe("127.0.0.1", zebra.port)
    assert r["online"] and r["answered"] and not r["paper_out"] and not r["head_up"]
    assert printer.scan("127.0.0.1/32", zebra.port) == ["127.0.0.1"]
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    closed = s.getsockname()[1]
    s.close()  # nothing listens there any more
    assert printer.probe("127.0.0.1", closed, timeout=1)["online"] is False
    for bad in ("8.8.8.0/24", "10.0.0.0/8"):
        with pytest.raises(ValueError):
            printer.scan(bad)


def test_home_assistant_power(base):
    seen = []

    class HA(http.server.BaseHTTPRequestHandler):
        def _go(self):
            n = int(self.headers.get("Content-Length") or 0)
            seen.append((self.command, self.path, self.headers.get("Authorization"), self.rfile.read(n)))
            out = b'{"state":"off","attributes":{"friendly_name":"Printer plug"}}' if "/states/" in self.path else b"[]"
            self.send_response(200)
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)
        do_GET = do_POST = _go

        def log_message(self, *a):
            pass

    ha = http.server.HTTPServer(("127.0.0.1", 0), HA)
    threading.Thread(target=ha.serve_forever, daemon=True).start()
    config.save_settings({"ha_url": f"http://127.0.0.1:{ha.server_port}", "ha_entity": "switch.printer", "ha_token": "TOKEN"})
    code, _, body = req(base, "/api/ha/test", "POST", {})
    assert code == 200 and json.loads(body)["name"] == "Printer plug"
    code, _, _ = req(base, "/api/power", "POST", {"action": "on"})
    assert code == 200
    method, path, auth, payload = seen[-1]
    assert (method, path, auth) == ("POST", "/api/services/homeassistant/turn_on", "Bearer TOKEN")
    assert json.loads(payload) == {"entity_id": "switch.printer"}
    assert req(base, "/api/power", "POST", {"action": "reboot"})[0] == 400
    ha.shutdown()


def _png(w, h, black_box=True):
    import io
    from PIL import Image, ImageDraw
    img = Image.new("L", (w, h), 255)
    if black_box:
        ImageDraw.Draw(img).rectangle((10, 10, 60, 40), fill=0)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def test_print_image_from_designer(base, zebra):
    config.save_settings({"printer_host": "127.0.0.1", "printer_port": zebra.port, "darkness": 10,
                          "label_sizes": ["100x150", "50.8x25.4"]})
    code, _, body = req(base, "/api/print-image?size=50.8x25.4&copies=3", "POST", data=_png(406, 203))
    assert code == 200 and json.loads(body)["result"] == "sent"
    code, _, body = req(base, "/api/print-image?size=50.8x25.4", "POST", data=_png(400, 203))
    assert code == 400 and b"406x203" in body
    assert req(base, "/api/print-image?size=101.6x152.4", "POST", data=_png(812, 1218))[0] == 400  # size not enabled
    assert req(base, "/api/print-image?size=50.8x25.4", "POST", data=b"not a png")[0] == 400
    import time
    for _ in range(50):
        if zebra.received:
            break
        time.sleep(0.05)
    label = zebra.received[-1]
    row = (406 + 7) // 8
    assert label.startswith("^XA^MD10") and "^PW406^LL203" in label and f"^GFA,{row * 203}," in label and "^PQ3^XZ" in label
    # the black box must arrive as black bits (FF bytes) in the graphic
    assert "FF" in label.split("^GFA,")[1]


def test_designs_crud_export_import(base):
    d = {"template": "icon-title", "icon": "package", "title": "Screws M4", "size": "50.8x25.4"}
    assert req(base, "/api/designs/Pantry jar".replace(" ", "%20"), "PUT", d)[0] == 200
    assert json.loads(req(base, "/api/designs")[2]) == {"Pantry jar": d}
    exported = json.loads(req(base, "/api/designs.json")[2])
    assert req(base, "/api/designs/Pantry%20jar", "DELETE")[0] == 200
    assert req(base, "/api/designs/Pantry%20jar", "DELETE")[0] == 404
    assert json.loads(req(base, "/api/designs/import", "POST", exported)[2]) == {"imported": 1}
    assert req(base, "/api/designs/bad", "PUT", {"no": "template"})[0] == 400
    assert req(base, "/api/designs/x", "PUT", {"template": "t", "pad": "x" * 33000})[0] == 400

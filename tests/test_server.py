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


def raw_get(base, path, **headers):
    try:
        with urllib.request.urlopen(urllib.request.Request(base + path, headers=headers), timeout=20) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def test_static_compression_and_revalidation(base):
    import gzip
    _, h, plain = raw_get(base, "/app.js")
    assert "Content-Encoding" not in h and h["Vary"] == "Accept-Encoding"
    code, hz, packed = raw_get(base, "/app.js", **{"Accept-Encoding": "gzip, br"})
    assert code == 200 and hz["Content-Encoding"] == "gzip" and gzip.decompress(packed) == plain
    assert len(packed) < len(plain) / 2 and hz["ETag"] != h["ETag"]
    code, h304, body = raw_get(base, "/app.js", **{"Accept-Encoding": "gzip", "If-None-Match": hz["ETag"]})
    assert code == 304 and body == b"" and h304["ETag"] == hz["ETag"]
    assert raw_get(base, "/app.js", **{"If-None-Match": '"old"'})[0] == 200
    assert "Content-Encoding" not in raw_get(base, "/icon-180.png", **{"Accept-Encoding": "gzip"})[1]


def test_settings_do_not_wait_for_the_printer(base, monkeypatch):
    config.save_settings({"printer_host": "127.0.0.1"})
    monkeypatch.setattr(printer, "probe", lambda *a, **k: pytest.fail("asked the printer"))
    s = json.loads(req(base, "/api/settings")[2])
    assert s["mode"] == "live" and s["version"] and "online" not in s and "ha_token" not in s


def test_status_is_quick_with_the_plug_off(base, monkeypatch):
    import time

    from labelprint import homeassistant
    config.save_settings({"printer_host": "127.0.0.1"})

    def slow(*_a, **_k):
        time.sleep(2)
        return {"online": False, "error": "timed out"}
    monkeypatch.setattr(printer, "probe", slow)
    monkeypatch.setattr(homeassistant, "plug_state", lambda: "off")
    t = time.monotonic()
    s = json.loads(req(base, "/api/status")[2])
    assert time.monotonic() - t < 1.5 and s["power"] == "off" and s["online"] is False and s["mode"] == "live"
    monkeypatch.setattr(printer, "probe", lambda *a, **k: {"online": True, "answered": True})
    assert json.loads(req(base, "/api/status")[2])["online"] is True     # plug "off" but the printer answers


def test_dry_run_without_printer(base):
    code, _, body = req(base, "/api/status")
    s = json.loads(body)
    assert code == 200 and s["mode"] == "dry-run" and "ha_token" not in s and s["version"] and s["power"] is None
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
    import base64
    basic = lambda s: {"Authorization": "Basic " + base64.b64encode(s.encode()).decode()}
    assert req(base, "/api/status", headers=basic("anyone:s3cret"))[0] == 200
    assert req(base, "/api/status", headers=basic("anyone:wrong"))[0] == 401
    assert req(base, "/api/status", headers={"Authorization": "Basic !!!"})[0] == 401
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
    assert json.loads(req(base, "/api/status")[2])["power"] == "off"   # plug state from Home Assistant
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


def _wait_jobs(zebra, n):
    import time
    for _ in range(100):
        if len(zebra.received) >= n:
            return
        time.sleep(0.05)


def test_history_ship_reprint_restore(base, zebra, monkeypatch):
    import base64
    import os
    import shutil

    from labelprint import history, shipping
    history.clear()
    config.save_settings({"printer_host": "127.0.0.1", "printer_port": zebra.port, "label_sizes": ["100x150", "50.8x25.4"]})
    up = json.loads(req(base, "/api/upload", "POST", data=make_pdf())[2])
    # no crop and no profile: the automatic crop must be stored as numbers, not as "auto"
    assert json.loads(req(base, "/api/print-file", "POST", {"id": up["id"], "name": "dhl.pdf"})[2])["result"] == "sent"
    entries = json.loads(req(base, "/api/history")[2])
    assert len(entries) == 1 and entries[0]["kind"] == "ship" and entries[0]["title"] == "dhl.pdf" and entries[0]["can_restore"]
    eid = entries[0]["id"]
    code, ct, thumb = req(base, f"/api/history/{eid}/thumb")
    assert code == 200 and ct == "image/png" and thumb[:4] == b"\x89PNG"

    # reprint sends exactly the same graphic
    assert json.loads(req(base, f"/api/history/{eid}/reprint", "POST", {"copies": 2})[2])["result"] == "sent"
    _wait_jobs(zebra, 2)
    first, again = zebra.received[-2:]
    assert first.split("^GFA,")[1].split("^FS")[0] == again.split("^GFA,")[1].split("^FS")[0] and "^PQ2" in again

    # restore still works after the upload directory was wiped (e.g. a redeploy)
    shutil.rmtree(shipping.UPLOAD_DIR)
    r = json.loads(req(base, f"/api/history/{eid}/restore", "POST", {})[2])
    assert r["kind"] == "ship" and r["pages"] == 1 and len(r["render"]["crop"]) == 4 and "DHL" in r["text"]
    assert req(base, f"/api/render/{r['id']}?crop=" + ",".join(map(str, r["render"]["crop"])))[0] == 200

    # designer print via JSON keeps the design
    from PIL import Image
    import io
    buf = io.BytesIO()
    Image.new("L", (406, 203), 255).save(buf, "PNG")
    body = {"png": base64.b64encode(buf.getvalue()).decode(), "size": "50.8x25.4", "copies": 1,
            "title": "Flour jar", "design": {"template": "icon-title", "title": "Flour"}}
    assert json.loads(req(base, "/api/print-image", "POST", body)[2])["result"] == "sent"
    d = json.loads(req(base, "/api/history")[2])[0]
    assert d["kind"] == "design" and d["title"] == "Flour jar" and d["size"] == "50.8x25.4"
    assert json.loads(req(base, f"/api/history/{d['id']}/restore", "POST", {})[2])["design"]["title"] == "Flour"

    # cap and cleanup of unreferenced source files
    monkeypatch.setattr(history, "MAX_ENTRIES", 1)
    req(base, "/api/print-file", "POST", {"id": r["id"], "crop": "0,0,0.5,0.3"})
    assert len(json.loads(req(base, "/api/history")[2])) == 1
    assert len(os.listdir(os.path.join(config.DATA_DIR, "history", "files"))) == 1
    assert req(base, f"/api/history/{eid}/thumb")[0] == 400   # pruned entry is gone
    assert json.loads(req(base, "/api/history", "DELETE")[2])["deleted"] == 1
    assert json.loads(req(base, "/api/history")[2]) == []
    assert req(base, "/api/history/../../etc/thumb")[0] in (400, 404)


def test_paperless_asn_counter_and_media_length(base, zebra):
    import base64
    import io

    from PIL import Image
    seen = []

    class PL(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path, self.headers.get("Authorization")))
            out = b"42" if self.path == "/api/documents/next_asn/" else b"{}"
            self.send_response(200 if self.headers.get("Authorization") == "Token PTOKEN" else 401)
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *a):
            pass

    pl = http.server.HTTPServer(("127.0.0.1", 0), PL)
    threading.Thread(target=pl.serve_forever, daemon=True).start()
    config.save_settings({"printer_host": "127.0.0.1", "printer_port": zebra.port, "label_sizes": ["100x150", "50.8x25.4"],
                          "paperless_url": f"http://127.0.0.1:{pl.server_port}", "paperless_token": "PTOKEN"})
    s = json.loads(req(base, "/api/status")[2])
    assert s["paperless_configured"] and "PTOKEN" not in json.dumps(s)
    assert s["media_length_dots"] == 1218                       # from the fake printer's ~HS answer

    n = json.loads(req(base, "/api/asn/next")[2])
    assert n == {"number": 42, "text": "ASN00042", "paperless_next": 42, "last_printed": 0, "code": "qr", "source": "paperless"}
    assert seen[-1] == ("/api/documents/next_asn/", "Token PTOKEN")

    buf = io.BytesIO()
    Image.new("L", (406, 203), 255).save(buf, "PNG")
    png = base64.b64encode(buf.getvalue()).decode()
    for _ in range(2):                                           # two labels before Paperless saw the documents
        nxt = json.loads(req(base, "/api/asn/next")[2])["number"]
        assert json.loads(req(base, "/api/print-image", "POST", {"png": png, "size": "50.8x25.4", "asn": nxt,
                                                                   "title": f"ASN{nxt:05d}"})[2])["result"] == "sent"
    after = json.loads(req(base, "/api/asn/next")[2])
    assert after["number"] == 44 and after["last_printed"] == 43   # no duplicates although Paperless still says 42

    # an already used number can be printed again without moving the counter back
    assert json.loads(req(base, "/api/print-image", "POST", {"png": png, "size": "50.8x25.4", "asn": 42})[2])["result"] == "sent"
    assert json.loads(req(base, "/api/asn/next")[2])["number"] == 44
    # forgetting test prints: the next number comes from Paperless again
    r = json.loads(req(base, "/api/asn/reset", "POST", {})[2])
    assert r["forgotten"] == 43 and r["number"] == 42 and r["last_printed"] == 0
    config.save_settings({"asn_prefix": "", "asn_digits": 7, "asn_code": "code128"})
    assert json.loads(req(base, "/api/asn/next")[2])["text"] == "0000042"
    for bad in ({"asn_code": "pdf417"}, {"asn_digits": 0}, {"asn_prefix": "a b"}, {"paperless_url": "ftp://x"}):
        assert req(base, "/api/settings", "PUT", bad)[0] == 400
    config.save_settings({"paperless_token": "WRONG"})
    code, _, body = req(base, "/api/asn/next")
    assert code == 400 and b"401" in body
    pl.shutdown()


def test_asn_without_paperless(base):
    config.save_settings({"paperless_url": "", "paperless_token_clear": True})
    n = json.loads(req(base, "/api/asn/next")[2])
    assert n["source"] == "local" and n["number"] == 1 and n["text"] == "ASN00001" and n["paperless_next"] is None
    assert json.loads(req(base, "/api/asn/next", "POST", {"number": 1043})[2])["text"] == "ASN01043"
    from labelprint import paperless
    paperless.mark_printed(1043)
    assert json.loads(req(base, "/api/asn/next")[2])["number"] == 1044
    assert req(base, "/api/asn/next", "POST", {"number": 0})[0] == 400
    assert json.loads(req(base, "/api/asn/reset", "POST", {})[2])["number"] == 1


def test_open_upload_by_id(base):
    up = json.loads(req(base, "/api/upload", "POST", data=make_pdf())[2])
    info = json.loads(req(base, f"/api/upload/{up['id']}")[2])
    assert info == {"id": up["id"], "pages": 1, "detected": None}
    assert req(base, "/api/upload/0123456789abcdef")[0] == 400
    assert req(base, "/api/upload/")[0] == 404                   # empty id: not found, not a crash
    code, ct, body = req(base, "/api/upload?format=id", "POST", data=make_pdf())
    assert code == 200 and ct.startswith("text/plain") and len(body) == 16
    code, _, body = req(base, "/api/upload?format=id", "POST", data=b"not a file")
    assert code == 200 and body.startswith(b"error:unsupported%20file") and b" " not in body
    assert req(base, "/api/upload/../../etc")[0] in (400, 404)

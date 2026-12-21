"""HTTP server: static web UI and the JSON/PNG API."""
import gzip
import hashlib
import hmac
import json
import mimetypes
import os
import socket
import sys
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from . import __version__, config, designs, history, homeassistant, paperless, printer, shipping, zpl
from .config import HOST_RE, public_settings, save_settings, settings, size_mm

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
MAX_JSON = 1_000_000
mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("font/woff2", ".woff2")
MAX_PNG = 5 * 1024 * 1024
COMPRESSIBLE = (".html", ".js", ".css", ".json", ".svg", ".webmanifest", ".txt")


@lru_cache(maxsize=64)
def static_file(path: str, _mtime: int) -> tuple[bytes, bytes | None, str]:
    """Content, gzipped content (text files only) and content hash; read once per file version."""
    with open(path, "rb") as f:
        data = f.read()
    packed = gzip.compress(data, 9, mtime=0) if path.endswith(COMPRESSIBLE) else None
    return data, packed, hashlib.sha256(data).hexdigest()[:20]


def settings_info() -> dict:
    """Settings for the UI, without asking the printer (which takes seconds while it is off)."""
    cfg = public_settings()
    return {"mode": "live" if cfg["printer_host"] else "dry-run", **cfg, "version": __version__}


def full_status() -> dict:
    """Printer and smart plug are asked in parallel. With the plug off there is no point in waiting for the
    printer's timeout; it still gets a moment to answer, in case the wrong plug is configured."""
    pool = ThreadPoolExecutor(2)
    probe, plug = pool.submit(printer.status), pool.submit(homeassistant.plug_state)
    pool.shutdown(wait=False)
    power = plug.result()
    try:
        state = probe.result(timeout=0.5 if power == "off" else None)
    except TimeoutError:
        state = {"mode": "live", "online": False, "error": "switched off"}
    return {**settings_info(), **state, "power": power}


class HTTPError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


def label_dots(size: str | None = None) -> tuple[int, int]:
    cfg = settings()
    size = size or cfg["ship_size"]
    if config.parse_size(size) not in cfg["label_sizes"]:
        raise ValueError(f"label size {size} is not enabled (Settings > Labels)")
    w_mm, h_mm = size_mm(size)
    return zpl.dots(w_mm, cfg["dpi"]), zpl.dots(h_mm, cfg["dpi"])


def render_args(d: dict) -> dict:
    crop = d.get("crop")
    if isinstance(crop, str):
        crop = [float(v) for v in crop.split(",")] if crop else None
    return {"page": int(d.get("page") or 0), "crop": crop or None,
            "rotate": int(d.get("rotate") or 0), "profile": d.get("profile") or None}


def print_upload(uid: str, d: dict) -> str:
    copies = zpl.check_copies(d.get("copies", 1))
    w, h = label_dots()
    data = shipping.read_upload(uid)
    img, used = shipping.render_with_params(shipping.Source(data), w, h, **render_args(d))
    result = printer.print_label(zpl.image_label(img, copies))
    title = used["profile"] or str(d.get("name") or "").strip() or "Shipping label"
    history.record("ship", img, title=title, size=settings()["ship_size"], copies=copies, result=result,
                   source=data, render=used)
    return result


def designer_image(data: bytes, size: str):
    """A label rendered by the browser (designer): PNG of exactly the label's size in dots -> 1-bit image."""
    import io

    from PIL import Image, UnidentifiedImageError
    w, h = label_dots(size)
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (UnidentifiedImageError, OSError):
        raise ValueError("expected a PNG image")
    if img.size != (w, h):
        raise ValueError(f"image is {img.size[0]}x{img.size[1]} dots, the {size} mm label needs {w}x{h}")
    return img.convert("L").point(lambda v: 255 if v > 127 else 0).convert("1", dither=Image.NONE)


def text_label_zpl(d: dict) -> str:
    cfg = settings()
    size = config.parse_size(d.get("size") or cfg["ship_size"])
    label_dots(size)  # validates that the size is enabled
    w_mm, h_mm = size_mm(size)
    return zpl.text_label(d, w_mm, h_mm, cfg["dpi"])


class Handler(BaseHTTPRequestHandler):
    server_version = f"labelprint/{__version__}"

    # ------------------------------------------------------------------ plumbing
    def _send(self, code: int, payload, ctype="application/json", headers=None):
        if isinstance(payload, (dict, list)):
            payload = json.dumps(payload)
        raw = payload.encode() if isinstance(payload, str) else payload
        self.send_response(code)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith(("text/", "application/j")) else ""))
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)

    def _body(self, limit=MAX_JSON) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        if n > limit:
            raise HTTPError(413, "request too large")
        return self.rfile.read(n)

    def _json(self) -> dict:
        data = json.loads(self._body() or b"{}")
        if not isinstance(data, dict):
            raise ValueError("expected a JSON object")
        return data

    def _authorized(self) -> bool:
        """With API_TOKEN set, /api/* needs "Authorization: Bearer <token>", Basic auth with the token as password
        (iOS shortcuts), or the UI's SameSite cookie (images such as previews cannot send headers)."""
        if not config.API_TOKEN:
            return True
        expected = config.API_TOKEN.encode()
        header = self.headers.get("Authorization", "")
        if header.startswith("Bearer ") and hmac.compare_digest(header[7:].encode(), expected):
            return True
        if header.startswith("Basic "):                          # iOS shortcut: any user name, the token as password
            import base64
            import binascii
            try:
                password = base64.b64decode(header[6:].strip()).partition(b":")[2]
            except (binascii.Error, ValueError):
                password = b""
            if password and hmac.compare_digest(password, expected):
                return True
        cookies = SimpleCookie(self.headers.get("Cookie", ""))
        cookie = cookies.get("labelprint_token")
        return bool(cookie) and hmac.compare_digest(unquote(cookie.value).encode(), expected)

    def _dispatch(self, routes: dict):
        u = urlparse(self.path)
        self.query = {k: v[0] for k, v in parse_qs(u.query).items()}
        path = u.path
        try:
            if path.startswith("/api/") and not self._authorized():
                raise HTTPError(401, "unauthorized")
            for prefix, fn in routes.items():
                if prefix.endswith("/"):                         # "/api/x/" routes need something after the slash
                    if path.startswith(prefix) and len(path) > len(prefix):
                        return fn(unquote(path[len(prefix):]))
                elif path == prefix:
                    return fn()
            if self.command in ("GET", "HEAD"):
                return self._static(path)
            raise HTTPError(404, "not found")
        except HTTPError as e:
            self._send(e.code, {"error": str(e)})
        except printer.NoPrinter as e:
            self._send(409, {"error": str(e)})
        except (ValueError, TypeError, KeyError, json.JSONDecodeError) as e:
            self._send(400, {"error": str(e)})
        except (ConnectionError, TimeoutError, socket.timeout, socket.gaierror) as e:
            self._send(502, {"error": f"printer not reachable: {e}"})
        except OSError as e:                                     # e.g. an unreadable image file
            self._send(400, {"error": f"could not read the file: {e}"})

    def _static(self, path: str):
        name = "index.html" if path in ("", "/") else path.lstrip("/")
        full = os.path.realpath(os.path.join(STATIC_DIR, name))
        if not full.startswith(STATIC_DIR + os.sep) or not os.path.isfile(full):
            raise HTTPError(404, "not found")
        data, packed, digest = static_file(full, os.stat(full).st_mtime_ns)
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        cache = "no-cache" if name.endswith((".html", ".js", ".css")) else "max-age=86400"
        headers = {"Cache-Control": cache}
        if packed:
            headers["Vary"] = "Accept-Encoding"
            if "gzip" in self.headers.get("Accept-Encoding", ""):
                data, digest = packed, digest + "-gz"
                headers["Content-Encoding"] = "gzip"
        headers["ETag"] = f'"{digest}"'
        if headers["ETag"] in self.headers.get("If-None-Match", ""):   # unchanged: the browser keeps its copy
            self.send_response(304)
            for k in ("ETag", "Cache-Control", "Vary"):
                if k in headers:
                    self.send_header(k, headers[k])
            return self.end_headers()
        self._send(200, data, ctype, headers)

    def log_message(self, fmt, *args):
        print(f"{self.address_string()} - {fmt % args}", file=sys.stderr, flush=True)

    # ------------------------------------------------------------------ GET
    def do_GET(self):
        self._dispatch({
            "/healthz": lambda: self._send(200, {"ok": True}),
            "/api/status": lambda: self._send(200, full_status()),
            "/api/settings": lambda: self._send(200, settings_info()),
            "/api/profiles": lambda: self._send(200, shipping.load_profiles()),
            "/api/profiles.json": self.export_profiles,
            "/api/printer/network": lambda: self._send(200, printer.network_info()),
            "/api/designs": lambda: self._send(200, designs.load()),
            "/api/history": lambda: self._send(200, history.entries()),
            "/api/asn/next": lambda: self._send(200, paperless.next_asn()),
            "/api/history/": self.history_get,
            "/api/designs.json": lambda: self._send(200, json.dumps(designs.load(), ensure_ascii=False, indent=1),
                                                    "application/json",
                                                    {"Content-Disposition": 'attachment; filename="labelprint-designs.json"'}),
            "/api/page/": self.page_png,
            "/api/upload/": self.upload_info,
            "/api/render/": self.render_png,
        })

    do_HEAD = do_GET

    def export_profiles(self):
        self._send(200, json.dumps(shipping.load_profiles(), ensure_ascii=False, indent=2), "application/json",
                   {"Content-Disposition": 'attachment; filename="labelprint-profiles.json"'})

    def upload_info(self, uid):
        """An earlier upload (e.g. made by an iOS shortcut), to open it in the editor."""
        src = shipping.load_upload(uid)
        self._send(200, {"id": uid, "pages": src.pages, "detected": shipping.detect_profile(src)})

    def page_png(self, uid):
        src = shipping.load_upload(uid)
        img = src.page_image(src.page(self.query.get("page", 0)))
        self._send(200, shipping.png(img), "image/png")

    def render_png(self, uid):
        w, h = label_dots()
        img = shipping.render(shipping.load_upload(uid), w, h, **render_args(self.query))
        self._send(200, shipping.png(img), "image/png")

    # ------------------------------------------------------------------ PUT / DELETE
    def do_PUT(self):
        self._dispatch({
            "/api/settings": lambda: (save_settings(self._json()), self._send(200, settings_info())),
            "/api/profiles/": self.put_profile,
            "/api/designs/": lambda name: self._send(200, designs.save(name, self._json())),
        })

    def put_profile(self, name):
        d = self._json()
        self._send(200, shipping.save_profile(name, d, rename_from=d.get("rename_from")))

    def do_DELETE(self):
        self._dispatch({"/api/profiles/": self.delete_profile, "/api/designs/": self.delete_design,
                        "/api/history": self.history_delete, "/api/history/": self.history_delete})

    def delete_design(self, name):
        if not designs.delete(name):
            raise HTTPError(404, "design not found")
        self._send(200, {"result": "deleted"})

    def delete_profile(self, name):
        if not shipping.delete_profile(name):
            raise HTTPError(404, "profile not found")
        self._send(200, {"result": "deleted"})

    # ------------------------------------------------------------------ POST
    def do_POST(self):
        self._dispatch({
            "/api/upload": self.upload,
            "/api/pdf": self.upload_and_print,
            "/api/print-file": self.print_file,
            "/api/print": self.print_text,
            "/api/preview": lambda: self._send(200, {"zpl": text_label_zpl(self._json())}),
            "/api/zpl": lambda: self._send(200, {"result": printer.print_label(self._body().decode("utf-8"))}),
            "/api/profiles/import": lambda: self._send(200, {"imported": shipping.import_profiles(self._json())}),
            "/api/designs/import": lambda: self._send(200, {"imported": designs.import_designs(self._json())}),
            "/api/print-image": self.print_image,
            "/api/asn/reset": lambda: self._send(200, {"forgotten": paperless.reset(), **paperless.next_asn()}),
            "/api/asn/next": self.asn_set_next,
            "/api/history/": self.history_post,
            "/api/printer/test": self.printer_test,
            "/api/printer/scan": lambda: self._send(200, {"hosts": printer.scan(self._json().get("cidr", ""))}),
            "/api/printer/resume": self.printer_resume,
            "/api/printer/calibrate": lambda: self._raw("~JC"),
            "/api/printer/config-label": lambda: self._raw("^XA^HH^XZ"),
            "/api/printer/config": lambda: self._raw(zpl.config_commands(self._json())),
            "/api/printer/network": self.printer_network,
            "/api/power": lambda: self._send(200, homeassistant.power(self._json().get("action", ""))),
            "/api/ha/test": lambda: self._send(200, homeassistant.test()),
        })

    def print_file(self):
        d = self._json()
        self._send(200, {"result": print_upload(d.get("id", ""), d)})

    def print_image(self):
        """Designer labels. Either a raw PNG body with ?size=WxH&copies=N, or JSON
        {png: base64, size, copies, title, design} (then the design is kept in the history)."""
        import base64
        if (self.headers.get("Content-Type") or "").startswith("application/json"):
            d = json.loads(self._body(MAX_PNG * 2) or b"{}")
            data, meta = base64.b64decode(str(d.get("png", "")).split(",")[-1]), d
        else:
            data, meta = self._body(MAX_PNG), self.query
        size = config.parse_size(meta.get("size") or settings()["ship_size"])
        copies = zpl.check_copies(meta.get("copies", 1))
        img = designer_image(data, size)
        result = printer.print_label(zpl.image_label(img, copies))
        if meta.get("asn") not in (None, "") and result != "dry-run":
            paperless.mark_printed(int(meta["asn"]))
        design = meta.get("design") if isinstance(meta.get("design"), dict) else None
        history.record("design", img, title=str(meta.get("title") or "Designer label"), size=size, copies=copies,
                       result=result, design=design)
        self._send(200, {"result": result})

    # ------------------------------------------------------------------ history
    def history_get(self, rest):
        entry_id, _, what = rest.partition("/")
        if what in ("thumb", "label"):
            return self._send(200, history.image(entry_id, thumb=what == "thumb"), "image/png", {"Cache-Control": "max-age=86400"})
        raise HTTPError(404, "not found")

    def history_post(self, rest):
        entry_id, _, action = rest.partition("/")
        entry = history.get(entry_id)
        if action == "reprint":
            copies = zpl.check_copies(self._json().get("copies", 1))
            result = printer.print_label(zpl.image_label(history.label(entry_id), copies))
            return self._send(200, {"result": result})
        if action == "restore":
            if entry["kind"] == "design" and entry.get("design"):
                return self._send(200, {"kind": "design", "design": entry["design"], "title": entry["title"]})
            uid = shipping.store_upload(history.source(entry_id))
            src = shipping.load_upload(uid)
            text = " ".join(src.text(src.page((entry.get("render") or {}).get("page", 0))).split())[:400]
            return self._send(200, {"kind": "ship", "id": uid, "pages": src.pages, "render": entry.get("render") or {},
                                    "title": entry["title"], "text": text})
        raise HTTPError(404, "not found")

    def history_delete(self, rest=None):
        if rest is None:
            return self._send(200, {"deleted": history.clear()})
        if not history.delete(rest):
            raise HTTPError(404, "history entry not found")
        self._send(200, {"result": "deleted"})

    def asn_set_next(self):
        paperless.set_next(int(self._json().get("number", 0)))
        self._send(200, paperless.next_asn())

    def print_text(self):
        label = text_label_zpl(self._json())
        self._send(200, {"result": printer.print_label(label), "zpl": label})

    def _raw(self, commands: str):
        printer.send_raw(commands)
        self._send(200, {"result": "sent"})

    def upload(self):
        data = self._body(shipping.MAX_UPLOAD)
        as_id = self.query.get("format") == "id"                 # for iOS shortcuts: just the id as plain text
        try:
            uid = shipping.store_upload(data)
        except ValueError as e:
            ctype = self.headers.get("Content-Type", "-")
            print(f"upload rejected: {len(data)} bytes, starts {data[:12].hex()}, content-type {ctype}: {e}",
                  file=sys.stderr, flush=True)
            if as_id:                                            # the shortcut opens #upload=error:<reason>
                from urllib.parse import quote
                return self._send(200, "error:" + quote(str(e)), "text/plain")   # no spaces: it ends up in a URL
            raise
        if as_id:
            return self._send(200, uid, "text/plain")
        src = shipping.load_upload(uid)
        self._send(200, {"id": uid, "pages": src.pages, "detected": shipping.detect_profile(src)})

    def upload_and_print(self):
        """One shot for scripts: upload, detect the profile (or ?profile=NAME), print (?copies=N)."""
        uid = shipping.store_upload(self._body(shipping.MAX_UPLOAD))
        profile = self.query.get("profile") or shipping.detect_profile(shipping.load_upload(uid))
        result = print_upload(uid, {"profile": profile, "copies": self.query.get("copies", 1)})
        self._send(200, {"profile": profile, "result": result})

    def printer_test(self):
        d = self._json()
        host = str(d.get("host", "")).strip()
        if not HOST_RE.fullmatch(host):
            raise ValueError("invalid printer address")
        self._send(200, printer.probe(host, int(d.get("port") or 9100)))

    def printer_resume(self):
        """~PS ends a pause; with cancel=true ~JA first drops every queued job."""
        self._raw(("~JA" if self._json().get("cancel") else "") + "~PS")

    def printer_network(self):
        d = self._json()
        printer.send_raw(zpl.network_commands(d))
        if d.get("protocol") == "static":  # keep talking to the printer at its new address
            save_settings({"printer_host": str(d["ip"]).strip()})
        self._send(200, {"result": "sent"})


def serve(listen: str = config.LISTEN, port: int = config.PORT) -> None:
    os.makedirs(config.DATA_DIR, exist_ok=True)
    cfg = settings()
    print(f"labelprint {__version__} listening on http://{listen}:{port} "
          f"(printer: {cfg['printer_host'] or 'not configured'}, data: {config.DATA_DIR})", file=sys.stderr, flush=True)
    ThreadingHTTPServer.address_family = socket.AF_INET6 if ":" in listen else socket.AF_INET
    ThreadingHTTPServer((listen, port), Handler).serve_forever()

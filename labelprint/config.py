"""Runtime settings.

Environment variables provide the defaults; everything that can be changed in the web UI is stored in
``$DATA_DIR/settings.json`` and takes precedence over the environment.
"""
import json
import os
import re
import threading

DATA_DIR = os.environ.get("DATA_DIR", os.path.join(os.getcwd(), "data"))
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
PROFILE_FILE = os.path.join(DATA_DIR, "profiles.json")

LISTEN = os.environ.get("LISTEN", "0.0.0.0")
PORT = int(os.environ.get("PORT", "8090"))
API_TOKEN = os.environ.get("API_TOKEN", "")

DPI_CHOICES = (152, 203, 300, 600)
DEFAULT_LABEL_SIZES = "100x150,101.6x152.4,100x50,57x32,50.8x25.4"

_lock = threading.Lock()


def parse_size(value) -> str:
    """Normalise a label size given as "WxH" (mm) and validate it."""
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)\s*", str(value))
    if not m:
        raise ValueError(f"invalid label size {value!r} (expected e.g. 100x150)")
    w, h = float(m[1]), float(m[2])
    if not (10 <= w <= 120 and 10 <= h <= 1000):
        raise ValueError("label size out of range (width 10-120 mm, height 10-1000 mm)")
    return f"{w:g}x{h:g}"


def size_mm(size: str) -> tuple[float, float]:
    w, h = parse_size(size).split("x")
    return float(w), float(h)


def _env_defaults() -> dict:
    sizes = [parse_size(s) for s in os.environ.get("LABEL_SIZES", DEFAULT_LABEL_SIZES).split(",") if s.strip()]
    return {
        "printer_host": os.environ.get("PRINTER_HOST", ""),
        "printer_port": int(os.environ.get("PRINTER_PORT", "9100")),
        "dpi": int(os.environ.get("DPI", "203")),
        "label_sizes": sizes,
        "ship_size": parse_size(os.environ.get("SHIP_SIZE", sizes[0])),
        "darkness": int(os.environ.get("DARKNESS", "0")),
        "speed": int(os.environ.get("SPEED", "0")),
        "ha_url": os.environ.get("HA_URL", ""),
        "ha_entity": os.environ.get("HA_ENTITY", ""),
        "ha_token": os.environ.get("HA_TOKEN", ""),
        "paperless_url": os.environ.get("PAPERLESS_URL", ""),
        "paperless_token": os.environ.get("PAPERLESS_TOKEN", ""),
        "asn_prefix": os.environ.get("ASN_PREFIX", "ASN"),
        "asn_digits": int(os.environ.get("ASN_DIGITS", "5")),
        "asn_code": os.environ.get("ASN_CODE", "qr"),
    }


def _read_file() -> dict:
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    # Settings written by versions < 1.0 stored the label size as two numbers.
    if "ship_size" not in data and "label_w_mm" in data and "label_h_mm" in data:
        data["ship_size"] = f"{float(data['label_w_mm']):g}x{float(data['label_h_mm']):g}"
    return data


def settings() -> dict:
    """Effective settings (including the Home Assistant token, so never send this to a client)."""
    cfg = _env_defaults()
    cfg.update({k: v for k, v in _read_file().items() if k in cfg})
    if cfg["ship_size"] not in cfg["label_sizes"]:
        cfg["label_sizes"] = [cfg["ship_size"], *cfg["label_sizes"]]
    return cfg


def public_settings() -> dict:
    """Settings for the UI; the Home Assistant token never leaves the server."""
    cfg = settings()
    token = cfg.pop("ha_token")
    cfg["ha_token_set"] = bool(token)
    cfg["ha_configured"] = bool(cfg["ha_url"] and cfg["ha_entity"] and token)
    ptoken = cfg.pop("paperless_token")
    cfg["paperless_token_set"] = bool(ptoken)
    cfg["paperless_configured"] = bool(cfg["paperless_url"] and ptoken)
    return cfg


HOST_RE = re.compile(r"[A-Za-z0-9.\-]{1,253}")
HA_URL_RE = re.compile(r"https?://[A-Za-z0-9.\-]+(:\d{1,5})?(/[A-Za-z0-9._~/\-]*)?")
ENTITY_RE = re.compile(r"[a-z_]+\.[a-z0-9_]+")


def save_settings(changes: dict) -> dict:
    """Validate and persist a partial update. An empty ``ha_token`` keeps the stored token."""
    with _lock:
        cfg = settings()
        new = dict(cfg)
        for key in ("printer_host", "ha_url", "ha_entity", "paperless_url", "asn_prefix", "asn_code"):
            if key in changes:
                new[key] = str(changes[key]).strip()
        new["ha_url"] = new["ha_url"].rstrip("/")
        new["paperless_url"] = new["paperless_url"].rstrip("/")
        for key in ("ha_token", "paperless_token"):          # an empty value keeps the stored token
            if changes.get(key):
                new[key] = str(changes[key]).strip()
            if changes.get(key + "_clear"):
                new[key] = ""
        for key in ("printer_port", "dpi", "darkness", "speed", "asn_digits"):
            if key in changes:
                new[key] = int(changes[key])
        if "label_sizes" in changes:
            sizes = []
            for s in changes["label_sizes"]:
                s = parse_size(s)
                if s not in sizes:
                    sizes.append(s)
            if not sizes:
                raise ValueError("keep at least one label size")
            new["label_sizes"] = sizes
        if "ship_size" in changes:
            new["ship_size"] = parse_size(changes["ship_size"])
        if new["ship_size"] not in new["label_sizes"]:
            new["ship_size"] = new["label_sizes"][0]

        if new["printer_host"] and not HOST_RE.fullmatch(new["printer_host"]):
            raise ValueError("invalid printer address")
        if not 1 <= new["printer_port"] <= 65535:
            raise ValueError("invalid port")
        if new["dpi"] not in DPI_CHOICES:
            raise ValueError("dpi must be one of " + ", ".join(map(str, DPI_CHOICES)))
        if not -30 <= new["darkness"] <= 30:
            raise ValueError("darkness must be between -30 and 30")
        if new["speed"] != 0 and not 1 <= new["speed"] <= 12:
            raise ValueError("speed must be 0 (printer default) or 1-12")
        if new["ha_url"] and not HA_URL_RE.fullmatch(new["ha_url"]):
            raise ValueError("invalid Home Assistant URL (expected http(s)://host:8123)")
        if new["ha_entity"] and not ENTITY_RE.fullmatch(new["ha_entity"]):
            raise ValueError("invalid entity id (expected e.g. switch.label_printer)")
        if new["paperless_url"] and not HA_URL_RE.fullmatch(new["paperless_url"]):
            raise ValueError("invalid Paperless URL (expected http(s)://host[:port])")
        if not re.fullmatch(r"[A-Za-z0-9\-_]{0,10}", new["asn_prefix"]):
            raise ValueError("ASN prefix: up to 10 letters/digits")
        if not 1 <= new["asn_digits"] <= 10:
            raise ValueError("ASN digits must be 1-10")
        if new["asn_code"] not in ("qr", "code128"):
            raise ValueError("ASN code must be qr or code128")

        os.makedirs(DATA_DIR, exist_ok=True)
        tmp = SETTINGS_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(new, f, indent=2)
        os.chmod(tmp, 0o600)  # holds the Home Assistant / Paperless tokens
        os.replace(tmp, SETTINGS_FILE)
        return new

"""Archive serial numbers (ASN) for labels printed right before scanning - optionally from Paperless-ngx.

Without Paperless, labelprint simply counts on from the last number it printed (the next number can be set).

Paperless does not reserve numbers: /api/documents/next_asn/ is "highest ASN in Paperless + 1". Labels printed
before their documents are consumed would get the same number again, so the last number printed here is kept
in $DATA_DIR/asn.json and the next number is max(Paperless next, last printed + 1)."""
import json
import os
import threading
import urllib.error
import urllib.request

from . import config
from .config import settings

_lock = threading.Lock()


def _state_file() -> str:
    return os.path.join(config.DATA_DIR, "asn.json")


def last_printed() -> int:
    try:
        with open(_state_file(), encoding="utf-8") as f:
            return int(json.load(f).get("last", 0))
    except (FileNotFoundError, json.JSONDecodeError, ValueError):
        return 0


def mark_printed(number: int) -> None:
    with _lock:
        if number > last_printed():
            os.makedirs(config.DATA_DIR, exist_ok=True)
            tmp = _state_file() + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"last": int(number)}, f)
            os.replace(tmp, _state_file())


def set_next(number: int) -> None:
    """Make `number` the next ASN (also backwards, e.g. after test prints)."""
    if int(number) < 1:
        raise ValueError("the next number must be 1 or higher")
    with _lock:
        os.makedirs(config.DATA_DIR, exist_ok=True)
        tmp = _state_file() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"last": int(number) - 1}, f)
        os.replace(tmp, _state_file())


def configured() -> bool:
    cfg = settings()
    return bool(cfg["paperless_url"] and cfg["paperless_token"])


def reset() -> int:
    """Forget the locally printed numbers (e.g. after test prints); the next ASN comes from Paperless again."""
    with _lock:
        previous = last_printed()
        os.makedirs(config.DATA_DIR, exist_ok=True)
        tmp = _state_file() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"last": 0}, f)
        os.replace(tmp, _state_file())
    return previous


def _get(path: str):
    cfg = settings()
    if not (cfg["paperless_url"] and cfg["paperless_token"]):
        raise ValueError("Paperless is not configured (Settings > Paperless)")
    req = urllib.request.Request(cfg["paperless_url"] + path,
                                 headers={"Authorization": "Token " + cfg["paperless_token"], "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise LookupError(path)
        raise ValueError({401: "Paperless rejected the token (401)", 403: "Paperless: the token has no permission (403)"}
                         .get(e.code, f"Paperless: HTTP {e.code}"))
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ValueError(f"Paperless is not reachable: {getattr(e, 'reason', e)}")


def paperless_next() -> int:
    try:
        return int(_get("/api/documents/next_asn/"))
    except LookupError:                                          # older Paperless versions
        data = _get("/api/documents/?ordering=-archive_serial_number&page_size=1&fields=archive_serial_number")
        results = (data or {}).get("results") or []
        return int(results[0].get("archive_serial_number") or 0) + 1 if results else 1


def fmt(number: int) -> str:
    cfg = settings()
    return f"{cfg['asn_prefix']}{int(number):0{cfg['asn_digits']}d}"


def next_asn() -> dict:
    """Next ASN: max(Paperless next, last printed here + 1); without Paperless just last printed + 1."""
    from_paperless = paperless_next() if configured() else None
    number = max(from_paperless or 0, last_printed() + 1)
    return {"number": number, "text": fmt(number), "paperless_next": from_paperless, "last_printed": last_printed(),
            "code": settings()["asn_code"], "source": "paperless" if from_paperless is not None else "local"}

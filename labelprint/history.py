"""Print history: every printed shipping or designer label, with the exact image that was printed.

Entries live in $DATA_DIR/history: index.json (newest first), <id>.png (the 1-bit label), <id>-thumb.png,
and files/<sha256> (the original upload of shipping labels, shared between entries). Shipping labels contain
names and addresses, so the history is capped and can be cleared from the UI."""
import hashlib
import io
import json
import os
import secrets
import threading
import time

from PIL import Image

from . import config

MAX_ENTRIES = int(os.environ.get("HISTORY_SIZE", "50"))      # 0 disables the history
MAX_SOURCE_BYTES = 200 * 1024 * 1024

_lock = threading.Lock()


def _dir() -> str:
    return os.path.join(config.DATA_DIR, "history")


def _index_file() -> str:
    return os.path.join(_dir(), "index.json")


def _load() -> list:
    try:
        with open(_index_file(), encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def _save(entries: list) -> None:
    tmp = _index_file() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(entries, f, ensure_ascii=False)
    os.replace(tmp, _index_file())


def _check_id(entry_id: str) -> str:
    if not (isinstance(entry_id, str) and len(entry_id) == 16 and all(c in "0123456789abcdef" for c in entry_id)):
        raise ValueError("invalid history id")
    return entry_id


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def _prune(entries: list) -> list:
    """Enforce the caps and delete files nobody references any more (call with the lock held)."""
    keep, total = [], 0
    for e in entries:
        size = e.get("source_bytes", 0)
        if len(keep) < MAX_ENTRIES and total + size <= MAX_SOURCE_BYTES:
            keep.append(e)
            total += size
        else:
            for suffix in (".png", "-thumb.png"):
                try:
                    os.remove(os.path.join(_dir(), e["id"] + suffix))
                except FileNotFoundError:
                    pass
    used = {e["source"] for e in keep if e.get("source")}
    files = os.path.join(_dir(), "files")
    if os.path.isdir(files):
        for name in os.listdir(files):
            if name not in used:
                os.remove(os.path.join(files, name))
    return keep


def record(kind: str, img: Image.Image, *, title: str, size: str, copies: int, result: str,
           source: bytes | None = None, render: dict | None = None, design: dict | None = None) -> dict | None:
    """Store a printed label. kind: 'ship' or 'design'."""
    if MAX_ENTRIES <= 0:
        return None
    entry_id = secrets.token_hex(8)
    entry = {"id": entry_id, "kind": kind, "time": time.time(), "title": str(title)[:80], "size": size,
             "copies": int(copies), "result": result}
    with _lock:
        os.makedirs(os.path.join(_dir(), "files"), exist_ok=True)
        with open(os.path.join(_dir(), entry_id + ".png"), "wb") as f:
            f.write(_png(img))
        thumb = img.convert("L")
        thumb.thumbnail((240, 240))
        with open(os.path.join(_dir(), entry_id + "-thumb.png"), "wb") as f:
            f.write(_png(thumb))
        if source is not None:
            digest = hashlib.sha256(source).hexdigest()
            path = os.path.join(_dir(), "files", digest)
            if not os.path.exists(path):
                with open(path, "wb") as f:
                    f.write(source)
            entry.update(source=digest, source_bytes=len(source), render=render)
        if design is not None:
            entry["design"] = design
        entries = _prune([entry] + _load())
        _save(entries)
    return entry


def entries() -> list:
    """Newest first, without the stored design (keeps the list small)."""
    return [{k: v for k, v in e.items() if k not in ("design", "source", "source_bytes")} |
            {"can_restore": bool(e.get("source") or e.get("design"))} for e in _load()]


def get(entry_id: str) -> dict:
    _check_id(entry_id)
    for e in _load():
        if e["id"] == entry_id:
            return e
    raise ValueError("history entry not found")


def image(entry_id: str, thumb=False) -> bytes:
    get(entry_id)
    with open(os.path.join(_dir(), entry_id + ("-thumb.png" if thumb else ".png")), "rb") as f:
        return f.read()


def label(entry_id: str) -> Image.Image:
    return Image.open(io.BytesIO(image(entry_id))).convert("1")


def source(entry_id: str) -> bytes:
    e = get(entry_id)
    if not e.get("source"):
        raise ValueError("this entry has no source file")
    with open(os.path.join(_dir(), "files", e["source"]), "rb") as f:
        return f.read()


def delete(entry_id: str) -> bool:
    _check_id(entry_id)
    with _lock:
        all_entries = _load()
        rest = [e for e in all_entries if e["id"] != entry_id]
        if len(rest) == len(all_entries):
            return False
        for suffix in (".png", "-thumb.png"):
            try:
                os.remove(os.path.join(_dir(), entry_id + suffix))
            except FileNotFoundError:
                pass
        _save(_prune(rest))
    return True


def clear() -> int:
    with _lock:
        n = len(_load())
        if os.path.isdir(_dir()):
            for root, _dirs, files in os.walk(_dir(), topdown=False):
                for name in files:
                    os.remove(os.path.join(root, name))
        os.makedirs(os.path.join(_dir(), "files"), exist_ok=True)
        _save([])
    return n

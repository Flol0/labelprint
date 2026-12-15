"""Saved label designs from the designer. The browser renders them; the server only stores them."""
import json
import os
import threading

from . import config
from .shipping import NAME_RE

MAX_DESIGNS = 300
MAX_DESIGN_BYTES = 32_000

_lock = threading.Lock()


def _file() -> str:
    return os.path.join(config.DATA_DIR, "designs.json")


def load() -> dict:
    try:
        with open(_file(), encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _write(designs: dict) -> None:
    os.makedirs(config.DATA_DIR, exist_ok=True)
    tmp = _file() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(designs, f, ensure_ascii=False, indent=1)
    os.replace(tmp, _file())


def clean(name: str, design: dict) -> tuple[str, dict]:
    name = str(name).strip()
    if not NAME_RE.fullmatch(name):
        raise ValueError("invalid design name (letters, digits, space . - _; max. 40)")
    if not isinstance(design, dict) or not isinstance(design.get("template"), str):
        raise ValueError("not a label design")
    if len(json.dumps(design)) > MAX_DESIGN_BYTES:
        raise ValueError("design too large")
    return name, design


def save(name: str, design: dict) -> dict:
    name, design = clean(name, design)
    with _lock:
        designs = load()
        if name not in designs and len(designs) >= MAX_DESIGNS:
            raise ValueError(f"too many designs (max. {MAX_DESIGNS})")
        designs[name] = design
        _write(designs)
    return design


def delete(name: str) -> bool:
    with _lock:
        designs = load()
        if designs.pop(name, None) is None:
            return False
        _write(designs)
    return True


def import_designs(data: dict) -> int:
    if not isinstance(data, dict) or len(data) > MAX_DESIGNS:
        raise ValueError("not a design export")
    cleaned = dict(clean(n, d) for n, d in data.items())
    with _lock:
        designs = load()
        designs.update(cleaned)
        _write(designs)
    return len(cleaned)

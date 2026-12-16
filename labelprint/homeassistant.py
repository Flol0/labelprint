"""Optional: switch the printer's smart plug through the Home Assistant REST API."""
import json
import urllib.error
import urllib.request

from .config import settings


def call(method: str, path: str, body: dict | None = None, timeout: float = 10):
    cfg = settings()
    if not (cfg["ha_url"] and cfg["ha_token"]):
        raise ValueError("Home Assistant is not configured (Settings > Power)")
    req = urllib.request.Request(
        cfg["ha_url"] + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": "Bearer " + cfg["ha_token"], "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        raise ValueError({401: "Home Assistant rejected the token (401)",
                          404: "Home Assistant: entity or path not found (404)"}.get(e.code, f"Home Assistant: HTTP {e.code}"))
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ValueError(f"Home Assistant is not reachable: {getattr(e, 'reason', e)}")


def power(action: str) -> dict:
    if action not in ("on", "off"):
        raise ValueError("action must be 'on' or 'off'")
    entity = settings()["ha_entity"]
    if not entity:
        raise ValueError("no Home Assistant entity configured")
    call("POST", f"/api/services/homeassistant/turn_{action}", {"entity_id": entity})
    return {"result": "sent", "action": action}


def test() -> dict:
    entity = settings()["ha_entity"]
    call("GET", "/api/")
    state = call("GET", "/api/states/" + entity) if entity else {}
    return {"ok": True, "entity": entity, "state": state.get("state", ""),
            "name": state.get("attributes", {}).get("friendly_name", "")}


def plug_state() -> str | None:
    """'on', 'off' or 'unknown' for the configured plug; None if Home Assistant is not set up."""
    cfg = settings()
    if not (cfg["ha_url"] and cfg["ha_token"] and cfg["ha_entity"]):
        return None
    try:
        state = (call("GET", "/api/states/" + cfg["ha_entity"], timeout=3) or {}).get("state", "")
    except ValueError:
        return "unknown"
    return state if state in ("on", "off") else "unknown"

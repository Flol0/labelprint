"""Talking to the printer over its raw TCP port (usually 9100)."""
import ipaddress
import socket
import sys
from concurrent.futures import ThreadPoolExecutor

from . import zpl
from .config import settings

NET_KEYS = {"ip": "internal_wired.ip.addr", "netmask": "internal_wired.ip.netmask",
            "gateway": "internal_wired.ip.gateway", "protocol": "internal_wired.ip.protocol",
            "port": "internal_wired.ip.port", "mac": "internal_wired.mac_addr"}


class NoPrinter(ValueError):
    pass


def _target():
    cfg = settings()
    if not cfg["printer_host"]:
        raise NoPrinter("no printer configured yet (Settings > Printer)")
    return cfg["printer_host"], cfg["printer_port"]


def send_raw(data: str) -> None:
    with socket.create_connection(_target(), timeout=5) as s:
        s.sendall(data.encode("utf-8"))


def print_label(label_zpl: str) -> str:
    """Send a label format with the configured darkness and speed. Without a printer: dry run (logged)."""
    cfg = settings()
    label_zpl = zpl.apply_print_settings(label_zpl, cfg["darkness"], cfg["speed"])
    if not cfg["printer_host"]:
        print("[dry-run] " + label_zpl[:300] + ("..." if len(label_zpl) > 300 else ""), file=sys.stderr, flush=True)
        return "dry-run"
    send_raw(label_zpl)
    return "sent"


def probe(host: str, port: int, timeout=3) -> dict:
    """Connect and ask ~HS. online = TCP works; answered = it replied like a Zebra."""
    try:
        with socket.create_connection((host, port), timeout=timeout) as s:
            s.settimeout(timeout)
            s.sendall(b"~HS")
            buf = b""
            try:
                while buf.count(b"\x03") < 3:  # three STX..ETX status lines
                    chunk = s.recv(1024)
                    if not chunk:
                        break
                    buf += chunk
            except socket.timeout:
                pass
    except OSError as e:
        return {"online": False, "error": str(e)}
    parts = [p.strip(b"\x02\x03\r\n ").split(b",") for p in buf.split(b"\x03") if p.strip()]
    out = {"online": True, "answered": bool(parts)}
    if parts:
        line1, line2 = parts[0], parts[1] if len(parts) > 1 else []
        length = line1[3] if len(line1) > 3 else b""
        out.update(media_length_dots=int(length) if length.isdigit() else None,   # label + gap, as measured
                   paper_out=len(line1) > 1 and line1[1] == b"1",
                   paused=len(line1) > 2 and line1[2] == b"1",
                   head_up=len(line2) > 2 and line2[2] == b"1")
    return out


def status() -> dict:
    cfg = settings()
    if not cfg["printer_host"]:
        return {"mode": "dry-run", "online": False}
    return {"mode": "live", **probe(cfg["printer_host"], cfg["printer_port"])}


def scan(cidr: str, port=9100) -> list:
    """Hosts with an open raw-print port in a private IPv4 network of at most /22."""
    net = ipaddress.ip_network(str(cidr).strip(), strict=False)
    if net.version != 4 or not net.is_private or net.num_addresses > 1024:
        raise ValueError("only private IPv4 networks up to /22 can be scanned")

    def check(ip):
        try:
            with socket.create_connection((str(ip), port), timeout=0.6):
                return str(ip)
        except OSError:
            return None
    hosts = list(net.hosts()) if net.num_addresses > 2 else [net.network_address]
    with ThreadPoolExecutor(64) as ex:
        return [h for h in ex.map(check, hosts) if h]


def sgd_get(keys) -> dict:
    """Read printer variables with `! U1 getvar` (one connection per key)."""
    target = _target()
    out = {}
    for key in keys:
        with socket.create_connection(target, timeout=5) as s:
            s.settimeout(3)
            s.sendall(f'! U1 getvar "{key}"\r\n'.encode())
            buf = b""
            try:
                while buf.count(b'"') < 2:
                    chunk = s.recv(256)
                    if not chunk:
                        break
                    buf += chunk
            except socket.timeout:
                pass
        out[key] = buf.decode("ascii", "replace").strip().strip('"')
    return out


def network_info() -> dict:
    values = sgd_get(NET_KEYS.values())
    return {name: values[key] for name, key in NET_KEYS.items()}

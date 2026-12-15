"""ZPL generation: text labels, raster graphics, printer configuration commands."""
import ipaddress

from PIL import Image, ImageOps

MAX_COPIES = 500


def dots(mm: float, dpi: int) -> int:
    return round(mm / 25.4 * dpi)


def escape(text: str) -> str:
    """Encode text for a ^FH field: UTF-8 bytes; ^ ~ \\ _ and non-ASCII become _XX."""
    out = []
    for b in text.encode("utf-8"):
        out.append("_%02X" % b if b < 0x20 or b > 0x7E or chr(b) in "^~\\_" else chr(b))
    return "".join(out)


def check_copies(copies) -> int:
    copies = int(copies)
    if not 1 <= copies <= MAX_COPIES:
        raise ValueError(f"copies must be between 1 and {MAX_COPIES}")
    return copies


def text_label(data: dict, w_mm: float, h_mm: float, dpi: int) -> str:
    """Text label from {title, lines[], barcode, qr, copies}. Small labels (< 40 mm high) get a compact layout."""
    title = str(data.get("title", "")).strip()
    lines = [str(line) for line in data.get("lines", []) if str(line).strip()]
    barcode = str(data.get("barcode", "")).strip()
    qr = str(data.get("qr", "")).strip()
    copies = check_copies(data.get("copies", 1))
    if not (title or lines or barcode or qr):
        raise ValueError("the label is empty")

    def d(mm):
        return dots(mm, dpi)

    w, h = d(w_mm), d(h_mm)
    small = h_mm < 40
    margin = d(1.5 if small else 2)
    title_mm, line_mm, qr_mm, bar_mm = (3.8, 2.6, 12, 7) if small else (5, 3.2, 18, 10)
    title_lines = 1 if small else 2

    z = ["^XA", "^CI28", f"^PW{w}", f"^LL{h}", "^LH0,0"]
    y = margin
    qr_w = min(d(qr_mm), h - 2 * margin) if qr else 0
    text_w = w - 2 * margin - (qr_w + margin if qr else 0)
    if title:
        fh = d(title_mm)
        z.append(f"^FO{margin},{y}^A0N,{fh},{fh}^FB{text_w},{title_lines},0,L^FH^FD{escape(title)}^FS")
        y += fh * title_lines + d(1)
    for line in lines:
        fh = d(line_mm)
        z.append(f"^FO{margin},{y}^A0N,{fh},{fh}^FB{text_w},1,0,L^FH^FD{escape(line)}^FS")
        y += fh + d(0.8 if small else 1)
    if qr:
        module = max(2, qr_w // 29)  # about 29 modules for short URLs
        z.append(f"^FO{w - qr_w - margin},{margin}^BQN,2,{module}^FH^FDQA,{escape(qr)}^FS")
    if barcode:
        interp = d(2.5)  # human-readable line below the bars
        bar_h = max(d(5), min(d(bar_mm), h - y - margin - interp))
        module = 2 if (len(barcode) * 11 + 35) * 2 <= w - 2 * margin else 1
        z.append(f"^FO{margin},{max(y, h - bar_h - margin - interp)}^BY{module},3,{bar_h}"
                 f"^BCN,{bar_h},Y,N,N^FH^FD{escape(barcode)}^FS")
    z += [f"^PQ{copies}", "^XZ"]
    return "\n".join(z)


def image_label(img: Image.Image, copies=1) -> str:
    """1-bit image (white = 1) as a single ^GFA graphic filling the label."""
    w, h = img.size
    row = (w + 7) // 8
    data = ImageOps.invert(img.convert("L")).convert("1").tobytes()  # ZPL: 1 = black
    return (f"^XA^CI28^PW{w}^LL{h}^LH0,0^FO0,0^GFA,{row * h},{row * h},{row},"
            f"{data.hex().upper()}^FS^PQ{check_copies(copies)}^XZ")


def apply_print_settings(zpl: str, darkness: int, speed: int) -> str:
    """Insert darkness (^MD, relative to the printer setting) and speed (^PR) into a label format."""
    if not zpl.startswith("^XA") or "^MD" in zpl:
        return zpl
    prefix = "^XA"
    if darkness:
        prefix += f"^MD{darkness}"
    if speed:
        prefix += f"^PR{speed},{speed}"
    return prefix + zpl[3:]


CONFIG_MAP = {  # whitelist: UI value -> ZPL command
    "media": {"gap": "^MNY", "continuous": "^MNN", "mark": "^MNM"},
    "method": {"direct": "^MTD", "transfer": "^MTT"},
    "mode": {"tear": "^MMT", "peel": "^MMP"},
}


def config_commands(d: dict) -> str:
    """Media tracking / print method / print mode, optionally saved to the printer's flash."""
    cmds = ""
    for key, table in CONFIG_MAP.items():
        if d.get(key) not in (None, ""):
            if d[key] not in table:
                raise ValueError(f"invalid {key}")
            cmds += table[d[key]]
    if not cmds:
        raise ValueError("nothing to change")
    return f"^XA{cmds}^XZ" + ("^XA^JUS^XZ" if d.get("save") else "")


def network_commands(d: dict) -> str:
    """SGD commands for the printer's wired network settings, then save and restart.

    Every value is validated, so nothing user-supplied reaches the printer verbatim."""
    protocol = d.get("protocol")
    if protocol == "dhcp":
        pairs = [("internal_wired.ip.protocol", "dhcp")]
    elif protocol == "static":
        ip = ipaddress.IPv4Address(str(d.get("ip", "")).strip())
        mask = ipaddress.IPv4Address(str(d.get("netmask", "")).strip())
        gateway = ipaddress.IPv4Address(str(d.get("gateway", "")).strip())
        net = ipaddress.IPv4Network(f"{ip}/{mask}", strict=False)  # raises on an invalid mask
        if not ip.is_private or ip in (net.network_address, net.broadcast_address):
            raise ValueError("the IP must be a private host address")
        if gateway not in net or gateway == ip:
            raise ValueError("the gateway must be in the same network")
        pairs = [("internal_wired.ip.protocol", "permanent"), ("internal_wired.ip.addr", str(ip)),
                 ("internal_wired.ip.netmask", str(mask)), ("internal_wired.ip.gateway", str(gateway))]
    else:
        raise ValueError("protocol must be 'dhcp' or 'static'")
    out = "".join(f'! U1 setvar "{k}" "{v}"\r\n' for k, v in pairs) + "^XA^JUS^XZ"
    return out + ("~JR" if d.get("apply", True) else "")

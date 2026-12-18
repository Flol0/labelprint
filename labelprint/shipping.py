"""Shipping labels: uploads (PDF/PNG/JPG), shop profiles with keyword detection, rendering to 1-bit."""
import io
import json
import os
import re
import secrets
import subprocess
import tempfile
import threading

import fitz  # PyMuPDF
from PIL import Image, ImageFile, ImageOps

try:                                                             # iPhone photos are HEIC/HEIF
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:                                              # optional for development installs
    pass

# Files handed over from phones (e.g. via a link) sometimes lose the last byte or two - usually only the JPEG/PNG end
# marker. Read what is there instead of failing.
ImageFile.LOAD_TRUNCATED_IMAGES = True

from . import config

UPLOAD_DIR = os.environ.get("UPLOAD_DIR", os.path.join(tempfile.gettempdir(), "labelprint-uploads"))
MAX_UPLOAD = 20 * 1024 * 1024
MAX_UPLOADS = 50
THRESHOLD = int(os.environ.get("THRESHOLD", "170"))
OCR_LANG = os.environ.get("OCR_LANG", "eng+deu")
NAME_RE = re.compile(r"[\w .\-]{1,40}")

_lock = threading.Lock()


# ------------------------------------------------------------------------------------------ profiles
def load_profiles() -> dict:
    try:
        with open(config.PROFILE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _write_profiles(profiles: dict) -> None:
    os.makedirs(config.DATA_DIR, exist_ok=True)
    tmp = config.PROFILE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(profiles, f, ensure_ascii=False, indent=2)
    os.replace(tmp, config.PROFILE_FILE)


def clean_profile(name: str, p: dict) -> tuple[str, dict]:
    name = str(name).strip()
    if not NAME_RE.fullmatch(name):
        raise ValueError("invalid profile name (letters, digits, space . - _; max. 40)")
    crop = [float(v) for v in p.get("crop", [0, 0, 1, 1])]
    if len(crop) != 4 or not (0 <= crop[0] < crop[2] <= 1 and 0 <= crop[1] < crop[3] <= 1):
        raise ValueError("crop must be [x0, y0, x1, y1] as fractions of the page (0-1)")
    rotate = int(p.get("rotate", 0))
    if rotate not in (0, 90, 180, 270):
        raise ValueError("rotate must be 0, 90, 180 or 270")
    keywords = [str(k).strip().lower() for k in p.get("keywords", []) if str(k).strip()][:20]
    return name, {"keywords": keywords, "crop": crop, "rotate": rotate, "page": max(0, int(p.get("page", 0)))}


def save_profile(name: str, p: dict, rename_from: str | None = None) -> dict:
    name, entry = clean_profile(name, p)
    with _lock:
        profiles = load_profiles()
        if rename_from and rename_from != name:
            profiles.pop(rename_from, None)
        profiles[name] = entry
        _write_profiles(profiles)
    return entry


def delete_profile(name: str) -> bool:
    with _lock:
        profiles = load_profiles()
        if profiles.pop(name, None) is None:
            return False
        _write_profiles(profiles)
    return True


def import_profiles(data: dict) -> int:
    """Merge profiles from an export file (same format as profiles.json); existing names are replaced."""
    if not isinstance(data, dict) or len(data) > 200:
        raise ValueError("not a profile export")
    cleaned = dict(clean_profile(name, p) for name, p in data.items())
    with _lock:
        profiles = load_profiles()
        profiles.update(cleaned)
        _write_profiles(profiles)
    return len(cleaned)


# ------------------------------------------------------------------------------------------- uploads
def _path(uid: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{16}", str(uid)):
        raise ValueError("invalid upload id")
    return os.path.join(UPLOAD_DIR, uid)


def _is_image(data: bytes) -> bool:
    try:
        Image.open(io.BytesIO(data)).verify()
        return True
    except Exception:
        return False


def unwrap_webarchive(data: bytes) -> bytes:
    """Safari web archives (iOS share sheet: Options › Web Archive) contain the loaded file - e.g. the original PDF
    of a PDF shown in Safari. Return that file; anything else is returned unchanged."""
    if not data.startswith(b"bplist00"):
        return data
    import plistlib
    try:
        archive = plistlib.loads(data)
    except Exception:
        return data
    if not isinstance(archive, dict):
        return data
    resources = [archive.get("WebMainResource") or {}] + list(archive.get("WebSubresources") or [])
    for res in resources:
        body = res.get("WebResourceData") if isinstance(res, dict) else None
        if isinstance(body, bytes) and (body.startswith(b"%PDF") or _is_image(body)):
            return body
    raise ValueError("the web archive contains no PDF or image")


def store_upload(data: bytes) -> str:
    if len(data) > MAX_UPLOAD:
        raise ValueError("file too large (max. 20 MB)")
    data = unwrap_webarchive(data)
    if not (data.startswith(b"%PDF") or _is_image(data)):
        raise ValueError("unsupported file: use a PDF or an image (PNG, JPG, HEIC)")
    os.makedirs(UPLOAD_DIR, mode=0o700, exist_ok=True)
    with _lock:
        files = sorted((os.path.join(UPLOAD_DIR, f) for f in os.listdir(UPLOAD_DIR)), key=os.path.getmtime)
        for old in files[: max(0, len(files) - MAX_UPLOADS + 1)]:
            os.remove(old)
        uid = secrets.token_hex(8)
        with open(_path(uid), "wb") as f:
            f.write(data)
    return uid


def read_upload(uid: str) -> bytes:
    try:
        with open(_path(uid), "rb") as f:
            return f.read()
    except FileNotFoundError:
        raise ValueError("upload not found (it may have expired) - please upload the file again")


def load_upload(uid: str) -> "Source":
    try:
        with open(_path(uid), "rb") as f:
            return Source(f.read())
    except FileNotFoundError:
        raise ValueError("upload not found (it may have expired) - please upload the file again")


# -------------------------------------------------------------------------------------------- source
class Source:
    """A PDF or an image, with page rendering, text extraction and cropping."""

    def __init__(self, data: bytes):
        self.is_pdf = data.startswith(b"%PDF")
        if self.is_pdf:
            self.doc = fitz.open(stream=data, filetype="pdf")
            if self.doc.page_count == 0:
                raise ValueError("the PDF has no pages")
            self.pages = self.doc.page_count
        else:
            self.img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
            self.pages = 1

    def page(self, page: int) -> int:
        return min(max(0, int(page)), self.pages - 1)

    def page_size(self, page=0) -> tuple[float, float]:
        if self.is_pdf:
            r = self.doc[page].rect
            return r.width, r.height
        return self.img.size

    def text(self, page=0) -> str:
        if not self.is_pdf:
            return ocr(self.img)
        text = self.doc[page].get_text()
        if len(text.strip()) < 10:                               # a scan, photo or screenshot saved as PDF
            text = ocr(self.page_image(page, 2000))
        return text

    def page_image(self, page=0, max_side=1100) -> Image.Image:
        if self.is_pdf:
            r = self.doc[page].rect
            z = max_side / max(r.width, r.height)
            pix = self.doc[page].get_pixmap(matrix=fitz.Matrix(z, z), alpha=False)
            return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        im = self.img.copy()
        im.thumbnail((max_side, max_side))
        return im

    def crop_image(self, page, crop, target_w, target_h, rotate) -> Image.Image:
        """The cropped region, rotated and rendered at the size that fits (target_w, target_h).

        PDFs are rendered directly at the final scale (no resampling), which keeps barcodes sharp."""
        x0, y0, x1, y1 = crop
        if self.is_pdf:
            pg = self.doc[page]
            r = pg.rect
            clip = fitz.Rect(r.x0 + x0 * r.width, r.y0 + y0 * r.height, r.x0 + x1 * r.width, r.y0 + y1 * r.height)
            cw, ch = (clip.height, clip.width) if rotate in (90, 270) else (clip.width, clip.height)
            z = min(target_w / cw, target_h / ch)
            pix = pg.get_pixmap(matrix=fitz.Matrix(z, z).prerotate(rotate), clip=clip, alpha=False)
            return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        w, h = self.img.size
        im = self.img.crop((round(x0 * w), round(y0 * h), round(x1 * w), round(y1 * h)))
        if rotate:
            im = im.rotate(-rotate, expand=True)  # PIL rotates counter-clockwise
        z = min(target_w / im.width, target_h / im.height)
        return im.resize((max(1, round(im.width * z)), max(1, round(im.height * z))), Image.LANCZOS)


def ocr(img: Image.Image) -> str:
    try:
        buf = io.BytesIO()
        img.save(buf, "PNG")
        r = subprocess.run(["tesseract", "stdin", "stdout", "-l", OCR_LANG],
                           input=buf.getvalue(), capture_output=True, timeout=60)
        return r.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return ""


# ----------------------------------------------------------------------------------------- detection
def detect_profile(src: Source, profiles: dict | None = None) -> str | None:
    """Name of the profile with the most keyword hits on its page, or None."""
    profiles = load_profiles() if profiles is None else profiles
    texts: dict[int, str] = {}
    best, best_score = None, 0
    for name, p in profiles.items():
        page = src.page(p.get("page", 0))
        if page not in texts:
            texts[page] = src.text(page).lower()
        score = sum(1 for k in p.get("keywords", []) if k in texts[page])
        if score > best_score:
            best, best_score = name, score
    return best


def auto_crop(src: Source, page=0, pad=0.01) -> list:
    """Bounding box of the non-white content, as page fractions."""
    im = ImageOps.invert(src.page_image(page, 800).convert("L")).point(lambda v: 255 if v > 40 else 0)
    bbox = im.getbbox()
    if not bbox:
        return [0, 0, 1, 1]
    w, h = im.size
    return [max(0, bbox[0] / w - pad), max(0, bbox[1] / h - pad), min(1, bbox[2] / w + pad), min(1, bbox[3] / h + pad)]


# ----------------------------------------------------------------------------------------- rendering
def render(src: Source, w: int, h: int, page=0, crop=None, rotate=0, profile: str | None = None) -> Image.Image:
    """1-bit image of exactly w x h dots (white padded, content centred)."""
    return render_with_params(src, w, h, page, crop, rotate, profile)[0]


def render_with_params(src: Source, w: int, h: int, page=0, crop=None, rotate=0, profile: str | None = None):
    """Like render(), plus the parameters actually used (resolved profile, automatic crop and rotation)."""
    page = src.page(page)
    if profile:
        p = load_profiles().get(profile)
        if not p:
            raise ValueError(f"unknown profile {profile!r}")
        crop, rotate, page = p["crop"], p["rotate"], src.page(p.get("page", 0))
    if crop is None:
        crop = auto_crop(src, page)
        if rotate == 0:  # turn the content if its orientation does not match the label
            pw, ph = src.page_size(page)
            content_landscape = (crop[2] - crop[0]) * pw > (crop[3] - crop[1]) * ph
            if content_landscape != (w > h):
                rotate = 90
    im = src.crop_image(page, crop, w - 2, h - 2, rotate).convert("L")
    im = im.point(lambda v: 255 if v > THRESHOLD else 0).convert("1", dither=Image.NONE)
    canvas = Image.new("1", (w, h), 1)
    canvas.paste(im, ((w - im.width) // 2, (h - im.height) // 2))
    return canvas, {"page": page, "crop": [round(v, 4) for v in crop], "rotate": rotate, "profile": profile}


def png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=img.mode == "1")
    return buf.getvalue()

import pytest
from conftest import make_pdf

from labelprint import shipping


def test_profiles_roundtrip_detection_and_rename():
    shipping.save_profile("DHL", {"crop": [0, 0, .5, .3], "keywords": ["DHL Paket"]})
    src = shipping.load_upload(shipping.store_upload(make_pdf()))
    assert shipping.detect_profile(src) == "DHL"
    assert shipping.detect_profile(shipping.load_upload(shipping.store_upload(make_pdf("Amazon")))) is None
    shipping.save_profile("DHL Paket", {"crop": [0, 0, .5, .3], "keywords": ["dhl"]}, rename_from="DHL")
    assert list(shipping.load_profiles()) == ["DHL Paket"]
    assert shipping.delete_profile("DHL Paket") and not shipping.delete_profile("DHL Paket")


def test_import_profiles():
    n = shipping.import_profiles({"Böttcher": {"crop": [0, 0, 1, .5], "keywords": ["boettcher"]},
                                  "DPD": {"crop": [.1, .1, .9, .9], "rotate": 90}})
    assert n == 2 and set(shipping.load_profiles()) == {"Böttcher", "DPD"}
    for bad in ([], {"../x": {}}, {"ok": {"crop": [.5, 0, .2, 1]}}, {"ok": {"rotate": 45}}):
        with pytest.raises((ValueError, TypeError, AttributeError)):
            shipping.import_profiles(bad)


def test_render_size_centre_and_auto_rotation():
    src = shipping.load_upload(shipping.store_upload(make_pdf()))
    img = shipping.render(src, 799, 1199, crop=[0, 0, .5, .3])
    assert img.size == (799, 1199) and img.mode == "1"
    # auto-crop of a landscape page onto a landscape label must not rotate it
    land = shipping.load_upload(shipping.store_upload(make_pdf(landscape=True)))
    assert shipping.render(land, 406, 203).size == (406, 203)


def test_rejects_bad_uploads():
    with pytest.raises(ValueError):
        shipping.store_upload(b"hello")
    with pytest.raises(ValueError):
        shipping.store_upload(b"%PDF" + b"x" * (shipping.MAX_UPLOAD + 1))
    with pytest.raises(ValueError):
        shipping.load_upload("../../etc/passwd")
    with pytest.raises(ValueError):
        shipping.load_upload("0123456789abcdef")  # unknown id


def test_truncated_image_is_tolerated():
    import io

    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (600, 900), "white").save(buf, "JPEG")
    data = buf.getvalue()[:-1]                       # the last byte got lost on the way
    src = shipping.load_upload(shipping.store_upload(data))
    assert shipping.render(src, 799, 1199).size == (799, 1199)


def test_pdf_without_text_uses_ocr(monkeypatch):
    """A photo saved as PDF has no text layer; detection then reads the page image."""
    import fitz
    import io

    from PIL import Image
    img = Image.new("RGB", (400, 300), "white")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    doc = fitz.open()
    page = doc.new_page(width=400, height=300)
    page.insert_image(page.rect, stream=buf.getvalue())
    seen = []
    monkeypatch.setattr(shipping, "ocr", lambda im: seen.append(im.size) or "DHL Paket")
    shipping.save_profile("DHL", {"crop": [0, 0, 1, 1], "keywords": ["dhl paket"]})
    src = shipping.load_upload(shipping.store_upload(doc.tobytes()))
    assert shipping.detect_profile(src) == "DHL" and seen


def test_heic_photo():
    """iPhone photos arrive as HEIC when a shortcut passes the original file."""
    import io

    import pillow_heif
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (640, 480), "white").save(buf, "HEIF")
    data = buf.getvalue()
    assert data[4:12] in (b"ftypheic", b"ftypmif1", b"ftypheix")
    src = shipping.load_upload(shipping.store_upload(data))
    assert shipping.render(src, 799, 1199).size == (799, 1199)
    assert pillow_heif  # imported for the HEIF encoder


def test_safari_web_archive_with_pdf():
    """iOS Safari can share a PDF view as a web archive; the original PDF is inside."""
    import plistlib
    from conftest import make_pdf
    pdf = make_pdf("DHL Paket web archive")
    archive = plistlib.dumps({"WebMainResource": {"WebResourceData": pdf, "WebResourceMIMEType": "application/pdf",
                                                  "WebResourceURL": "https://mail.example.com/a.pdf"}},
                             fmt=plistlib.FMT_BINARY)
    src = shipping.load_upload(shipping.store_upload(archive))
    assert src.is_pdf and "web archive" in src.text(0)
    empty = plistlib.dumps({"WebMainResource": {"WebResourceData": b"<html></html>"}}, fmt=plistlib.FMT_BINARY)
    with pytest.raises(ValueError):
        shipping.store_upload(empty)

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

import re

import pytest
from PIL import Image

from labelprint import zpl


def test_escape():
    assert zpl.escape("a^b~c_d") == "a_5Eb_7Ec_5Fd"
    assert zpl.escape("Ü") == "_C3_9C"


def test_text_label_large_and_small_fit():
    big = zpl.text_label({"title": "Hi", "barcode": "X1", "copies": 3}, 100, 150, 203)
    assert big.startswith("^XA") and big.endswith("^XZ") and "^PQ3" in big and "^PW799" in big
    small = zpl.text_label({"title": "Test", "lines": ["a", "b"], "barcode": "TEST-0001",
                            "qr": "http://printer.local"}, 50.8, 25.4, 203)
    assert "^PW406" in small and "^LL203" in small
    assert all(int(y) < 203 for y in re.findall(r"\^FO\d+,(\d+)", small))


@pytest.mark.parametrize("data", [{}, {"title": "x", "copies": 0}, {"title": "x", "copies": 501}])
def test_text_label_rejects(data):
    with pytest.raises(ValueError):
        zpl.text_label(data, 100, 150, 203)


def test_image_label():
    img = Image.new("1", (799, 1199), 1)
    z = zpl.image_label(img, 2)
    row = (799 + 7) // 8
    assert "^PW799^LL1199" in z and f"^GFA,{row * 1199},{row * 1199},{row}," in z and "^PQ2" in z


def test_print_settings_are_inserted_once():
    assert zpl.apply_print_settings("^XA^FDx^XZ", 0, 0) == "^XA^FDx^XZ"
    assert zpl.apply_print_settings("^XA^FDx^XZ", 15, 3) == "^XA^MD15^PR3,3^FDx^XZ"
    assert zpl.apply_print_settings("^XA^MD5^XZ", 15, 3) == "^XA^MD5^XZ"
    assert zpl.apply_print_settings("~HS", 15, 3) == "~HS"


def test_config_commands():
    assert zpl.config_commands({"media": "gap", "method": "direct", "mode": "tear", "save": True}) == \
        "^XA^MNY^MTD^MMT^XZ^XA^JUS^XZ"
    for bad in ({}, {"media": "bogus"}, {"method": "^XZ"}):
        with pytest.raises(ValueError):
            zpl.config_commands(bad)


def test_network_commands_validated():
    z = zpl.network_commands({"protocol": "static", "ip": "192.168.1.50", "netmask": "255.255.255.0", "gateway": "192.168.1.1"})
    assert '"internal_wired.ip.protocol" "permanent"' in z and '"internal_wired.ip.addr" "192.168.1.50"' in z
    assert z.endswith("^XA^JUS^XZ~JR")
    assert zpl.network_commands({"protocol": "dhcp", "apply": False}).count("setvar") == 1
    bad = [{"protocol": "static", "ip": "8.8.8.8", "netmask": "255.255.255.0", "gateway": "8.8.8.1"},
           {"protocol": "static", "ip": "192.168.1.50", "netmask": "255.0.255.0", "gateway": "192.168.1.1"},
           {"protocol": "static", "ip": "192.168.1.50", "netmask": "255.255.255.0", "gateway": "192.168.2.1"},
           {"protocol": "static", "ip": "192.168.1.255", "netmask": "255.255.255.0", "gateway": "192.168.1.1"},
           {"protocol": "static", "ip": '192.168.1.5" "x', "netmask": "255.255.255.0", "gateway": "192.168.1.1"},
           {"protocol": "wifi"}]
    for d in bad:
        with pytest.raises(ValueError):
            zpl.network_commands(d)

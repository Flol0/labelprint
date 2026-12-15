import json
import os

import pytest

from labelprint import config


def test_defaults_are_generic():
    cfg = config.settings()
    assert cfg["printer_host"] == "" and cfg["darkness"] == 0 and cfg["speed"] == 0
    assert "100x150" in cfg["label_sizes"] and cfg["ship_size"] == cfg["label_sizes"][0]


def test_parse_size():
    assert config.parse_size(" 50.8 x 25.4 ") == "50.8x25.4"
    assert config.parse_size("100×150") == "100x150"
    for bad in ("abc", "5x5", "200x100", "100"):
        with pytest.raises(ValueError):
            config.parse_size(bad)


def test_label_sizes_and_ship_size():
    config.save_settings({"label_sizes": ["100x150", "50.8x25.4", "100x150"], "ship_size": "100x150"})
    assert config.settings()["label_sizes"] == ["100x150", "50.8x25.4"]
    config.save_settings({"label_sizes": ["50.8x25.4"]})  # removing the shipping size moves it
    assert config.settings()["ship_size"] == "50.8x25.4"
    with pytest.raises(ValueError):
        config.save_settings({"label_sizes": []})


def test_validation():
    for bad in ({"printer_host": "a b;rm"}, {"printer_port": 0}, {"dpi": 123}, {"darkness": 99}, {"speed": 20},
                {"ha_url": "file:///etc/passwd"}, {"ha_entity": "switch.x; rm"}):
        with pytest.raises(ValueError):
            config.save_settings(bad)


def test_token_is_kept_and_hidden():
    config.save_settings({"ha_url": "http://ha.local:8123", "ha_entity": "switch.printer", "ha_token": "SECRET"})
    config.save_settings({"darkness": 5})  # unrelated save keeps the token
    assert config.settings()["ha_token"] == "SECRET"
    pub = config.public_settings()
    assert pub["ha_configured"] and "SECRET" not in json.dumps(pub)
    assert oct(os.stat(config.SETTINGS_FILE).st_mode & 0o777) == "0o600"
    config.save_settings({"ha_token_clear": True})
    assert config.settings()["ha_token"] == ""


def test_old_settings_file_is_migrated():
    os.makedirs(config.DATA_DIR, exist_ok=True)
    with open(config.SETTINGS_FILE, "w") as f:
        json.dump({"printer_host": "192.168.1.9", "label_w_mm": 100.0, "label_h_mm": 150.0, "darkness": 20, "speed": 2}, f)
    cfg = config.settings()
    assert cfg["ship_size"] == "100x150" and cfg["darkness"] == 20 and cfg["printer_host"] == "192.168.1.9"

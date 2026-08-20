from __future__ import annotations

import json

from kaff.config import CONFIG_VERSION, Config


def test_defaults_are_sane():
    cfg = Config()
    assert cfg.version == CONFIG_VERSION
    assert 0.0 < cfg.cursor.active_zone <= 1.0
    assert cfg.gestures.pinch_release > cfg.gestures.pinch_threshold
    assert cfg.hotkeys.pause == "<ctrl>+<alt>+k"


def test_round_trip_through_disk(tmp_path):
    path = tmp_path / "config.json"
    cfg = Config()
    cfg.camera.index = 2
    cfg.gestures.pinch_threshold = 0.33
    cfg.ui.hud = True
    cfg.save(path)

    loaded = Config.load(path)
    assert loaded.camera.index == 2
    assert loaded.gestures.pinch_threshold == 0.33
    assert loaded.ui.hud is True


def test_missing_file_falls_back_to_defaults(tmp_path):
    cfg = Config.load(tmp_path / "nope.json")
    assert cfg.camera.index == 0


def test_corrupt_file_falls_back_to_defaults(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{ this is not json", encoding="utf-8")
    assert Config.load(path).cursor.active_zone == Config().cursor.active_zone


def test_unknown_keys_are_ignored(tmp_path):
    path = tmp_path / "config.json"
    data = Config().to_dict()
    data["from_the_future"] = {"x": 1}
    data["gestures"]["unknown_threshold"] = 5
    path.write_text(json.dumps(data), encoding="utf-8")

    cfg = Config.load(path)
    assert not hasattr(cfg, "from_the_future")
    assert not hasattr(cfg.gestures, "unknown_threshold")


def test_out_of_range_values_are_clamped():
    data = Config().to_dict()
    data["cursor"]["active_zone"] = 99.0
    data["cursor"]["speed"] = -5.0
    data["gestures"]["double_click_ms"] = 100000
    data["tracking"]["detection_confidence"] = 2.0

    cfg = Config.from_dict(data)
    assert cfg.cursor.active_zone == 1.0
    assert cfg.cursor.speed == 0.2
    assert cfg.gestures.double_click_ms == 900
    assert cfg.tracking.detection_confidence == 0.95


def test_release_threshold_is_kept_above_pinch_threshold():
    data = Config().to_dict()
    data["gestures"]["pinch_threshold"] = 0.7
    data["gestures"]["pinch_release"] = 0.2  # nonsensical: would chatter
    cfg = Config.from_dict(data)
    assert cfg.gestures.pinch_release > cfg.gestures.pinch_threshold


def test_invalid_enums_fall_back():
    data = Config().to_dict()
    data["cursor"]["screen"] = "hologram"
    data["smoothing"]["filter"] = "kalman"
    data["tracking"]["hand_preference"] = "third"
    cfg = Config.from_dict(data)
    assert cfg.cursor.screen == "primary"
    assert cfg.smoothing.filter == "one_euro"
    assert cfg.tracking.hand_preference == "auto"


def test_copy_is_independent():
    cfg = Config()
    clone = cfg.copy()
    clone.gestures.pinch_threshold = 0.9
    assert cfg.gestures.pinch_threshold != 0.9


def test_save_is_atomic_and_leaves_no_temp_file(tmp_path):
    path = tmp_path / "config.json"
    Config().save(path)
    assert path.exists()
    assert not (tmp_path / "config.json.tmp").exists()
    json.loads(path.read_text(encoding="utf-8"))

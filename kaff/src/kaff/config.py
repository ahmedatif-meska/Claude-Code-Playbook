"""Configuration: typed schema, defaults, validation, JSON persistence.

Stored at %APPDATA%\\Kaff\\config.json. Every gesture threshold lives here so it
can be tuned per user - hand size, camera distance and lighting vary too much
for hardcoded values to feel right for everyone.
"""
from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field, fields, is_dataclass
from pathlib import Path
from typing import Any

from .paths import config_file

log = logging.getLogger(__name__)

CONFIG_VERSION = 1


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


@dataclass
class CameraConfig:
    index: int = 0
    width: int = 640
    height: int = 480
    fps: int = 30
    mirror: bool = True  # selfie view: moving right moves the cursor right

    def validate(self) -> None:
        self.index = max(0, int(self.index))
        self.width = int(_clamp(self.width, 160, 3840))
        self.height = int(_clamp(self.height, 120, 2160))
        self.fps = int(_clamp(self.fps, 5, 120))
        self.mirror = bool(self.mirror)


@dataclass
class TrackingConfig:
    detection_confidence: float = 0.5
    presence_confidence: float = 0.5
    tracking_confidence: float = 0.5
    # Frames are downscaled before inference to keep CPU load low.
    process_width: int = 384
    hand_preference: str = "auto"  # auto | left | right
    paused_fps: int = 5  # detection rate while paused (to catch the resume palm)

    def validate(self) -> None:
        self.detection_confidence = _clamp(float(self.detection_confidence), 0.1, 0.95)
        self.presence_confidence = _clamp(float(self.presence_confidence), 0.1, 0.95)
        self.tracking_confidence = _clamp(float(self.tracking_confidence), 0.1, 0.95)
        self.process_width = int(_clamp(self.process_width, 192, 1280))
        if self.hand_preference not in ("auto", "left", "right"):
            self.hand_preference = "auto"
        self.paused_fps = int(_clamp(self.paused_fps, 1, 30))


@dataclass
class CursorConfig:
    # The inner "active_zone" fraction of the frame maps to the whole screen, so
    # the user never has to reach the very edge of the camera's view.
    active_zone: float = 0.8
    speed: float = 1.0
    screen: str = "primary"  # primary | all (all = full virtual desktop)
    dead_zone: float = 0.0015  # ignore sub-pixel jitter (normalised units)
    freeze_on_click_ms: int = 120  # hold the cursor still around a click

    def validate(self) -> None:
        self.active_zone = _clamp(float(self.active_zone), 0.3, 1.0)
        self.speed = _clamp(float(self.speed), 0.2, 3.0)
        if self.screen not in ("primary", "all"):
            self.screen = "primary"
        self.dead_zone = _clamp(float(self.dead_zone), 0.0, 0.05)
        self.freeze_on_click_ms = int(_clamp(self.freeze_on_click_ms, 0, 600))


@dataclass
class SmoothingConfig:
    filter: str = "one_euro"  # one_euro | ema | none
    ema_alpha: float = 0.35
    min_cutoff: float = 1.2
    beta: float = 0.02
    d_cutoff: float = 1.0

    def validate(self) -> None:
        if self.filter not in ("one_euro", "ema", "none"):
            self.filter = "one_euro"
        self.ema_alpha = _clamp(float(self.ema_alpha), 0.02, 1.0)
        self.min_cutoff = _clamp(float(self.min_cutoff), 0.05, 10.0)
        self.beta = _clamp(float(self.beta), 0.0, 1.0)
        self.d_cutoff = _clamp(float(self.d_cutoff), 0.1, 10.0)


@dataclass
class GestureConfig:
    # Thresholds are ratios of hand size (wrist -> middle-finger MCP), not raw
    # pixels, so they hold at different distances from the camera.
    # Measured against real MediaPipe output: a relaxed open hand can sit near
    # 0.40, so the trigger stays well below that to avoid false clicks.
    pinch_threshold: float = 0.35
    pinch_release: float = 0.55  # hysteresis, must be > pinch_threshold
    right_pinch_threshold: float = 0.35
    right_pinch_release: float = 0.55
    double_click_ms: int = 400
    drag_hold_ms: int = 200
    scroll_speed: float = 14.0
    scroll_dead_zone: float = 0.004
    palm_hold_ms: int = 1000
    palm_spread: float = 0.22  # mean fingertip gap / hand size for "open palm"
    min_confidence: float = 0.6  # hand must be this confident before any gesture

    enable_left_click: bool = True
    enable_right_click: bool = True
    enable_double_click: bool = True
    enable_drag: bool = True
    enable_scroll: bool = True
    enable_palm_pause: bool = True

    def validate(self) -> None:
        self.pinch_threshold = _clamp(float(self.pinch_threshold), 0.1, 1.2)
        self.pinch_release = _clamp(float(self.pinch_release), self.pinch_threshold + 0.02, 1.6)
        self.right_pinch_threshold = _clamp(float(self.right_pinch_threshold), 0.1, 1.2)
        self.right_pinch_release = _clamp(
            float(self.right_pinch_release), self.right_pinch_threshold + 0.02, 1.6
        )
        self.double_click_ms = int(_clamp(self.double_click_ms, 120, 900))
        self.drag_hold_ms = int(_clamp(self.drag_hold_ms, 80, 1200))
        self.scroll_speed = _clamp(float(self.scroll_speed), 1.0, 60.0)
        self.scroll_dead_zone = _clamp(float(self.scroll_dead_zone), 0.0, 0.05)
        self.palm_hold_ms = int(_clamp(self.palm_hold_ms, 300, 4000))
        self.palm_spread = _clamp(float(self.palm_spread), 0.05, 1.0)
        self.min_confidence = _clamp(float(self.min_confidence), 0.1, 0.99)


@dataclass
class HotkeyConfig:
    pause: str = "<ctrl>+<alt>+k"

    def validate(self) -> None:
        if not isinstance(self.pause, str) or not self.pause.strip():
            self.pause = "<ctrl>+<alt>+k"


@dataclass
class UIConfig:
    hud: bool = False
    click_sound: bool = False
    autostart: bool = False
    first_run: bool = True
    start_paused: bool = False

    def validate(self) -> None:
        for name in ("hud", "click_sound", "autostart", "first_run", "start_paused"):
            setattr(self, name, bool(getattr(self, name)))


@dataclass
class Config:
    version: int = CONFIG_VERSION
    camera: CameraConfig = field(default_factory=CameraConfig)
    tracking: TrackingConfig = field(default_factory=TrackingConfig)
    cursor: CursorConfig = field(default_factory=CursorConfig)
    smoothing: SmoothingConfig = field(default_factory=SmoothingConfig)
    gestures: GestureConfig = field(default_factory=GestureConfig)
    hotkeys: HotkeyConfig = field(default_factory=HotkeyConfig)
    ui: UIConfig = field(default_factory=UIConfig)

    # -- (de)serialisation -------------------------------------------------

    def validate(self) -> "Config":
        self.version = CONFIG_VERSION
        for f in fields(self):
            value = getattr(self, f.name)
            if is_dataclass(value):
                value.validate()
        return self

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "Config":
        cfg = cls()
        if not isinstance(data, dict):
            return cfg.validate()
        for f in fields(cls):
            if f.name not in data:
                continue
            incoming = data[f.name]
            current = getattr(cfg, f.name)
            if is_dataclass(current) and isinstance(incoming, dict):
                known = {sf.name for sf in fields(current)}
                for key, val in incoming.items():
                    if key in known:
                        try:
                            setattr(current, key, val)
                        except Exception:  # pragma: no cover - defensive
                            log.warning("ignoring bad config value %s.%s", f.name, key)
            elif not is_dataclass(current) and isinstance(incoming, type(current)):
                setattr(cfg, f.name, incoming)
        return cfg.validate()

    def copy(self) -> "Config":
        return Config.from_dict(self.to_dict())

    # -- persistence -------------------------------------------------------

    @classmethod
    def load(cls, path: Path | None = None) -> "Config":
        path = path or config_file()
        try:
            with open(path, "r", encoding="utf-8") as fh:
                return cls.from_dict(json.load(fh))
        except FileNotFoundError:
            log.info("no config file yet, using defaults")
        except (json.JSONDecodeError, OSError) as exc:
            log.warning("config unreadable (%s), falling back to defaults", exc)
        return cls().validate()

    def save(self, path: Path | None = None) -> None:
        path = path or config_file()
        self.validate()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.to_dict(), fh, indent=2)
        tmp.replace(path)
        log.info("config saved to %s", path)

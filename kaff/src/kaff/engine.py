"""The capture -> track -> recognise -> control loop, on its own thread.

Deliberately free of Qt: main.py runs this behind the tray UI, but the same
engine backs the headless CLI mode (``kaff --cli``) used during development.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

import cv2

from .capture import Camera, CameraError
from .config import Config
from .controller import MouseController
from .gestures import EventKind, GestureRecognizer, State
from .landmarks import INDEX_TIP, MIDDLE_TIP, THUMB_TIP, HandFrame
from .smoothing import make_filter
from .tracker import HandTracker, TrackerError

log = logging.getLogger(__name__)

RECONNECT_DELAY_S = 2.0
MAX_READ_FAILURES = 15


@dataclass
class Status:
    running: bool = False
    paused: bool = False
    hand_detected: bool = False
    gesture: str = "none"
    fps: float = 0.0
    error: str | None = None
    camera_index: int = 0


@dataclass
class Metrics:
    """Per-frame diagnostics for the HUD and the calibration wizard."""

    hand: HandFrame | None = None
    pinch_ratio: float = 0.0
    right_pinch_ratio: float = 0.0
    spread: float = 0.0
    score: float = 0.0
    gesture: str = "none"
    extended: dict[int, bool] = field(default_factory=dict)


class KaffEngine:
    def __init__(
        self,
        config: Config,
        on_status: Callable[[Status], None] | None = None,
        on_metrics: Callable[[Metrics], None] | None = None,
        on_frame: Callable[[object], None] | None = None,
    ) -> None:
        self._cfg = config
        self._cfg_lock = threading.Lock()
        self._pending_cfg: Config | None = None

        self.on_status = on_status
        self.on_metrics = on_metrics
        self.on_frame = on_frame

        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._paused = threading.Event()
        self._locked = threading.Event()   # observe only: never touch the mouse
        self._detail = threading.Event()   # emit per-frame metrics
        self._preview = threading.Event()  # emit preview frames

        self.controller = MouseController(config.cursor, config.ui)
        self.recognizer = GestureRecognizer(config.gestures, config.cursor)
        self._filter = make_filter(config.smoothing)
        self._status = Status(paused=config.ui.start_paused, camera_index=config.camera.index)

    # -- lifecycle ---------------------------------------------------------

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        if self._cfg.ui.start_paused:
            self._paused.set()
        self._thread = threading.Thread(target=self._run, name="kaff-engine", daemon=True)
        self._thread.start()
        log.info("engine started (paused=%s)", self.is_paused)

    def stop(self, timeout: float = 3.0) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=timeout)
            self._thread = None
        self.controller.release_all()
        log.info("engine stopped")

    # -- control -----------------------------------------------------------

    @property
    def is_paused(self) -> bool:
        return self._paused.is_set()

    @property
    def status(self) -> Status:
        return self._status

    def pause(self) -> None:
        if not self._paused.is_set():
            self._paused.set()
            # Never leave a button held when handing control back to the user.
            self.controller.release_all()
            self.recognizer.on_tracking_lost()
            self._filter.reset()
            self._emit_status(paused=True, gesture="paused")
            log.info("paused")

    def resume(self) -> None:
        if self._paused.is_set():
            self._paused.clear()
            self._filter.reset()
            self._emit_status(paused=False, gesture="idle")
            log.info("resumed")

    def toggle_pause(self) -> None:
        self.resume() if self.is_paused else self.pause()

    def set_locked(self, locked: bool) -> None:
        """Observe-only mode used while the calibration wizard is open.

        Tracking keeps running at full frame rate so the preview stays smooth,
        but no gesture can reach the OS cursor - including the palm gesture
        that would otherwise resume tracking mid-calibration.
        """
        if locked:
            self._locked.set()
            self.controller.release_all()
            self.recognizer.on_tracking_lost()
        else:
            self._locked.clear()
            self._filter.reset()
        log.info("gesture lock %s", "engaged" if locked else "released")

    @property
    def is_locked(self) -> bool:
        return self._locked.is_set()

    def set_detail_enabled(self, enabled: bool) -> None:
        self._detail.set() if enabled else self._detail.clear()

    def set_preview_enabled(self, enabled: bool) -> None:
        self._preview.set() if enabled else self._preview.clear()
        if enabled:
            self._detail.set()

    def update_config(self, cfg: Config) -> None:
        """Hand new settings to the loop; picked up on the next iteration."""
        with self._cfg_lock:
            self._pending_cfg = cfg.copy()

    # -- the loop ----------------------------------------------------------

    def _run(self) -> None:
        camera: Camera | None = None
        tracker: HandTracker | None = None
        read_failures = 0
        fps_ema = 0.0
        last_frame_t = time.perf_counter()
        last_status_push = 0.0

        while not self._stop.is_set():
            restart = self._consume_config()

            if restart and (camera or tracker):
                camera, tracker = self._teardown(camera, tracker)

            if camera is None or tracker is None:
                try:
                    camera, tracker = self._setup()
                except (CameraError, TrackerError) as exc:
                    self._emit_status(error=str(exc), gesture="error", hand_detected=False)
                    log.warning("startup failed: %s", exc)
                    self._teardown(camera, tracker)
                    camera = tracker = None
                    if self._stop.wait(RECONNECT_DELAY_S):
                        break
                    continue

            frame = camera.read()
            if frame is None:
                read_failures += 1
                if read_failures >= MAX_READ_FAILURES:
                    log.warning("camera stopped delivering frames - reconnecting")
                    self._on_tracking_lost()
                    self._emit_status(error="camera disconnected", gesture="error")
                    camera, tracker = self._teardown(camera, tracker)
                    read_failures = 0
                    if self._stop.wait(RECONNECT_DELAY_S):
                        break
                continue
            read_failures = 0

            cfg = self._cfg
            if cfg.camera.mirror:
                frame = cv2.flip(frame, 1)

            now = time.perf_counter()
            t_ms = now * 1000.0
            try:
                hand = tracker.process(frame, int(t_ms))
            except Exception:
                log.exception("inference failed")
                hand = None

            paused = self._paused.is_set()
            if self._locked.is_set():
                events = []
            elif paused:
                events = self.recognizer.update_paused(hand, t_ms)
            else:
                events = self.recognizer.update(hand, t_ms)

            for event in events:
                if event.kind is EventKind.PAUSE_TOGGLE:
                    self.toggle_pause()
                    paused = self._paused.is_set()
                    continue
                if paused:
                    continue
                if event.kind is EventKind.MOVE:
                    x, y = self._filter.filter(event.value[0], event.value[1], now)
                    self.controller.move_normalized(x, y)
                else:
                    self.controller.handle(event)

            if hand is None:
                self._filter.reset()

            self._emit_detail(hand, frame)

            dt = now - last_frame_t
            last_frame_t = now
            if dt > 0:
                fps_ema = (1.0 / dt) if fps_ema == 0.0 else fps_ema * 0.9 + (1.0 / dt) * 0.1

            if now - last_status_push > 0.4:
                last_status_push = now
                self._emit_status(
                    hand_detected=hand is not None,
                    gesture="paused" if paused else self.recognizer.state.value,
                    fps=round(fps_ema, 1),
                    error=None,
                )

            if paused and not self._locked.is_set():
                # Near-idle while paused: just enough frames to spot an open palm.
                time.sleep(max(0.0, (1.0 / max(1, cfg.tracking.paused_fps)) - (time.perf_counter() - now)))

        self._on_tracking_lost()
        self._teardown(camera, tracker)
        self._emit_status(running=False, gesture="stopped", hand_detected=False)

    # -- helpers -----------------------------------------------------------

    def _setup(self) -> tuple[Camera, HandTracker]:
        cfg = self._cfg
        camera = Camera(cfg.camera.index, cfg.camera.width, cfg.camera.height, cfg.camera.fps)
        camera.open()
        tracker = HandTracker(cfg.tracking, mirrored=cfg.camera.mirror)
        tracker.open()
        self._emit_status(running=True, error=None, camera_index=cfg.camera.index,
                          gesture="paused" if self.is_paused else "idle")
        return camera, tracker

    def _teardown(self, camera, tracker) -> tuple[None, None]:
        if tracker is not None:
            tracker.close()
        if camera is not None:
            camera.release()
        return None, None

    def _consume_config(self) -> bool:
        """Apply pending settings. Returns True if the camera must restart."""
        with self._cfg_lock:
            new = self._pending_cfg
            self._pending_cfg = None
        if new is None:
            return False
        old = self._cfg
        self._cfg = new
        self.controller.apply_config(new.cursor, new.ui)
        self.recognizer.apply_config(new.gestures, new.cursor)
        if old.smoothing != new.smoothing:
            self._filter = make_filter(new.smoothing)
        log.info("configuration reloaded")
        return (
            old.camera != new.camera
            or old.tracking.hand_preference != new.tracking.hand_preference
            or old.tracking.detection_confidence != new.tracking.detection_confidence
            or old.tracking.tracking_confidence != new.tracking.tracking_confidence
            or old.tracking.presence_confidence != new.tracking.presence_confidence
        )

    def _on_tracking_lost(self) -> None:
        for event in self.recognizer.on_tracking_lost():
            self.controller.handle(event)
        self.controller.release_all()

    def _emit_detail(self, hand: HandFrame | None, frame) -> None:
        if not self._detail.is_set() or self.on_metrics is None:
            pass
        else:
            gesture = "calibrating" if self._locked.is_set() else self.recognizer.state.value
            metrics = Metrics(gesture=gesture)
            if hand is not None:
                metrics.hand = hand
                metrics.pinch_ratio = hand.ratio(THUMB_TIP, INDEX_TIP)
                metrics.right_pinch_ratio = hand.ratio(THUMB_TIP, MIDDLE_TIP)
                metrics.spread = hand.spread()
                metrics.score = hand.score
                metrics.extended = hand.extended_fingers()
            self._safe(self.on_metrics, metrics)

        if self._preview.is_set() and self.on_frame is not None:
            self._safe(self.on_frame, frame)

    def _emit_status(self, **changes) -> None:
        status = self._status
        for key, value in changes.items():
            setattr(status, key, value)
        status.paused = self._paused.is_set()
        status.running = changes.get("running", status.running)
        if self.on_status is not None:
            self._safe(self.on_status, status)

    @staticmethod
    def _safe(callback, payload) -> None:
        try:
            callback(payload)
        except Exception:  # pragma: no cover - never let a UI bug kill the loop
            log.exception("callback failed")

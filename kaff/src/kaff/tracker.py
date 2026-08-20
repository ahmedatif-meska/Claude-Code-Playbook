"""MediaPipe Hands wrapper: BGR frames in, normalised landmark sets out.

Uses the MediaPipe Tasks HandLandmarker in VIDEO mode. Frames are downscaled
before inference (see TrackingConfig.process_width) - running detection at full
camera resolution is the single biggest CPU cost and buys nothing here.
"""
from __future__ import annotations

import logging

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions
from mediapipe.tasks.python.vision import (
    HandLandmarker,
    HandLandmarkerOptions,
    RunningMode,
)

from .landmarks import HandFrame
from .paths import model_path

log = logging.getLogger(__name__)


class TrackerError(RuntimeError):
    pass


class HandTracker:
    def __init__(self, cfg, mirrored: bool = True) -> None:
        self.cfg = cfg
        self.mirrored = mirrored
        self._landmarker: HandLandmarker | None = None
        self._last_ts = -1

    def open(self) -> None:
        path = model_path()
        if not path.exists():
            raise TrackerError(f"hand landmark model missing: {path}")
        options = HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(path)),
            running_mode=RunningMode.VIDEO,
            num_hands=2 if self.cfg.hand_preference != "auto" else 1,
            min_hand_detection_confidence=self.cfg.detection_confidence,
            min_hand_presence_confidence=self.cfg.presence_confidence,
            min_tracking_confidence=self.cfg.tracking_confidence,
        )
        self._landmarker = HandLandmarker.create_from_options(options)
        self._last_ts = -1
        log.info("hand landmarker ready (model=%s)", path.name)

    def close(self) -> None:
        if self._landmarker is not None:
            try:
                self._landmarker.close()
            except Exception:  # pragma: no cover - defensive
                log.exception("error closing landmarker")
            self._landmarker = None

    def __enter__(self) -> "HandTracker":
        self.open()
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # -- inference ---------------------------------------------------------

    def process(self, frame_bgr: np.ndarray, timestamp_ms: int) -> HandFrame | None:
        """Detect one hand. Returns None when no hand is visible."""
        if self._landmarker is None:
            raise TrackerError("tracker not opened")

        h, w = frame_bgr.shape[:2]
        aspect = w / h if h else 1.0

        target_w = min(self.cfg.process_width, w)
        if target_w < w:
            scale = target_w / w
            small = cv2.resize(
                frame_bgr, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA
            )
        else:
            small = frame_bgr

        rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)

        # MediaPipe requires strictly increasing timestamps in VIDEO mode.
        ts = max(timestamp_ms, self._last_ts + 1)
        self._last_ts = ts

        result = self._landmarker.detect_for_video(image, ts)
        if not result.hand_landmarks:
            return None

        chosen = self._select_hand(result)
        if chosen is None:
            return None
        idx, label, score = chosen
        points = [(lm.x, lm.y, lm.z) for lm in result.hand_landmarks[idx]]
        return HandFrame(points=points, handedness=label, score=score, aspect=aspect)

    def _select_hand(self, result) -> tuple[int, str, float] | None:
        candidates: list[tuple[int, str, float]] = []
        for i, hand in enumerate(result.handedness):
            cat = hand[0]
            label = cat.category_name or "Right"
            # Handedness is reported for the image as given to MediaPipe. We
            # feed it a mirrored (selfie) frame, so the label is inverted.
            if self.mirrored:
                label = "Left" if label == "Right" else "Right"
            candidates.append((i, label, float(cat.score)))

        if not candidates:
            return None

        pref = self.cfg.hand_preference
        if pref in ("left", "right"):
            wanted = pref.capitalize()
            matching = [c for c in candidates if c[1] == wanted]
            if matching:
                return max(matching, key=lambda c: c[2])
            return None  # the preferred hand is not in frame: ignore the other
        return max(candidates, key=lambda c: c[2])

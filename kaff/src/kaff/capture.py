"""Webcam lifecycle: opening, frame grabbing, enumeration.

Frames live in memory only. Nothing here writes a frame to disk or sends one
anywhere - that is a product guarantee, not an implementation detail.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

import cv2

log = logging.getLogger(__name__)


class CameraError(RuntimeError):
    pass


@dataclass
class CameraInfo:
    index: int
    name: str

    def __str__(self) -> str:
        return self.name


def list_cameras(max_index: int = 5) -> list[CameraInfo]:
    """Probe camera indices by opening them.

    Slow (roughly a second per index), so callers should run this off the UI
    thread. Friendly device names come from Qt in the settings window; here we
    only report what actually opens.
    """
    found: list[CameraInfo] = []
    for idx in range(max_index + 1):
        cap = cv2.VideoCapture(idx)
        try:
            if cap.isOpened() and cap.read()[0]:
                found.append(CameraInfo(idx, f"Camera {idx}"))
        finally:
            cap.release()
    return found


class Camera:
    """Thin wrapper over cv2.VideoCapture with explicit error reporting."""

    def __init__(self, index: int = 0, width: int = 640, height: int = 480, fps: int = 30):
        self.index = index
        self.width = width
        self.height = height
        self.fps = fps
        self._cap: cv2.VideoCapture | None = None

    @property
    def is_open(self) -> bool:
        return self._cap is not None and self._cap.isOpened()

    def open(self) -> None:
        self.release()
        cap = cv2.VideoCapture(self.index)
        if not cap.isOpened():
            cap.release()
            raise CameraError(f"could not open camera {self.index}")
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        cap.set(cv2.CAP_PROP_FPS, self.fps)
        # A small buffer keeps latency down: we always want the newest frame.
        try:
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception:
            pass
        self._cap = cap
        log.info(
            "camera %s opened at %sx%s",
            self.index,
            int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
            int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
        )

    def read(self):
        """Return the next BGR frame, or None if the grab failed."""
        if self._cap is None:
            return None
        ok, frame = self._cap.read()
        if not ok or frame is None:
            return None
        return frame

    def release(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None
            log.info("camera %s released", self.index)

    def __enter__(self) -> "Camera":
        self.open()
        return self

    def __exit__(self, *exc) -> None:
        self.release()

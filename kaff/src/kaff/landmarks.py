"""Hand landmark data structures and geometry helpers.

MediaPipe returns 21 landmarks per hand:
    0  wrist
    1-4   thumb   (4  = tip)
    5-8   index   (8  = tip)
    9-12  middle  (12 = tip)
    13-16 ring    (16 = tip)
    17-20 pinky   (20 = tip)

Keeping these here (rather than in tracker.py) means gestures.py can be tested
with synthetic fixtures without importing MediaPipe or touching a camera.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

WRIST = 0
THUMB_MCP = 2
THUMB_IP = 3
THUMB_TIP = 4
INDEX_MCP = 5
INDEX_PIP = 6
INDEX_TIP = 8
MIDDLE_MCP = 9
MIDDLE_PIP = 10
MIDDLE_TIP = 12
RING_MCP = 13
RING_PIP = 14
RING_TIP = 16
PINKY_MCP = 17
PINKY_PIP = 18
PINKY_TIP = 20

FINGER_TIPS = (THUMB_TIP, INDEX_TIP, MIDDLE_TIP, RING_TIP, PINKY_TIP)

# Skeleton edges, for the HUD and the calibration preview.
CONNECTIONS: tuple[tuple[int, int], ...] = (
    (0, 1), (1, 2), (2, 3), (3, 4),
    (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12),
    (9, 13), (13, 14), (14, 15), (15, 16),
    (13, 17), (17, 18), (18, 19), (19, 20),
    (0, 17),
)


@dataclass
class HandFrame:
    """One detected hand, in normalised image coordinates (0..1).

    ``aspect`` is the source frame's width/height. Normalised x and y are scaled
    by different pixel counts, so every distance measurement multiplies x by the
    aspect ratio - otherwise a pinch would read differently held sideways.
    """

    points: list[tuple[float, float, float]] = field(default_factory=list)
    handedness: str = "Right"
    score: float = 1.0
    aspect: float = 1.0

    def __post_init__(self) -> None:
        if len(self.points) not in (0, 21):
            raise ValueError(f"expected 21 landmarks, got {len(self.points)}")

    # -- geometry ----------------------------------------------------------

    def xy(self, idx: int) -> tuple[float, float]:
        p = self.points[idx]
        return p[0], p[1]

    def _corrected(self, idx: int) -> tuple[float, float]:
        p = self.points[idx]
        return p[0] * self.aspect, p[1]

    def distance(self, a: int, b: int) -> float:
        """Aspect-corrected 2D distance between two landmarks."""
        ax, ay = self._corrected(a)
        bx, by = self._corrected(b)
        return math.hypot(ax - bx, ay - by)

    @property
    def scale(self) -> float:
        """Hand size reference: wrist to middle-finger MCP.

        Every threshold is expressed relative to this, so gestures behave the
        same whether the hand is close to the camera or far from it.
        """
        s = self.distance(WRIST, MIDDLE_MCP)
        return s if s > 1e-6 else 1e-6

    def ratio(self, a: int, b: int) -> float:
        """Distance between two landmarks as a fraction of hand size."""
        return self.distance(a, b) / self.scale

    # -- pose helpers ------------------------------------------------------

    def finger_extended(self, tip: int) -> bool:
        """Rotation-invariant extension test.

        A finger is extended when its tip sits further from the wrist than its
        middle joint does - true whichever way the hand is rotated.
        """
        if tip == THUMB_TIP:
            # The thumb folds sideways, so measure it against the pinky knuckle.
            return self.distance(THUMB_TIP, PINKY_MCP) > self.distance(THUMB_IP, PINKY_MCP) * 1.05
        pip = {INDEX_TIP: INDEX_PIP, MIDDLE_TIP: MIDDLE_PIP,
               RING_TIP: RING_PIP, PINKY_TIP: PINKY_PIP}[tip]
        return self.distance(WRIST, tip) > self.distance(WRIST, pip) * 1.12

    def extended_fingers(self) -> dict[int, bool]:
        return {tip: self.finger_extended(tip) for tip in FINGER_TIPS}

    def spread(self) -> float:
        """Mean gap between neighbouring fingertips, relative to hand size."""
        tips = (INDEX_TIP, MIDDLE_TIP, RING_TIP, PINKY_TIP)
        gaps = [self.ratio(a, b) for a, b in zip(tips, tips[1:])]
        return sum(gaps) / len(gaps)

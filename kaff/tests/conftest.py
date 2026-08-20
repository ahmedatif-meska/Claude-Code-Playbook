"""Synthetic hand fixtures so the rules engine can be tested without a camera."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from kaff.config import CursorConfig, GestureConfig  # noqa: E402
from kaff.landmarks import HandFrame  # noqa: E402

# A right hand, palm to camera, fingers up. Wrist (0.50, 0.80), middle MCP
# (0.50, 0.60), so hand scale is exactly 0.20 - thresholds read as ratios of it.
BASE: dict[int, tuple[float, float]] = {
    0: (0.50, 0.80),
    1: (0.44, 0.78), 2: (0.40, 0.74), 3: (0.37, 0.70), 4: (0.33, 0.64),
    5: (0.46, 0.62), 6: (0.45, 0.56), 7: (0.45, 0.52), 8: (0.45, 0.48),
    9: (0.50, 0.60), 10: (0.50, 0.54), 11: (0.50, 0.50), 12: (0.50, 0.46),
    13: (0.54, 0.62), 14: (0.55, 0.56), 15: (0.55, 0.52), 16: (0.55, 0.49),
    17: (0.58, 0.65), 18: (0.59, 0.60), 19: (0.59, 0.57), 20: (0.59, 0.54),
}

FINGERS = {
    "index": (5, 6, 7, 8),
    "middle": (9, 10, 11, 12),
    "ring": (13, 14, 15, 16),
    "pinky": (17, 18, 19, 20),
}


def _fold(pts: dict[int, tuple[float, float]], finger: str) -> None:
    """Curl a finger toward the wrist so its tip sits inside its knuckle."""
    mcp, pip, dip, tip = FINGERS[finger]
    mx, my = pts[mcp]
    wx, wy = pts[0]
    for joint, frac in ((pip, 0.10), (dip, 0.28), (tip, 0.42)):
        pts[joint] = (mx + (wx - mx) * frac, my + (wy - my) * frac)


def make_hand(
    pose: str = "open",
    pinch: bool = False,
    right_pinch: bool = False,
    offset: tuple[float, float] = (0.0, 0.0),
    score: float = 0.95,
    aspect: float = 1.0,
) -> HandFrame:
    """Build a hand.

    pose: "open"  - all five fingers extended and spread (the pause gesture)
          "point" - index only (normal cursor movement)
          "scroll"- index + middle extended, ring + pinky curled
    """
    pts = dict(BASE)

    if pose == "point":
        for finger in ("middle", "ring", "pinky"):
            _fold(pts, finger)
    elif pose == "scroll":
        for finger in ("ring", "pinky"):
            _fold(pts, finger)
    elif pose != "open":
        raise ValueError(f"unknown pose {pose!r}")

    if pinch:  # thumb tip meets index tip, thumb curls in
        ix, iy = pts[8]
        pts[4] = (ix - 0.01, iy + 0.025)
        pts[3] = (ix - 0.05, iy + 0.09)
    if right_pinch:  # thumb tip meets middle tip
        mx, my = pts[12]
        pts[4] = (mx - 0.01, my + 0.025)
        pts[3] = (mx - 0.05, my + 0.09)

    dx, dy = offset
    points = [(pts[i][0] + dx, pts[i][1] + dy, 0.0) for i in range(21)]
    return HandFrame(points=points, handedness="Right", score=score, aspect=aspect)


@pytest.fixture
def gesture_cfg() -> GestureConfig:
    return GestureConfig()


@pytest.fixture
def cursor_cfg() -> CursorConfig:
    cfg = CursorConfig()
    cfg.freeze_on_click_ms = 0  # keep MOVE assertions simple
    return cfg

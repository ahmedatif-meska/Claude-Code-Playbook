from __future__ import annotations

import random

import pytest

from kaff.config import SmoothingConfig
from kaff.smoothing import EMAFilter, OneEuroFilter, PassThrough, make_filter


def test_passthrough_changes_nothing():
    f = PassThrough()
    assert f.filter(0.3, 0.7, 0.0) == (0.3, 0.7)


def test_ema_starts_at_the_first_sample():
    f = EMAFilter(0.5)
    assert f.filter(0.4, 0.6, 0.0) == (0.4, 0.6)


def test_ema_converges_toward_a_held_position():
    f = EMAFilter(0.5)
    f.filter(0.0, 0.0, 0.0)
    for i in range(40):
        x, y = f.filter(1.0, 1.0, i * 0.033)
    assert x == pytest.approx(1.0, abs=1e-3)
    assert y == pytest.approx(1.0, abs=1e-3)


def test_ema_lags_a_step_change():
    f = EMAFilter(0.3)
    f.filter(0.0, 0.0, 0.0)
    x, _ = f.filter(1.0, 0.0, 0.033)
    assert 0.0 < x < 1.0


def test_ema_reset_forgets_history():
    f = EMAFilter(0.3)
    f.filter(0.0, 0.0, 0.0)
    f.reset()
    assert f.filter(0.9, 0.9, 0.1) == (0.9, 0.9)


def _jitter_amplitude(values: list[float]) -> float:
    return max(values) - min(values)


def test_one_euro_suppresses_jitter_on_a_still_hand():
    rng = random.Random(7)
    f = OneEuroFilter(min_cutoff=1.0, beta=0.0)
    raw, smoothed = [], []
    t = 0.0
    for _ in range(120):
        t += 1 / 30
        noisy = 0.5 + rng.uniform(-0.01, 0.01)
        raw.append(noisy)
        smoothed.append(f.filter(noisy, noisy, t)[0])
    # Ignore the settling period, then compare steadiness.
    assert _jitter_amplitude(smoothed[30:]) < _jitter_amplitude(raw[30:]) * 0.5


def test_one_euro_keeps_up_with_fast_motion():
    """beta > 0 must reduce lag when the hand moves quickly."""
    slowish = OneEuroFilter(min_cutoff=1.0, beta=0.0)
    adaptive = OneEuroFilter(min_cutoff=1.0, beta=1.0)
    t = 0.0
    for i in range(20):
        t += 1 / 30
        target = i * 0.05
        lagging = slowish.filter(target, target, t)[0]
        keeping_up = adaptive.filter(target, target, t)[0]
    assert keeping_up > lagging


def test_one_euro_survives_a_stalled_frame():
    f = OneEuroFilter()
    f.filter(0.5, 0.5, 0.0)
    x, y = f.filter(0.5, 0.5, 30.0)  # a 30 second gap must not blow up
    assert 0.0 <= x <= 1.0 and 0.0 <= y <= 1.0


def test_make_filter_honours_config():
    cfg = SmoothingConfig()
    cfg.filter = "ema"
    assert isinstance(make_filter(cfg), EMAFilter)
    cfg.filter = "none"
    assert isinstance(make_filter(cfg), PassThrough)
    cfg.filter = "one_euro"
    assert isinstance(make_filter(cfg), OneEuroFilter)

"""Cursor coordinate filtering.

Raw landmark coordinates are noisy frame to frame, so smoothing is part of the
core loop rather than a nicety. Two filters are available:

* EMA - one constant, dead simple, but trades lag against steadiness.
* One-Euro - adaptive: heavy smoothing when the hand is still (kills jitter),
  light smoothing when it moves fast (keeps latency low). Default.
"""
from __future__ import annotations

import math
from typing import Protocol


class Filter2D(Protocol):
    def filter(self, x: float, y: float, t: float) -> tuple[float, float]: ...
    def reset(self) -> None: ...


class PassThrough:
    """No smoothing - useful for tests and for measuring raw jitter."""

    def filter(self, x: float, y: float, t: float) -> tuple[float, float]:
        return x, y

    def reset(self) -> None:
        return None


class EMAFilter:
    """Exponential moving average. alpha=1 means no smoothing."""

    def __init__(self, alpha: float = 0.35) -> None:
        self.alpha = max(0.01, min(1.0, alpha))
        self._x: float | None = None
        self._y: float | None = None

    def filter(self, x: float, y: float, t: float) -> tuple[float, float]:
        if self._x is None or self._y is None:
            self._x, self._y = x, y
        else:
            a = self.alpha
            self._x = a * x + (1.0 - a) * self._x
            self._y = a * y + (1.0 - a) * self._y
        return self._x, self._y

    def reset(self) -> None:
        self._x = self._y = None


class _LowPass:
    def __init__(self) -> None:
        self.value: float | None = None

    def apply(self, x: float, alpha: float) -> float:
        if self.value is None:
            self.value = x
        else:
            self.value = alpha * x + (1.0 - alpha) * self.value
        return self.value

    def reset(self) -> None:
        self.value = None


class _OneEuroAxis:
    def __init__(self, min_cutoff: float, beta: float, d_cutoff: float) -> None:
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.d_cutoff = d_cutoff
        self._x = _LowPass()
        self._dx = _LowPass()
        self._prev: float | None = None

    @staticmethod
    def _alpha(cutoff: float, dt: float) -> float:
        tau = 1.0 / (2.0 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def filter(self, x: float, dt: float) -> float:
        prev = self._prev if self._prev is not None else x
        derivative = (x - prev) / dt
        self._prev = x
        edx = self._dx.apply(derivative, self._alpha(self.d_cutoff, dt))
        cutoff = self.min_cutoff + self.beta * abs(edx)
        return self._x.apply(x, self._alpha(cutoff, dt))

    def reset(self) -> None:
        self._x.reset()
        self._dx.reset()
        self._prev = None


class OneEuroFilter:
    """2D One-Euro filter (Casiez, Roussel & Vogel, 2012)."""

    def __init__(
        self, min_cutoff: float = 1.2, beta: float = 0.02, d_cutoff: float = 1.0
    ) -> None:
        self._ax = _OneEuroAxis(min_cutoff, beta, d_cutoff)
        self._ay = _OneEuroAxis(min_cutoff, beta, d_cutoff)
        self._last_t: float | None = None

    def filter(self, x: float, y: float, t: float) -> tuple[float, float]:
        if self._last_t is None:
            dt = 1.0 / 30.0
        else:
            dt = t - self._last_t
            if dt <= 0.0 or dt > 1.0:
                # Clock jump or a long stall: restart rather than spike.
                dt = 1.0 / 30.0
                self._ax.reset()
                self._ay.reset()
        self._last_t = t
        return self._ax.filter(x, dt), self._ay.filter(y, dt)

    def reset(self) -> None:
        self._ax.reset()
        self._ay.reset()
        self._last_t = None


def make_filter(cfg) -> Filter2D:
    """Build the filter described by a SmoothingConfig."""
    if cfg.filter == "none":
        return PassThrough()
    if cfg.filter == "ema":
        return EMAFilter(cfg.ema_alpha)
    return OneEuroFilter(cfg.min_cutoff, cfg.beta, cfg.d_cutoff)

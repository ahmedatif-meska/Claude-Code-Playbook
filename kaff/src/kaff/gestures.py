"""Gesture recognition: landmarks in, semantic mouse events out.

This module is deliberately free of camera, MediaPipe and OS-mouse code so the
whole rules engine can be unit tested against synthetic landmark fixtures.

Precedence, highest first:
    1. open palm (pause toggle)  - all five fingers extended and spread
    2. scroll pose               - index + middle extended, ring + pinky folded
    3. pinches                   - thumb+index (left/drag), thumb+middle (right)
    4. plain cursor movement

Higher-precedence poses suppress the lower ones, which is what stops a folded
thumb during a scroll from registering as a click.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import Enum
from typing import Any

from .landmarks import (
    INDEX_TIP,
    MIDDLE_TIP,
    PINKY_TIP,
    RING_TIP,
    THUMB_TIP,
    HandFrame,
)

log = logging.getLogger(__name__)


class EventKind(str, Enum):
    MOVE = "move"
    CLICK_LEFT = "click_left"
    CLICK_RIGHT = "click_right"
    DOUBLE_CLICK = "double_click"
    DRAG_START = "drag_start"
    DRAG_END = "drag_end"
    SCROLL = "scroll"
    PAUSE_TOGGLE = "pause_toggle"


@dataclass(frozen=True)
class Event:
    kind: EventKind
    value: Any = None  # MOVE -> (x, y) in 0..1 screen space; SCROLL -> ticks

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"Event({self.kind.value}{'' if self.value is None else f', {self.value}'})"


class State(str, Enum):
    IDLE = "idle"
    MOVING = "move"
    PINCHING = "pinch"
    DRAGGING = "drag"
    RIGHT_PINCH = "right-pinch"
    SCROLLING = "scroll"
    PALM = "palm"
    LOST = "none"


class GestureRecognizer:
    """Stateful rules engine turning a stream of hands into mouse events."""

    def __init__(self, gesture_cfg, cursor_cfg) -> None:
        self.g = gesture_cfg
        self.c = cursor_cfg
        self.state = State.LOST
        self._reset_transient()
        self._last_click_ms: float = -1e9
        self._freeze_until_ms: float = -1e9

    def _reset_transient(self) -> None:
        self._pinch_down_ms: float | None = None
        self._dragging = False
        self._right_pinched = False
        self._scroll_prev_y: float | None = None
        self._scroll_accum = 0.0
        self._palm_since_ms: float | None = None
        self._palm_latched = False

    # -- configuration -----------------------------------------------------

    def apply_config(self, gesture_cfg, cursor_cfg) -> None:
        """Live-update thresholds from the settings window."""
        self.g = gesture_cfg
        self.c = cursor_cfg

    @property
    def is_dragging(self) -> bool:
        return self._dragging

    # -- main entry point --------------------------------------------------

    def update(self, hand: HandFrame | None, t_ms: float) -> list[Event]:
        if hand is None or not hand.points or hand.score < self.g.min_confidence:
            return self.on_tracking_lost()

        events: list[Event] = []

        if self._handle_palm(hand, t_ms, events):
            return events
        if self._handle_scroll(hand, t_ms, events):
            return events
        self._handle_pinches(hand, t_ms, events)
        self._handle_move(hand, t_ms, events)
        return events

    def update_paused(self, hand: HandFrame | None, t_ms: float) -> list[Event]:
        """While paused, only the resume gesture is evaluated.

        Kaff keeps looking for an open palm so the user can hand back control
        without touching the keyboard, but no other gesture can reach the OS.
        """
        if hand is None or not hand.points or hand.score < self.g.min_confidence:
            self._palm_since_ms = None
            self._palm_latched = False
            self.state = State.LOST
            return []
        events: list[Event] = []
        if not self._handle_palm(hand, t_ms, events):
            self.state = State.IDLE
        return [e for e in events if e.kind is EventKind.PAUSE_TOGGLE]

    def on_tracking_lost(self) -> list[Event]:
        """Camera lost the hand (or the camera itself).

        Safety rule: never leave a mouse button held down. If a drag was in
        progress the button is released here, so the OS cursor can never get
        stuck mid-drag.
        """
        events: list[Event] = []
        if self._dragging:
            log.info("tracking lost while dragging - releasing button")
            events.append(Event(EventKind.DRAG_END))
        self._reset_transient()
        self.state = State.LOST
        return events

    # -- individual gestures ----------------------------------------------

    def _handle_palm(self, hand: HandFrame, t_ms: float, events: list[Event]) -> bool:
        if not self.g.enable_palm_pause:
            return False
        extended = hand.extended_fingers()
        is_palm = all(extended.values()) and hand.spread() >= self.g.palm_spread
        if not is_palm:
            self._palm_since_ms = None
            self._palm_latched = False
            return False

        # An open palm cancels anything in flight, including a held drag.
        if self._dragging:
            events.append(Event(EventKind.DRAG_END))
            self._dragging = False
        self._pinch_down_ms = None
        self._scroll_prev_y = None
        self.state = State.PALM

        if self._palm_since_ms is None:
            self._palm_since_ms = t_ms
        elif not self._palm_latched and (t_ms - self._palm_since_ms) >= self.g.palm_hold_ms:
            # Latch until the palm opens again, so one hold is one toggle.
            self._palm_latched = True
            events.append(Event(EventKind.PAUSE_TOGGLE))
        return True

    def _handle_scroll(self, hand: HandFrame, t_ms: float, events: list[Event]) -> bool:
        if not self.g.enable_scroll:
            return False
        ext = hand.extended_fingers()
        pose = (
            ext[INDEX_TIP]
            and ext[MIDDLE_TIP]
            and not ext[RING_TIP]
            and not ext[PINKY_TIP]
        )
        if not pose:
            self._scroll_prev_y = None
            self._scroll_accum = 0.0
            return False

        if self._dragging:
            events.append(Event(EventKind.DRAG_END))
            self._dragging = False
        self._pinch_down_ms = None
        self.state = State.SCROLLING

        _, iy = hand.xy(INDEX_TIP)
        _, my = hand.xy(MIDDLE_TIP)
        y = (iy + my) / 2.0
        if self._scroll_prev_y is not None:
            dy = self._scroll_prev_y - y  # hand up (y decreases) -> scroll up
            if abs(dy) >= self.g.scroll_dead_zone:
                self._scroll_accum += dy * self.g.scroll_speed
                ticks = int(self._scroll_accum)
                if ticks:
                    self._scroll_accum -= ticks
                    events.append(Event(EventKind.SCROLL, ticks))
        self._scroll_prev_y = y
        return True

    def _handle_pinches(self, hand: HandFrame, t_ms: float, events: list[Event]) -> None:
        left_ratio = hand.ratio(THUMB_TIP, INDEX_TIP)
        right_ratio = hand.ratio(THUMB_TIP, MIDDLE_TIP)

        # --- left pinch: click, double click, drag ---
        if self.g.enable_left_click or self.g.enable_drag:
            pinched = self._pinch_down_ms is not None
            if not pinched and left_ratio < self.g.pinch_threshold:
                self._pinch_down_ms = t_ms
                self.state = State.PINCHING
            elif pinched:
                if left_ratio > self.g.pinch_release:
                    held = t_ms - (self._pinch_down_ms or t_ms)
                    self._pinch_down_ms = None
                    if self._dragging:
                        self._dragging = False
                        events.append(Event(EventKind.DRAG_END))
                        self.state = State.MOVING
                    elif self.g.enable_left_click:
                        self._emit_click(t_ms, events)
                        log.debug("left pinch released after %.0fms", held)
                elif (
                    not self._dragging
                    and self.g.enable_drag
                    and (t_ms - self._pinch_down_ms) >= self.g.drag_hold_ms
                ):
                    self._dragging = True
                    self.state = State.DRAGGING
                    events.append(Event(EventKind.DRAG_START))

        # --- right pinch: thumb + middle ---
        if self.g.enable_right_click and self._pinch_down_ms is None and not self._dragging:
            if not self._right_pinched and right_ratio < self.g.right_pinch_threshold:
                self._right_pinched = True
                self.state = State.RIGHT_PINCH
                self._freeze_until_ms = t_ms + self.c.freeze_on_click_ms
                events.append(Event(EventKind.CLICK_RIGHT))
            elif self._right_pinched and right_ratio > self.g.right_pinch_release:
                self._right_pinched = False
        elif self._right_pinched:
            self._right_pinched = False

    def _emit_click(self, t_ms: float, events: list[Event]) -> None:
        double = (
            self.g.enable_double_click
            and (t_ms - self._last_click_ms) <= self.g.double_click_ms
        )
        self._freeze_until_ms = t_ms + self.c.freeze_on_click_ms
        if double:
            # The first click of the pair has already been delivered, so the
            # controller only needs to complete it - the OS pairs them up.
            self._last_click_ms = -1e9  # a third pinch starts a fresh pair
            events.append(Event(EventKind.DOUBLE_CLICK))
        else:
            self._last_click_ms = t_ms
            events.append(Event(EventKind.CLICK_LEFT))

    def _handle_move(self, hand: HandFrame, t_ms: float, events: list[Event]) -> None:
        # Hold the cursor still briefly around a click so the pointer does not
        # slide off the target while the fingers come together.
        if not self._dragging and t_ms < self._freeze_until_ms:
            return
        x, y = hand.xy(INDEX_TIP)
        events.append(Event(EventKind.MOVE, self.map_to_screen(x, y)))
        if self.state in (State.IDLE, State.LOST):
            self.state = State.MOVING

    # -- coordinate mapping ------------------------------------------------

    def map_to_screen(self, x: float, y: float) -> tuple[float, float]:
        """Map a normalised frame position into normalised screen space.

        Only the inner ``active_zone`` of the frame is used, so the user never
        has to stretch to the edge of the camera's view; ``speed`` then scales
        that region about its centre.
        """
        z = max(0.05, self.c.active_zone)
        lo = (1.0 - z) / 2.0
        u = (x - lo) / z
        v = (y - lo) / z
        s = self.c.speed
        u = 0.5 + (u - 0.5) * s
        v = 0.5 + (v - 0.5) * s
        return _clamp01(u), _clamp01(v)


def _clamp01(v: float) -> float:
    return 0.0 if v < 0.0 else (1.0 if v > 1.0 else v)

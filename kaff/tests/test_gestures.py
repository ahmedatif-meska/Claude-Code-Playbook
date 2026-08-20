"""Rules-engine tests. No camera, no MediaPipe - just synthetic landmarks."""
from __future__ import annotations

import pytest

from conftest import make_hand
from kaff.gestures import EventKind, GestureRecognizer, State
from kaff.landmarks import INDEX_TIP, MIDDLE_TIP, PINKY_TIP, RING_TIP, THUMB_TIP


@pytest.fixture
def rec(gesture_cfg, cursor_cfg) -> GestureRecognizer:
    return GestureRecognizer(gesture_cfg, cursor_cfg)


def kinds(events) -> list[EventKind]:
    return [e.kind for e in events]


# -- fixture sanity ------------------------------------------------------


def test_fixture_poses_are_what_they_claim():
    open_hand = make_hand("open")
    assert all(open_hand.extended_fingers().values())

    point = make_hand("point")
    ext = point.extended_fingers()
    assert ext[INDEX_TIP] and not ext[MIDDLE_TIP] and not ext[RING_TIP]

    scroll = make_hand("scroll")
    ext = scroll.extended_fingers()
    assert ext[INDEX_TIP] and ext[MIDDLE_TIP]
    assert not ext[RING_TIP] and not ext[PINKY_TIP]


def test_pinch_ratio_is_scale_invariant():
    """The same gesture further from the camera must read the same."""
    near = make_hand("point", pinch=True)
    far_points = [(0.5 + (x - 0.5) * 0.4, 0.5 + (y - 0.5) * 0.4, z) for x, y, z in near.points]
    far = make_hand("point", pinch=True)
    far.points = far_points

    assert near.ratio(THUMB_TIP, INDEX_TIP) == pytest.approx(
        far.ratio(THUMB_TIP, INDEX_TIP), rel=1e-6
    )


# -- cursor movement -----------------------------------------------------


def test_cursor_follows_index_fingertip(rec):
    events = rec.update(make_hand("point"), 0.0)
    move = [e for e in events if e.kind is EventKind.MOVE]
    assert len(move) == 1
    x, y = move[0].value
    assert 0.0 <= x <= 1.0 and 0.0 <= y <= 1.0


def test_active_zone_maps_inner_frame_to_full_screen(rec, cursor_cfg):
    cursor_cfg.active_zone = 0.8
    cursor_cfg.speed = 1.0
    assert rec.map_to_screen(0.5, 0.5) == pytest.approx((0.5, 0.5))
    assert rec.map_to_screen(0.1, 0.1) == pytest.approx((0.0, 0.0))
    assert rec.map_to_screen(0.9, 0.9) == pytest.approx((1.0, 1.0))
    # Beyond the active zone the cursor clamps instead of running away.
    assert rec.map_to_screen(0.0, 1.0) == pytest.approx((0.0, 1.0))


def test_low_confidence_hand_is_ignored(rec, gesture_cfg):
    assert rec.update(make_hand("point", score=0.2), 0.0) == []
    assert rec.state is State.LOST


# -- clicking ------------------------------------------------------------


def test_quick_pinch_is_a_left_click(rec):
    rec.update(make_hand("point"), 0.0)
    rec.update(make_hand("point", pinch=True), 50.0)          # pinch down
    events = rec.update(make_hand("point"), 120.0)            # release quickly
    assert EventKind.CLICK_LEFT in kinds(events)
    assert EventKind.DRAG_START not in kinds(events)


def test_two_quick_pinches_are_a_double_click(rec):
    rec.update(make_hand("point"), 0.0)
    rec.update(make_hand("point", pinch=True), 20.0)
    first = rec.update(make_hand("point"), 100.0)
    rec.update(make_hand("point", pinch=True), 200.0)
    second = rec.update(make_hand("point"), 280.0)

    assert EventKind.CLICK_LEFT in kinds(first)
    assert EventKind.DOUBLE_CLICK in kinds(second)


def test_slow_pinches_stay_separate_clicks(rec, gesture_cfg):
    rec.update(make_hand("point"), 0.0)
    rec.update(make_hand("point", pinch=True), 20.0)
    first = rec.update(make_hand("point"), 100.0)
    later = 100.0 + gesture_cfg.double_click_ms + 50.0
    rec.update(make_hand("point", pinch=True), later)
    second = rec.update(make_hand("point"), later + 80.0)

    assert kinds(first).count(EventKind.CLICK_LEFT) == 1
    assert EventKind.CLICK_LEFT in kinds(second)
    assert EventKind.DOUBLE_CLICK not in kinds(second)


def test_third_pinch_after_a_double_click_starts_a_fresh_pair(rec):
    rec.update(make_hand("point"), 0.0)
    for t in (20.0, 200.0, 380.0):
        rec.update(make_hand("point", pinch=True), t)
        events = rec.update(make_hand("point"), t + 80.0)
    # 1st -> click, 2nd -> double, 3rd -> click again (not a second double)
    assert EventKind.CLICK_LEFT in kinds(events)


def test_right_click_fires_once_per_pinch(rec):
    rec.update(make_hand("point"), 0.0)
    down = rec.update(make_hand("point", right_pinch=True), 30.0)
    held = rec.update(make_hand("point", right_pinch=True), 60.0)
    assert EventKind.CLICK_RIGHT in kinds(down)
    assert EventKind.CLICK_RIGHT not in kinds(held)


# -- dragging ------------------------------------------------------------


def test_held_pinch_starts_and_ends_a_drag(rec, gesture_cfg):
    rec.update(make_hand("point"), 0.0)
    rec.update(make_hand("point", pinch=True), 10.0)
    holding = rec.update(make_hand("point", pinch=True), 10.0 + gesture_cfg.drag_hold_ms + 5)
    assert EventKind.DRAG_START in kinds(holding)
    assert rec.is_dragging

    moved = rec.update(make_hand("point", pinch=True, offset=(0.05, 0.0)), 400.0)
    assert EventKind.MOVE in kinds(moved)  # the cursor still tracks while dragging

    released = rec.update(make_hand("point"), 500.0)
    assert EventKind.DRAG_END in kinds(released)
    assert EventKind.CLICK_LEFT not in kinds(released)  # a drag is not a click
    assert not rec.is_dragging


def test_tracking_loss_always_releases_a_held_button(rec, gesture_cfg):
    rec.update(make_hand("point", pinch=True), 0.0)
    rec.update(make_hand("point", pinch=True), gesture_cfg.drag_hold_ms + 10)
    assert rec.is_dragging

    events = rec.update(None, 400.0)  # hand leaves the frame mid-drag
    assert kinds(events) == [EventKind.DRAG_END]
    assert not rec.is_dragging
    assert rec.state is State.LOST


def test_pinch_release_uses_hysteresis(rec, gesture_cfg):
    """A pinch must fully open to release, so a borderline hand cannot chatter."""
    assert gesture_cfg.pinch_release > gesture_cfg.pinch_threshold


# -- scrolling -----------------------------------------------------------


def test_scroll_pose_emits_ticks_and_suppresses_the_cursor(rec):
    rec.update(make_hand("scroll"), 0.0)  # first frame establishes a reference
    events = rec.update(make_hand("scroll", offset=(0.0, -0.20)), 60.0)  # hand up
    scrolls = [e for e in events if e.kind is EventKind.SCROLL]
    assert scrolls and scrolls[0].value > 0
    assert EventKind.MOVE not in kinds(events)
    assert rec.state is State.SCROLLING


def test_scroll_direction_follows_the_hand(rec):
    rec.update(make_hand("scroll"), 0.0)
    down = rec.update(make_hand("scroll", offset=(0.0, 0.20)), 60.0)
    ticks = [e.value for e in down if e.kind is EventKind.SCROLL]
    assert ticks and ticks[0] < 0


def test_tiny_movements_do_not_scroll(rec, gesture_cfg):
    rec.update(make_hand("scroll"), 0.0)
    events = rec.update(make_hand("scroll", offset=(0.0, gesture_cfg.scroll_dead_zone / 4)), 60.0)
    assert EventKind.SCROLL not in kinds(events)


# -- pause ---------------------------------------------------------------


def test_open_palm_held_toggles_pause_exactly_once(rec, gesture_cfg):
    rec.update(make_hand("open"), 0.0)
    early = rec.update(make_hand("open"), gesture_cfg.palm_hold_ms - 100)
    assert EventKind.PAUSE_TOGGLE not in kinds(early)

    fired = rec.update(make_hand("open"), gesture_cfg.palm_hold_ms + 10)
    assert EventKind.PAUSE_TOGGLE in kinds(fired)

    still_held = rec.update(make_hand("open"), gesture_cfg.palm_hold_ms + 2000)
    assert EventKind.PAUSE_TOGGLE not in kinds(still_held)  # latched until reopened


def test_palm_cancels_a_drag(rec, gesture_cfg):
    rec.update(make_hand("point", pinch=True), 0.0)
    rec.update(make_hand("point", pinch=True), gesture_cfg.drag_hold_ms + 10)
    assert rec.is_dragging
    events = rec.update(make_hand("open"), 500.0)
    assert EventKind.DRAG_END in kinds(events)
    assert not rec.is_dragging


def test_while_paused_only_the_resume_gesture_gets_through(rec, gesture_cfg):
    assert rec.update_paused(make_hand("point", pinch=True), 0.0) == []
    assert rec.update_paused(make_hand("point"), 50.0) == []

    rec.update_paused(make_hand("open"), 100.0)
    resumed = rec.update_paused(make_hand("open"), 100.0 + gesture_cfg.palm_hold_ms + 10)
    assert kinds(resumed) == [EventKind.PAUSE_TOGGLE]


# -- toggles -------------------------------------------------------------


def test_disabled_gestures_are_not_emitted(rec, gesture_cfg):
    gesture_cfg.enable_left_click = False
    gesture_cfg.enable_drag = False
    gesture_cfg.enable_scroll = False
    gesture_cfg.enable_palm_pause = False

    rec.update(make_hand("point", pinch=True), 0.0)
    events = rec.update(make_hand("point"), 100.0)
    assert EventKind.CLICK_LEFT not in kinds(events)

    rec.update(make_hand("scroll"), 200.0)
    events = rec.update(make_hand("scroll", offset=(0.0, -0.2)), 260.0)
    assert EventKind.SCROLL not in kinds(events)

    rec.update(make_hand("open"), 300.0)
    events = rec.update(make_hand("open"), 300.0 + gesture_cfg.palm_hold_ms + 50)
    assert EventKind.PAUSE_TOGGLE not in kinds(events)


def test_click_freeze_holds_the_cursor_still(gesture_cfg, cursor_cfg):
    cursor_cfg.freeze_on_click_ms = 150
    rec = GestureRecognizer(gesture_cfg, cursor_cfg)
    rec.update(make_hand("point"), 0.0)
    rec.update(make_hand("point", pinch=True), 20.0)
    clicked = rec.update(make_hand("point"), 100.0)
    assert EventKind.CLICK_LEFT in kinds(clicked)
    assert EventKind.MOVE not in kinds(clicked)  # frozen right after the click

    later = rec.update(make_hand("point"), 300.0)
    assert EventKind.MOVE in kinds(later)  # and moving again afterwards

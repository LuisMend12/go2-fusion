"""Tests for goal_progress.GoalProgress, which notices when Oak stops getting anywhere."""

from go2_auto_mapper.goal_progress import GoalProgress, is_pinned

WINDOW_SEC = 10.0
MIN_MOVE_M = 0.3


def watched(points, window=WINDOW_SEC):
    """Return a GoalProgress fed (time, x, y) samples, oldest first."""
    progress = GoalProgress(window, MIN_MOVE_M)
    for t, x, y in points:
        progress.add(t, (x, y))
    return progress


def test_off_when_the_window_is_zero():
    progress = watched([(t, 0.0, 0.0) for t in range(0, 30, 2)], window=0.0)
    assert not progress.enabled
    assert progress.stalled_move(28.0) is None


def test_not_judged_before_a_whole_window_has_passed():
    progress = watched([(0.0, 0.0, 0.0), (2.0, 0.0, 0.0), (8.0, 0.0, 0.0)])
    assert progress.stalled_move(8.0) is None


def test_a_robot_that_stood_still_for_a_window_is_stalled():
    progress = watched([(t, 1.0, 1.0) for t in range(0, 12, 2)])
    assert progress.stalled_move(10.0) == 0.0


def test_a_robot_that_kept_moving_is_not_stalled():
    progress = watched([(t, 0.1 * t, 0.0) for t in range(0, 12, 2)])
    assert progress.stalled_move(10.0) is None


def test_jiggling_in_place_counts_as_no_progress():
    points = [(t, 0.2 if (t // 2) % 2 else 0.0, 0.0) for t in range(0, 12, 2)]
    moved = watched(points).stalled_move(10.0)
    assert moved is not None and moved < MIN_MOVE_M


def test_only_the_last_window_counts():
    # Drove 5 m in the first 20 s, then stopped for 12 s.
    points = [(t, 0.25 * t, 0.0) for t in range(0, 22, 2)]
    points += [(t, 5.0, 0.0) for t in range(22, 34, 2)]
    assert watched(points).stalled_move(32.0) == 0.0


def test_reset_forgets_the_last_goal():
    progress = watched([(t, 1.0, 1.0) for t in range(0, 12, 2)])
    progress.reset()
    progress.add(12.0, (1.0, 1.0))
    assert progress.stalled_move(12.0) is None


def test_pinned_means_oak_never_got_going():
    assert is_pinned(0.0)
    assert is_pinned(0.04)
    assert not is_pinned(0.05)
    assert not is_pinned(0.2)    # stalled, but it was moving
    assert not is_pinned(None)   # not stalled at all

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


def turned(yaws, min_turn_rad):
    """Return a GoalProgress fed a robot standing still at (1, 1) with these yaws, 2 s apart."""
    progress = GoalProgress(WINDOW_SEC, MIN_MOVE_M, min_turn_rad)
    for i, yaw in enumerate(yaws):
        progress.add(2.0 * i, (1.0, 1.0, yaw))
    return progress


def test_turning_in_place_is_no_progress_by_default():
    progress = turned([0.2 * i for i in range(6)], min_turn_rad=0.0)
    assert progress.stalled_move(10.0) == 0.0


def test_turning_toward_the_goal_counts_as_progress_when_asked():
    progress = turned([0.2 * i for i in range(6)], min_turn_rad=0.5)
    assert progress.stalled_move(10.0) is None


def test_a_small_turn_is_still_stalled():
    progress = turned([0.05 * i for i in range(6)], min_turn_rad=0.5)
    assert progress.stalled_move(10.0) == 0.0


def test_wiggling_back_and_forth_is_still_stalled():
    progress = turned([0.0, 0.6, 0.0, 0.6, 0.0, 0.1], min_turn_rad=0.5)
    assert progress.stalled_move(10.0) == 0.0


def test_a_turn_across_the_back_is_measured_the_short_way():
    # From just under +pi to just over -pi is a 0.2 rad turn, not 6.1 rad.
    progress = turned([3.04, 3.08, 3.12, -3.12, -3.10, -3.08], min_turn_rad=0.5)
    assert progress.stalled_move(10.0) == 0.0


def test_a_position_without_heading_never_counts_as_turning():
    progress = GoalProgress(WINDOW_SEC, MIN_MOVE_M, 0.5)
    for t in range(0, 12, 2):
        progress.add(float(t), (1.0, 1.0))
    assert progress.stalled_move(10.0) == 0.0


def test_pinned_means_oak_never_got_going():
    assert is_pinned(0.0)
    assert is_pinned(0.04)
    assert not is_pinned(0.05)
    assert not is_pinned(0.2)    # stalled, but it was moving
    assert not is_pinned(None)   # not stalled at all

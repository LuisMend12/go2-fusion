"""
ROS-dependent tests of a stalled goal in the explorer; run in the Humble container.

A goal given up for no progress with Oak not having moved at all queues the
explorer's own back-up before the next goal, since another Nav2 goal from the
same spot fails the same way. A goal on which Oak moved, just too little, does not.
"""

import sys
from types import SimpleNamespace

from go2_auto_mapper.explorer import FrontierExplorer

# The clock the explorer reads (a test sim may have swapped it in).
CLOCK = sys.modules[FrontierExplorer.__module__].time


def stalled_goal(moved, is_escape=False):
    """Run the stalled-goal handler on a stub whose goal has moved `moved` meters."""
    messages, failures, cancels = [], [], []
    node = SimpleNamespace(
        goal_active=True, goal_sent_time=CLOCK.monotonic(), goal_timeout_sec=180.0,
        goal_progress=SimpleNamespace(window_sec=10.0),
        current_goal_handle=SimpleNamespace(cancel_goal_async=lambda: cancels.append(1)),
        goal_cancelled_for_scan=False, goal_cancelled_for_obstacle=False,
        goal_is_escape=is_escape, backup_pending=False,
        messages=messages, failures=failures, cancels=cancels,
    )
    node._goal_progress_stalled = lambda _now: moved
    node.get_logger = lambda: SimpleNamespace(warn=messages.append, info=messages.append)
    node.record_goal_failure = failures.append
    handled = FrontierExplorer.handle_stalled_goal(node)
    return handled, node


def test_oak_that_never_moved_backs_up_before_the_next_goal():
    handled, node = stalled_goal(0.0)
    assert handled
    assert node.failures == ['no progress']
    assert node.backup_pending
    assert node.cancels == [1] and not node.goal_active
    assert any('not moved at all' in m for m in node.messages)


def test_oak_that_crawled_picks_another_goal_without_backing_up():
    handled, node = stalled_goal(0.2)
    assert handled
    assert node.failures == ['no progress']
    assert not node.backup_pending


def test_a_pinned_escape_goal_also_backs_up():
    handled, node = stalled_goal(0.01, is_escape=True)
    assert handled and node.backup_pending


def loop_tick_after_pinned_stall():
    """Run one exploration-loop tick on a stub whose goal just stalled pinned."""
    calls = []
    node = SimpleNamespace(
        recovery_move=None, recovery_fault=False, refresh_after=None,
        maneuver_active=False, goal_active=True, backup_pending=False,
        scan_pending=False, escape_pending=False, map=object(),
    )

    def stall():
        node.goal_active = False
        node.backup_pending = True
        return True

    node.handle_stalled_goal = stall
    node.start_backup = lambda: calls.append('backup')
    node.get_robot_position = lambda: calls.append('new goal') or (0.0, 0.0)
    node.find_frontiers = lambda: calls.append('frontiers') or []
    FrontierExplorer._exploration_loop_impl(node)
    FrontierExplorer._exploration_loop_impl(node)
    return calls


def test_a_pinned_stall_backs_up_before_any_new_goal():
    # The tick that gives up the goal must not pick the next one, or the
    # queued back-up never runs (it did not, in a Dec 31 simulator batch).
    assert loop_tick_after_pinned_stall()[:1] == ['backup']


def progress_sample(min_turn_rad):
    """Return what the explorer hands the progress check on one tick."""
    seen = []
    node = SimpleNamespace(
        map_frame='map',
        goal_progress=SimpleNamespace(
            enabled=True, min_turn_rad=min_turn_rad,
            add=lambda now, pose: seen.append(pose),
            stalled_move=lambda now: None),
    )
    node.get_robot_pose = lambda frame: (1.0, 2.0, 0.5) if frame == 'map' else None
    node.get_robot_position = lambda: (1.0, 2.0)
    FrontierExplorer._goal_progress_stalled(node, 12.0)
    return seen


def test_the_progress_check_is_given_oaks_heading_when_turns_count():
    # Turning toward the goal can only count as progress if the check sees it.
    assert progress_sample(0.5) == [(1.0, 2.0, 0.5)]


def test_the_progress_check_reads_position_as_before_when_turns_do_not_count():
    assert progress_sample(0.0) == [(1.0, 2.0)]


def test_a_goal_still_moving_is_left_alone():
    handled, node = stalled_goal(None)
    assert not handled
    assert node.goal_active and not node.backup_pending and node.failures == []

"""
ROS-dependent tests of a stalled goal in the explorer; run in the Humble container.

A goal given up for no progress with Oak not having moved at all queues the
explorer's own back-up before the next goal, since another Nav2 goal from the
same spot fails the same way. A goal on which Oak moved, just too little, does
not, unless backup_after_stall is set.
"""

import sys
from types import SimpleNamespace

from go2_auto_mapper.explorer import FrontierExplorer

# The clock the explorer reads (a test sim may have swapped it in).
CLOCK = sys.modules[FrontierExplorer.__module__].time


def stalled_goal(moved, is_escape=False, backup_after_stall=False):
    """Run the stalled-goal handler on a stub whose goal has moved `moved` meters."""
    messages, failures, cancels = [], [], []
    node = SimpleNamespace(
        goal_active=True, goal_sent_time=CLOCK.monotonic(), goal_timeout_sec=180.0,
        goal_progress=SimpleNamespace(window_sec=10.0),
        current_goal_handle=SimpleNamespace(cancel_goal_async=lambda: cancels.append(1)),
        goal_cancelled_for_scan=False, goal_cancelled_for_obstacle=False,
        goal_is_escape=is_escape, backup_pending=False,
        backup_after_stall=backup_after_stall,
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


def test_a_goal_still_moving_is_left_alone():
    handled, node = stalled_goal(None)
    assert not handled
    assert node.goal_active and not node.backup_pending and node.failures == []


def test_with_backup_after_stall_oak_that_crawled_backs_up_too():
    handled, node = stalled_goal(0.2, backup_after_stall=True)
    assert handled
    assert node.failures == ['no progress']
    assert node.backup_pending
    assert any('moved only 0.20 m' in m for m in node.messages)


def test_backup_after_stall_leaves_a_goal_still_moving_alone():
    handled, node = stalled_goal(None, backup_after_stall=True)
    assert not handled and not node.backup_pending


def test_backup_after_stall_does_not_back_up_after_a_timeout():
    # Gave up for time, not for no progress: Oak was moving, so no back-up.
    _, node = stalled_goal(None, backup_after_stall=True)
    node.goal_sent_time = CLOCK.monotonic() - 999.0
    node.record_goal_failure = lambda detail='timed out': node.failures.append(detail)
    handled = FrontierExplorer.handle_stalled_goal(node)
    assert handled and not node.backup_pending
    assert node.failures == ['timed out']

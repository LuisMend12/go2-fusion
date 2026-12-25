"""
ROS-dependent tests of trap_radius in the explorer; run in the Humble container.

A failed exploration goal sent from near where the last failed one was sent
from heads for open space at once, instead of waiting for stuck_failure_count
failures in a row.
"""

from types import SimpleNamespace

from go2_auto_mapper.explorer import FrontierExplorer


def explorer_stub(trap_radius=1.5):
    node = SimpleNamespace(
        trap_radius=trap_radius, stuck_failure_count=3, consecutive_failures=0,
        goal_start=None, last_failed_start=None, goal_is_escape=False,
        escape_spot=None, goal_frontier=None, escapes=[],
    )
    node.emit_goal_outcome = lambda *a: None
    node.blacklist_current_goal = lambda: None
    node.request_escape = node.escapes.append
    node.failed_from_trap_spot = lambda: FrontierExplorer.failed_from_trap_spot(node)
    return node


def fail_from(node, start):
    node.goal_start = start
    FrontierExplorer.record_goal_failure(node, 'no progress')


def test_a_second_failure_from_the_same_spot_escapes_at_once():
    node = explorer_stub()
    fail_from(node, (0.0, 0.0))
    assert node.escapes == []
    fail_from(node, (1.0, 0.5))
    assert node.escapes == ['second failed goal from the same spot']
    assert node.consecutive_failures == 0


def test_failures_from_different_spots_wait_for_the_usual_count():
    node = explorer_stub()
    fail_from(node, (0.0, 0.0))
    fail_from(node, (3.0, 0.0))
    assert node.escapes == []
    fail_from(node, (6.0, 0.0))
    assert node.escapes == ['3 goals failed in a row']


def test_after_a_trap_escape_counting_starts_afresh():
    node = explorer_stub()
    fail_from(node, (0.0, 0.0))
    fail_from(node, (0.2, 0.0))
    fail_from(node, (0.3, 0.0))     # first failure after the escape
    assert len(node.escapes) == 1


def test_off_by_default_behaviour_is_unchanged():
    node = explorer_stub(trap_radius=0.0)
    fail_from(node, (0.0, 0.0))
    fail_from(node, (0.0, 0.0))
    assert node.escapes == []
    fail_from(node, (0.0, 0.0))
    assert node.escapes == ['3 goals failed in a row']


def test_a_goal_with_no_known_start_is_not_a_trap():
    node = explorer_stub()
    fail_from(node, (0.0, 0.0))
    fail_from(node, None)
    assert node.escapes == []


def test_a_failed_escape_goal_does_not_count():
    node = explorer_stub()
    fail_from(node, (0.0, 0.0))
    node.goal_is_escape = True
    node.get_logger = lambda: SimpleNamespace(warn=lambda m: None)
    fail_from(node, (0.1, 0.0))
    node.goal_is_escape = False
    assert node.escapes == []
    assert node.last_failed_start == (0.0, 0.0)

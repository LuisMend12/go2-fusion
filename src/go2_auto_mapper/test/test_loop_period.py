"""
The "no usable goal" escape waits the same seconds whatever loop_period is.

ROS-dependent (imports the explorer); run in the Humble container.
"""

from go2_auto_mapper.explorer import no_goal_cycles_for


def test_default_period_keeps_two_loops():
    assert no_goal_cycles_for(2.0) == 2


def test_faster_loop_waits_the_same_seconds():
    assert no_goal_cycles_for(0.5) == 8
    assert no_goal_cycles_for(1.0) == 4


def test_uneven_period_rounds_up_to_at_least_the_same_wait():
    assert no_goal_cycles_for(0.3) * 0.3 >= 4.0


def test_slower_loop_never_drops_below_two_loops():
    assert no_goal_cycles_for(5.0) == 2

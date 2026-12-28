"""
backout_first backs Oak out before a goal when its own spot is too close to a wall.

Nav2's planner refuses to start a path from an inscribed or lethal cell, so
such a goal stalls where Oak stands. The explorer queues its own back-up
instead, but not twice from the same spot and not right after a back-up.
"""

import sys
from types import SimpleNamespace

from go2_auto_mapper.explorer import BACKUP_RETRY_SEC, FrontierExplorer

CLOCK = sys.modules[FrontierExplorer.__module__].time


def costmap(cost_here):
    """Build a 1 m square local costmap, 0.1 m cells, with `cost_here` at its middle."""
    data = [0] * 100
    data[5 * 10 + 5] = cost_here
    info = SimpleNamespace(width=10, height=10, resolution=0.1,
                           origin=SimpleNamespace(position=SimpleNamespace(x=0.0, y=0.0)))
    return SimpleNamespace(info=info, data=data)


def node_at(cost_here, view=True):
    warnings = []
    node = SimpleNamespace(backup_pending=False, last_backup_time=None,
                           last_backout_spot=None, warnings=warnings)
    grid = costmap(cost_here)
    node.local_view = (lambda: (grid, 0.55, 0.55, 0.0, 0.0)) if view else (lambda: None)
    node.get_logger = lambda: SimpleNamespace(warn=warnings.append)
    return node


def back_out(node, x=2.0, y=3.0):
    return FrontierExplorer.back_out_before_goal(node, x, y)


def test_inscribed_or_lethal_spot_backs_out_first():
    for cost in (99, 100):
        node = node_at(cost)
        assert back_out(node)
        assert node.backup_pending and node.last_backout_spot == (2.0, 3.0)
        assert any('backing out before the next goal' in w for w in node.warnings)


def test_clear_spot_or_no_costmap_sends_the_goal():
    for node in (node_at(98), node_at(0), node_at(-1), node_at(100, view=False)):
        assert not back_out(node)
        assert not node.backup_pending


def test_not_twice_from_the_same_spot():
    node = node_at(100)
    assert back_out(node)
    node.backup_pending = False
    assert not back_out(node, 2.1, 3.1)
    assert back_out(node, 2.5, 3.0)


def test_not_right_after_another_back_up():
    node = node_at(100)
    node.last_backup_time = CLOCK.monotonic()
    assert not back_out(node)
    node.last_backup_time -= BACKUP_RETRY_SEC + 0.1
    assert back_out(node)


def test_the_real_node_keeps_exploring_with_it_on():
    from oak_corridor import Sim
    sim = Sim(spin_status=4)
    sim.node.backout_first = True
    sim.run(120.0)
    assert sim.nav_goals
    assert not any('Exploration loop error' in msg for _, msg in sim.node.log)
    assert not sim.collided

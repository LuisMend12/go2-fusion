"""
backout_first backs Oak out before a goal when its body touches a wall.

Nav2's planner refuses to start a path when Oak's footprint touches a wall on
the global costmap, so such a goal stalls where Oak stands. The explorer checks
the body outline the same way and queues its own back-up instead, but not
twice from the same spot and not right after a back-up.
"""

import math
import sys
from array import array
from types import SimpleNamespace

from go2_auto_mapper.explorer import BACKUP_RETRY_SEC, FrontierExplorer
from go2_auto_mapper.obstacle_sensing import body_blocked

CLOCK = sys.modules[FrontierExplorer.__module__].time
LETHAL, INSCRIBED = 100, 99


def grid(walls=(), cost=LETHAL, size=60, resolution=0.05):
    """Build a 3 m square costmap centered on (0, 0) with `cost` at world points `walls`."""
    data = array('b', [0] * (size * size))
    half = size * resolution / 2.0
    for wx, wy in walls:
        gx = int(math.floor((wx + half) / resolution))
        gy = int(math.floor((wy + half) / resolution))
        data[gy * size + gx] = cost
    info = SimpleNamespace(width=size, height=size, resolution=resolution,
                           origin=SimpleNamespace(position=SimpleNamespace(x=-half, y=-half)))
    return SimpleNamespace(info=info, data=data, frame='map')


def test_open_floor_is_not_blocked():
    assert not body_blocked(grid(), 0.0, 0.0, 0.0)


def test_a_wall_on_the_body_outline_blocks_but_one_just_outside_does_not():
    # The nose edge is 0.36 m ahead; the left side 0.2 m to the left, on a
    # cell boundary, so that wall is two cells thick.
    assert body_blocked(grid([(0.36, 0.0)]), 0.0, 0.0, 0.0)
    assert body_blocked(grid([(-0.1, 0.19), (-0.1, 0.21)]), 0.0, 0.0, 0.0)
    assert not body_blocked(grid([(0.5, 0.0)]), 0.0, 0.0, 0.0)
    assert not body_blocked(grid([(0.0, 0.32)]), 0.0, 0.0, 0.0)


def test_heading_matters_for_the_long_body():
    # 0.45 m behind the center (two cells, it is a cell boundary): on the
    # tail edge facing +x, beside the body facing +y.
    wall = grid([(-0.44, 0.0), (-0.46, 0.0)])
    assert body_blocked(wall, 0.0, 0.0, 0.0)
    assert not body_blocked(wall, 0.0, 0.0, math.pi / 2)


def test_inscribed_center_or_off_the_grid_blocks():
    assert body_blocked(grid([(0.0, 0.0)], cost=INSCRIBED), 0.0, 0.0, 0.0)
    assert body_blocked(grid(), 1.3, 0.0, 0.0)


def node_on(costmap, pose=(0.0, 0.0, 0.0)):
    warnings = []
    node = SimpleNamespace(backup_pending=False, last_backup_time=None,
                           last_backout_spot=None, global_costmap=costmap, warnings=warnings)
    node.get_robot_pose = lambda frame: pose if frame == 'map' else None
    node.get_logger = lambda: SimpleNamespace(warn=warnings.append, info=warnings.append)
    return node


def back_out(node, x=2.0, y=3.0):
    return FrontierExplorer.back_out_before_goal(node, x, y)


def test_body_on_a_wall_backs_out_first():
    node = node_on(grid([(0.36, 0.0)]))
    assert back_out(node)
    assert node.backup_pending and node.last_backout_spot == (2.0, 3.0)
    assert any('backing out before the next goal' in w for w in node.warnings)


def test_clear_body_or_no_costmap_or_pose_sends_the_goal():
    for node in (node_on(grid()), node_on(None), node_on(grid([(0.36, 0.0)]), pose=None)):
        assert not back_out(node)
        assert not node.backup_pending


def test_not_twice_from_the_same_spot():
    node = node_on(grid([(0.36, 0.0)]))
    assert back_out(node)
    node.backup_pending = False
    assert not back_out(node, 2.1, 3.1)
    assert back_out(node, 2.5, 3.0)


def test_not_right_after_another_back_up():
    node = node_on(grid([(0.36, 0.0)]))
    node.last_backup_time = CLOCK.monotonic()
    assert not back_out(node)
    node.last_backup_time -= BACKUP_RETRY_SEC + 0.1
    assert back_out(node)


def test_costmap_patches_are_copied_into_the_kept_grid():
    full = grid()
    node = SimpleNamespace(global_costmap=None,
                           get_logger=lambda: SimpleNamespace(info=lambda _: None))
    msg = SimpleNamespace(info=full.info, data=full.data,
                          header=SimpleNamespace(frame_id='map'))
    FrontierExplorer.global_costmap_callback(node, msg)
    patch = SimpleNamespace(x=10, y=20, width=2, height=2, data=[LETHAL, 0, 0, LETHAL])
    FrontierExplorer.global_costmap_update_callback(node, patch)
    kept = node.global_costmap.data
    assert kept[20 * 60 + 10] == LETHAL and kept[21 * 60 + 11] == LETHAL
    assert kept[20 * 60 + 11] == 0 and sum(1 for v in kept if v) == 2
    FrontierExplorer.global_costmap_update_callback(
        node, SimpleNamespace(x=59, y=0, width=2, height=1, data=[1, 1]))
    assert sum(1 for v in kept if v) == 2


def test_the_real_node_keeps_exploring_with_it_on():
    from oak_corridor import Sim
    sim = Sim(spin_status=4)
    sim.node.backout_first = True
    sim.run(120.0)
    assert sim.nav_goals
    assert not any('Exploration loop error' in msg for _, msg in sim.node.log)
    assert not sim.collided

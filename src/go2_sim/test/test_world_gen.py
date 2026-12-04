"""Unit tests for go2_sim.world_gen, the random room and hallway worlds (no ROS or Gazebo)."""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from go2_sim import world_gen as wg  # noqa: E402
from go2_sim import world_tools as wt  # noqa: E402

SEEDS = range(6)


def test_the_same_seed_makes_the_same_world():
    assert wg.layout_sdf(wg.make_layout(4), 'gen_4') == wg.layout_sdf(wg.make_layout(4), 'gen_4')


def test_different_seeds_make_different_worlds():
    texts = {wg.layout_sdf(wg.make_layout(s), 'gen') for s in SEEDS}
    assert len(texts) == len(SEEDS)


@pytest.mark.parametrize('seed', SEEDS)
def test_layout_has_rooms_hallways_and_doors_oak_fits_through(seed):
    layout = wg.make_layout(seed)
    assert 4 <= len(layout.rooms) <= 9
    assert 1 <= len(layout.halls) <= 2
    assert all(wg.DOOR_MIN_M <= d.width <= wg.DOOR_MAX_M for d in layout.doors)
    # Every room has at least one door.
    for room in layout.rooms:
        assert any(wg.door_touches(d, room) for d in layout.doors), room


@pytest.mark.parametrize('seed', SEEDS)
def test_world_is_closed_and_every_room_and_hallway_is_reachable(seed):
    layout = wg.make_layout(seed)
    obstacles, skipped = wt.load_obstacles(wg.layout_sdf(layout, f'gen_{seed}'))
    assert skipped == []
    grid = wt.rasterize(obstacles)
    inside = wt.interior_mask(grid)
    # The building's floor is one closed area that holds the middle of every
    # room and hallway; a sealed-off room would be a separate area.
    for x0, y0, x1, y1 in layout.rooms + layout.halls:
        r, c = grid.world_to_cell((x0 + x1) / 2, (y0 + y1) / 2)
        assert inside[r, c], (x0, y0, x1, y1)
    r, c = grid.world_to_cell(-0.6, -0.6)
    assert not inside[r, c]                     # outside the outer wall
    area = inside.sum() * grid.resolution ** 2
    assert 0.8 * layout.width * layout.height < area <= layout.width * layout.height


def test_world_size_is_about_twenty_meters():
    layout = wg.make_layout(0)
    assert (layout.width, layout.height) == (20.0, 20.0)


def test_command_line_writes_one_world_per_seed(tmp_path):
    wg.main(['--seeds', '3-5', '--out', str(tmp_path)])
    names = sorted(os.listdir(tmp_path))
    assert names == ['gen_rooms_003.sdf', 'gen_rooms_004.sdf', 'gen_rooms_005.sdf']
    with open(os.path.join(tmp_path, names[0])) as f:
        assert wt.world_name(f.read()) == 'gen_rooms_003'

import math
import random

from go2_auto_mapper.frontier_scoring import (
    OCCUPIED_THRESHOLD,
    count_revealed_unknown,
    count_revealed_unknown_grid,
    grid_array,
    near_wall_mask,
    ray_steps,
)
from oak_corridor import Sim

FREE, WALL, UNKNOWN = 0, 100, -1


def random_map(width, height, seed):
    rng = random.Random(seed)
    return [rng.choice((FREE, FREE, FREE, UNKNOWN, UNKNOWN, WALL))
            for _ in range(width * height)]


def wall_within(data, width, height, gx, gy, radius):
    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            x, y = gx + dx, gy + dy
            if (dx * dx + dy * dy <= radius * radius
                    and 0 <= x < width and 0 <= y < height
                    and data[y * width + x] >= OCCUPIED_THRESHOLD):
                return True
    return False


def test_wall_mask_matches_the_cell_by_cell_check():
    width, height = 37, 23
    for seed, radius in ((1, 1), (2, 3), (3, 10)):
        data = random_map(width, height, seed)
        mask = near_wall_mask(grid_array(data, width, height), radius)
        for gy in range(height):
            for gx in range(width):
                assert mask[gy, gx] == wall_within(data, width, height, gx, gy, radius)


def test_numpy_rays_count_the_same_unknown_cells():
    width, height = 60, 45
    data = random_map(width, height, 7)
    # Mostly free, so rays travel far before a wall stops them.
    data = [FREE if v == WALL and (i % 5) else v for i, v in enumerate(data)]
    grid = grid_array(data, width, height)
    for range_cells, rays in ((10, 72), (80, 48)):
        steps = ray_steps(range_cells, rays)
        for gx, gy in ((0, 0), (59, 44), (30, 22), (3, 40), (57, 2), (12, 31)):
            assert count_revealed_unknown_grid(grid, gx, gy, steps) == \
                count_revealed_unknown(data, width, height, gx, gy, range_cells, rays)


def first_goal(fast):
    sim = Sim(spin_status=4, start=(0.0, 0.0, math.radians(60.0)))
    sim.node.fast_frontier_choice = fast
    sim.run(120.0)
    return sim.nav_goals


def test_fast_choice_sends_the_same_first_goal_in_the_corridor():
    slow, fast = first_goal(False), first_goal(True)
    assert fast, 'no goal sent with fast_frontier_choice'
    assert fast[0] == slow[0]

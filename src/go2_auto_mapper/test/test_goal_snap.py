from go2_auto_mapper.goal_snap import is_free, snap_goal

FREE, WALL, UNKNOWN = 0, 100, -1


def make_grid(width, height, fill=FREE):
    return [fill] * (width * height)


def put(data, width, x0, x1, y0, y1, value):
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            data[y * width + x] = value


def room(width=40, height=20):
    data = make_grid(width, height)
    put(data, width, 0, width - 1, 0, 0, WALL)
    put(data, width, 0, width - 1, height - 1, height - 1, WALL)
    put(data, width, 0, 0, 0, height - 1, WALL)
    put(data, width, width - 1, width - 1, 0, height - 1, WALL)
    return data


def test_reachable_goal_stays_put():
    data = room()

    assert snap_goal(data, 40, 20, (5, 10), (30, 10), wall_gap=3, radius=10) == (30, 10)


def test_goal_hugging_a_wall_moves_off_it():
    data = room()

    x, y = snap_goal(data, 40, 20, (5, 10), (30, 1), wall_gap=3, radius=10)

    assert (x, y) == (30, 4)


def test_goal_in_unknown_moves_to_the_known_edge():
    # Right part of the room unseen: the goal sits 3 cells into it.
    data = room()
    put(data, 40, 25, 38, 1, 18, UNKNOWN)

    x, y = snap_goal(data, 40, 20, (5, 10), (27, 10), wall_gap=3, radius=10)

    assert (x, y) == (24, 10)


def test_goal_behind_a_gap_too_narrow_for_oak_moves_to_oak_side():
    # Wall across x=20 with a 2-cell gap: wide enough to see through, not
    # for Oak with a 3-cell gap to each side.
    data = room()
    put(data, 40, 20, 20, 1, 18, WALL)
    put(data, 40, 20, 20, 9, 10, FREE)

    x, y = snap_goal(data, 40, 20, (5, 10), (25, 10), wall_gap=3, radius=10)

    assert x < 20


def test_nothing_reachable_within_radius_gives_none():
    data = room()
    put(data, 40, 20, 20, 1, 18, WALL)

    assert snap_goal(data, 40, 20, (5, 10), (35, 10), wall_gap=3, radius=5) is None


def test_oak_pressed_against_a_wall_can_still_leave():
    data = room()

    assert snap_goal(data, 40, 20, (1, 1), (30, 10), wall_gap=3, radius=5) == (30, 10)


def test_oak_on_unknown_cell_gives_none():
    data = room()
    put(data, 40, 4, 6, 9, 11, UNKNOWN)

    assert snap_goal(data, 40, 20, (5, 10), (30, 10), wall_gap=3, radius=5) is None


def test_is_free_reads_known_free_floor_only():
    data = room()
    data[10 * 40 + 5] = UNKNOWN

    assert is_free(data, 40, 20, (6, 10))
    assert not is_free(data, 40, 20, (5, 10))   # unknown
    assert not is_free(data, 40, 20, (0, 10))   # wall
    assert not is_free(data, 40, 20, (40, 10))  # off the map
    assert not is_free(data, 40, 20, (-1, 10))

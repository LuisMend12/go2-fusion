"""
ROS-dependent tests of goal_snap_skip in the explorer; run in the Humble container.

With goal snap on and goal_snap_skip set, a goal with nothing Oak can reach
near it is avoided like a failed goal instead of sent as is.
"""

from types import SimpleNamespace

from go2_auto_mapper.explorer import FrontierExplorer

FREE, WALL, UNKNOWN = 0, 100, -1
WIDTH, HEIGHT, RES = 40, 20, 0.1


def put(data, x0, x1, y0, y1, value):
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            data[y * WIDTH + x] = value


def walled_box_map():
    """A room with a closed box at x 25..35, y 5..15: its inside is free but
    not joined to the rest of the room."""
    data = [FREE] * (WIDTH * HEIGHT)
    put(data, 0, WIDTH - 1, 0, 0, WALL)
    put(data, 0, WIDTH - 1, HEIGHT - 1, HEIGHT - 1, WALL)
    put(data, 0, 0, 0, HEIGHT - 1, WALL)
    put(data, WIDTH - 1, WIDTH - 1, 0, HEIGHT - 1, WALL)
    put(data, 25, 35, 5, 5, WALL)
    put(data, 25, 35, 15, 15, WALL)
    put(data, 25, 25, 5, 15, WALL)
    put(data, 35, 35, 5, 15, WALL)
    return data


def explorer_stub(skip, data=None):
    messages = []
    node = SimpleNamespace(
        goal_snap_radius=0.3, goal_snap_wall_gap=0.2, goal_snap_skip=skip,
        failed_goals=[], failed_goal_cooldown_sec=60.0, messages=messages,
        map=SimpleNamespace(
            data=data if data is not None else walled_box_map(),
            info=SimpleNamespace(resolution=RES, width=WIDTH, height=HEIGHT)),
    )
    logger = SimpleNamespace(info=lambda m, **k: messages.append(m))
    node.get_logger = lambda: logger
    node.world_to_grid = lambda x, y: (round(x / RES), round(y / RES))
    node.grid_to_world = lambda x, y: (x * RES, y * RES)
    return node


def snap(node, goal_x, goal_y, robot=(0.5, 1.0)):
    return FrontierExplorer.snap_to_reachable(node, robot[0], robot[1], goal_x, goal_y)


def test_an_unreachable_goal_is_skipped_and_avoided():
    node = explorer_stub(skip=True)

    assert snap(node, 3.0, 1.0) is None
    assert [(x, y) for x, y, _ in node.failed_goals] == [(3.0, 1.0)]
    assert 'skipping it for 60 s' in node.messages[-1]


def test_without_skip_an_unreachable_goal_is_sent_as_is():
    node = explorer_stub(skip=False)

    assert snap(node, 3.0, 1.0) == (3.0, 1.0)
    assert node.failed_goals == []
    assert 'sending it as is' in node.messages[-1]


def test_a_reachable_goal_is_not_skipped():
    node = explorer_stub(skip=True)

    assert snap(node, 1.5, 1.0) == (1.5, 1.0)
    assert node.failed_goals == []


def test_oak_off_known_floor_sends_the_goal_as_is():
    # Oak's own cell unknown: every goal would look unreachable, so none
    # is skipped.
    data = walled_box_map()
    put(data, 5, 5, 10, 10, UNKNOWN)
    node = explorer_stub(skip=True, data=data)

    assert snap(node, 3.0, 1.0) == (3.0, 1.0)
    assert node.failed_goals == []

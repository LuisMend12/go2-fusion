"""
ROS-dependent tests of the path check before a goal; run in the Humble container.

With path_check_gap above 0 the explorer asks Nav2's planner for a path to the
chosen goal first. A path ending within the gap sends the goal; a path that
stops short (the planner's 3 m tolerance) or no path skips it for a while; no
answer in time sends it anyway.
"""

import math
import sys
from types import SimpleNamespace

from geometry_msgs.msg import PoseStamped
from go2_auto_mapper.explorer import PATH_CHECK_TIMEOUT_SEC, FrontierExplorer

CLOCK = sys.modules[FrontierExplorer.__module__].time
GOAL = (-1.0, 2.0, 2.0, 12, [(1, 2)])  # (score, x, y, size, frontier)


class Future:
    def __init__(self, value):
        self.value = value
        self.callbacks = []

    def result(self):
        return self.value

    def add_done_callback(self, callback):
        callback(self)


def planner(path_end, status=4, ready=True):
    """A path client whose plan ends at `path_end` (None: an empty path)."""
    sent = []
    poses = [] if path_end is None else [
        SimpleNamespace(pose=SimpleNamespace(position=SimpleNamespace(x=path_end[0],
                                                                      y=path_end[1])))]
    answer = SimpleNamespace(status=status, result=SimpleNamespace(
        path=SimpleNamespace(poses=poses)))
    handle = SimpleNamespace(accepted=True, get_result_async=lambda: Future(answer))

    def send_goal_async(request):
        sent.append(request)
        return Future(handle)
    return SimpleNamespace(server_is_ready=lambda: ready, send_goal_async=send_goal_async,
                           sent=sent)


def node_with(client, gap=0.5):
    messages, dispatched = [], []
    node = SimpleNamespace(
        path_check_gap=gap, goal_path_check=None, path_client=client, failed_goals=[],
        failed_goal_cooldown_sec=60.0, messages=messages, dispatched=dispatched,
    )
    node.make_goal_pose = lambda x, y: PoseStamped()
    node.get_logger = lambda: SimpleNamespace(info=messages.append, warn=messages.append)
    node.dispatch_goal = lambda rx, ry, goal: dispatched.append(goal)
    return node


def check(node):
    started = FrontierExplorer.start_goal_path_check(node, GOAL)
    if started:
        FrontierExplorer.finish_goal_path_check(node, 0.0, 0.0)
    return started


def test_a_path_that_reaches_the_goal_sends_it():
    node = node_with(planner((2.2, 2.0)))
    assert check(node)
    assert node.dispatched == [GOAL] and node.failed_goals == [] and node.goal_path_check is None


def test_a_path_that_stops_short_skips_the_goal_for_a_while():
    node = node_with(planner((2.0, 0.5)))
    assert check(node)
    assert node.dispatched == []
    assert [(x, y) for x, y, _ in node.failed_goals] == [(2.0, 2.0)]
    assert any('1.50 m short' in m for m in node.messages)


def test_no_path_skips_the_goal():
    for client in (planner(None), planner((2.0, 2.0), status=6)):
        node = node_with(client)
        check(node)
        assert node.dispatched == [] and len(node.failed_goals) == 1


def test_off_or_planner_down_sends_without_checking():
    assert not FrontierExplorer.start_goal_path_check(node_with(planner(None), gap=0.0), GOAL)
    down = planner(None, ready=False)
    assert not FrontierExplorer.start_goal_path_check(node_with(down), GOAL)
    assert down.sent == []


def test_the_loop_waits_for_the_answer_then_sends_after_the_timeout():
    node = node_with(planner((2.0, 2.0)))
    node.goal_path_check = {'goal': GOAL, 'started': CLOCK.monotonic(), 'gap': None}
    FrontierExplorer.finish_goal_path_check(node, 0.0, 0.0)
    assert node.goal_path_check is not None and node.dispatched == []
    node.goal_path_check['started'] -= PATH_CHECK_TIMEOUT_SEC + 0.1
    FrontierExplorer.finish_goal_path_check(node, 0.0, 0.0)
    assert node.dispatched == [GOAL] and node.goal_path_check is None


def test_a_stale_check_is_dropped_so_the_goal_is_picked_again():
    node = node_with(planner((2.0, 2.0)))
    node.goal_path_check = {'goal': GOAL, 'started': CLOCK.monotonic() - 60.0, 'gap': 0.1}
    FrontierExplorer.finish_goal_path_check(node, 0.0, 0.0)
    assert node.dispatched == [] and node.failed_goals == [] and node.goal_path_check is None


def test_gap_is_measured_from_the_end_of_the_path():
    node = node_with(planner((2.0 + 0.3, 2.0 + 0.4)))
    FrontierExplorer.start_goal_path_check(node, GOAL)
    assert math.isclose(node.goal_path_check['gap'], 0.5)


def test_the_real_node_sends_goals_with_the_check_on_and_socialnav_off():
    # The corridor's planner never answers, so each goal waits out the timeout and goes.
    from oak_corridor import Sim
    sim = Sim()
    sim.node.path_check_gap = 0.5
    sim.run(60.0)
    assert sim.nav_goals
    assert not any('Exploration loop error' in msg for _, msg in sim.node.log)
    assert any('Path check: no answer' in msg for _, msg in sim.node.log)

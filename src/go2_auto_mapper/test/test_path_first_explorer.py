"""
ROS-dependent tests of check_path_first in the explorer; run in the Humble container.

With check_path_first on, a goal Nav2's planner has no path to is never driven
to: it is skipped like a failed goal, and a run of such goals sends Oak to open
space. A goal with a path goes to Nav2 as before.
"""

from concurrent.futures import Future
from types import SimpleNamespace

import oak_corridor as oc
import test_finish_with_unreachable_frontier as tf
from ros_stubs import Auto
from go2_auto_mapper.path_first import PathFirst

ex = oc.ex      # the explorer module the corridor sim drives
FrontierExplorer = ex.FrontierExplorer
GOAL = (0.5, 2.0, 3.0, 40, 'frontier')


def explorer_stub():
    messages, sent, escapes = [], [], []
    node = SimpleNamespace(path_first=PathFirst(True), failed_goals=[],
                           messages=messages, sent=sent, escapes=escapes)
    node.get_logger = lambda: SimpleNamespace(info=messages.append)
    node.send_selected = lambda selected, x, y: sent.append(selected)
    node.request_escape = escapes.append
    return node


def answer(node, result):
    node.path_first.ask(GOAL, ex.time.monotonic())['result'] = result
    return FrontierExplorer.act_on_path_answer(node, 0.0, 0.0)


def test_a_goal_with_a_path_is_sent():
    node = explorer_stub()
    assert answer(node, True) is True
    assert node.sent == [GOAL] and node.failed_goals == []


def test_a_goal_without_a_path_is_skipped_and_another_chosen_now():
    node = explorer_stub()
    assert answer(node, False) is False
    assert node.sent == []
    assert [(x, y) for x, y, _ in node.failed_goals] == [(2.0, 3.0)]
    assert 'no path' in node.messages[-1]


def test_three_goals_without_a_path_send_oak_to_open_space():
    node = explorer_stub()
    done = [answer(node, False) for _ in range(3)]
    assert done == [False, False, True]
    assert len(node.escapes) == 1


class PathCheckedRun(tf.Run):
    """
    Run the half-mapped corridor room with check_path_first on.

    The planner has a path only where `reachable(x, y)` says so.
    """

    def __init__(self, reachable):
        real = ex.FrontierExplorer.declare_parameter

        def declare(node, name, value=None, *rest):
            return real(node, name, True if name == 'check_path_first' else value, *rest)
        ex.FrontierExplorer.declare_parameter = declare
        try:
            super().__init__(oc.World())
        finally:
            del ex.FrontierExplorer.declare_parameter   # back to the inherited one
        self.reachable = reachable
        self.path_questions = []
        self.ask_times = []

    def server(self, name):
        if name != '/compute_path_to_pose':
            return super().server(name)
        sim = self

        def send_goal_async(goal):
            position = goal.goal.pose.position
            ok = sim.reachable(position.x, position.y)
            sim.path_questions.append((round(position.x, 3), round(position.y, 3), ok))
            sim.ask_times.append(sim.clock.t)
            result = Future()
            result.set_result(Auto(status=4 if ok else 6, result=Auto(
                path=Auto(poses=[position] if ok else []))))
            handle = Future()
            handle.set_result(Auto(accepted=True, get_result_async=lambda: result))
            return handle

        return Auto(server_is_ready=lambda: True, send_goal_async=send_goal_async,
                    wait_for_server=lambda **_: True)


def test_explorer_never_drives_to_goals_the_planner_has_no_path_to():
    run = PathCheckedRun(lambda x, y: y > 0.0)
    run.run(240.0)
    assert run.node.path_first.enabled
    refused = {(x, y) for x, y, ok in run.path_questions if not ok}
    assert refused, f'no goal the planner refuses was chosen: {run.path_questions}'
    driven = {(round(x, 3), round(y, 3)) for _, x, y in run.nav_goals}
    assert not refused & driven
    assert run.count_log('no path') >= len(refused)
    assert not run.collided


def test_a_goal_with_a_path_goes_to_nav2_within_the_same_second():
    run = PathCheckedRun(lambda x, y: True)
    run.run(60.0)
    assert run.path_questions and run.nav_goals, 'no goal was asked about or sent'
    x, y, _ok = run.path_questions[0]
    t, gx, gy = run.nav_goals[0]
    assert (round(gx, 3), round(gy, 3)) == (x, y)
    assert t - run.ask_times[0] < 1.0

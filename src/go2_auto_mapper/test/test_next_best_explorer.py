"""
ROS-dependent tests of next_best_goals; run in the Humble container.

With next_best_goals above 0 the explorer asks Nav2's planner for a path to
the chosen goal first. A path sends it. No path chooses again without that
goal, up to next_best_goals goals, and if none has a path the first goes
anyway. No answer from the planner sends the goal, as without the check.
"""

import sys
from types import SimpleNamespace

from go2_auto_mapper.explorer import NEXT_BEST_ANSWER_SEC, FrontierExplorer
from go2_auto_mapper.next_best import GoalDecision

CLOCK = sys.modules[FrontierExplorer.__module__].time

# (score, x, y, size, frontier), best first.
A = (3.0, 2.0, 0.0, 12, 'A')
B = (2.0, 0.0, 3.0, 10, 'B')
C = (1.0, -3.0, 0.0, 8, 'C')
D = (0.5, 0.0, -3.0, 6, 'D')

BOUND = ('start_goal_decision', 'on_path_answer', 'wait_for_path_answer',
         'finish_goal_decision', 'can_dispatch_now', 'is_goal_blacklisted')


def node_with(goals, max_goals=3, ready=True):
    """A stub explorer whose frontier choice takes the best goal not set aside."""
    node = SimpleNamespace(
        next_best_goals=max_goals, socialnav_mode='off', goal_decision=None,
        path_client=SimpleNamespace(server_is_ready=lambda: ready),
        shutting_down=False, recovery_fault=None, recovery_move=None,
        maneuver_active=False, goal_active=False,
        failed_goals=[], failed_goal_cooldown_sec=60.0, failed_goal_radius=0.5,
        log=[], asked=[], sent=[],
    )
    for name in BOUND:
        setattr(node, name, getattr(FrontierExplorer, name).__get__(node))
    node.get_logger = lambda: SimpleNamespace(info=node.log.append, warn=node.log.append)
    node.find_frontiers = lambda: []
    node.choose_frontier = lambda _f, _x, _y: next(
        (g for g in goals if not node.is_goal_blacklisted(g[1], g[2])), None)
    node.ask_planner = lambda decision: node.asked.append(decision.current)
    node.dispatch_goal = lambda _x, _y, goal: node.sent.append(goal)
    return node


def answer(node, found):
    node.on_path_answer(node.goal_decision, found)


def test_a_goal_with_a_path_goes_out_at_once():
    node = node_with([A, B])
    assert node.start_goal_decision(0.0, 0.0, A)
    answer(node, True)
    assert node.asked == [A] and node.sent == [A] and node.goal_decision is None


def test_no_path_checks_the_next_best_goal():
    node = node_with([A, B, C])
    node.start_goal_decision(0.0, 0.0, A)
    answer(node, False)
    answer(node, True)
    assert node.asked == [A, B] and node.sent == [B]
    assert any('no path to x=2.00, y=0.00' in m for m in node.log)


def test_no_path_to_any_of_three_sends_the_first_anyway():
    node = node_with([A, B, C, D])
    node.start_goal_decision(0.0, 0.0, A)
    for _ in range(3):
        answer(node, False)
    assert node.asked == [A, B, C] and node.sent == [A]
    assert any('no path to any of 3' in m for m in node.log)


def test_no_other_goal_sends_the_first_anyway():
    node = node_with([A])
    node.start_goal_decision(0.0, 0.0, A)
    answer(node, False)
    assert node.sent == [A] and node.goal_decision is None


def test_no_usable_answer_sends_the_goal_being_checked():
    node = node_with([A, B])
    node.start_goal_decision(0.0, 0.0, A)
    answer(node, False)
    answer(node, None)
    assert node.sent == [B]


def test_goals_set_aside_come_back_once_the_choice_is_over():
    node = node_with([A, B])
    node.start_goal_decision(0.0, 0.0, A)
    answer(node, False)
    assert node.is_goal_blacklisted(2.0, 0.0)
    answer(node, True)
    assert not node.is_goal_blacklisted(2.0, 0.0) and node.failed_goals == []


def test_a_stale_answer_is_ignored():
    node = node_with([A, B])
    node.start_goal_decision(0.0, 0.0, A)
    old = node.goal_decision
    node.goal_decision = None
    node.on_path_answer(old, True)
    assert node.sent == []


def test_nothing_goes_out_if_something_else_took_over_oak():
    node = node_with([A, B])
    node.start_goal_decision(0.0, 0.0, A)
    node.recovery_move = 'backing up'
    answer(node, True)
    assert node.sent == [] and node.goal_decision is None


def test_the_loop_sends_the_goal_if_the_planner_stays_silent():
    node = node_with([A, B])
    node.start_goal_decision(0.0, 0.0, A)
    node.wait_for_path_answer()
    assert node.sent == []
    node.goal_decision.asked_at -= NEXT_BEST_ANSWER_SEC + 0.1
    node.wait_for_path_answer()
    assert node.sent == [A] and node.goal_decision is None


def test_off_by_default_or_planner_down_sends_without_asking():
    assert not node_with([A], max_goals=0).start_goal_decision(0.0, 0.0, A)
    assert not node_with([A], ready=False).start_goal_decision(0.0, 0.0, A)
    social = node_with([A])
    social.socialnav_mode = 'active'
    assert not social.start_goal_decision(0.0, 0.0, A)


def test_goal_decision_counts_goals_with_no_path():
    decision = GoalDecision(A, (0.0, 0.0), 0.0, 2)
    decision.mark_no_path()
    assert decision.can_try_another()
    decision.try_next(B, 1.0)
    decision.mark_no_path()
    assert not decision.can_try_another()
    assert decision.first == A and decision.current == B and decision.asked_at == 1.0
    assert decision.excludes(2.1, 0.0, 0.5) and not decision.excludes(5.0, 5.0, 0.5)


def test_the_real_node_sends_goals_with_next_best_on():
    # The corridor's planner never answers, so each goal waits out the timeout and goes.
    from oak_corridor import Sim
    sim = Sim()
    sim.node.next_best_goals = 3
    sim.run(60.0)
    assert sim.nav_goals
    assert not any('Exploration loop error' in msg for _, msg in sim.node.log)
    assert any('Next-best goal: no answer' in msg for _, msg in sim.node.log)

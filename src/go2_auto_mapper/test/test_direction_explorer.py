"""
ROS-dependent tests of the direction facts in the navigation log; run in the Humble container.

Every finished scan keeps what the map and lidar say each way, and each goal
line carries those facts, the direction the goal lies in, and whether the goal
was picked at random.
"""

import math
from types import SimpleNamespace

from go2_auto_mapper.explorer import FrontierExplorer


class FakeNavLog:
    def __init__(self):
        self.sent = []

    def goal_sent(self, robot, target, known_cells, frontier_size, score, jpeg=None,
                  extra=None):
        self.sent.append(dict(robot=robot, target=target, extra=extra))


def stub(nav_log=None, facts=(0.0, 0.0, [{'heading_deg': 22.5, 'unknown_cells': 3,
                                          'free_m': 2.0}] * 8)):
    node = SimpleNamespace(
        nav_log=nav_log, direction_scan=None, goal_was_random=False,
        scene_ranker=None, scene_scan_id=0, vlm_client=None,
        map=SimpleNamespace(data=[0, 0, -1, 100]),
    )
    warnings = []
    node.get_logger = lambda: SimpleNamespace(warn=warnings.append, info=lambda m: None)
    node.warnings = warnings
    node.scene_facts = lambda: facts
    node.goal_log_extra = lambda x, y: FrontierExplorer.goal_log_extra(node, x, y)
    return node


def test_a_finished_scan_keeps_the_direction_facts_when_logging():
    node = stub(nav_log=FakeNavLog())
    FrontierExplorer.remember_direction_facts(node)
    when, x, y, facts = node.direction_scan
    assert (x, y) == (0.0, 0.0) and len(facts) == 8 and when > 0


def test_no_facts_are_kept_without_a_navigation_log():
    node = stub(nav_log=None)
    FrontierExplorer.remember_direction_facts(node)
    assert node.direction_scan is None


def test_no_facts_are_kept_without_a_map_or_pose():
    node = stub(nav_log=FakeNavLog(), facts=None)
    FrontierExplorer.remember_direction_facts(node)
    assert node.direction_scan is None


def test_the_goal_line_carries_the_facts_and_the_random_flag():
    log = FakeNavLog()
    node = stub(nav_log=log)
    FrontierExplorer.remember_direction_facts(node)
    node.goal_was_random = True
    FrontierExplorer.log_goal_sent(node, 0.0, 0.0, 0.0, 2.0, 5, -10.0)
    extra = log.sent[0]['extra']
    assert extra['random_goal'] is True
    assert extra['directions']['goal_direction'] == 2          # straight north
    assert len(extra['directions']['facts']) == 8
    assert node.goal_was_random is False                         # used once


def test_the_goal_line_has_no_directions_before_the_first_scan():
    log = FakeNavLog()
    node = stub(nav_log=log)
    FrontierExplorer.log_goal_sent(node, 0.0, 0.0, 1.0, 0.0, 5, -10.0)
    assert log.sent[0]['extra'] == {'random_goal': False}


def test_describe_mode_adds_the_scan_descriptions():
    log = FakeNavLog()
    node = stub(nav_log=log)
    node.scene_ranker = SimpleNamespace(descriptions_for=lambda scan_id: {0: 'a hallway'})
    node.scene_scan_id = 4
    node.views = None
    FrontierExplorer.remember_direction_facts(node)
    FrontierExplorer.log_goal_sent(node, 0.0, 0.0, 1.0, 0.1, 5, -10.0)
    facts = log.sent[0]['extra']['directions']['facts']
    assert facts[0]['description'] == 'a hallway'
    assert facts[1]['description'] is None
    assert math.isfinite(log.sent[0]['extra']['directions']['scan_age_sec'])


# --- the learned scorer in goal choice ------------------------------------------

POOL = [(-50.0, 3.0, 0.1, 'east'), (-40.0, -0.3, 2.0, 'north')]


def scorer_stub(facts=(0.0, 0.0, [{'heading_deg': 22.5, 'unknown_cells': 3,
                                   'free_m': 2.0}] * 8)):
    node = stub(facts=facts)
    node.scorer_weights = (0.0, 0.0, 0.0, 1.0, 0.0)   # goal-spot unknown only
    node.scorer_fallback_warned = False
    return node


def test_the_line_rescores_the_pool_when_it_has_facts():
    node = scorer_stub()
    pool = FrontierExplorer.score_with_line(node, POOL, [100, 900])
    assert [c[0] for c in pool] == [-100.0, -900.0]
    assert min(pool)[3] == 'north'


def test_without_facts_the_pool_keeps_map_score_and_says_so_once():
    node = scorer_stub(facts=None)
    assert FrontierExplorer.score_with_line(node, POOL, [100, 900]) == POOL
    assert FrontierExplorer.score_with_line(node, POOL, [100, 900]) == POOL
    assert len(node.warnings) == 1

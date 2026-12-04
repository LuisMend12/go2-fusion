"""Tests of the direction facts logged per goal and of the random goal pick (no ROS)."""

import json
import math
import os
import random

from go2_auto_mapper.direction_log import direction_record, pick_goal
from go2_auto_mapper.nav_log import NavLog


def facts8():
    return [{'heading_deg': 22.5 + 45 * i, 'unknown_cells': 10 * i, 'free_m': 1.0 + i}
            for i in range(8)]


# --- the record written with each goal ----------------------------------------

def test_record_names_the_direction_the_goal_lies_in_from_the_scan_spot():
    # Scan made at (1, 1); the goal is 3 m north of it, at 90 degrees, the
    # lower edge of direction 2 (90-135 degrees).
    record = direction_record((100.0, 1.0, 1.0, facts8()), (1.0, 4.0), now=103.5, bins=8)
    assert record['goal_direction'] == 2
    assert record['scan_xy'] == [1.0, 1.0]
    assert record['scan_age_sec'] == 3.5
    assert math.isclose(record['goal_distance_m'], 3.0)
    assert [f['unknown_cells'] for f in record['facts']] == [10 * i for i in range(8)]


def test_record_adds_descriptions_where_there_are_some():
    record = direction_record((0.0, 0.0, 0.0, facts8()), (1.0, 0.1), now=0.0, bins=8,
                              descriptions={0: 'an open doorway', 5: 'a wall'})
    assert record['goal_direction'] == 0
    assert record['facts'][0]['description'] == 'an open doorway'
    assert record['facts'][5]['description'] == 'a wall'
    assert record['facts'][1]['description'] is None


def test_record_leaves_out_descriptions_without_describe_mode():
    record = direction_record((0.0, 0.0, 0.0, facts8()), (1.0, 0.0), now=0.0, bins=8)
    assert 'description' not in record['facts'][0]


def test_record_does_not_change_the_facts_it_was_given():
    facts = facts8()
    direction_record((0.0, 0.0, 0.0, facts), (1.0, 0.0), now=0.0, bins=8,
                     descriptions={0: 'a hallway'})
    assert 'description' not in facts[0]


def test_record_is_plain_json():
    record = direction_record((0.0, 0.0, 0.0, facts8()), (-2.0, -2.0), now=1.0, bins=8)
    assert json.loads(json.dumps(record)) == record


# --- the random goal pick ----------------------------------------------------

# (score, x, y, ...); lower is better, so the best is the -120 one.
POOL = [(-100.0, 1.0, 0.0), (-120.0, -1.0, 0.0), (-50.0, 0.0, 2.0)]


def test_without_a_random_share_the_best_goal_wins():
    best, was_random = pick_goal(POOL, 0.0, random.Random(1))
    assert best == POOL[1] and not was_random


def test_with_a_full_random_share_any_goal_of_the_pool_can_win():
    rng = random.Random(3)
    picks = {pick_goal(POOL, 1.0, rng) for _ in range(60)}
    assert {p for p, _ in picks} == set(POOL)
    assert all(was_random for _, was_random in picks)


def test_a_seeded_pick_repeats():
    rng_a, rng_b = random.Random(7), random.Random(7)
    a = [pick_goal(POOL, 0.3, rng_a) for _ in range(50)]
    b = [pick_goal(POOL, 0.3, rng_b) for _ in range(50)]
    assert a == b


def test_the_random_share_is_roughly_kept():
    rng = random.Random(11)
    hits = sum(pick_goal(POOL, 0.3, rng)[1] for _ in range(2000))
    assert 500 < hits < 700


def test_a_single_goal_is_never_counted_as_random():
    assert pick_goal(POOL[:1], 1.0, random.Random(1)) == (POOL[0], False)


# --- the navigation log carries the extra fields ------------------------------

def test_nav_log_writes_extra_fields_on_the_goal(tmp_path):
    log = NavLog(str(tmp_path))
    log.goal_sent((0.0, 0.0), (1.0, 0.0), 100, 5, -10.0,
                  extra={'random_goal': True, 'directions': {'goal_direction': 0}})
    log.finish(150)
    with open(os.path.join(tmp_path, 'goals.jsonl')) as f:
        goal = json.loads(f.readline())
    assert goal['random_goal'] is True
    assert goal['directions'] == {'goal_direction': 0}
    assert goal['revealed_cells'] == 50

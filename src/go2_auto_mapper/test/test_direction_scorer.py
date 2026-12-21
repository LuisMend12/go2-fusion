"""Tests of the learned direction scorer's goal ranking (no ROS)."""

import math

import pytest

from go2_auto_mapper.direction_scorer import learned_pool, parse_weights, predicted_reveal


def facts8(free_m=2.0):
    return [{'heading_deg': 22.5 + 45 * i, 'unknown_cells': 10 * i, 'free_m': free_m}
            for i in range(8)]


# (score, x, y, ...rest); the rest must come through unchanged.
EAST = (-50.0, 3.0, 0.1, 'east')
NORTH = (-40.0, -0.3, 2.0, 'north')   # bearing about 98 degrees: direction 2


# --- the weights parameter ---------------------------------------------------

def test_no_weights_means_the_scorer_is_off():
    assert parse_weights('') is None
    assert parse_weights('   ') is None


def test_weights_are_four_inputs_and_a_constant():
    weights = parse_weights('-1.66, 970.04,-28.84,4.12,-3378')
    assert weights == (-1.66, 970.04, -28.84, 4.12, -3378.0)


def test_weights_can_add_the_two_log_inputs():
    weights = parse_weights('0.26,25.8,-89.6,0.199,458.7,-29.0,-300')
    assert weights == (0.26, 25.8, -89.6, 0.199, 458.7, -29.0, -300.0)


@pytest.mark.parametrize('text', ['1,2,3,4', '1,2,3,4,5,6', '1,2,3,4,5,6,7,8', '1,a,3,4,5'])
def test_wrong_weights_are_refused(text):
    with pytest.raises(ValueError):
        parse_weights(text)


# --- the prediction ---------------------------------------------------------

def test_prediction_is_the_weighted_sum_plus_the_constant():
    weights = (2.0, 100.0, -10.0, 0.5, 7.0)
    assert predicted_reveal(weights, [10, 3.0, 2.0, 400]) == 20 + 300 - 20 + 200 + 7


def test_seven_weights_add_log_of_distance_and_of_goal_spot_unknown():
    weights = (0.0, 0.0, 0.0, 0.0, 2.0, 3.0, 1.0)
    expected = 2.0 * math.log1p(2.0) + 3.0 * math.log1p(400) + 1.0
    assert math.isclose(predicted_reveal(weights, [10, 3.0, 2.0, 400]), expected)


def test_negative_goal_spot_unknown_counts_as_zero_in_its_log():
    weights = (0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0)
    assert predicted_reveal(weights, [0, 1.0, 1.0, -5]) == 0.0


# --- ranking a pool ---------------------------------------------------------

def test_goals_are_scored_by_minus_the_predicted_reveal_of_their_direction():
    # Robot at (0, 0). EAST lies in direction 0 (10*0 unknown), NORTH in
    # direction 2 (20 unknown). Only unknown cells count here.
    weights = (1.0, 0.0, 0.0, 0.0, 0.0)
    pool = learned_pool([EAST, NORTH], [500, 600], (0.0, 0.0, facts8()), weights, 8)
    assert [c[0] for c in pool] == [-0.0, -20.0]
    assert [c[1:] for c in pool] == [EAST[1:], NORTH[1:]]


def test_distance_and_goal_spot_unknown_come_from_the_goal():
    weights = (0.0, 0.0, -100.0, 1.0, 0.0)
    pool = learned_pool([EAST], [500], (0.0, 0.0, facts8()), weights, 8)
    assert math.isclose(pool[0][0], -(500 - 100 * math.hypot(3.0, 0.1)))


def test_a_seven_weight_line_ranks_a_pool():
    # Only log(1 + distance) counts, charged: the nearer goal (NORTH, 2 m)
    # scores lower than EAST (3 m), and lower is better.
    weights = (0.0, 0.0, 0.0, 0.0, -1.0, 0.0, 0.0)
    pool = learned_pool([EAST, NORTH], [0, 0], (0.0, 0.0, facts8()), weights, 8)
    assert math.isclose(pool[0][0], math.log1p(math.hypot(3.0, 0.1)))
    assert pool[1][0] < pool[0][0]


def test_lidar_distance_counts_from_the_goals_direction():
    facts = facts8()
    facts[2] = dict(facts[2], free_m=5.0)
    weights = (0.0, 1.0, 0.0, 0.0, 0.0)
    pool = learned_pool([EAST, NORTH], [0, 0], (0.0, 0.0, facts), weights, 8)
    assert [c[0] for c in pool] == [-2.0, -5.0]


def test_without_facts_there_is_no_learned_pool():
    assert learned_pool([EAST], [500], None, (1, 1, 1, 1, 0), 8) is None


def test_a_direction_without_lidar_gives_no_learned_pool():
    # Training left these goals out, so the line knows nothing about them.
    assert learned_pool([EAST], [500], (0.0, 0.0, facts8(free_m=None)), (1, 1, 1, 1, 0), 8) is None


def test_the_pool_given_is_not_changed():
    pool = [EAST, NORTH]
    learned_pool(pool, [1, 2], (0.0, 0.0, facts8()), (1, 1, 1, 1, 0), 8)
    assert pool == [EAST, NORTH]

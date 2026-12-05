"""
A learned straight-line scorer for frontier goals, in place of map_score.

The line was fit offline on navigation logs from generated worlds (see
direction_log.py): it predicts how many new map cells a goal will reveal from
four inputs, then a constant:

    unknown cells in the goal's direction (within info_gain_range),
    how far the lidar sees in that direction (m),
    the goal's distance from the robot (m),
    the unknown cells seen from the goal spot itself.

A goal scores minus its prediction, so like map_score lower is better.
Nothing here needs ROS.
"""

import math

from go2_auto_mapper.vlm_ranking import heading_bin

WEIGHT_COUNT = 5        # four inputs and the constant


def parse_weights(text):
    """Return the weights from 'w1,w2,w3,w4,constant', or None for an empty string."""
    if not text.strip():
        return None
    weights = tuple(float(part) for part in text.split(','))
    if len(weights) != WEIGHT_COUNT:
        raise ValueError(
            f'direction_scorer_weights needs {WEIGHT_COUNT} numbers, got {len(weights)}')
    return weights


def predicted_reveal(weights, inputs):
    """Return the line's predicted revealed cells for the four inputs."""
    return sum(w * x for w, x in zip(weights, inputs)) + weights[-1]


def learned_pool(pool, revealed, scan, weights, bins):
    """
    Return the pool rescored by the line, or None if the line can't score it.

    pool holds (score, x, y, ...) goals; revealed holds the unknown cells seen
    from each goal spot, in the same order. scan is (x, y, facts) from where
    the robot stands now, one fact dict per direction. Without facts, or with
    a goal whose direction has no lidar reading (never seen in training),
    there is no learned pool and the caller keeps map_score.
    """
    if scan is None:
        return None
    x, y, facts = scan
    out = []
    for goal_unknown, candidate in zip(revealed, pool):
        gx, gy = candidate[1], candidate[2]
        fact = facts[heading_bin(math.atan2(gy - y, gx - x), bins)]
        if fact.get('free_m') is None:
            return None
        inputs = (fact['unknown_cells'], fact['free_m'], math.hypot(gx - x, gy - y),
                  goal_unknown)
        out.append((-predicted_reveal(weights, inputs),) + tuple(candidate[1:]))
    return out

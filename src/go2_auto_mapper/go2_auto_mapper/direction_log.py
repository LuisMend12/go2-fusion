"""
Training data for a learned direction scorer, and goals picked at random.

The navigation log (nav_log.py) labels each goal with how many new map cells it
led to. To learn which directions pay off, each goal line also needs what the
last scan said about every direction (unknown map cells within reach, how far
the lidar sees, and in describe mode what the camera saw), and which of those
directions the goal lies in. direction_record builds that.

A log of the explorer's own choices only shows what its favourite direction
revealed. pick_goal can take a random goal from the safe pool instead, now and
then, so the data also covers directions the map score would have skipped.

Nothing here needs ROS, so it can be tested with hand-made data.
"""

import math

from go2_auto_mapper.vlm_ranking import heading_bin


def direction_record(scan, goal_xy, now, bins, descriptions=None):
    """
    Return the direction facts to log with a goal, as plain JSON.

    scan is (finished_at, x, y, facts): when the scan ended (time.monotonic()),
    where the robot stood, and one dict per direction (heading_deg,
    unknown_cells, free_m). The goal's direction is its bearing from that spot.
    descriptions maps a direction index to what the camera saw, in describe
    mode; without it the facts carry no description field.
    """
    finished_at, x, y, facts = scan
    gx, gy = goal_xy
    record_facts = []
    for index, fact in enumerate(facts):
        entry = dict(fact)
        if descriptions is not None:
            entry['description'] = descriptions.get(index)
        record_facts.append(entry)
    return {
        'scan_xy': [round(x, 3), round(y, 3)],
        'scan_age_sec': round(now - finished_at, 1),
        'goal_direction': heading_bin(math.atan2(gy - y, gx - x), bins),
        'goal_distance_m': round(math.hypot(gx - x, gy - y), 3),
        'facts': record_facts,
    }


def pick_goal(pool, share, rng):
    """
    Return (goal, was_random) from a pool of (score, ...) goals, lower is better.

    With chance `share` the goal is drawn at random from the pool, otherwise
    the best one is taken. A pool of one is never counted as random.
    """
    best = min(pool, key=lambda c: c[0])
    if share <= 0.0 or len(pool) < 2 or rng.random() >= share:
        return best, False
    return rng.choice(pool), True

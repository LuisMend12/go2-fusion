"""Next-best goal: when Nav2's planner finds no path to a goal, try the next one."""

import math


class GoalDecision:
    """
    Hold one goal choice that waits on Nav2's planner.

    Keeps the first choice, the goal being checked now, and the goals the
    planner found no path to, so the next frontier choice can leave them
    out. Those goals are set aside for this choice only: Nav2 often finds a
    path a few seconds later, once SLAM has seen more of the area.
    """

    def __init__(self, first, robot, now, max_goals):
        self.first = first
        self.current = first
        self.robot = robot
        self.asked_at = now
        self.max_goals = max_goals
        self.no_path = []

    def mark_no_path(self):
        """Note that the planner found no path to the goal being checked."""
        _, x, y, _, _ = self.current
        self.no_path.append((x, y))

    def can_try_another(self):
        """Return True while fewer than max_goals goals came back with no path."""
        return len(self.no_path) < self.max_goals

    def try_next(self, candidate, now):
        """Check candidate next."""
        self.current = candidate
        self.asked_at = now

    def excludes(self, x, y, radius):
        """Return True if (x, y) is within radius of a goal with no path."""
        return any(math.hypot(x - nx, y - ny) < radius for nx, ny in self.no_path)

"""
Notice when Oak has stopped getting anywhere on its current goal.

The explorer gives up on a goal Nav2 has not finished after a fixed time
(goal_timeout_sec). In the simulator about 4 in 10 goals cut off that way had
already stopped for their last 10 s, and the rest crawled while mapping little.
With goal_progress_timeout set, a goal is given up as soon as Oak has moved
less than GOAL_PROGRESS_MIN_M (net, start to end) over that many seconds.

Net movement, not path length: jiggling in place or turning on the spot is no
progress, while a path that bends around a wall still is. Nothing here needs
ROS.

With min_turn_rad above 0 (goal_progress_turn_rad), a net turn of at least that
much over the window also counts as progress: Nav2 often turns Oak in place to
face its path first. With Nav2's minimum speeds raised so those turns move the
simulated Oak, 71 % of goals given up as pinned had turned 0.5 rad or more in
their last 10 s (batch 0101_2128_minspeed). Net turn again: wiggling left and
right, or spinning a full circle, is no progress.

A goal given up with Oak not having moved at all (under PINNED_M) means Nav2's
controller cannot move it from where it stands. In the simulator 707 of 1034
stalls were like that, and in the 20 runs that ended stuck this way such goals
came 3 to 11 in a row from the same spot, escape goals included. The explorer
then backs up on its own before choosing again.
"""

import math

# Net movement over the window below which a goal counts as stalled.
GOAL_PROGRESS_MIN_M = 0.3
# Net movement below which a stalled Oak counts as pinned where it stands.
PINNED_M = 0.05


def is_pinned(moved_m):
    """Tell whether a stalled goal's net movement means Oak never got going."""
    return moved_m is not None and moved_m < PINNED_M


class GoalProgress:
    """Where Oak was over the last window of its current goal."""

    def __init__(self, window_sec, min_move_m=GOAL_PROGRESS_MIN_M,
                 min_turn_rad=0.0):
        self.window_sec = max(0.0, float(window_sec))
        self.min_move_m = float(min_move_m)
        # 0 is off: turning never counts as progress.
        self.min_turn_rad = max(0.0, float(min_turn_rad))
        self.samples = []  # (time, x, y, yaw or None), oldest first

    @property
    def enabled(self):
        """Return True when the check is on (a window above zero)."""
        return self.window_sec > 0.0

    def reset(self):
        """Forget the last goal's positions; call when a new goal is sent."""
        self.samples = []

    def add(self, now, position):
        """Note Oak's (x, y) or (x, y, yaw) at time now, in seconds."""
        yaw = position[2] if len(position) > 2 else None
        self.samples.append((now, position[0], position[1], yaw))
        # Keep one sample at or before the window's start, to measure from.
        start = now - self.window_sec
        while len(self.samples) > 1 and self.samples[1][0] <= start:
            self.samples.pop(0)

    def stalled_move(self, now):
        """
        Return the net meters moved over the last window if below the minimum.

        None while the check is off, before a whole window has been watched,
        or when Oak moved enough.
        """
        if not self.enabled or len(self.samples) < 2:
            return None
        t0, x0, y0, yaw0 = self.samples[0]
        if now - t0 < self.window_sec:
            return None
        _, x1, y1, yaw1 = self.samples[-1]
        if self._turned_enough(yaw0, yaw1):
            return None
        moved = math.hypot(x1 - x0, y1 - y0)
        return moved if moved < self.min_move_m else None

    def _turned_enough(self, yaw0, yaw1):
        """Tell whether a net turn from yaw0 to yaw1 counts as progress."""
        if self.min_turn_rad <= 0.0 or yaw0 is None or yaw1 is None:
            return False
        # The short way round: +3.1 to -3.1 rad is a 0.08 rad turn.
        turn = math.atan2(math.sin(yaw1 - yaw0), math.cos(yaw1 - yaw0))
        return abs(turn) >= self.min_turn_rad

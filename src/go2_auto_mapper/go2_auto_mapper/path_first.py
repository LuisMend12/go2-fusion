"""
Ask Nav2's planner for a path before driving to a frontier goal.

The explorer used to send a goal and learn only from Nav2's abort, about 45 s
later, that no path existed. With check_path_first on, a chosen goal is first
sent to the planner alone (ComputePathToPose, no driving):

- a path: the goal is sent to Nav2 as usual;
- no path: the goal is skipped like a failed one, and the explorer picks
  another on the same tick; after MISSES_TO_ESCAPE misses in a row it heads
  for open space, since Oak itself may be boxed in;
- no answer within ANSWER_TIMEOUT_S: the goal is sent anyway, as before.

The robot stays where it is while it waits, a fraction of a second normally.
Nothing here needs ROS: the explorer does the asking and the sending.
"""

from dataclasses import dataclass

ANSWER_TIMEOUT_S = 5.0      # a planner this slow is no reason to stop exploring
STALE_S = 10.0              # an answer this old is about a map that has moved on
MISSES_TO_ESCAPE = 3


@dataclass(frozen=True)
class Verdict:
    """What the explorer does now: 'wait', 'send' or 'skip' the goal it chose."""

    action: str
    selected: tuple = None
    escape: bool = False


class PathFirst:
    """One pending planner question at a time, and the run of misses."""

    def __init__(self, enabled, timeout_s=ANSWER_TIMEOUT_S, stale_s=STALE_S,
                 misses_to_escape=MISSES_TO_ESCAPE):
        self.enabled = bool(enabled)
        self.timeout_s = timeout_s
        self.stale_s = stale_s
        self.misses_to_escape = misses_to_escape
        self.pending = None
        self.misses = 0

    def ask(self, selected, now):
        """Start a question about the chosen goal; return the dict the answer lands in."""
        self.pending = {'selected': selected, 'started': now, 'result': None}
        return self.pending

    def answered(self):
        return self.pending is not None and self.pending['result'] is not None

    def verdict(self, now):
        """
        Return the Verdict for the pending question, or None if there is none.

        None also when the question is too old to act on: choose again.
        """
        check = self.pending
        if check is None:
            return None
        age = now - check['started']
        if age > self.stale_s:
            self.pending = None
            return None
        if check['result'] is None:
            if age <= self.timeout_s:
                return Verdict('wait')
            self.pending = None
            return Verdict('send', check['selected'])
        self.pending = None
        if check['result']:
            self.misses = 0
            return Verdict('send', check['selected'])
        self.misses += 1
        escape = self.misses >= self.misses_to_escape
        if escape:
            self.misses = 0
        return Verdict('skip', check['selected'], escape)

    def forget(self):
        """Drop a pending question (a goal or maneuver took over)."""
        self.pending = None

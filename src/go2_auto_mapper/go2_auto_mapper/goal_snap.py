"""Moves a frontier goal onto floor Oak can drive to, before Nav2 sees it.

Nav2 refuses a goal ("no path") when it sits in a gap too narrow for Oak, in
unknown space, or on a patch of floor not connected to Oak. Offline, on the
maps of 708 refused goals, about half had a reachable cell within 1.5 m
(median 0.27 m away). This finds that cell.

"Drivable" means known free and at least `wall_gap` cells from any wall.
"Reachable" means joined to Oak's own cell through drivable cells
(8-connected). Unknown cells block the way but do not count as walls, since
frontier goals sit on the edge of unknown space by nature. Works on the raw
OccupancyGrid data (no ROS), so it can be tested with a hand-made grid.
"""

from collections import deque

import numpy as np

# OccupancyGrid values: 0 free, 100 occupied, -1 unknown.
OCCUPIED_THRESHOLD = 65

# Oak may stand closer to a wall than `wall_gap` (it just squeezed past one):
# within this many cells of Oak, any free cell lets the search through.
START_SLACK_CELLS = 10

# The search only looks this far (cells) past the box around Oak and the goal.
WINDOW_MARGIN_CELLS = 60

NEIGHBORS_8 = (
    (1, 0), (-1, 0), (0, 1), (0, -1),
    (1, 1), (1, -1), (-1, 1), (-1, -1),
)


def snap_goal(data, width, height, robot, goal, wall_gap, radius):
    """Nearest cell to `goal` that Oak can reach, within `radius` cells.

    `data` is the OccupancyGrid's row-major list, `robot` and `goal` (x, y)
    cells, `wall_gap` and `radius` in cells. Returns (x, y): `goal` itself
    when it is already reachable, or None when nothing within `radius` is.
    """
    x0 = max(0, min(robot[0], goal[0]) - radius - WINDOW_MARGIN_CELLS)
    x1 = min(width - 1, max(robot[0], goal[0]) + radius + WINDOW_MARGIN_CELLS)
    y0 = max(0, min(robot[1], goal[1]) - radius - WINDOW_MARGIN_CELLS)
    y1 = min(height - 1, max(robot[1], goal[1]) + radius + WINDOW_MARGIN_CELLS)
    if not (x0 <= robot[0] <= x1 and y0 <= robot[1] <= y1):
        return None

    grid = np.asarray(data, dtype=np.int16).reshape(height, width)
    window = grid[y0:y1 + 1, x0:x1 + 1]
    free = (window >= 0) & (window < OCCUPIED_THRESHOLD)
    drivable = free & ~_near_wall(window >= OCCUPIED_THRESHOLD, wall_gap)

    reached = _reachable(free, drivable, (robot[0] - x0, robot[1] - y0))
    return _nearest_reached(reached, (goal[0] - x0, goal[1] - y0), radius,
                            (x0, y0))


def is_free(data, width, height, cell):
    """True when (x, y) `cell` is on the map and known free floor."""
    x, y = cell
    if not (0 <= x < width and 0 <= y < height):
        return False
    value = data[y * width + x]
    return 0 <= value < OCCUPIED_THRESHOLD


def _near_wall(walls, gap):
    """Cells within `gap` cells (Euclidean) of a wall cell."""
    near = walls.copy()
    if gap <= 0:
        return near
    rows, cols = walls.shape
    for dy in range(-gap, gap + 1):
        for dx in range(-gap, gap + 1):
            if (dx or dy) and dx * dx + dy * dy <= gap * gap:
                near[max(0, dy):rows + min(0, dy), max(0, dx):cols + min(0, dx)] |= \
                    walls[max(0, -dy):rows + min(0, -dy), max(0, -dx):cols + min(0, -dx)]
    return near


def _reachable(free, drivable, start):
    """Drivable cells joined to `start`; near `start` any free cell passes."""
    rows, cols = free.shape
    sx, sy = start
    reached = np.zeros_like(free)
    if not free[sy, sx]:
        return reached
    reached[sy, sx] = True
    queue = deque([start])
    while queue:
        x, y = queue.popleft()
        for dx, dy in NEIGHBORS_8:
            nx, ny = x + dx, y + dy
            if not (0 <= nx < cols and 0 <= ny < rows) or reached[ny, nx]:
                continue
            near_start = max(abs(nx - sx), abs(ny - sy)) <= START_SLACK_CELLS
            if drivable[ny, nx] or (near_start and free[ny, nx]):
                reached[ny, nx] = True
                queue.append((nx, ny))
    # Only drivable cells are places to stop; the slack is for passing.
    return reached & drivable


def _nearest_reached(reached, goal, radius, offset):
    gx, gy = goal
    rows, cols = reached.shape
    ys, xs = np.nonzero(reached[max(0, gy - radius):gy + radius + 1,
                                max(0, gx - radius):gx + radius + 1])
    if len(xs) == 0:
        return None
    xs = xs + max(0, gx - radius)
    ys = ys + max(0, gy - radius)
    dist2 = (xs - gx) ** 2 + (ys - gy) ** 2
    best = int(np.argmin(dist2))
    if dist2[best] > radius * radius:
        return None
    return int(xs[best]) + offset[0], int(ys[best]) + offset[1]

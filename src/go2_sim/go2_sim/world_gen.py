"""
Random room and hallway worlds for the Oak simulator, from a seed.

Training a direction scorer on the benchmark world itself would only teach it
that building. These worlds give it other layouts: one or two straight hallways
across the floor, rooms on both sides of each, a door from every room to a
hallway, and now and then a door between neighbouring rooms. Walls are plain
boxes, so the ground truth for scoring comes from world_tools like for any
other world. The same seed always makes the same world.

    python3 -m go2_sim.world_gen --seeds 0-19 --out ~/oak_sim/worlds/gen

No ROS or Gazebo needed.
"""

import argparse
import os
import random
from collections import namedtuple

WALL_M = 0.2
WALL_HEIGHT_M = 2.4
DOOR_MIN_M = 0.9           # Oak is 0.40 m wide; Nav2 needs room on both sides
DOOR_MAX_M = 1.4
HALL_MIN_M = 1.6
HALL_MAX_M = 2.4
ROOM_MIN_M = 3.0           # narrowest room, along the hallway
BAND_MIN_M = 3.5           # shallowest row of rooms, across the hallway
SIDE_DOOR_CHANCE = 0.35    # a door between two neighbouring rooms
SECOND_HALL_DOOR_CHANCE = 0.5
DOOR_END_GAP_M = 0.3       # door edge to the nearest wall corner

# A door is a gap in a wall: its middle (x, y), its width, and whether that
# wall runs along x (horizontal) or along y.
Door = namedtuple('Door', 'x y width horizontal')
# Rooms and halls are (x0, y0, x1, y1) floor rectangles; walls are boxes
# (cx, cy, sx, sy) on the floor. The floor is 0..width by 0..height.
Layout = namedtuple('Layout', 'width height rooms halls doors walls')


def door_touches(door, rect):
    """Check that the door is in one of the rectangle's sides."""
    x0, y0, x1, y1 = rect
    tol = WALL_M
    if door.horizontal:
        on_side = abs(door.y - y0) <= tol or abs(door.y - y1) <= tol
        return on_side and x0 <= door.x <= x1
    on_side = abs(door.x - x0) <= tol or abs(door.x - x1) <= tol
    return on_side and y0 <= door.y <= y1


def _split(rng, total, parts, minimum):
    """Split `total` into `parts` random lengths, none under `minimum`."""
    weights = [rng.random() + 0.2 for _ in range(parts)]
    spare = total - parts * minimum
    return [minimum + spare * w / sum(weights) for w in weights]


def _pieces(lo, hi, gaps):
    """Return the stretches of lo..hi left between the (middle, width) gaps."""
    out, start = [], lo
    for middle, width in sorted(gaps):
        if middle - width / 2 > start:
            out.append((start, middle - width / 2))
        start = middle + width / 2
    if hi > start:
        out.append((start, hi))
    return out


def _door_along(rng, lo, hi):
    """Return (middle, width) for a door somewhere along lo..hi."""
    width = round(rng.uniform(DOOR_MIN_M, DOOR_MAX_M), 2)
    margin = WALL_M / 2 + DOOR_END_GAP_M + width / 2
    return round(rng.uniform(lo + margin, hi - margin), 2), width


def _bands(rng, height, halls):
    """Return (room rows, hall rows) as (v0, v1) spans across the floor."""
    hall_widths = [round(rng.uniform(HALL_MIN_M, HALL_MAX_M), 2) for _ in range(halls)]
    depths = _split(rng, height - sum(hall_widths), halls + 1, BAND_MIN_M)
    rows, hall_rows, v = [], [], 0.0
    for i, depth in enumerate(depths):
        rows.append((v, v + depth))
        v += depth
        if i < halls:
            hall_rows.append((v, v + hall_widths[i]))
            v += hall_widths[i]
    return rows, hall_rows


def _layout_along(rng, width, height):
    """Build a layout whose hallways run along u, in (u, v) floor coordinates."""
    halls = rng.choice((1, 2))
    rows, hall_rows = _bands(rng, height, halls)
    per_row = (2, 4) if halls == 1 else (2, 3)
    rooms, doors, walls = [], [], []
    # Walls between each row of rooms and a hallway: (v, gaps) along u.
    edge_gaps = {}
    for v0, v1 in hall_rows:
        edge_gaps.setdefault(v0, [])
        edge_gaps.setdefault(v1, [])
    for v0, v1 in rows:
        count = rng.randint(*per_row)
        u = 0.0
        row_rooms = []
        for length in _split(rng, width, count, ROOM_MIN_M):
            row_rooms.append((u, v0, u + length, v1))
            u += length
        for i, (u0, _, u1, _) in enumerate(row_rooms):
            sides = [v for v in (v0, v1) if v in edge_gaps]
            rng.shuffle(sides)
            for n, v in enumerate(sides):
                if n == 0 or rng.random() < SECOND_HALL_DOOR_CHANCE:
                    middle, door_w = _door_along(rng, u0, u1)
                    edge_gaps[v].append((middle, door_w))
                    doors.append(Door(middle, v, door_w, True))
            if i + 1 < len(row_rooms):
                gaps = []
                if rng.random() < SIDE_DOOR_CHANCE:
                    middle, door_w = _door_along(rng, v0, v1)
                    gaps.append((middle, door_w))
                    doors.append(Door(u1, middle, door_w, False))
                for a, b in _pieces(v0, v1, gaps):
                    walls.append((u1, (a + b) / 2, WALL_M, b - a))
        rooms += row_rooms
    for v, gaps in sorted(edge_gaps.items()):
        for a, b in _pieces(0.0, width, gaps):
            walls.append(((a + b) / 2, v, b - a, WALL_M))
    halls_rects = [(0.0, v0, width, v1) for v0, v1 in hall_rows]
    return rooms, halls_rects, doors, walls


def _outer_walls(width, height):
    t = WALL_M
    return [
        (width / 2, -t / 2, width + 2 * t, t),
        (width / 2, height + t / 2, width + 2 * t, t),
        (-t / 2, height / 2, t, height),
        (width + t / 2, height / 2, t, height),
    ]


def make_layout(seed, width=20.0, height=20.0):
    """Return the Layout for `seed`: same seed, same world."""
    rng = random.Random(seed)
    across = rng.random() < 0.5          # hallways along x, or along y
    if across:
        rooms, halls, doors, walls = _layout_along(rng, width, height)
    else:
        rooms, halls, doors, walls = _layout_along(rng, height, width)
        rooms = [(y0, x0, y1, x1) for x0, y0, x1, y1 in rooms]
        halls = [(y0, x0, y1, x1) for x0, y0, x1, y1 in halls]
        doors = [Door(d.y, d.x, d.width, not d.horizontal) for d in doors]
        walls = [(cy, cx, sy, sx) for cx, cy, sx, sy in walls]
    walls = _outer_walls(width, height) + walls
    rnd = [tuple(round(v, 3) for v in w) for w in walls]
    return Layout(width, height, rooms, halls, doors, rnd)


HEADER = """<?xml version="1.0"?>
<sdf version="1.8">
  <world name="{name}">
    <!--Generated by go2_sim.world_gen: {width:g} x {height:g} m floor, {rooms} rooms,
        {halls} hallway(s), {doors} doors. Not a real building.-->
    <physics name="4ms" type="ignored">
      <max_step_size>0.004</max_step_size>
      <real_time_factor>1.0</real_time_factor>
    </physics>
    <plugin filename="ignition-gazebo-physics-system" name="ignition::gazebo::systems::Physics" />
    <plugin filename="ignition-gazebo-sensors-system" name="ignition::gazebo::systems::Sensors">
      <render_engine>ogre2</render_engine>
    </plugin>
    <plugin filename="ignition-gazebo-scene-broadcaster-system"
            name="ignition::gazebo::systems::SceneBroadcaster" />
    <plugin filename="ignition-gazebo-user-commands-system"
            name="ignition::gazebo::systems::UserCommands" />
    <plugin filename="ignition-gazebo-contact-system" name="ignition::gazebo::systems::Contact" />
    <light type="directional" name="sun">
      <cast_shadows>false</cast_shadows>
      <pose>0 0 10 0 0 0</pose>
      <diffuse>0.9 0.9 0.9 1</diffuse>
      <direction>-0.5 0.1 -0.9</direction>
    </light>
    <model name="ground_plane">
      <static>true</static>
      <link name="link">
        <collision name="collision">
          <geometry>
            <plane><normal>0 0 1</normal><size>{ground:g} {ground:g}</size></plane>
          </geometry>
        </collision>
        <visual name="visual">
          <geometry>
            <plane><normal>0 0 1</normal><size>{ground:g} {ground:g}</size></plane>
          </geometry>
        </visual>
      </link>
    </model>
"""

WALL = """    <model name="wall_{i:03d}">
      <static>true</static>
      <pose>{cx:g} {cy:g} {cz:g} 0 0 0</pose>
      <link name="link">
        <collision name="collision">
          <geometry><box><size>{sx:g} {sy:g} {sz:g}</size></box></geometry>
        </collision>
        <visual name="visual">
          <geometry><box><size>{sx:g} {sy:g} {sz:g}</size></box></geometry>
          <material><ambient>0.45 0.5 0.6 1</ambient><diffuse>0.45 0.5 0.6 1</diffuse></material>
        </visual>
      </link>
    </model>
"""


def layout_sdf(layout, name):
    """Return the Gazebo SDF text of a layout, as world `name`."""
    text = HEADER.format(name=name, width=layout.width, height=layout.height,
                         rooms=len(layout.rooms), halls=len(layout.halls),
                         doors=len(layout.doors),
                         ground=max(layout.width, layout.height) * 3)
    for i, (cx, cy, sx, sy) in enumerate(layout.walls):
        text += WALL.format(i=i, cx=cx, cy=cy, cz=WALL_HEIGHT_M / 2, sx=sx, sy=sy,
                            sz=WALL_HEIGHT_M)
    return text + '  </world>\n</sdf>\n'


def parse_seeds(text):
    """Return the seeds in '3-5' or '1,4,9' form."""
    seeds = []
    for part in text.split(','):
        if '-' in part:
            lo, hi = part.split('-')
            seeds += range(int(lo), int(hi) + 1)
        else:
            seeds.append(int(part))
    return seeds


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--seeds', required=True, help="e.g. '0-19' or '1,4,9'")
    parser.add_argument('--out', required=True, help='folder for the .sdf files')
    parser.add_argument('--size', type=float, default=20.0, help='floor side, meters')
    args = parser.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    for seed in parse_seeds(args.seeds):
        name = f'gen_rooms_{seed:03d}'
        layout = make_layout(seed, args.size, args.size)
        with open(os.path.join(args.out, name + '.sdf'), 'w') as f:
            f.write(layout_sdf(layout, name))
        print(f'{name}: {len(layout.rooms)} rooms, {len(layout.halls)} hallway(s), '
              f'{len(layout.doors)} doors')


if __name__ == '__main__':
    main()

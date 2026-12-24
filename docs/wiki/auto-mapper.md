---
title: Auto mapper
parent: maps-nav
code: [src/go2_auto_mapper/**]
verified: ae8d60fd73ae
---

# Auto mapper

The auto mapper lets Oak map a room by itself: it keeps finding the edges of what it has already mapped and walks there to see more, until nothing is left to explore. **It moves the robot on its own, so only run it with a person watching Oak in a cleared area.**

Part of: [Maps and navigation](maps-nav.md)

## Recovery changes

Jeth's recovery change (original commit fd78cac) was merged through PR #65
separately from the Header repair. It adds backward diagonal moves and a bounded Nav2
turn toward open scan space, and reduces false cancellation during turns.
Some close-wall moves use a non-worsening clearance test rather than the old
conservative envelope. Five matched hallway starts averaged 52.6% coverage
versus 39.9% without this change, with zero collisions but no completed maps.
This is simulation evidence, not physical Oak validation. Keep the callback
ownership and scoring repairs separate when comparing behavior.

## How it works

**Frontiers.** On the [SLAM](slam.md) map, every 5 cm square is free, wall, or unknown. A frontier is a free square right next to an unknown one: the border between "explored" and "not yet seen". Imagine exploring a dark building with a flashlight: the frontier is every doorway and corner you have glimpsed but not walked through. Go stand at a frontier, look around, and the map grows. Repeat until there are no frontiers left.

**One exploration loop** (node `explorer`, every 2 seconds):

1. **Look around first.** At start and after each goal, Oak turns a full circle using Nav2's Spin behavior, so the lidar sees everything around it and SLAM can place it on the map.
2. **Find frontiers.** It scans `/map` for frontier squares and groups neighbours into regions; regions under 5 squares are treated as noise. Since 2026-10-17 this is one fast numpy pass: about 4.4 ms instead of 0.5 s on a 40 x 40 m map.
3. **Pick a goal.** For each region it picks spots 0.8 m back into known space and at least 0.5 m from walls. It skips directions it was just blocked in, spots closer than 1.5 m, and spots without a clear straight line. Of the rest, it picks the one that would reveal the most: it casts 48 imaginary rays from each spot out to 4 m and counts unknown squares they would uncover, minus a cost per meter of walking.
   **Optionally, ask a vision-language model (VLM).** With `vlm_mode` on, the best 4 spots are shown to a VLM (Qwen3-VL 8B Instruct served by Ollama by default), plus the best spot on the longest unexplored edge when none of those 4 is on it: one camera picture and a map fact per spot. The prompt labels them `candidate_1`, `candidate_2`, and so on. The model chooses exactly one ID from this safe shortlist and gives a short reason; it does not invent a goal or score every candidate. `shadow` logs its pick but keeps the map choice. `active` uses the selected candidate. The map, lidar, and Nav2 still control safety and navigation. In `active` mode with the panel's VLM view on, the separate VLM direction suggestion can also affect the candidate ranking. See [Using the VLM](#using-the-vlm).
4. **Go.** It sends the goal to [Nav2](nav2.md) on `/navigate_to_pose`, exactly like clicking "Nav2 Goal" in RViz, so Nav2's obstacle avoidance still applies.
5. **Learn from it.** If a visit did not shrink the frontier (the opening can't be seen into), that frontier is skipped for 2 minutes. Failed goals are also skipped for 2 minutes.
6. **Get unstuck.** If something is within 0.3 m of the nose, it cancels the goal and checks short moves backward, left and right against the live `/scan` and Nav2's local costmap. It tries the configured distance first, then bounded 0.15 m and 0.08 m fallbacks when the longer move cannot fit, sliding at 0.2 m/s along the safest one. Slower than about 0.15 m/s, Oak stands still instead of walking, so a 0.1 m/s slide never moved it (issue #134). These moves go out on `/cmd_vel_mapper`, a [twist_mux](twist-mux.md) input at priority 6 (above Nav2, below keyboard and gamepad). If no slide is safe, it asks Nav2 to turn Oak in place toward the most open direction (at most once every 10 s). If Nav2 refuses that turn too, Oak stops only until the next fresh scan. Then it hands control back to the loop, which asks Nav2 for a new goal.
7. **Head for open space.** After 3 failed goals in a row (or similar signs of being stuck), it first goes back to the closest spot (by walking distance on the map, up to 8 m) where it finished a 360 degree scan with at least 0.8 m of room on the lidar, if the map still shows that spot open. If there is none, or Nav2 can't get there, it drives to the nearest spot with 0.8 m of room on every side instead. Either way it scans there and carries on.
8. **Let people pass.** While walking to a goal, if a person, where they are about to step, or a group is within 1.5 m straight ahead, Oak stands still (zero speed on `/cmd_vel_mapper`) for up to 6 s, then carries on and lets Nav2 steer around them. It waits again only after the way has been clear once, so someone standing in a hallway can't stop exploring.
9. **Finish.** It says the room is finished (logs "Exploration complete" and sends an `exploration_completed` event) when no frontiers are left. It also finishes when every frontier left is shorter than 0.6 m, so narrower than any door, and either they add up to fewer than 100 squares or no usable goal is left. Those last bits are gaps behind furniture or in corners that the lidar can't see into; before, Oak drove to them one by one until the run timed out. Many short frontiers at once (the broken-up edge right after the first scan) do not count. Once finished, short gaps don't reopen the run; a frontier 0.6 m or longer does, in case a door opens. An overnight simulator hillclimb picked these numbers; its [decision trail](https://github.com/maxhawksby/go2-fusion/blob/max/exp/finish-hillclimb/.audit/finish-hillclimb.tsv) shows each try.

**People.** When [object detection](object-detection.md) runs, it publishes `/people`: where each person is, a straight-line guess of where they will walk, and who stands together in a group (ideas from [SocialNav](https://github.com/ram95d/SocialNav)). The explorer keeps goals out of a 1 m circle around each person, out of a 0.6 m band along their next 2.4 s of walking, and out of the inside of a group (a robot should go around two people talking, not between them). A goal whose straight path crosses one of these only loses ties. This is a ranking step like the others, so a room full of people never stops exploring. Without `/people`, nothing changes.

At the same state transitions it publishes structured, reliable
`/auto_mapper/events` messages for the [Scoreboard](scoreboard.md): exploration
start/stop/completion, goal sent/accepted/outcome, recovery start/finish and
stale sensing. These messages observe existing choices; they do not choose a
frontier, change a threshold or send motion.

**Buttons.** The RViz AutoMapper panel has **Start/Stop**, **Scan** (pause the goal, forget recent failures, turn 360 degrees; the same as calling `/frontier_explorer/scan`) and **Reset maps** (restart SLAM with an empty 2D map and clear the 3D point cloud).

### The finer details

- **Replies belong to their own goal.** Each navigation submission and result
  callback keeps the sequence number of the goal that created it. A late reply
  from a timed-out or replaced goal cannot clear the new handle, blacklist the
  new destination or count as its failure. A late accepted old submission goes
  through the existing orphan-action cancellation/stop path until its end is
  confirmed. This corrects action bookkeeping; it does not make unknown space
  traversable or establish a complete map. See the
  [callback investigation](navigation-goal-callback-investigation.md).

- **Before SLAM is ready.** Until SLAM publishes the `map` frame, the explorer logs "Waiting for robot position" and does nothing else.
- **Goal spots.** Each region offers its middle plus one spot about every meter along long regions. The "clear straight line" check uses Nav2's local costmap (`/local_costmap/costmap`). The reveal score subtracts `info_gain_cells_per_meter` (100) unknown squares per meter of travel; the logic lives in `frontier_scoring.py`.
- **Unstuck moves, exactly.** It checks the whole padded body (0.36 m forward, 0.45 m back, 0.40 m wide, plus a 5 cm margin) everywhere it could be during the move: anywhere along the way, up to 0.05 m off the line and turned up to 0.10 rad (about 6 degrees), which are the limits that abort the move. They were 0.10 m and 0.15 rad; at those, the bigger envelope touched walls 0.17 m away and Oak never made a recovery move in the simulator. Only walls themselves (lethal costmap cells) block it, not their inflation. The one exception is the obstacle that stopped Oak: while backing straight away from it, anything past the nose is ignored. Unknown cells, a scan older than 0.75 s, and missing or infinite rays toward the space the move enters all count as unsafe. It picks the safe corridor with the most extra clearance, moves for at most 8 seconds, and rechecks 4 times a second. `/scan` must be in the `base_link` frame. If no direction is safe, the robot drifts, or clearance disappears, it stops (a "latch"). The next fresh scan ends the latch in one of four ways. If the way ahead is open, exploring carries on. If a rear or side corridor has opened, it starts another short move. Otherwise it tries a turn in place. If a turn was already tried in the last 10 s, or no heading has room, it releases the stop anyway and lets the loop ask Nav2 for a goal, because a robot standing still sees the same scan every time and would wait forever (issue #93). Nav2 checks Oak's footprint for that goal itself. If Nav2's turn server is not up, the stop holds: nothing has judged a turn yet. **Scan** clears the latch at once. A latch caused by stale or missing sensing waits for fresh `/scan`, cloud, costmap and transforms first, and so does any stop latched on top of it.
- **After a move** it stays stopped until a newer `/scan`, live `/point_cloud2`, local costmap and map/odom transforms arrive. A new SLAM `/map` is needed only when the move was at least 0.2 m (slam_toolbox's minimum travel). Obstacles that moved away are cleared by Nav2's costmap voxel layer tracing `/scan` (`clearing: true` in `nav2_params.yaml`); unknown local costmap cells stay unknown, so recovery never treats them as free. The scan's height filter also limits which obstacles recovery can see.
- **Stuck** means 3 failed goals in a row (`stuck_failure_count`), an obstacle-ahead abort, or "No usable goal" twice running. The open-space search goes through free space up to 4 m away (so never through walls). A spot is only remembered after a full turn with a fresh scan that sees all around. Remembered spots (the last 10) are compared by the walk to them through known-free squares, so one just behind a wall isn't counted as close, and are checked against the current map before use, so one an obstacle has since appeared at is skipped. If Nav2 fails or times out on the way to a remembered spot, that spot is forgotten and the nearest open space is tried right away, the one exception to the 30 s gap below. If something comes within 0.3 m of the nose on the way to either kind of open spot, the trip only counts as interrupted: Oak backs up, the spot is not blacklisted, and a remembered spot is forgotten only after the second such interruption. Otherwise a failed escape does not trigger another one, escapes are at least 30 s apart, and escape goals always trigger a scan, even with `scan_after_goal` off. A failed scan also leaves exploration stopped.
- **Stopping.** Ctrl+C (or `docker stop`, which sends SIGTERM) first stops the explorer's own timers, so nothing new starts moving Oak, and refuses new Scan requests. It sends a zero speed on `/cmd_vel_mapper` and cancels the goal Oak is walking to first, then any Spin or back-up still running, waiting up to 2 s for each cancel to reach Nav2, so Oak does not keep walking toward a goal nobody tracks. A goal Nav2 has not answered yet has nothing to cancel, so it waits up to 2 s for the answer; if Nav2 never answers, it cancels every goal on that action, other programs' too, because stopping the robot is the safe side. Publishing an empty Twist on `/cmd_vel_joy` works as an emergency stop because twist_mux gives it the highest priority (10), overriding Nav2.

### Settings

| Parameter | Default | Meaning |
| --- | --- | --- |
| `map_topic` | `/map` | Occupancy grid topic to read |
| `robot_frame` | `base_link` | TF frame for the robot's position |
| `map_frame` | `map` | TF frame the map is published in |
| `min_frontier_size` | `5` | Minimum cluster size (in cells) to count as a real frontier |
| `goal_distance` | `0.8` | How far inside known space, toward the robot, to place the goal |
| `min_goal_distance` | `1.5` | Skip goals closer than this (meters) while any farther frontier is left |
| `wall_clearance` | `0.5` | Skip goal spots closer than this (meters) to a wall in the SLAM map |
| `info_gain_range` | `4.0` | How far (meters) the lidar is assumed to see when estimating what a goal would reveal |
| `info_gain_rays` | `48` | Rays cast per candidate for that estimate |
| `info_gain_cells_per_meter` | `100.0` | Unknown cells a meter of travel must be worth (400 cells = 1 square meter at 5 cm) |
| `obstacle_stop_distance` | `0.3` | Gap (meters) in front of the nose that counts as blocked |
| `blocked_timeout` | `0.0` | Seconds an obstacle must stay ahead before a goal is given up (0 = at once). In the simulator, 2 s mapped +6.7 and +5.7 points more on two seeds of 100 ITE spots, and 2 s with `obstacle_stop_distance:=0.2` +8.7 and +8.4, with no collisions. Not yet tried on Oak, which cannot see things shorter than about 0.28 m |
| `goal_timeout_sec` | `60.0` | Seconds before a goal Nav2 has not finished is given up |
| `goal_progress_timeout` | `0.0` (off) | Give a goal up sooner once Oak has moved less than 0.3 m (start to end, so turning on the spot does not count) in this many seconds. Simulator, seed 28: 10 s alone mapped -1.5 points against `blocked_timeout:=2.0` alone; with `scan_after_goal:=false` as well, +3.3 (95 % range -0.1 to +6.8), with more runs ending stuck. When a goal is given up with Oak not having moved at all (under 5 cm), Oak backs up before the next goal, because in the simulator 707 of 1034 such stalls were Nav2's controller unable to start from that spot and the next goals failed the same way (not yet measured in a batch) |
| `goal_snap_radius` | `0.0` (off) | Before sending a frontier goal, move it to the nearest spot within this many meters that Oak can drive to: known floor joined to where Oak stands, at least `goal_snap_wall_gap` (default 0.2 m) from walls. A goal that is already reachable stays put; one with nothing reachable near it is sent as is. On the simulator's maps, about half the goals Nav2 refused had such a spot within 1.5 m (median 0.27 m away); whether that maps more floor is not yet measured |
| `goal_snap_skip` | `false` | Only with `goal_snap_radius` on: a goal with nothing reachable near it is skipped instead of sent, and Oak avoids that spot for `failed_goal_cooldown_sec` like a failed goal, then picks another frontier on the next loop. When Oak itself stands off known floor, goals are sent as is, since from there every goal would look unreachable. In the simulator about 2 goals per run had nothing reachable near them; whether skipping them maps more floor is not yet measured |
| `backup_distance` | `0.3` | Preferred unstuck distance in meters, clamped to 0.05-0.5 m; shorter 0.15 m and 0.08 m moves are tried only when needed |
| `open_space_clearance` | `0.8` | Room (meters) on every side that counts as open space when stuck |
| `stuck_failure_count` | `3` | Failed goals in a row that count as stuck |
| `use_spot_memory` | `true` | When stuck, try the closest remembered open spot it scanned from before the nearest open space |
| `spot_memory_size` | `10` | How many scanned open spots to remember |
| `scan_on_start` | `true` | Turn a full circle before exploring |
| `scan_after_goal` | `true` | Turn a full circle after each goal it reaches |
| `scan_yaw` | `6.283` (2 pi) | How far to turn per scan, in radians |
| `scan_time_allowance` | `30.0` | Seconds Nav2 has to finish the turn before giving up |
| `scan_steps` | `1` | Turn each scan in this many pieces; a refused piece sends the rest the other way round (see [Stepped scan](#stepped-scan)). The benchmarks below used `4` |
| `vlm_mode` | `off` | `off`; `shadow` (ask the VLM and log its candidate ID, but use the map choice); `active` (use the VLM's selected safe candidate); `describe` (the VLM describes the views and a text model ranks directions; see [Describe mode](#describe-mode)) |
| `llm_url` | `http://localhost:11434/v1/chat/completions` | Describe mode: the text model's OpenAI-style chat address; `LLM_URL` overrides it |
| `llm_model` | `qwen3:30b-a3b-instruct-2507-q4_K_M` | Describe mode: the text model that ranks the directions; `LLM_MODEL` overrides it |
| `describe_views` | `true` | Describe mode: `false` sends no pictures to the VLM, so the text model ranks from the map and lidar numbers alone (for comparing) |
| `rank_wait_s` | `0` | Describe mode: how long (s, from the scan's end) the first goal choice after a scan may wait for that scan's ranking; Oak stands still meanwhile. `0` never waits |
| `llm_no_think` | `false` | Describe mode: `true` tells a Qwen3 text model served by vLLM not to reason out loud first (otherwise it uses up the answer thinking and sends no scores) |
| `vlm_url` | Ollama on port 11434 | OpenAI-style chat address. Windows Compose uses `host.docker.internal`. Set `VLM_URL` to use another server. |
| `vlm_model` | `qwen3-vl:8b-instruct` | Model name the server knows it by (this is Ollama's name; `VLM_MODEL` in the environment overrides it) |
| `direction_scorer_weights` | empty (off) | A learned straight-line goal score in place of the map score: five numbers `w1,w2,w3,w4,constant` for unknown cells and lidar distance in the goal's direction, goal distance, and unknown cells seen from the goal spot. Seven numbers add two more weights, for the log of the goal distance and of the goal-spot unknown cells, before the constant; so the cost of distance can bend instead of growing in a straight line. Falls back to the map score when a fact is missing. For simulator tests: a seven-weight line fit to cells revealed per second ranked ITE goals better than the map score on paper, but mapped only +0.8 points more over 187 paired ITE spots (95 % range -0.9 to +2.4) |
| `vlm_weight` | `400.0` | How much a score counts: from a sure "no" to a sure "yes" is worth this many unknown cells (400 = 1 square meter). Used by describe mode's direction scores and by older score-list VLM replies; a direct candidate-ID choice does not use it |
| `vlm_timeout` | `8.0` | Seconds to wait for the VLM before going with the map score alone |
| `nav_log_dir` | empty | Folder for the navigation log; empty is off |
| `random_goal_share` | `0.0` | Chance (0-1) that a goal is drawn at random from the safe goals instead of taking the best one; only for collecting training data |
| `random_goal_seed` | `-1` | Seed for those random draws; -1 draws differently every run |
| `vlm_candidates` | `4` | How many of the best spots to show the VLM |
| `vlm_include_longest` | `true` | Also show the VLM the best spot on the longest unexplored edge when the best spots miss it |

### The navigation log

Set `NAV_LOG_DIR` in the container's environment (or the `nav_log_dir` parameter) and the explorer keeps a diary in that folder: `goals.jsonl` has one line per goal, with where Oak was, the goal, how it ended (`reached`, `failed` or `paused`), how many new map squares it led to (`revealed_cells`), and any recovery moves or stuck moments. With the VLM on, it also saves the camera picture toward the goal. Off by default. It is there for reading a run afterwards, and as training data if the VLM is ever fine-tuned: a picture labeled by what walking that way really showed. Each goal is written when the next one is sent, and the last one when the explorer stops.

With the VLM on (`shadow` or `active`), it also writes `decisions.jsonl`: one line per VLM choice, with every candidate goal, the map pick, the selected candidate ID, and the map at that moment saved beside it (`map_0001.npz` and so on). In `shadow` mode the VLM's pick is never driven to, so this is the only trace of what it would have done; the [Simulator](simulator.md#score-vlm-decisions) can score each pick against the true map.
Each goal line also says what the last scan showed in each of 8 directions (unknown map cells within 4 m, how far the lidar sees, and in describe mode what the camera saw), which of those directions the goal lies in, and whether the goal was drawn at random (`random_goal_share`). That is training data for a learned direction scorer: what each direction looked like, and what walking one of them really revealed. With `random_goal_share` above 0 Oak explores worse on purpose, so leave it at 0 except when collecting data in the simulator.

### SocialNav paths (watch only)

`ros2 run go2_auto_mapper socialnav_view` asks the [SocialNav](https://github.com/AMAP-EAI/SocialNav) model (CVPR 2026, Apache-2.0), served by `host_tools/socialnav/server.py` on a GPU server, which way to walk. Every 3 s it sends the last 5 camera pictures (1 s apart), where Oak was for each, and the goal: the explorer's current goal (`/frontier_explorer/goal`), or a point 3 m ahead (`goal_ahead_m`, `goal_left_m`) if the explorer is off. It publishes the 5 waypoints it gets back as `/socialnav/path` (add a Path display in RViz) and a line on `/socialnav/status` saying how many have room by the lidar. **It never drives Oak.** It needs `SOCIALNAV_URL` (default `http://localhost:8100/waypoints`). How well it works on Oak is unknown: the model's training prompt is private, `step_scale` is a guess (at least 0.3 m), and in a first test on fake pictures the goal barely changed its path.

### SocialNav steps (`socialnav_mode:=active`)

Off by default. When on, the explorer still picks **where** to go (a frontier on the lidar map), and SocialNav plans **how**: the explorer keeps the last 5 camera pictures with Oak's position (1 s apart), asks the SocialNav server for 5 waypoints toward the goal, and walks them itself instead of handing the goal to Nav2. Before each step it checks that the lidar sees room out to the waypoint (plus 0.3 m), that the padded body fits the costmap and the live scan along the way (the same check as the unstuck moves), and that Nav2's planner finds a path there (/compute_path_to_pose, which plans without driving). Then it slides straight there, sideways if needed and without turning, at most 0.5 m per step at `socialnav_speed` (0.10 m/s) on `/cmd_vel_mapper`, rechecking 4 times a second. After the 5 waypoints it asks again; within 0.5 m of the goal counts as reached (a scan follows, as after a Nav2 goal).

**The lidar wins.** A step that fails any check, or a slide whose clearance disappears, drops the goal (blacklisted like a failed Nav2 goal), Oak backs up with an unstuck move, and the explorer picks another goal. Three answers in a row with nowhere to move also drop it, and so does something within 0.3 m of the nose between slides. A planner approval only counts if Oak hasn't moved while the planner was thinking. **People:** with `yield_to_people` on, a person, their next steps or a group on the line of the next slide (or around its end) makes Oak wait up to 6 s for them to pass, like a Nav2 goal does, then carry on with the lidar and costmap checks still in force; it doesn't wait again until the way has been clear once. **If SocialNav doesn't answer for 30 s, Oak holds still** (no back-ups either) and keeps asking, and carries on by itself once it answers. It needs `SOCIALNAV_URL` (or `socialnav_url`) and the camera. Expect slower exploring than with Nav2 (0.10 m/s against up to 0.5 m/s); escapes to open space still use Nav2. TODO(Luis): how it compares in the simulator and on Oak.

### Using the VLM

Run Ollama on the Docker host or on a GPU server reachable from the container. The explorer and RViz VLM view send camera pictures to that server when enabled. The explorer falls back to the map score if Ollama takes longer than `vlm_timeout`, which can happen on the first request while the model loads.

1. On the machine running Ollama, start the service and run `ollama pull qwen3-vl:8b-instruct`. Run `ollama run qwen3-vl:8b-instruct "Reply with OK"` to load the model before the trial.
2. If Ollama is on a GPU server, forward port 11434 with `ssh -N -L 11434:localhost:11434 <user>@<gpu-server>`. Docker must be able to reach the forwarded port. The Linux Compose file uses localhost and the Windows Compose file uses `host.docker.internal`. Set `VLM_URL` before starting Compose if your endpoint differs. Set both `VLM_URL` and `VLM_MODEL` for vLLM, for example with the server's `/v1/chat/completions` URL and `Qwen/Qwen3-VL-8B-Instruct`.
3. From `docker/`, run a simulator trial in shadow mode. Shadow mode logs the model's pick while using the map's ranking. On Windows, run:

   ```shell
   docker compose -f docker-compose.windows.yml run --rm unitree_ros ros2 launch go2_sim sim.launch.py explore:=true vlm_mode:=shadow
   ```

   On Linux or WSL, use `docker compose run --rm` with the same service and launch arguments.
4. Look for `VLM agrees` or `VLM differs` in the explorer log. The log includes both picks and the model's reason.

### Describe mode

`vlm_mode:=describe` splits the job between two models, and by default the explorer **never waits** for either:

1. **While Oak turns its 360 degree scan**, each new 45 degree slice of the camera view goes to the VLM (`vlm_url`, `vlm_model`), which describes it in one sentence ("an open doorway into a dark room").
2. **Once all 8 slices are described** (or the turn ends, if sooner), a text model (`llm_url`, `llm_model`) gets the descriptions plus, for each direction, the unknown map cells within 4 m and how far the lidar sees. It answers with a whole number from 0 to 9 per direction, scores only, which keeps the answer short (40 tokens at most); Oak reads 9 as 1.0. Older answers with decimals between 0 and 1 still work. Both prompts are laid out in labelled parts (task, limits, score guide, output), and the direction data is fenced off and marked as observations, not instructions, so a description cannot steer the model.
3. **At a goal choice**, if a ranking made within 2 m and 120 s of where Oak stands is ready, goals in each direction earn `vlm_weight` times that direction's score. Otherwise the map score decides alone and the log says why (`none yet`, `made N m away`, `N s old`). Lidar and Nav2 still decide what is safe; a ranking only reorders goals the map offered.

The view prompt carries a short example, and the ranking prompt a score guide (0-2 little new space up to 8-9 strong evidence). Neither model issues a motion command or makes the safety decision.

The log shows `Direction ranking ready N s after the scan (K of 8 views described)`, then `Direction ranking used: it keeps/changes the goal`.

`rank_wait_s` (default `0`, off) lets the goal choice right after a scan wait up to that many seconds, counted from the scan's end, for that scan's ranking. Oak stands still while it waits. The log says `Waited N s for the direction ranking: it arrived` or `not ready, map score alone`. If the wait runs out, the map score decides as before.

**Fast models (simulator only).** With both models on vLLM (Qwen3-VL 8B describing each view and also ranking from text), one view took 0.40 s instead of 1.59 s on Ollama. On 100 ITE spots with the stepped scan, the camera on and `rank_wait_s:=1.5`, 322 of 345 rankings were ready before the scan ended (median 3.7 s early), so the wait never ran. Rankings changed the goal at 92 of 386 choices, but mapping did not change: -0.5 points against the same setup without describe mode (95 % range -2.9 to +2.0, 94 paired spots). With the current shorter prompt and `blocked_timeout:=2.0` in both arms, all 369 rankings that arrived were ready within the 1.5 s wait (median 3.4 s before the scan ended), and mapping was still the same: +0.1 points (95 % range -3.4 to +3.7, 96 paired spots).

**What it does to mapping (simulator only): nothing measurable.** In Noah's ITE hallway world with the Oak-matched simulator, 100 start spots per arm, with Qwen3-VL 8B describing and Qwen3 30B-A3B ranking, no setting mapped clearly more or less than with the VLM off: weight 400 -1.1 points, weight 5000 +1.4, weight 5000 with rankings reused within 2 m and 120 s -1.7, all within the noise. Ranking from map and lidar numbers alone, with no pictures, did as well as with them (-0.3). In every arm about half the runs end stuck near 25-30 % mapped, which a goal ranking cannot fix. Details in the [evidence page](../evidence/2026-11-29-describe-then-rank-ite.md). Nothing has run on Oak.

### Stepped scan

Next to a wall, Nav2's Spin often refuses a full 360 degree turn about 1.5 s in ("Collision Ahead"), because Oak's turning body would touch something on the costmap. Then the scan ends early, and in describe mode only a few directions get a picture. With `scan_steps:=4` the turn goes in four 90 degree pieces. When a piece is refused, the next pieces go the other way round toward the headings not yet seen; once both ways are refused, the scan ends with what it covered. A scan counts as done if it covered at least half a turn. Each piece gets its share of `scan_time_allowance` times 1.5, and a stepped scan left unfinished for more than 60 s starts over.

In the simulator benchmark, 90 % of stepped scans made a full circle, and describe mode got a description for 7.3 of 8 directions (4.3 to 4.7 with a single turn). Mapping did not change measurably: stepped scan alone was -1.4 points against a single turn, within the noise.

### Bigger text models

Two bigger text models, served with vLLM instead of Ollama, ranked no better (simulator only, 100 ITE spots each, stepped scan, weight 5000): Qwen2.5-72B-Instruct (AWQ) +0.8 points against the 30B model and Qwen3-32B (AWQ, `llm_no_think:=true`) -1.3, both within the noise. Both answered too slowly for the ranking to matter much: with six simulators sharing one server, a ranking was ready a median 8 s after the scan ended, so it was used at about 40 % of goal choices instead of 78 % with the 30B model. Details in the [stepped scan and bigger models evidence page](../evidence/2026-12-03-stepped-scan-bigger-rankers-ite.md).

**Running it.** Both models must stay loaded with a short context: with Ollama's default context the 30B model's working memory (22 GB) pushed most of it onto the CPU and one ranking took 26 s; with `OLLAMA_CONTEXT_LENGTH=4096` it fit on two 23 GB GPUs and took about 4 s. Load each model once before a run: the first answer after loading is slow.
With vLLM on the university server's Turing GPUs (no bfloat16, no FlashAttention), serve AWQ models with `--dtype half --quantization awq`; the 72B model fits on two 23 GB GPUs only with `--max-model-len 2048 --gpu-memory-utilization 0.98 --enforce-eager`, and the 32B model fits on one GPU with the same short context. Once, a two-GPU vLLM server froze while starting right after another one stopped; serving on one GPU avoided it. TODO(Luis): find out why the two-GPU start froze.

## Connects to

- [SLAM](slam.md) - reads `/map` and the `map` frame.
- [Nav2](nav2.md) - sends goals to `/navigate_to_pose`, uses `/spin` and `/backup`, reads `/local_costmap/costmap`.
- [Lidar](lidar.md) - reads `/scan` and `/point_cloud2` to check it is safe to move.
- [twist_mux](twist-mux.md) - recovery moves and waits for people on `/cmd_vel_mapper` (priority 6).
- [Object detection](object-detection.md) - reads `/people` (people, their walking forecast and groups, `odom` frame).
- [RViz panels](rviz-panels.md) - the AutoMapper panel starts and stops it.
- [Simulator](simulator.md) - try it with no robot, or score it over 10 runs.
- [Scoreboard](scoreboard.md) - counts goals and recoveries from structured events.
- [RViz panels](rviz-panels.md) - the VLM view button runs `vlm_view`, which publishes `/vlm/view` (picture) and `/vlm/description` (text).
- [Camera](camera.md) - with `vlm_mode` on, keeps one `/camera/image_raw` picture per direction for the VLM.

## How it breaks

From the package README and Luis's commits (Oct 14-19):

- **Stopping for no reason.** Drifted floor points in the 3D cloud were marked as obstacles, and a 0.5 m lidar cut-off hid walls beside the robot. Fixed by giving Nav2 only the filtered 2D scan and lowering the minimum range to 0.1 m.
- **"No usable goal".** Press Scan: it re-looks and retries recently failed spots.
- **Nibbling the nearest edge.** Ranking goals by distance made it creep along the closest frontier; replaced by "most revealed per meter" on 2026-10-16.
- **Two motions at once.** Codex reviews on 2026-10-17 found cases where a late Nav2 reply or a recovery move could override a stop; each maneuver is now tracked until Nav2 confirms it ended, and a latched stop always wins.
- **Latched stopped next to the first close wall.** The unstuck check used to look at Oak's whole padded body, including the nose. Once something was within about 0.25 m of the nose, its inflated cost already covered the body, so backing away and both side moves all looked blocked, and Oak waited forever ("no safe direction: rear and both sides lack clearance"). It also refused moves through Nav2's inscribed band (cells where the robot's *centre* would touch) on top of the padded body, which doubled the body's width, so backing out along a wall 0.2 m away looked blocked too. And it never accepted backing up at all: straight behind Oak is the scan's last-plus-one ray, which it read as "no measurement". Found in the [Simulator](simulator.md). Now the whole body is checked through the allowed drift against walls themselves (lethal cells), only the obstacle Oak backs away from is ignored, and the scan wraps around. A first version checked only the half of the body facing the move, which a review caught: a wall beside the front half could be hit if Oak turned while backing up. These fixes reached master in pull request #41 (2026-11-05). In the simulator Oak could still latch stopped beside a 1.2 m doorway: a 10-run batch on master `714de91` (2026-11-06) finished 0 of 10, mean 71.0 %, and 8 of the 10 ended on "no safe direction" ([Experiments](experiments.md), [1648e94](https://github.com/maxhawksby/go2-fusion/commit/1648e943ec5ae0d3a839ee45fb0e6b4330896408)). Since then the explorer also tries shorter moves (0.15 m, then 0.08 m) through the same safety checks when the normal 0.3 m move cannot fit. The shorter-move behavior still needs a repeatable simulator comparison and supervised Oak confirmation.
- **Stopped forever when Nav2 refused its turns.** Wedged near a wall, with no slide that fits and Nav2 refusing every turn, Oak logged `Still stopped: no safe direction on the latest scan` and never asked for a goal again. Since issue #93 the latch is released after the next fresh scan, and the loop asks Nav2 for a goal. This is only proven in a test with a fake world and a fake Nav2 (`test/test_stuck_in_corridor.py`); the test shows goals are sent, not that Oak gets out, because its fake Nav2 never moves Oak. The same test file checks that the stop still holds while the lidar cloud is dead or Nav2's turn server is down. While something is within 0.3 m of the nose and no slide fits, the obstacle watch still drops each new goal at once, and an earlier simulator experiment that released the latch after 20 s never freed Oak (see [Experiments](experiments.md)). TODO(Max): run the 10-run simulator batch and one supervised hallway run on Oak.
- **Finishing with small gaps left.** Since the finish rule above, a finished map can still have a few unmapped patches, each smaller than a door. In 50 simulator runs it ended, every map was at least 97 % complete (the three under 98 % were checked by eye and missed no doorway), but that was the old simulator (perfect odometry, 12 m lidar). A real doorway seen only at a sharp angle could look shorter than 0.6 m and be given up. TODO(Max): rerun on the new simulator and once on Oak.
- **Backing up is new on the real Oak.** Before pull request #41 these moves were always refused, so Oak has never actually backed up or slid sideways on its own. Now it will. The first tries on the real floor need a spotter ready to stop it (an empty Twist on `/cmd_vel_joy`, or the gamepad).
- **Ctrl+C did not stop cleanly.** ROS shut itself down before the auto mapper's stop step ran, so the final zero speed and the Nav2 goal cancel never went out. Fixed in pull request #41: ROS now stays up until that step is done.
- **Waits for fresh data.** After every scan or move it waits up to 12 s for newer `/scan`, `/point_cloud2`, `/map`, costmap and TF. If they don't come, exploration stays stopped until Scan is pressed.
- **The 3D cloud forgets moved objects only where Oak looks** (see [Lidar](lidar.md)); neither SLAM nor the 3D map is cleared during recovery.
- **People positions are rough.** They come from the camera's box-height guess (see [Object detection](object-detection.md)), so Oak can wait for a person who is farther away than they look, or steer around one who is not quite where they seem. The camera only looks forward, so people behind or beside Oak are not seen. TODO(Luis): test with people in the lab.
- **Waiting too long gets the goal dropped.** Nav2 gives up a goal after 10 s without movement (`movement_time_allowance`); the 6 s wait stays under that, so don't raise one without the other.
- **Big maps** make each step slower, because the whole map is rescanned every cycle.
- **VLM server down or slow** (tunnel closed, server off, wrong address): it logs the error, uses the map choice, and retries after 30 s. Exploring never stops for it. In `active` and `shadow` modes, a goal choice can wait up to `vlm_timeout` seconds for the response.
- **VLM has no current view of a candidate.** The camera only sees ahead, so if none of the shortlisted goals has a recent facing picture (for example right after a move, before the next 360 degree turn), the explorer uses the map choice. Candidates without a view are not sent to the model. The VLM is new and untested on Oak (added 2026-10-28).

## Who's on it and what's next

**Luis** owns the auto mapper. In the week of 2026-10-18 he made exploration reliable (fixes above, Scan and Reset maps buttons, faster frontiers, Nav2 and SLAM tuning) and merged it to master. Max fixed the unstuck move after the [Simulator](simulator.md) found it latching (pull request #41), and Noah fixed the Ctrl+C cleanup in the same pull request. Next: full exploration tests on Oak, with a spotter for the first back-up moves.

## The code

https://github.com/maxhawksby/go2-fusion/tree/master/src/go2_auto_mapper (`explorer.py` runs the loop; `frontier_scoring.py`, `vlm_ranking.py`, `recovery.py`, `obstacle_sensing.py` and `open_space.py` hold the logic that has unit tests).

With the robot stack running (SLAM and Nav2 on) and a person watching Oak:

```shell
cd docker
docker compose exec unitree_ros bash -ic 'ros2 run go2_auto_mapper explorer'
```

Change a setting at start, for example `ros2 run go2_auto_mapper explorer --ros-args -p min_frontier_size:=10`. Scan on demand: `ros2 service call /frontier_explorer/scan std_srvs/srv/Trigger`.

Ctrl+C stops it and cancels the Nav2 goal. If it runs in the background, stop it with `pkill -f 'go2_auto_mapper/lib/go2_auto_mapper/explorer'`. Emergency stop from another terminal:

```shell
docker compose exec unitree_ros bash -ic 'ros2 service call /navigate_to_pose/_action/cancel_goal action_msgs/srv/CancelGoal "{}"'
docker compose exec unitree_ros bash -ic 'ros2 topic pub /cmd_vel_joy geometry_msgs/msg/Twist "{}" --once'
```

Tests, no robot needed:

```shell
docker compose run --rm unitree_ros bash -c 'python3 -m pytest /ros2_ws/src/go2_auto_mapper/test'
```

The robot build check on GitHub also runs these tests on every pull request (style checks are skipped there for now). `test_stuck_in_corridor.py`, `test_recovery.py` and `test_obstacle_sensing.py` also run outside Docker with only Python, numpy and pytest. The corridor test runs the real explorer against fake ROS modules (`test/ros_stubs.py`) in a fake world (`test/oak_corridor.py`).

<!-- sources: src/go2_auto_mapper/README.md, go2_auto_mapper/explorer.py (subscriptions, action clients, /cmd_vel_mapper), obstacle_sensing.py, frontier_scoring.py, src/go2_robot_sdk/config/twist_mux.yaml, src/go2_rviz_plugins/src/auto_mapper_panel.cpp, docs/USEFUL_COMMANDS.md, AGENTS.md, docs/FUSION.md, git log Oct 14-19 (commits 7ebad74, 6bf385f, 1973d50, 7b3a8e7, 9b9e25b, 264939b, a51627d), contract team updates (Luis) -->

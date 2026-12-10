# INF1771 – Final assignment (drone challenge)

Python agent that connects to the INF1771 server (TCP, port 8888), explores the map, collects treasures,
fights other drones and logs every action on screen.

## Group members

| Name | Student ID |
|---|---|
| Noemie Wawrzyniak | 2620620 |
| Gabrielle Mulinari | 1811897 |

Drone name used at the competition (09/12): **Tinkie**.

## Project overview

The drone never sees the map: it builds its own map from its sensors and combines three AI techniques
covered in the course.

1. **Logic (perception):** a Wumpus-world style knowledge base. A breeze means a pit in a neighbouring cell,
   a flash means a teleporter. From these facts the drone deduces which cells are safe, certainly dangerous
   or still risky, and it only walks on cells proven safe.
2. **Search (planning):** Dijkstra over (x, y, direction) with the real action costs (moving and turning both
   cost 1), used to reach the nearest unexplored safe cell, a treasure, a potion or a way out of a line of fire.
3. **Finite state machine (decision):** at every step the drone picks one action according to a priority list
   of states: flee when low on energy and under fire, attack an enemy in sight, pick up items, look around
   when an enemy is heard, go heal, explore, revisit treasure spots that may have respawned, use teleporters
   when nothing safe is left, or wait.

The behaviour was tuned with logs from real matches on the training server (e.g. reading the `d;`/`h;` hit
notifications, fleeing before energy gets too low, giving up on targets that are out of reach).

## Running

```
python main.py [--host=atari.icad.puc-rio.br] [--port=8888] [--name=NAME] [--fast] [--duration=SECONDS] [--log=FILE]
```

The program waits for the `Game` state, plays the match, then waits for the next one. Everything is printed
on screen and also written to `main_log.txt` (with the raw server traffic), or to `main_log_<name>.txt` when `--name=` is given, or to the file given with `--log=`.

`python explore.py [max_actions] [--fast]` runs the exploration only (part A), writing `explore_log.txt`.

## Structure

| File | Role |
|---|---|
| `perception.py` | Part A: socket client, parsing of observations/status, `WorldMap` with logical deduction, `Perception` (actions + state) |
| `explore.py` | Part A: Dijkstra planning over (x, y, direction) and the exploration loop |
| `strategy.py` | Part B: finite state machine that decides each action |
| `main.py` | Competition program: match loop, game state checks, logging |
| `test_*.py` | Offline tests (no server needed) |

## AI techniques

- **Logic (Wumpus-world deduction):** a breeze means a pit in a neighbouring cell, a flash means a teleporter.
  Cells are classified as safe, risky, certain pit, certain teleporter or wall; the drone only walks on safe cells.
- **Search:** Dijkstra over (x, y, direction) with the real action costs (forward, backward and turn cost 1),
  used to reach the nearest frontier cell, item spot or potion.
- **Finite state machine (part B):** priority-ordered states, one action per step:

| State | When | What it does |
|---|---|---|
| FLEE | energy ≤ 50 and damaged or enemy in sight, unless the enemy is nearly dead (100 − 10 × our hits in the current duel ≤ 20, reset when it leaves our sight) | step out of the enemy's row/column |
| ATTACK | enemy in the line of sight | shoot; after 4 shots without a hit at the same target, ignore it for 10 s (out of reach) |
| GRAB | light on the current cell | pick it up (potion only if energy ≤ 90) |
| SCAN | damaged / steps heard, nobody in sight (not with energy ≤ 50) | turn up to 3 times to find the enemy |
| HEAL | energy ≤ 60 and a potion spot is known | walk to it |
| EXPLORE | safe unvisited cells left | walk to the nearest one |
| COLLECT | an emptied treasure spot may have respawned | walk back to it (waiting time doubles if it was still empty) |
| RISK | only pit-free cells left (at most 6 per match) | step in; if it is a teleporter the drone is relocated |
| CAMP | nothing else to do | wait on a treasure spot; observing costs no points |
| WAIT | agent not in `game` state (e.g. dead) | poll the server |

Cells that may contain a pit are never entered. With energy ≤ 50, paths also avoid the row and column of the
last enemy seen (its line of fire) for 15 seconds.

When an enemy we never saw shoots us, the drone knows it is on its row or column. With energy ≤ 50 it first leaves
both lines, then avoids them for 30 s (doubled at each new episode on the same row/column, max 15 min), so it does
not walk straight back into the same line of fire. A static shooter guarding a corridor can still wear it down
slowly: potions (HEAL) are the only real answer.

`WorldMap` caches its deductions (they only change when the map grows), so each decision stays at about 1–2 ms
even on a fully explored map.

Damage and hits are not part of the `o` reply on the real server: it pushes `d;<shooter>` and `h;<target>` lines,
which `Perception` turns into `obs.damage` / `obs.hit`.

## Tests

```
python test_perception.py   # deduction + exploration on a fake world
python test_reel.py         # client against a local server that mimics the real replies
python test_strategy.py     # state machine: enemy, teleporter, potion, treasure, pits
```

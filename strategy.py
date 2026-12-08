"""Part B: decision layer, a finite state machine on top of Perception (part A) and explore.plan.

Each call to Agent.step() looks at the latest observation and runs exactly ONE action (or a free wait).
States, in priority order:
  FLEE     low energy, under fire or enemy in sight, and the
           enemy is not nearly dead (estimated from our hits) -> step out of the line of fire
  ATTACK   enemy in the line of sight                     -> shoot (-10 per shot, 10 damage, +1000 per kill)
  GRAB     light on the current cell                      -> pick it up (potion only if energy is not full)
  SCAN     took damage / heard steps, nobody in sight     -> turn around (up to 3 turns) to find the enemy
                                                             (skipped with low energy)
  HEAL     low energy and a potion spot is known          -> walk to it
  EXPLORE  safe unvisited cells left                      -> Dijkstra to the nearest one (part A)
  COLLECT  a treasure spot that may have respawned        -> walk back to it
  RISK     only pit-free cells left (maybe teleporters)   -> step in: a teleporter just relocates us
  CAMP     nothing useful left                            -> wait on a treasure spot (observing costs nothing)
  WAIT     agent not in 'game' state (e.g. dead)          -> wait and poll the server
Pits are never entered: falling in one costs -1000 and ends the game.
With low energy, every path also avoids the row and column of the last enemy seen (its line of fire) and of the
cells where an unseen enemy shot us (30 s, doubled at each new episode on the same row/column).
"""
import time
from perception import DIRS
from explore import plan, execute

FLEE, ATTACK, GRAB, SCAN, HEAL, EXPLORE, COLLECT, RISK, CAMP, WAIT = (
    "FLEE", "ATTACK", "GRAB", "SCAN", "HEAL", "EXPLORE", "COLLECT", "RISK", "CAMP", "WAIT")

class Agent:
    def __init__(self, p, log=print, potion_threshold=90, heal_energy=60, flee_energy=50,
                 respawn_wait=40.0, max_respawn_wait=300.0, scan_cooldown=6.0, max_risk=6,
                 camp_wait=0.5, inactive_wait=1.0, duel_timeout=5.0, enemy_energy=100, danger_memory=15.0,
                 max_misses=4, miss_ignore=10.0, hot_memory=30.0, hot_max=900.0, clock=time.time):
        self.p, self.log, self.clock = p, log, clock
        self.potion_threshold = potion_threshold  # same rule as part A: no potion above this energy
        self.heal_energy = heal_energy            # go looking for a potion at or below this energy
        self.flee_energy = flee_energy            # at or below this energy, run unless the enemy is weaker
                                                  # (50: leaving the line of fire takes ~2 actions = ~2 more hits)
        self.duel_timeout = duel_timeout          # seconds without combat that end the current duel
        self.enemy_energy = enemy_energy          # assumed energy of an enemy at the start of a duel
        self.danger_memory = danger_memory        # seconds the last seen enemy position is kept
        self.max_misses, self.miss_ignore = max_misses, miss_ignore   # give up on a target after N shots w/o hit
        self.hot_memory = hot_memory              # seconds the lines through a cell where an unseen enemy shot us stay "hot"
        self.hot_max = hot_max                    # ... doubled at each new episode on the same row/column, up to this
        self.respawn_wait = respawn_wait          # seconds before revisiting an emptied item spot
        self.max_respawn_wait = max_respawn_wait
        self.scan_cooldown = scan_cooldown        # seconds between two 360-degree scans
        self.max_risk = max_risk                  # max steps into not-proven-safe (but pit-free) cells per match
        self.camp_wait, self.inactive_wait = camp_wait, inactive_wait
        self.state = None
        self.spots = {}         # (x,y) -> "blue"|"red"|"weak": every cell where an item light was ever seen
        self.empty_since = {}   # spot -> time it was last seen without light
        self.spot_wait = {}     # spot -> current respawn wait (doubles each time a revisit finds it empty)
        self.grab_pos, self.grab_tries = None, 0
        self.scan_left, self.last_scan = 0, -1e9
        self.risk_moves = 0
        self.teleporters = set()  # cells that teleported us when we stepped in
        self.actions = self.shots = self.hits = self.grabs = self.teleports = 0
        self.duel_hits, self.last_combat = 0, -1e9   # our hits in the current duel -> estimated enemy energy
        self.enemy_cell, self.enemy_seen = None, -1e9  # last enemy position seen in the line of sight
        self.avoid = None                              # cells not to enter this step (enemy line of fire)
        self.hot = {}                                  # cell -> (time, duration) of a shot from an unseen enemy
        self.hot_hist = []                             # every cell where that happened (one per episode)
        self.flee_horizontal = None                    # axis to leave while fleeing (fixed for the whole flight)
        self.miss_key, self.misses, self.miss_until = None, 0, -1e9   # shots without a hit at the same target

    # ------------------------------------------------------------ helpers
    def _set(self, state, why=""):
        if state != self.state:
            self.log(f"[FSM] {self.state} -> {state}" + (f" ({why})" if why else ""))
            self.state = state

    def _act(self, act, note=""):
        """Runs F/B/L/R/G(grab)/S(shoot), logs it and detects teleports."""
        p = self.p
        before, d = p.pos, p.dir
        names = {"F": "forward", "B": "backward", "L": "turn left", "R": "turn right", "G": "grab", "S": "shoot"}
        self.log(f"[{self.state}] {names[act]} {note} (pos {before}, energy {p.energy}, score {p.score})")
        self.actions += 1
        if act == "G":
            self.grabs += 1; p.grab()
        elif act == "S":
            self.shots += 1; p.shoot()
        else:
            execute(p, act)
        if act in "FB" and before and p.pos and abs(p.pos[0] - before[0]) + abs(p.pos[1] - before[1]) > 1:
            dx, dy = DIRS[(d + (2 if act == "B" else 0)) % 4]
            entered = (before[0] + dx, before[1] + dy)
            self.teleporters.add(entered); self.teleports += 1
            self.log(f"[teleport] stepped into {entered}, woke up at {p.pos}")

    def _go(self, targets, state, why="", allow_enter=False):
        """One step of the cheapest path to the nearest target. False if no target is reachable."""
        if targets is not None and not targets: return False
        res = plan(self.p, targets, allow_enter, self.avoid)
        if not res: return False
        act, target = res
        self._set(state, why)
        self._act(act, f"towards {target}")
        return True

    def _remember(self):
        """Keeps track of item spots, including those already picked up (items may respawn)."""
        p, now = self.p, self.clock()
        pos, o = p.pos, p.obs
        if pos is None: return
        kind = "blue" if o.blue else "red" if o.red else "weak" if o.weak else None
        if kind:
            self.spots[pos] = kind
            if pos in self.empty_since:          # the item (re)appeared
                del self.empty_since[pos]
                self.spot_wait[pos] = self.respawn_wait
                if self.grab_pos == pos: self.grab_tries = 0
        elif pos in self.spots:
            if pos not in self.empty_since:
                self.empty_since[pos] = now      # just picked up (or taken by someone else)
            elif self._available(pos, now):      # came back for a respawn that did not happen: wait longer
                self.spot_wait[pos] = min(self.max_respawn_wait, 2 * self.spot_wait.get(pos, self.respawn_wait))
                self.empty_since[pos] = now

    def _available(self, c, now=None):
        now = self.clock() if now is None else now
        return c not in self.empty_since or now - self.empty_since[c] >= self.spot_wait.get(c, self.respawn_wait)

    def _spots(self, kinds, only_available=True):
        return {c for c, k in self.spots.items() if k in kinds and (not only_available or self._available(c))}

    def _risk_cells(self):
        """Unvisited cells next to visited ones that are proven pit-free but not proven teleporter-free."""
        m, out = self.p.map, set()
        for v in m.visited:
            for n in m.neighbors(*v):
                if n not in m.visited and n not in m.walls and m._hazard_free(n, "pit") and not m.is_safe(n):
                    out.add(n)
        return out

    def _combat_update(self, now):
        """Counts hits/damage pushed by the server and keeps track of the current duel."""
        p = self.p
        if p.hit_names: self.misses = 0
        for name in p.hit_names:
            self.hits += 1; self.duel_hits += 1
            self.log(f"[combat] hit {name}")
        for name in p.damage_names:
            self.log(f"[combat] damage from {name} (energy {p.energy})")
        if p.damage_names and p.obs.enemy_dist is None and p.pos:
            # Shot by an enemy we cannot see: it is on this cell's row or column. Remember it, so that with low
            # energy we do not walk straight back into the same line of fire (seen in a test: 4 round trips, dead).
            # Exponential back-off: each new episode on the same row/column doubles how long the lines stay hot.
            x, y = p.pos
            if p.pos in self._hot_area(now):
                dur = self.hot.get(p.pos, (0.0, self.hot_memory))[1]       # same episode: do not escalate
            else:
                prior = sum(1 for (hx, hy) in self.hot_hist if hx == x or hy == y)
                dur = min(self.hot_max, self.hot_memory * 2 ** prior)
                self.hot_hist.append(p.pos)
            self.hot[p.pos] = (now, dur)
            self.log(f"[combat] shot at {p.pos} by an unseen enemy: row/column marked hot for {dur:.0f} s")
        if p.obs.enemy_dist is not None:
            dx, dy = DIRS[p.dir]
            self.enemy_cell, self.enemy_seen = (p.pos[0] + dx * p.obs.enemy_dist, p.pos[1] + dy * p.obs.enemy_dist), now
        if p.hit_names or p.damage_names or p.obs.enemy_dist is not None:
            self.last_combat = now
        elif self.duel_hits:
            # Lost sight of the enemy: it may drink a potion before coming back, so forget the estimate.
            self.log(f"[combat] enemy out of sight, forgetting the {self.duel_hits} hits of this duel")
            self.duel_hits = 0

    def _line_of_fire(self, now):
        """Row and column (up to 10 cells, stopping at known walls) of the last enemy seen; None if too old."""
        if self.enemy_cell is None or now - self.enemy_seen > self.danger_memory: return None
        m, (ex, ey) = self.p.map, self.enemy_cell
        cells = {(ex, ey)}
        for dx, dy in DIRS:
            for k in range(1, 11):
                c = (ex + dx * k, ey + dy * k)
                if not m.inside(*c) or c in m.walls: break
                cells.add(c)
        return cells

    def _hot_area(self, now):
        """Rows and columns (up to 10 cells, stopping at known walls) through every recently "hot" cell."""
        m, cells = self.p.map, set()
        for c in [c for c, (t, dur) in self.hot.items() if now - t > dur]: del self.hot[c]
        for (hx, hy) in self.hot:
            cells.add((hx, hy))
            for dx, dy in DIRS:
                for k in range(1, 11):
                    c = (hx + dx * k, hy + dy * k)
                    if not m.inside(*c) or c in m.walls: break
                    cells.add(c)
        return cells

    def _target_ignored(self, now):
        """Same target (the enemy's cell, from our position + direction + distance) that already took
        max_misses shots without any hit: it is out of reach (seen in a real match: two drones 10 cells
        apart shooting forever). After miss_ignore seconds it gets max_misses new tries."""
        p = self.p
        dx, dy = DIRS[p.dir]
        key = (p.pos[0] + dx * p.obs.enemy_dist, p.pos[1] + dy * p.obs.enemy_dist)
        if self.misses >= self.max_misses and now >= self.miss_until:
            self.misses = 0                      # ignore period over: try again
        if key != self.miss_key:
            self.miss_key, self.misses, self.miss_until = key, 0, -1e9
        return self.misses >= self.max_misses and now < self.miss_until

    def _enemy_weaker(self):
        """Each of our hits removes 10 from the enemy. With low energy, keep fighting only if the enemy is
        nearly dead (estimate <= 20) AND should die before us; the estimate can be wrong (potions), so be careful."""
        est = self.enemy_energy - 10 * self.duel_hits
        return est <= 20 and est < self.p.energy

    def _flee(self, now):
        """Leaves the line of fire: shots go in straight lines, so a cell off the enemy's row/column is enough.
        The line is taken from the last enemy position seen; if unknown, from the facing direction when the
        flight started (kept fixed: recomputing it after each turn made the drone spin in place)."""
        p, m = self.p, self.p.map
        x, y = p.pos
        danger = self._line_of_fire(now)
        if self.state != FLEE or self.flee_horizontal is None:
            self.flee_horizontal = p.dir in (1, 3)
        near = {(x + dx, y + dy) for dx in range(-3, 4) for dy in range(-3, 4) if 0 < abs(dx) + abs(dy) <= 3}
        hot = self._hot_area(now)
        if danger:
            off = {c for c in near if c not in danger and m.is_safe(c)}
        elif hot and p.pos in hot:   # shot by an enemy we never saw: it is on our row OR column -> leave both
            off = {c for c in near if c not in hot and m.is_safe(c)}
        else:
            off = {c for c in near if (c[1] != y if self.flee_horizontal else c[0] != x) and m.is_safe(c)}
        why = f"energy {p.energy}, enemy estimated at {self.enemy_energy - 10 * self.duel_hits}"
        known = {c for c in off if c in m.visited}   # visited = surely free; a deduced-safe cell may be a wall
        if self._go(known, FLEE, why + ", leaving the line of fire"): return
        if self._go(off, FLEE, why + ", leaving the line of fire"): return
        self._set(FLEE, why)
        if p.obs.enemy_dist is not None:     # no way out of the line (e.g. a corridor): shooting beats spinning
            return self._act("S", "no way out of the line of fire, fighting back")
        if m.is_safe(p._front()): return self._act("F", "to get away")
        if m.is_safe(p._front(back=True)): return self._act("B", "to get away")
        return self._act("R", "looking for a way out")

    def _leave_hot(self, now):
        """Walks (<= 3 steps) to a cell outside every hot row/column. False if there is none within reach."""
        m = self.p.map
        hot, x, y = self._hot_area(now), *self.p.pos
        off = {(x + dx, y + dy) for dx in range(-3, 4) for dy in range(-3, 4) if 0 < abs(dx) + abs(dy) <= 3}
        off = {c for c in off if c not in hot and m.is_safe(c)}
        why = "still on a hot row/column, leaving it before exploring"
        return self._go({c for c in off if c in m.visited}, FLEE, why) or self._go(off, FLEE, why)

    def _should_grab(self):
        p, o = self.p, self.p.obs
        if not (o.blue or o.red or o.weak): return False
        if p.pos != self.grab_pos: self.grab_pos, self.grab_tries = p.pos, 0
        if self.grab_tries >= 2: return False
        if o.red and not (o.blue or o.weak) and p.energy > self.potion_threshold: return False
        return True

    # ------------------------------------------------------------ decision
    def step(self):
        p, o, now = self.p, self.p.obs, self.clock()
        self._remember()
        self._combat_update(now)
        low = p.energy <= self.flee_energy
        base = self._line_of_fire(now) if low else None
        self.avoid = base                      # used by FLEE: only the enemy's known line (hot cells would trap it)

        if low and p.pos in self._hot_area(now) and not (o.damage or o.enemy_dist is not None):
            # One step of the flight is not enough: we may still stand on the hot row/column, and exploring from
            # here would walk straight back into the shooter's line. Finish leaving it first.
            if self._leave_hot(now): return
        if low and (o.damage or o.enemy_dist is not None) and not self._enemy_weaker():   # low energy: do not pick fights
            self.scan_left = 0
            return self._flee(now)

        if o.enemy_dist is not None and not self._target_ignored(now):
            self.scan_left = 0
            self._set(ATTACK, f"enemy {o.enemy_dist} cells ahead")
            self._act("S")
            self.misses = 0 if p.hit_names else self.misses + 1
            if self.misses >= self.max_misses:
                self.miss_until = now + self.miss_ignore
                self.log(f"[combat] {self.misses} shots without a hit at enemy {o.enemy_dist} cells ahead: "
                         f"out of reach, ignoring it for {self.miss_ignore:.0f} s")
            return

        if self._should_grab():
            self.grab_tries += 1
            self._set(GRAB, f"{o.tokens()} on {p.pos}")
            return self._act("G")

        if low: self.scan_left = 0       # with low energy, do not turn around looking for a fight
        elif self.scan_left == 0 and (o.damage or (o.steps and now - self.last_scan >= self.scan_cooldown)):
            self.scan_left, self.last_scan = 3, now   # being shot always triggers a scan; steps at most every few seconds
        if self.scan_left > 0:
            self.scan_left -= 1
            self._set(SCAN, "under fire, enemy not in sight" if o.damage else "enemy nearby but not in sight")
            return self._act("R", "looking for the enemy")

        if low:                                # walking around with low energy: also keep out of the hot lines
            hot = self._hot_area(now)
            if hot and p.pos not in hot: self.avoid = (base | hot) if base else hot
        if p.energy <= self.heal_energy and self._go(self._spots({"red"}), HEAL, f"energy {p.energy}"): return
        if self._go(None, EXPLORE): return
        if self._go(self._spots({"blue", "weak"}), COLLECT, "item spot may have respawned"): return
        if self.risk_moves < self.max_risk:
            risk, tele_before = self._risk_cells(), self.teleports
            if self._go(risk, RISK, "no safe cell left, pit-free cell (maybe a teleporter)", allow_enter=True):
                if p.pos in risk or self.teleports > tele_before:   # actually stepped into one
                    self.risk_moves += 1
                return
        return self._camp()

    def _camp(self):
        """Stays on (or walks to) a treasure spot, waiting for a respawn or an enemy; waiting costs nothing."""
        p = self.p
        camp = self._spots({"blue", "weak"}, only_available=False) or self._spots({"red"}, only_available=False)
        if camp and p.pos not in camp and self._go(camp, CAMP, "walking to a treasure spot to wait"): return
        self._set(CAMP, "nothing left to do, waiting")
        time.sleep(self.camp_wait)
        p.refresh()

    def wait_inactive(self):
        """Called while the agent is not in 'game' state (dead, respawning...)."""
        self._set(WAIT, f"agent state '{self.p.state}'")
        self.scan_left = 0
        time.sleep(self.inactive_wait)
        self.p.refresh()

    def summary(self):
        return (f"actions {self.actions} | shots {self.shots} (hits {self.hits}) | grabs {self.grabs} | "
                f"item spots {len(self.spots)} | teleports {self.teleports}")

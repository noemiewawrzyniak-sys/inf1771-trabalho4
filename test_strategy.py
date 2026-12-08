"""Test of part B without a server: extends test_perception.FakeWorld with a static enemy, a teleporter,
item pickup and score, then lets the state machine play a few hundred steps on a small walled area.
Damage and hits are pushed as 'd;<name>' / 'h;<name>' lines, like the real server does.
Scenario 1: harmless enemy, low starting energy. Scenario 2: the enemy shoots back (duel)."""
import time
from perception import *
from strategy import Agent
from test_perception import FakeWorld   # also used directly in scenario 3

class FakeWorld2(FakeWorld):
    def __init__(self, shoots=False, energy=25, **kw):
        super().__init__(**kw)
        self.events, self.shoots = [], shoots
        self.enemy, self.enemy_hp = (2, 6), 100
        self.tele = {(7, 6)}
        self.potion = {(8, 2)}
        self.score, self.energy, self.hits, self.teleported = 0, energy, 0, 0
        self.damage_next = True

    def _in_sight(self):
        dx, dy = DIRS[self.d]
        x, y = self.pos
        for k in range(1, 11):
            x, y = x + dx, y + dy
            if not WorldMap.inside(x, y) or (x, y) in self.walls: return None
            if (x, y) == self.enemy and self.enemy_hp > 0: return k
        return None

    def _enemy_line(self):
        """True if the (living) enemy shares a row/column with us, no wall in between, within 10 cells."""
        (x, y), (ex, ey) = self.pos, self.enemy
        if self.enemy_hp <= 0 or (x != ex and y != ey) or abs(x - ex) + abs(y - ey) > 10: return False
        sx, sy = (ex > x) - (ex < x), (ey > y) - (ey < y)
        cx, cy = x + sx, y + sy
        while (cx, cy) != (ex, ey):
            if (cx, cy) in self.walls: return False
            cx, cy = cx + sx, cy + sy
        return True

    def cmd(self, c, expect=None):
        r = self._cmd(c, expect)
        if self.shoots and c in ("w", "s", "a", "d", "t", "e") and self._enemy_line() and self.energy > 0:
            self.energy -= 10; self.events.append("d;Bot")        # the enemy shoots back after each of our actions
        return r

    def _cmd(self, c, expect=None):
        if c in ("w", "s", "a", "d", "t", "e"): self.score -= 1
        if c == "t":
            self.score -= 5
            if self.pos in self.treasure: self.treasure.discard(self.pos); self.score += 1000
            if self.pos in self.potion: self.potion.discard(self.pos); self.energy = min(100, self.energy + 50)
            return "ok"
        if c == "e":
            self.score -= 10
            self.hit = self._in_sight() is not None
            if self.hit:
                self.hits += 1; self.enemy_hp -= 10; self.score += 250; self.events.append("h;Bot")
                if self.enemy_hp <= 0: self.score += 1000
            return "ok"
        r = super().cmd(c, expect)
        if c in ("w", "s") and self.pos in self.tele:
            self.pos = (2, 2); self.teleported += 1
        if c == "o":
            t = [x for x in r[2:].split(",") if x]
            if any(n in self.tele for n in WorldMap().neighbors(*self.pos)): t.append("flash")
            if self.pos in self.potion: t.append("redLight")
            if self.enemy_hp > 0 and abs(self.pos[0] - self.enemy[0]) + abs(self.pos[1] - self.enemy[1]) <= 2: t.append("steps")
            k = self._in_sight()
            if k is not None: t.append(f"enemy#{k}")
            if self.damage_next: self.events.append("d;Bot"); self.damage_next = False
            return "o;" + ",".join(t)
        if c == "q":
            st = "game" if self.energy > 0 else "dead"
            return f"s;{self.pos[0]};{self.pos[1]};{['north','east','south','west'][self.d]};{st};{self.score};{self.energy}"
        return r

BOX = {(x, 9) for x in range(12)} | {(11, y) for y in range(10)}   # keeps the test area small

def run(w, steps=600, dt=0.0):
    """dt = simulated seconds per step (the real server gives ~10 actions/s, i.e. dt=0.1). With dt=0 time is frozen,
    so time-limited memories (enemy line of fire, hot cells...) never expire during the test."""
    p = Perception(w, log=lambda *a: None)
    lines, now = [], [0.0]
    a = Agent(p, log=lines.append, camp_wait=0, inactive_wait=0, clock=(lambda: now[0]) if dt else time.time)
    for _ in range(steps):
        if p.state != "game": break
        now[0] += dt
        a.step()
        assert not w.dead, f"fell into a pit at {w.pos}"
    states = {l.split("-> ")[1].split()[0] for l in lines if l.startswith("[FSM]")}
    return a, lines, states

if __name__ == "__main__":
    w = FakeWorld2(pits={(3, 2), (6, 5)}, walls={(4, 4), (4, 3)} | BOX, start=(1, 1))
    a, lines, states = run(w, dt=0.1)   # 0.1 s per step: the 30 s memory of a shot from an unseen enemy expires
    print("\n".join(lines[:25]), "\n...")
    print("states visited:", sorted(states))
    print("score", w.score, "| energy", w.energy, "| enemy hp", w.enemy_hp, "| treasures left", w.treasure,
          "| potions left", w.potion, "| teleported", w.teleported)
    print(a.summary())
    assert not w.treasure, "treasure not collected"
    assert not w.potion, "potion not used while energy was low"
    assert w.enemy_hp <= 0, "enemy not killed"
    assert {"ATTACK", "EXPLORE", "GRAB", "FLEE"} <= states   # no SCAN: energy 25 is "low", scanning is skipped
    assert w.teleported <= a.max_risk, "risk limit not respected"
    assert a.hits == 10, "hits pushed as 'h;' lines not counted"
    print("OK (scenario 1)\n")

    # Scenario 2: the enemy shoots back; we start with 80 energy, it has 100 -> we must not die in the duel
    w = FakeWorld2(shoots=True, energy=80, pits={(3, 2), (6, 5)}, walls={(4, 4), (4, 3)} | BOX, start=(1, 1))
    w.potion, w.damage_next = set(), False
    a, lines, states = run(w, 400)
    print("\n".join(l for l in lines if l.startswith(("[FSM]", "[combat]", "[FLEE]")))[:1500], "\n...")
    print("states visited:", sorted(states), "| energy", w.energy, "| enemy hp", w.enemy_hp, "| score", w.score)
    assert w.energy > 0, "died in the duel"
    assert "FLEE" in states and "ATTACK" in states
    print("OK (scenario 2)")

    # Scenario 3 (regression from a real match): under fire with low energy, facing the enemy in an open area.
    # The drone used to recompute the flight axis after every turn and spun in place until it died.
    w = FakeWorld(pits=set(), walls=set(), start=(5, 5), d=3)
    p = Perception(w, log=lambda *a: None)
    p.map.visited.update((x, y) for x in range(2, 9) for y in range(2, 9))
    a = Agent(p, log=lambda *a: None)
    a.enemy_cell, a.enemy_seen = (2, 5), a.clock()          # enemy seen 3 cells to the west, same row
    for n in range(1, 5):
        p.obs.damage, p.energy = True, 40
        a.step()
        if p.pos[1] != 5: break
    assert p.pos[1] != 5, "still on the enemy's row: spinning instead of fleeing"
    print(f"OK (scenario 3): left the line of fire in {n} actions")

    # Scenario 4 (regression from a real match): enemy visible but out of reach, shots never hit.
    # The drone used to shoot forever (-10 points per shot).
    class Unreachable(FakeWorld2):
        def _cmd(self, c, expect=None):
            if c == "e": self.score -= 11; return "ok"          # the shot never hits
            return super()._cmd(c, expect)
    w = Unreachable(energy=100, pits=set(), walls=set(BOX), start=(2, 2))
    w.damage_next, w.enemy, w.d = False, (2, 8), 2               # enemy 6 cells south, we face south
    w.treasure, w.potion, w.tele = set(), set(), set()
    a, lines, states = run(w, 200)
    print("shots at the unreachable enemy:", a.shots)
    assert 4 <= a.shots <= 8, "keeps shooting at a target it never hits"
    print("OK (scenario 4)")

    # Scenario 5 (regression found with a local mock server): low energy, an enemy we never see keeps shooting along
    # a column/row we have to cross. The drone used to flee one step, walk straight back into the same line and die
    # after a few round trips. It must now stay alive and still collect the treasure.
    w = FakeWorld2(shoots=True, energy=40, pits=set(), walls=set(BOX), start=(1, 1))
    w.potion, w.tele, w.damage_next = set(), set(), False
    w.enemy, w.treasure = (5, 6), {(9, 2)}
    a, lines, states = run(w, 500)
    print("states visited:", sorted(states), "| energy", w.energy, "| treasure left", w.treasure, "| score", w.score)
    assert w.energy > 0, "died going back and forth through the line of fire of an unseen enemy"
    print("OK (scenario 5)")

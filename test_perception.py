"""Test sans serveur : faux monde (format de réponse HYPOTHÉTIQUE) + exploration naïve par BFS."""
from collections import deque
from perception import *

class FakeWorld:
    def __init__(self, pits, walls, start, d=1):
        self.pits, self.walls, self.pos, self.d, self.dead, self.blocked = set(pits), set(walls), start, d, False, False
        self.treasure = {(5, 3)}
    def cmd(self, c, expect=None):
        self.blocked = False
        if c in ("w", "s"):
            dx, dy = DIRS[(self.d + (2 if c == "s" else 0)) % 4]
            n = (self.pos[0] + dx, self.pos[1] + dy)
            if not WorldMap.inside(*n) or n in self.walls: self.blocked = True
            else:
                self.pos = n
                if n in self.pits: self.dead = True
            return "ok"
        if c == "a": self.d = (self.d - 1) % 4; return "ok"
        if c == "d": self.d = (self.d + 1) % 4; return "ok"
        if c == "o":
            t = []
            if self.blocked: t.append("blocked")
            if any(n in self.pits for n in WorldMap().neighbors(*self.pos)): t.append("breeze")
            if self.pos in self.treasure: t.append("blueLight")
            return "o;" + ",".join(t)
        if c == "q":
            return f"s;{self.pos[0]};{self.pos[1]};{['north','east','south','west'][self.d]};game;0;100"
        return "ok"

def bfs(m, a, b):
    q, prev = deque([a]), {a: None}
    while q:
        c = q.popleft()
        if c == b:
            p = []
            while c: p.append(c); c = prev[c]
            return p[::-1]
        for n in m.neighbors(*c):
            if n not in prev and m.is_safe(n): prev[n] = c; q.append(n)

def go(p, target):
    path = bfs(p.map, p.pos, target)
    for nxt in path[1:]:
        want = DIRS.index((nxt[0] - p.pos[0], nxt[1] - p.pos[1]))
        while p.dir != want: p.turn_right()
        p.forward()

if __name__ == "__main__":
    w = FakeWorld(pits={(3, 2), (6, 5)}, walls={(4, 4), (4, 3)}, start=(1, 1))
    p = Perception(w, log=lambda *a: None)
    for _ in range(80):
        fr = p.map.frontier()
        if not fr: break
        t = min(fr, key=lambda c: abs(c[0] - p.pos[0]) + abs(c[1] - p.pos[1]))
        go(p, t)
        assert not w.dead, f"mort en {w.pos}"
    print(p.map.render(p.pos))
    print("visitées:", len(p.map.visited), "| puits certains:", sorted(p.map.certain_hazards("pit")))
    print("puits réels:", sorted(w.pits), "| mort:", w.dead, "| trésors vus:", p.map.items)
    assert w.pits <= p.map.certain_hazards("pit") | p.map.possible_hazards("pit") or not w.dead

import re
import socket
from dataclasses import dataclass, field

W, H = 59, 34
DIRS = [(0, -1), (1, 0), (0, 1), (-1, 0)]
DIR_NAMES = {"north": 0, "up": 0, "east": 1, "right": 1, "south": 2, "down": 2, "west": 3, "left": 3}

class Client:
    def __init__(self, host="atari.icad.puc-rio.br", port=8888, log=print):
        import queue, threading
        self.log = log
        self.sock = socket.create_connection((host, port), timeout=10)
        self.sock.settimeout(None)
        self.f = self.sock.makefile("rw", encoding="utf8", newline="\n")
        self.q = queue.Queue()
        self.events = []
        self.nb_cmd = 0
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        for line in self.f:
            self.q.put(line.strip())

    def cmd(self, c, expect=None, timeout=3.0):
        import queue
        while True:
            try:
                line = self.q.get_nowait()
            except queue.Empty:
                break
            self.events.append(line)
            self.log(f"[net] (unsolicited line) {line!r}")
        self.f.write(c + "\n"); self.f.flush()
        self.nb_cmd += 1
        if expect is None:
            self.log(f"[net] {c!r}")
            return ""
        import queue, time
        end = time.time() + timeout
        while time.time() < end:
            try:
                line = self.q.get(timeout=max(0.01, end - time.time()))
            except queue.Empty:
                break
            if line.split(";", 1)[0] == expect:
                self.log(f"[net] {c!r} -> {line!r}")
                return line
            self.events.append(line)
            self.log(f"[net] (unsolicited line) {line!r}")
        self.log(f"[net] {c!r} -> NO '{expect}' reply")
        return ""

    def close(self):
        try:
            self.f.write("quit\n"); self.f.flush()
        finally:
            self.sock.close()

@dataclass
class Obs:
    blocked: bool = False
    steps: bool = False
    breeze: bool = False
    flash: bool = False
    blue: bool = False
    red: bool = False
    weak: bool = False
    green: bool = False
    enemy_dist: int | None = None
    damage: bool = False
    hit: bool = False

    def tokens(self):
        d = {"blocked": self.blocked, "steps": self.steps, "breeze": self.breeze, "flash": self.flash,
             "blueLight": self.blue, "redLight": self.red, "weakLight": self.weak,
             "greenLight": self.green, "damage": self.damage, "hit": self.hit}
        t = [k for k, v in d.items() if v]
        if self.enemy_dist is not None:
            t.append(f"enemy#{self.enemy_dist}")
        return t

def parse_observation(line: str) -> Obs:
    o = Obs()
    for tok in re.split(r"[;,\s]+", line.strip()):
        t = tok.lower()
        if t == "blocked": o.blocked = True
        elif t == "steps": o.steps = True
        elif t == "breeze": o.breeze = True
        elif t == "flash": o.flash = True
        elif t == "bluelight": o.blue = True
        elif t == "redlight": o.red = True
        elif t == "weaklight": o.weak = True
        elif t == "greenlight": o.green = True
        elif t == "damage": o.damage = True
        elif t == "hit": o.hit = True
        else:
            m = re.match(r"en[e]?[n]?[e]?my#(\d+)", t)
            if m: o.enemy_dist = int(m.group(1))
    return o

def parse_user_status(line: str):
    t = line.strip().split(";")
    if len(t) < 7 or t[0] != "s":
        return None
    try:
        return {"x": int(t[1]), "y": int(t[2]), "dir": DIR_NAMES.get(t[3].lower()), "state": t[4],
                "score": int(t[5]), "energy": int(t[6])}
    except ValueError:
        return None

UNKNOWN, FREE, WALL = "unknown", "free", "wall"

class WorldMap:
    def __init__(self):
        self.visited = set()
        self.walls = set()
        self.breeze = set()
        self.no_breeze = set()
        self.flash = set()
        self.no_flash = set()
        self.items = {}
        self.last_enemy = None

    @staticmethod
    def inside(x, y): return 0 <= x < W and 0 <= y < H

    def neighbors(self, x, y):
        return [(x + dx, y + dy) for dx, dy in DIRS if self.inside(x + dx, y + dy)]

    def record(self, pos, obs: Obs):
        self.visited.add(pos)
        (self.breeze if obs.breeze else self.no_breeze).add(pos)
        (self.flash if obs.flash else self.no_flash).add(pos)
        if obs.blue: self.items[pos] = "blue"
        elif obs.red: self.items[pos] = "red"
        elif obs.weak: self.items[pos] = "weak"
        else: self.items.pop(pos, None)

    def mark_wall(self, cell):
        if self.inside(*cell): self.walls.add(cell)

    def _hazard_free(self, c, kind):
        if c in self.visited: return True
        no = self.no_breeze if kind == "pit" else self.no_flash
        return any(n in no for n in self.neighbors(*c))

    def _suspects(self, src, kind):
        return [n for n in self.neighbors(*src) if n not in self.walls and not self._hazard_free(n, kind)]

    def _cache(self):
        sig = (len(self.visited), len(self.walls), len(self.breeze), len(self.no_breeze),
               len(self.flash), len(self.no_flash))
        if getattr(self, "_csig", None) != sig:
            self._csig, self._cdata = sig, {}
        return self._cdata

    def _certain(self, kind):
        c = self._cache()
        if ("certain", kind) not in c:
            src = self.breeze if kind == "pit" else self.flash
            out = set()
            for s in src:
                sus = self._suspects(s, kind)
                if len(sus) == 1: out.add(sus[0])
            c[("certain", kind)] = frozenset(out)
        return c[("certain", kind)]

    def _possible(self, kind):
        c = self._cache()
        if ("possible", kind) not in c:
            src = self.breeze if kind == "pit" else self.flash
            out = set()
            for s in src: out.update(self._suspects(s, kind))
            c[("possible", kind)] = frozenset(out)
        return c[("possible", kind)]

    def certain_hazards(self, kind="pit"): return set(self._certain(kind))

    def possible_hazards(self, kind="pit"): return set(self._possible(kind))

    def status(self, c):
        if not self.inside(*c) or c in self.walls: return WALL
        if c in self.visited: return "visited"
        if c in self._certain("pit"): return "pit"
        if c in self._certain("tele"): return "tele"
        if c in self._possible("pit") or c in self._possible("tele"): return "risky"
        if self._hazard_free(c, "pit") and self._hazard_free(c, "tele"): return "safe"
        return "unknown"

    def is_safe(self, c): return self.status(c) in ("visited", "safe")

    def frontier(self):
        cache = self._cache()
        if "frontier" not in cache:
            cand = set()
            for v in self.visited:
                for n in self.neighbors(*v):
                    if n not in self.visited and self.status(n) == "safe": cand.add(n)
            cache["frontier"] = frozenset(cand)
        return set(cache["frontier"])

    def render(self, pos=None):
        sym = {"wall": "#", "visited": ".", "pit": "P", "tele": "T", "risky": "?", "safe": "s", "unknown": " "}
        xs = [c[0] for c in self.visited | self.walls] or [0]
        ys = [c[1] for c in self.visited | self.walls] or [0]
        rows = []
        for y in range(max(0, min(ys) - 2), min(H, max(ys) + 3)):
            r = ""
            for x in range(max(0, min(xs) - 2), min(W, max(xs) + 3)):
                r += "@" if (x, y) == pos else (self.items and (x, y) in self.items and "$") or sym[self.status((x, y))]
            rows.append(r)
        return "\n".join(rows)

class Perception:
    def __init__(self, client, log=print, fast=False, sync_every=5):
        self.c, self.log, self.fast, self.sync_every = client, log, fast, sync_every
        self.map = WorldMap()
        self.pos, self.dir = None, 0
        self.energy, self.score, self.state = 100, 0, "?"
        self.obs = Obs()
        self.since_sync = 0
        self.desyncs = 0
        self._ev = len(getattr(client, "events", []))
        self.hit_names, self.damage_names = [], []
        self.refresh()

    def observe(self):
        self.obs = parse_observation(self.c.cmd("o", "o"))
        self._read_events()
        return self.obs

    def _read_events(self):
        ev = getattr(self.c, "events", None)
        if ev is None: return
        new, self._ev = ev[self._ev:], len(ev)
        self.hit_names = [l.split(";", 1)[1] for l in new if l.startswith("h;")]
        self.damage_names = [l.split(";", 1)[1] for l in new if l.startswith("d;")]
        if self.hit_names: self.obs.hit = True
        if self.damage_names: self.obs.damage = True

    def refresh(self, check=False, do_observe=True):
        if do_observe: self.observe()
        st = parse_user_status(self.c.cmd("q", "s"))
        if st:
            if check and ((st["x"], st["y"]) != self.pos or (st["dir"] is not None and st["dir"] != self.dir)):
                self.desyncs += 1
                self.log(f"[DESYNC] deduced pos={self.pos} dir={self.dir} / server pos={(st['x'], st['y'])} dir={st['dir']}")
            self.pos = (st["x"], st["y"])
            if st["dir"] is not None: self.dir = st["dir"]
            self.energy, self.score, self.state = st["energy"], st["score"], st["state"]
        if self.pos:
            self.map.record(self.pos, self.obs)
        self.since_sync = 0
        self.log(f"[state] pos={self.pos} dir={self.dir} energy={self.energy} score={self.score} obs={self.obs.tokens()}")
        return self.obs

    def _front(self, back=False):
        dx, dy = DIRS[(self.dir + (2 if back else 0)) % 4]
        return (self.pos[0] + dx, self.pos[1] + dy)

    def _move(self, cmd, back):
        target = self._front(back)
        before = self.pos
        safe = self.map.status(target) in ("safe", "visited")
        self.c.cmd(cmd)
        self.since_sync += 1
        if not self.fast:
            self.refresh()
        else:
            self.observe()
            if not self.obs.blocked:
                self.pos = target
            if not safe or self.since_sync >= self.sync_every:
                self.refresh(check=True, do_observe=False)
            else:
                self.map.record(self.pos, self.obs)
                self.log(f"[fast] pos={self.pos} obs={self.obs.tokens()}")
        moved = self.pos != before
        if not moved:
            self.map.mark_wall(target)
            self.log(f"[map] obstacle at {target}")
        return moved

    def _turn(self, cmd, delta):
        self.c.cmd(cmd)
        self.dir = (self.dir + delta) % 4
        self.since_sync += 1
        if self.fast and self.since_sync < self.sync_every:
            self.observe()
            return self.obs
        return self.refresh(check=self.fast)

    def forward(self): return self._move("w", False)
    def backward(self): return self._move("s", True)
    def turn_left(self): return self._turn("a", -1)
    def turn_right(self): return self._turn("d", +1)
    def grab(self): self.c.cmd("t"); return self.refresh()
    def shoot(self): self.c.cmd("e"); return self.refresh()

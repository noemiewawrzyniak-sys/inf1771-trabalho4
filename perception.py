"""Part A: connection, perception, state tracking, map and logical deduction.

REAL formats observed on the server (probe_log.txt):
  g -> "g;Game;272"                       (state;time)
  q -> "s;6;28;east;game;0;100"           (x;y;direction;state;score;energy)
  p -> "p;6;28"      o -> "o;" (empty if nothing perceived)      u -> "u;Player 5#connected#0#100#Color [...];..."
  On connection the server also sends "Welcome..." and "hello;Player N" without being asked.
  Turns (a, d) return NOTHING; o, q, p, u, g cost no points.
"""
import re
import socket
from dataclasses import dataclass, field

W, H = 59, 34
# 0=up(y-1) 1=right 2=down 3=left  (convention to be confirmed with 'q')
DIRS = [(0, -1), (1, 0), (0, 1), (-1, 0)]
DIR_NAMES = {"north": 0, "up": 0, "east": 1, "right": 1, "south": 2, "down": 2, "west": 3, "left": 3}

# ------------------------------------------------------------------ network
class Client:
    """A thread reads every line from the server. cmd() sends, then waits for a line whose prefix
    (e.g. 's' for q, 'o' for o) matches; other lines (Welcome, hello, broadcasts) are kept
    in self.events."""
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
        """expect = prefix of the expected reply ('g','s','p','o','u') or None (no reply)."""
        import queue
        while True:   # lines pushed by the server since the last command (e.g. 'd;Name', 'h;Name', stale 's;...')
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

# ------------------------------------------------------------------ parsing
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
    enemy_dist: int | None = None   # enemy in the line of sight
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
            m = re.match(r"en[e]?[n]?[e]?my#(\d+)", t)  # tolerates the "eneny" typo from the PDF
            if m: o.enemy_dist = int(m.group(1))
    return o

def parse_user_status(line: str):
    """'s;6;28;east;game;0;100' -> dict(x,y,dir,state,score,energy) ; None if unexpected format."""
    t = line.strip().split(";")
    if len(t) < 7 or t[0] != "s":
        return None
    try:
        return {"x": int(t[1]), "y": int(t[2]), "dir": DIR_NAMES.get(t[3].lower()), "state": t[4],
                "score": int(t[5]), "energy": int(t[6])}
    except ValueError:
        return None

# ------------------------------------------------------------------ map + logic
UNKNOWN, FREE, WALL = "unknown", "free", "wall"

class WorldMap:
    """Stored facts; safety/danger deduced on demand (Wumpus world: breeze -> neighboring pit)."""
    def __init__(self):
        self.visited = set()
        self.walls = set()
        self.breeze = set()      # visited cells where a breeze was felt
        self.no_breeze = set()
        self.flash = set()
        self.no_flash = set()
        self.items = {}          # (x,y) -> "blue"|"red"|"weak"
        self.last_enemy = None   # (x,y,turn) last probable enemy position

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
        else: self.items.pop(pos, None)   # empty cell or item already taken

    def mark_wall(self, cell):
        if self.inside(*cell): self.walls.add(cell)

    # --- deductions
    def _hazard_free(self, c, kind):
        """Cell guaranteed to have no pit (kind='pit') / no teleporter (kind='tele')."""
        if c in self.visited: return True
        no = self.no_breeze if kind == "pit" else self.no_flash
        return any(n in no for n in self.neighbors(*c))

    def _suspects(self, src, kind):
        """Neighbors of src (cell with breeze/flash) that may still contain the hazard."""
        return [n for n in self.neighbors(*src) if n not in self.walls and not self._hazard_free(n, kind)]

    # The deductions below only depend on the sets visited/walls/breeze/no_breeze/flash/no_flash, which only ever
    # grow. Their sizes are therefore a reliable "version" of the map: results are cached until one size changes
    # (this makes status()/frontier() cheap on big maps; before, every call rescanned all breeze/flash cells).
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
        """'wall' | 'visited' | 'pit' | 'tele' | 'risky' | 'safe' | 'unknown'."""
        if not self.inside(*c) or c in self.walls: return WALL
        if c in self.visited: return "visited"
        if c in self._certain("pit"): return "pit"
        if c in self._certain("tele"): return "tele"
        if c in self._possible("pit") or c in self._possible("tele"): return "risky"
        if self._hazard_free(c, "pit") and self._hazard_free(c, "tele"): return "safe"
        return "unknown"

    def is_safe(self, c): return self.status(c) in ("visited", "safe")

    def frontier(self):
        """Safe unvisited cells (exploration targets for part B). Returns a fresh set (callers may modify it)."""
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

# ------------------------------------------------------------------ agent (interface for part B)
class Perception:
    """Part B only calls: forward/backward/turn_left/turn_right/grab/shoot/refresh,
    then reads .pos .dir .energy .score .state .obs .map

    Normal mode : after each action we do 'o' + 'q' (position always read from the server).
    Fast mode   : after a move we only do 'o' (position deduced: moved if not 'blocked'),
                  and we resync with 'q' every `sync_every` actions, or right away if we step
                  into a cell that is not proven safe (teleporter risk). A mismatch is reported as [DESYNC]."""
    def __init__(self, client, log=print, fast=False, sync_every=5):
        self.c, self.log, self.fast, self.sync_every = client, log, fast, sync_every
        self.map = WorldMap()
        self.pos, self.dir = None, 0
        self.energy, self.score, self.state = 100, 0, "?"
        self.obs = Obs()
        self.since_sync = 0
        self.desyncs = 0
        # The real server does NOT put damage/hit in the 'o' reply: it pushes 'd;<shooter>' and 'h;<target>' lines.
        self._ev = len(getattr(client, "events", []))
        self.hit_names, self.damage_names = [], []
        self.refresh()

    # --- update
    def observe(self):
        self.obs = parse_observation(self.c.cmd("o", "o"))
        self._read_events()
        return self.obs

    def _read_events(self):
        """Turns the pushed 'h;<name>' / 'd;<name>' lines received since the last observation into obs.hit / obs.damage."""
        ev = getattr(self.c, "events", None)
        if ev is None: return
        new, self._ev = ev[self._ev:], len(ev)
        self.hit_names = [l.split(";", 1)[1] for l in new if l.startswith("h;")]
        self.damage_names = [l.split(";", 1)[1] for l in new if l.startswith("d;")]
        if self.hit_names: self.obs.hit = True
        if self.damage_names: self.obs.damage = True

    def refresh(self, check=False, do_observe=True):
        """Observation + server status. check=True: compare with the locally deduced state."""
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
                self.pos = target           # local deduction
            if not safe or self.since_sync >= self.sync_every:
                self.refresh(check=True, do_observe=False)   # check against the server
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
            self.observe()                  # enemies are detected in the facing direction
            return self.obs
        return self.refresh(check=self.fast)

    # --- actions for part B
    def forward(self): return self._move("w", False)
    def backward(self): return self._move("s", True)
    def turn_left(self): return self._turn("a", -1)
    def turn_right(self): return self._turn("d", +1)
    def grab(self): self.c.cmd("t"); return self.refresh()
    def shoot(self): self.c.cmd("e"); return self.refresh()

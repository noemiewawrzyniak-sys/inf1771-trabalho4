"""Exploration (part A) with Dijkstra planning: real costs (forward, backward, turn = 1 each),
so the drone backs up instead of turning around and avoids zigzags.
Usage: python explore.py [max_actions] [--fast] [--host=H] [--port=P]   -> writes explore_log.txt"""
import heapq, sys, time
from perception import Client, Perception, DIRS

def plan(p, targets=None, allow_enter=False, avoid=None):
    """Returns (action, target) with action in F/B/L/R: first action of the cheapest path
    to a safe unvisited cell. None if there is none.
    Part B: `targets` replaces the frontier with any set of cells; with allow_enter=True the final
    cell may be one that is not proven safe (used to step into a cell known to be pit-free);
    cells in `avoid` are never entered (e.g. an enemy's line of fire)."""
    m = p.map
    targets = m.frontier() if targets is None else set(targets)
    targets.discard(p.pos)
    if not targets: return None
    cache = {}
    def passable(c):
        if c not in cache: cache[c] = (not avoid or c not in avoid) and (m.is_safe(c) or (allow_enter and c in targets))
        return cache[c]
    start = (p.pos[0], p.pos[1], p.dir)
    dist, prev, heap, n = {start: 0.0}, {}, [(0.0, 0, start)], 0
    while heap:
        d, _, s = heapq.heappop(heap)
        if d > dist.get(s, 1e18): continue
        x, y, r = s
        if (x, y) in targets:
            while prev[s][0] != start: s = prev[s][0]
            return prev[s][1], (x, y)
        dx, dy = DIRS[r]
        opts = [("L", (x, y, (r - 1) % 4), 1.0), ("R", (x, y, (r + 1) % 4), 1.0)]
        if passable((x + dx, y + dy)): opts.insert(0, ("F", (x + dx, y + dy, r), 1.0))
        if passable((x - dx, y - dy)): opts.append(("B", (x - dx, y - dy, r), 1.001))
        for act, ns, c in opts:
            nd = d + c
            if nd < dist.get(ns, 1e18):
                dist[ns] = nd; prev[ns] = (s, act); n += 1
                heapq.heappush(heap, (nd, n, ns))
    return None

def execute(p, act):
    return {"F": p.forward, "B": p.backward, "L": p.turn_left, "R": p.turn_right}[act]()

def explore(p, log, max_actions=150, stop_on_enemy=True, potion_threshold=90):
    """Red potion picked up only if energy <= potion_threshold (otherwise -5 for nothing, energy already full)."""
    grab_attempts = {}
    skipped_potions = set()
    for i in range(max_actions):
        if p.state != "game": log("game not in 'game' state ->", p.state); return "state"
        if stop_on_enemy and (p.obs.damage or p.obs.enemy_dist is not None):
            log("!! enemy/damage ->", p.obs.tokens(), "-> stop (part B)"); return "enemy"
        o = p.obs
        if o.red and not (o.blue or o.weak) and p.energy > potion_threshold:
            if p.pos not in skipped_potions:
                skipped_potions.add(p.pos)
                log(f"[{i}] potion at {p.pos} but energy {p.energy} > {potion_threshold} -> left (stored in map.items)")
        elif (o.blue or o.red or o.weak) and grab_attempts.get(p.pos, 0) < 2:
            grab_attempts[p.pos] = grab_attempts.get(p.pos, 0) + 1
            log(f"[{i}] item on cell {p.pos} ({o.tokens()}) -> grab")
            p.grab(); log(f"    after grab: score={p.score} energy={p.energy} obs={p.obs.tokens()}"); continue
        res = plan(p)
        if not res:
            risk = sorted(c for c in {n for v in p.map.visited for n in p.map.neighbors(*v)} if p.map.status(c) == "risky")
            log(f"[{i}] no safe cell left to explore. Remaining risky cells: {risk[:10]} -> decision for part B")
            return "stuck"
        act, target = res
        log(f"[{i}] {act} towards {target} (pos {p.pos})")
        execute(p, act)
    return "max"

if __name__ == "__main__":
    args = sys.argv[1:]
    fast = "--fast" in args
    host = next((a[7:] for a in args if a.startswith("--host=")), "atari.icad.puc-rio.br")
    port = int(next((a[7:] for a in args if a.startswith("--port=")), 8888))
    nums = [a for a in args if a.isdigit()]
    n = int(nums[0]) if nums else 150
    logfile = open("explore_log.txt", "w", encoding="utf8")
    def log(*a):
        s = " ".join(str(x) for x in a); print(s); logfile.write(s + "\n"); logfile.flush()
    detail = lambda *a: logfile.write(" ".join(map(str, a)) + "\n")
    c = Client(host, port, log=detail)
    t0 = time.time()
    try:
        p = Perception(c, log=detail, fast=fast)
        log("Start", p.pos, "dir", p.dir, "| mode", "FAST" if fast else "normal")
        result = explore(p, log, n)
        dt = time.time() - t0
        log(f"\nEnd: {result} | position {p.pos} | score {p.score} | energy {p.energy}")
        log(f"Duration {dt:.1f} s | {c.nb_cmd} commands sent ({c.nb_cmd/dt:.1f}/s) | visited cells {len(p.map.visited)} | DESYNC {p.desyncs}")
        log("MAP (@=me .=visited s=safe ?=risky P=pit T=teleporter #=wall $=item):")
        log(p.map.render(p.pos))
        log("items seen:", p.map.items)
    finally:
        c.close()

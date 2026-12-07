"""Exploration (partie A) avec planification Dijkstra : coûts réels (avancer, reculer, tourner = 1 chacun),
donc le drone recule au lieu de faire demi-tour et évite les zigzags.
Usage : python explore.py [max_actions] [--rapide] [--host=H] [--port=P]   -> écrit explore_log.txt"""
import heapq, sys, time
from perception import Client, Perception, DIRS

def planifier(p):
    """Renvoie (action, cible) avec action dans F/B/L/R : première action du chemin le moins coûteux
    jusqu'à une case sûre non visitée. None s'il n'y en a pas."""
    m = p.map
    cibles = m.frontier()
    if not cibles: return None
    start = (p.pos[0], p.pos[1], p.dir)
    dist, prev, tas, n = {start: 0.0}, {}, [(0.0, 0, start)], 0
    while tas:
        d, _, s = heapq.heappop(tas)
        if d > dist.get(s, 1e18): continue
        x, y, r = s
        if (x, y) in cibles:
            while prev[s][0] != start: s = prev[s][0]
            return prev[s][1], (x, y)
        dx, dy = DIRS[r]
        opts = [("L", (x, y, (r - 1) % 4), 1.0), ("R", (x, y, (r + 1) % 4), 1.0)]
        if m.is_safe((x + dx, y + dy)): opts.insert(0, ("F", (x + dx, y + dy, r), 1.0))
        if m.is_safe((x - dx, y - dy)): opts.append(("B", (x - dx, y - dy, r), 1.001))
        for act, ns, c in opts:
            nd = d + c
            if nd < dist.get(ns, 1e18):
                dist[ns] = nd; prev[ns] = (s, act); n += 1
                heapq.heappush(tas, (nd, n, ns))
    return None

def executer(p, act):
    return {"F": p.forward, "B": p.backward, "L": p.turn_left, "R": p.turn_right}[act]()

def explorer(p, log, max_actions=150, arret_ennemi=True, seuil_potion=90):
    """Potion rouge ramassée seulement si énergie <= seuil_potion (sinon -5 pour rien, énergie déjà pleine)."""
    essais_grab = {}
    potion_ignoree = set()
    for i in range(max_actions):
        if p.state != "game": log("jeu pas en état 'game' ->", p.state); return "etat"
        if arret_ennemi and (p.obs.damage or p.obs.enemy_dist is not None):
            log("!! ennemi/dégât ->", p.obs.tokens(), "-> arrêt (partie B)"); return "ennemi"
        o = p.obs
        if o.red and not (o.blue or o.weak) and p.energy > seuil_potion:
            if p.pos not in potion_ignoree:
                potion_ignoree.add(p.pos)
                log(f"[{i}] potion en {p.pos} mais énergie {p.energy} > {seuil_potion} -> laissée (mémorisée dans map.items)")
        elif (o.blue or o.red or o.weak) and essais_grab.get(p.pos, 0) < 2:
            essais_grab[p.pos] = essais_grab.get(p.pos, 0) + 1
            log(f"[{i}] objet sur la case {p.pos} ({o.tokens()}) -> ramasser")
            p.grab(); log(f"    après ramassage: score={p.score} énergie={p.energy} obs={p.obs.tokens()}"); continue
        plan = planifier(p)
        if not plan:
            risk = sorted(c for c in {n for v in p.map.visited for n in p.map.neighbors(*v)} if p.map.status(c) == "risky")
            log(f"[{i}] plus de case sûre à explorer. Cases risquées restantes: {risk[:10]} -> décision pour B")
            return "bloque"
        act, cible = plan
        log(f"[{i}] {act} vers {cible} (pos {p.pos})")
        executer(p, act)
    return "max"

if __name__ == "__main__":
    args = sys.argv[1:]
    rapide = "--rapide" in args
    host = next((a[7:] for a in args if a.startswith("--host=")), "atari.icad.puc-rio.br")
    port = int(next((a[7:] for a in args if a.startswith("--port=")), 8888))
    nums = [a for a in args if a.isdigit()]
    n = int(nums[0]) if nums else 150
    fichier = open("explore_log.txt", "w", encoding="utf8")
    def log(*a):
        s = " ".join(str(x) for x in a); print(s); fichier.write(s + "\n"); fichier.flush()
    detail = lambda *a: fichier.write(" ".join(map(str, a)) + "\n")
    c = Client(host, port, log=detail)
    t0 = time.time()
    try:
        p = Perception(c, log=detail, rapide=rapide)
        log("Départ", p.pos, "dir", p.dir, "| mode", "RAPIDE" if rapide else "normal")
        fin = explorer(p, log, n)
        dt = time.time() - t0
        log(f"\nFin: {fin} | position {p.pos} | score {p.score} | énergie {p.energy}")
        log(f"Durée {dt:.1f} s | {c.nb_cmd} commandes envoyées ({c.nb_cmd/dt:.1f}/s) | cases visitées {len(p.map.visited)} | DESYNC {p.desyncs}")
        log("CARTE (@=moi .=visitée s=sûre ?=risquée P=puits T=téléporteur #=mur $=objet):")
        log(p.map.render(p.pos))
        log("objets vus:", p.map.items)
    finally:
        c.close()

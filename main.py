"""Programme complet pour la compétition : se connecte, attend l'état Game, explore tant que la partie dure,
enchaîne les parties. Écrit un log à l'écran ET dans main_log.txt.
Usage : python main.py [--host=H] [--port=P] [--rapide] [--nom=NOM] [--duree=SECONDES]"""
import sys, time
from perception import Client, Perception
from explore import explorer

def etat_jeu(c):
    """'g;Game;272' -> ('game', '272')"""
    t = c.cmd("g", "g").split(";")
    return (t[1].lower() if len(t) > 1 else "?"), (t[2] if len(t) > 2 else "")

def jouer(c, log, detail, rapide=False, duree_max=None, pause=1.0):
    debut = time.time()
    parties = 0
    while duree_max is None or time.time() - debut < duree_max:
        etat, _ = etat_jeu(c)
        if etat != "game":
            log(f"[attente] état du serveur : {etat}"); time.sleep(pause); continue
        parties += 1
        log(f"\n===== PARTIE {parties} =====")
        p = Perception(c, log=detail, rapide=rapide)
        log("Départ", p.pos, "dir", p.dir)
        fin = explorer(p, log, max_actions=10**9, arret_ennemi=False)   # ennemis : à gérer par la partie B
        log(f"Fin de la boucle d'exploration : {fin} | score {p.score} | énergie {p.energy} | cases visitées {len(p.map.visited)}")
        log(p.map.render(p.pos))
        while etat_jeu(c)[0] == "game":      # on attend la fin de la partie avant d'en recommencer une
            time.sleep(2)
    return parties

if __name__ == "__main__":
    args = sys.argv[1:]
    host = next((a[7:] for a in args if a.startswith("--host=")), "atari.icad.puc-rio.br")
    port = int(next((a[7:] for a in args if a.startswith("--port=")), 8888))
    nom = next((a[6:] for a in args if a.startswith("--nom=")), None)
    duree = next((float(a[8:]) for a in args if a.startswith("--duree=")), None)
    fichier = open("main_log.txt", "w", encoding="utf8")
    def log(*a):
        s = " ".join(str(x) for x in a); print(s); fichier.write(s + "\n"); fichier.flush()
    detail = lambda *a: fichier.write(" ".join(map(str, a)) + "\n")
    c = Client(host, port, log=detail)
    try:
        if nom: c.cmd(f"name;{nom}")     # format de la commande name NON vérifié
        jouer(c, log, detail, rapide="--rapide" in args, duree_max=duree)
    except KeyboardInterrupt:
        log("Arrêt demandé (Ctrl+C)")
    finally:
        c.close()

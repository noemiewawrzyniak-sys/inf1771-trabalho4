"""Test avec un mini-serveur local qui imite les VRAIES réponses du probe_log (lignes spontanées incluses)."""
import socket, threading
from perception import *

def serveur(srv):
    c, _ = srv.accept(); f = c.makefile("rw", newline="\n")
    f.write("Welcome to INF1771 Server\nhello;Player 6\n"); f.flush()
    for line in f:
        k = line.strip()
        rep = {"q": "s;6;28;east;game;0;100", "o": "o;", "g": "g;Game;272"}.get(k)
        if rep: f.write(rep + "\n"); f.flush()

srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1)
threading.Thread(target=serveur, args=(srv,), daemon=True).start()
c = Client("127.0.0.1", srv.getsockname()[1], log=print)
p = Perception(c)
assert p.pos == (6, 28) and p.dir == 1 and p.energy == 100 and p.state == "game", (p.pos, p.dir)
assert parse_observation("o;breeze,blueLight,enemy#3").enemy_dist == 3
assert parse_observation("o;").tokens() == []
print("OK : lignes spontanées ignorées, état lu correctement ->", p.pos, p.dir, p.score)

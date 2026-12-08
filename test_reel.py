"""Test with a local mini-server that mimics the REAL replies from probe_log (unsolicited lines included)."""
import socket, threading
from perception import *

def server(srv):
    c, _ = srv.accept(); f = c.makefile("rw", newline="\n")
    f.write("Welcome to INF1771 Server\nhello;Player 6\n"); f.flush()
    for line in f:
        k = line.strip()
        rep = {"q": "s;6;28;east;game;0;100", "o": "o;", "g": "g;Game;272"}.get(k)
        if k == "e": f.write("h;DroneX\nd;DroneX\ns;6;28;east;game;240;90\n"); f.flush()   # pushed, like the real server
        if rep: f.write(rep + "\n"); f.flush()

srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1)
threading.Thread(target=server, args=(srv,), daemon=True).start()
c = Client("127.0.0.1", srv.getsockname()[1], log=print)
p = Perception(c)
assert p.pos == (6, 28) and p.dir == 1 and p.energy == 100 and p.state == "game", (p.pos, p.dir)
assert parse_observation("o;breeze,blueLight,enemy#3").enemy_dist == 3
assert parse_observation("o;").tokens() == []
p.shoot()
assert p.obs.hit and p.obs.damage and p.hit_names == ["DroneX"] and p.damage_names == ["DroneX"], p.obs.tokens()
p.observe()
assert not p.obs.hit and not p.obs.damage, "events must be consumed only once"
print("OK: unsolicited lines ignored, state read correctly, d;/h; pushes read ->", p.pos, p.dir, p.score)

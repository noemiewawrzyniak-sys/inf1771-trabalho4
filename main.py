"""Full program for the competition: connects, waits for the Game state, plays each match with the
part B agent (strategy.py) while it lasts, then chains matches. Logs to the screen AND to main_log.txt.
Usage: python main.py [--host=H] [--port=P] [--fast] [--name=NAME] [--duration=SECONDS] [--log=FILE]"""
import sys, time
from perception import Client, Perception
from strategy import Agent

def game_state(c):
    """'g;Game;272' -> ('game', '272')"""
    t = c.cmd("g", "g").split(";")
    return (t[1].lower() if len(t) > 1 else "?"), (t[2] if len(t) > 2 else "")

def play_match(c, p, log, check_every=3.0):
    """Runs the agent until the server leaves the Game state ('g' costs no points)."""
    agent = Agent(p, log)
    last_check = time.time()
    while True:
        if time.time() - last_check >= check_every:
            last_check = time.time()
            if game_state(c)[0] not in ("game", "?"):   # '?' = no reply this time, keep playing
                return agent
        if p.state != "game":
            agent.wait_inactive()
        else:
            agent.step()

def play(c, log, detail, fast=False, max_duration=None, pause=1.0):
    start = time.time()
    matches = 0
    last_state = None
    while max_duration is None or time.time() - start < max_duration:
        state, _ = game_state(c)
        if state != "game":
            if state != last_state: log(f"[waiting] server state: {state}")   # only when it changes
            last_state = state
            time.sleep(pause); continue
        last_state = state
        matches += 1
        log(f"\n===== MATCH {matches} =====")
        p = Perception(c, log=detail, fast=fast)
        log("Start", p.pos, "dir", p.dir)
        agent = play_match(c, p, log)
        log(f"End of match | score {p.score} | energy {p.energy} | visited cells {len(p.map.visited)} | {agent.summary()}")
        log(p.map.render(p.pos))
    return matches

if __name__ == "__main__":
    args = sys.argv[1:]
    host = next((a[7:] for a in args if a.startswith("--host=")), "atari.icad.puc-rio.br")
    port = int(next((a[7:] for a in args if a.startswith("--port=")), 8888))
    name = next((a[7:] for a in args if a.startswith("--name=")), None)
    duration = next((float(a[11:]) for a in args if a.startswith("--duration=")), None)
    # default: one log per drone name, so two drones started from the same folder do not share a file
    logname = next((a[6:] for a in args if a.startswith("--log=")), f"main_log_{name}.txt" if name else "main_log.txt")
    logfile = open(logname, "w", encoding="utf8")
    def log(*a):
        s = " ".join(str(x) for x in a); print(s); logfile.write(s + "\n"); logfile.flush()
    print(f"[log] writing to {logname}")
    detail = lambda *a: logfile.write(" ".join(map(str, a)) + "\n")
    c = Client(host, port, log=detail)
    try:
        if name: c.cmd(f"name;{name}")     # 'name' command format NOT verified on the server
        play(c, log, detail, fast="--fast" in args, max_duration=duration)
    except KeyboardInterrupt:
        log("Stop requested (Ctrl+C)")
    finally:
        c.close()

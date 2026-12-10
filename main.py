import sys, time
from perception import Client, Perception
from strategy import Agent

ACTION_DELAY = 0.1

def game_state(c):
    t = c.cmd("g", "g").split(";")
    return (t[1].lower() if len(t) > 1 else "?"), (t[2] if len(t) > 2 else "")

def play_match(c, p, log, check_every=3.0):
    agent = Agent(p, log)
    last_check = time.time()
    while True:
        if time.time() - last_check >= check_every:
            last_check = time.time()
            if game_state(c)[0] not in ("game", "?"):
                return agent
        if p.state != "game":
            agent.wait_inactive()
        else:
            agent.step()
            time.sleep(ACTION_DELAY)

def play(c, log, detail, fast=False, max_duration=None, pause=1.0):
    start = time.time()
    matches = 0
    last_state = None
    while max_duration is None or time.time() - start < max_duration:
        state, _ = game_state(c)
        if state != "game":
            if state != last_state: log(f"[waiting] server state: {state}")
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
    logname = next((a[6:] for a in args if a.startswith("--log=")), f"main_log_{name}.txt" if name else "main_log.txt")
    logfile = open(logname, "w", encoding="utf8")
    def log(*a):
        s = " ".join(str(x) for x in a); print(s); logfile.write(s + "\n"); logfile.flush()
    print(f"[log] writing to {logname}")
    detail = lambda *a: logfile.write(" ".join(map(str, a)) + "\n")
    c = Client(host, port, log=detail)
    try:
        if name: c.cmd(f"name;{name}")
        c.cmd("color;75;83;32")
        play(c, log, detail, fast="--fast" in args, max_duration=duration)
    except KeyboardInterrupt:
        log("Stop requested (Ctrl+C)")
    finally:
        c.close()

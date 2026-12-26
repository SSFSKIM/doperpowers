"""The rig's network between the endpoint stand-ins: `endpoint_standin.hand` in a loop, each way between every two
machines, a machine reached through a Unix socket forwarded over an ssh connection of its own. `run/cut-log` under the
live folder holds everything back; what was held goes when it is gone.

    relay.py <tests directory> <machine>=<endpoint directory>...
"""
import json
import os
import sys
import time

sys.path.insert(0, sys.argv[1])
import endpoint_standin as ep  # noqa: E402

LIVE = os.environ["RIG_LIVE"]
dirs = dict(a.split("=", 1) for a in sys.argv[2:])
cut, said = os.path.join(LIVE, "run", "cut-log"), None


def state(d):
    with open(d + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d_state, f)
    os.replace(d + ".tmp", d)


d_state = {"handed": 0, "failed": {}, "at": 0}
while True:
    try:
        with open(cut, encoding="utf-8") as f:
            held = f.read().split() or list(dirs)      # the machines cut off; all of them when none is named
    except FileNotFoundError:
        held = []
    for a, da in dirs.items():
        for b, db in dirs.items():
            if a == b or a in held or b in held:
                continue
            try:
                d_state["handed"] += ep.hand_served(da, db)
                d_state["failed"].pop("%s>%s" % (a, b), None)
            except Exception as e:  # noqa: BLE001 — a stand-in away, a connection gone: the next pass hands it
                d_state["failed"]["%s>%s" % (a, b)] = "%s: %s" % (time.strftime("%H:%M:%S"), str(e)[:200])
    d_state.update(at=time.time(), cut=held)
    state(os.path.join(LIVE, "run", "relay.json"))
    time.sleep(0.5)

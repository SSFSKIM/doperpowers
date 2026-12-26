"""The rig's network between the endpoint stand-ins: `endpoint_standin.hand` in a loop, each way between every two
machines, a machine reached through a Unix socket forwarded over an ssh connection of its own. `run/cut-log` under the
live folder holds everything back; what was held goes when it is gone. A channel one machine holds is added to the org's
directory (run/org.json), as the hub does it, so that the others follow its log.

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


def state(d, value):
    with open(d + ".tmp", "w", encoding="utf-8") as f:
        json.dump(value, f)
    os.replace(d + ".tmp", d)


def channels(held):
    """The directory with every channel some machine opened as its own; told to all when it grew."""
    global org
    listed, new = {p["id"] for p in org["projects"]}, []
    for name, d in dirs.items():
        if name in held:
            continue
        for pid, p in ep.Served(d).opened()["projects"].items():
            if pid not in listed and ep.is_channel_id(pid) and not p["follow"]:
                listed.add(pid)
                new.append({"id": pid, "name": p["name"] or pid, "kind": "hub", "retired": False})
    if new:
        org = {**org, "projects": org["projects"] + new}
        state(os.path.join(LIVE, "run", "org.json"), org)
    for name, d in dirs.items():
        if name not in held and told.get(name) != len(org["projects"]):
            ep.Served(d).call("set", {"org": org})
            ep.Served(d).call("send", {"frames": [{"t": "org", **org}]})
            told[name] = len(org["projects"])


with open(os.path.join(LIVE, "run", "org.json"), encoding="utf-8") as f:
    org = json.load(f)
told = {}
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
    try:
        channels(held)
        d_state["failed"].pop("directory", None)
    except Exception as e:  # noqa: BLE001 — as above
        d_state["failed"]["directory"] = "%s: %s" % (time.strftime("%H:%M:%S"), str(e)[:200])
    d_state.update(at=time.time(), cut=held)
    state(os.path.join(LIVE, "run", "relay.json"), d_state)
    time.sleep(0.5)

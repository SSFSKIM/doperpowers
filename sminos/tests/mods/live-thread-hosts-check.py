#!/usr/bin/env python3
"""Live check of B10's refusals for a thread on another host (the sminos agent
tools spec, docs/doperpowers/specs/2026-12-12-sminos-agent-tools-design.md,
acceptance A12), in a real session with the sminos mod: an Agent call of
`sminos:thread@<machine>` is refused, in the mod's words, before anything is
accepted, for
- `mini`, an enrolled Mac: saying Macs are not supported yet and how to start
  a thread there by hand (devcloud is asked by the request's worker, so the
  refusal comes in the call or as the request's outcome message);
- a machine the org's directory retires, and one it does not list;
- a host together with `isolation: "remote"`, with devcloud never run.

What it reads of the world: the org's directory (daemon/org.json of the
machine's own sminos home, copied in) and devcloud's own `vm ls --json`, run
through a wrapper that logs each call and gives devcloud the person's HOME
(its seed and profile); nothing else of the person's is touched. The session
is enrolled by a stand-in identity naming this machine (no endpoint is
reached: no daemon runs in the check's home). The VM routes themselves (a
thread on a live VM, and on a new one) cost a VM and run by hand
(`live-thread-vm-check.py`).

It spends model calls (haiku, short prompts), so no suite runs it: run it by
hand with the model gateway's keys in the environment. Isolation is
live-thread-check.py's.

    sminos/tests/mods/live-thread-hosts-check.py [--keep]
"""

import importlib.util
import json
import os
import re
import shlex
import sys
import threading

HERE = os.path.dirname(os.path.realpath(__file__))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


LT = _load("live_thread_check", os.path.join(HERE, "live-thread-check.py"))
LB = LT.LB
wait_for = LB.wait_for
REAL_HOME = os.path.expanduser("~")


def real_sminos_home():
    return os.environ.get("SMINOS_HOME") or os.path.join(REAL_HOME, ".claude", "sminos")


class Hosts(LT.Threads):
    def setup(self):
        super().setup()
        real = real_sminos_home()
        with open(os.path.join(real, "daemon", "identity.json")) as f:
            name = json.load(f)["name"]
        with open(os.path.join(real, "daemon", "org.json")) as f:
            org = json.load(f)
        self.machine = name
        self.retired = next(m["name"] for m in org["machines"] if m.get("retired") is True)
        daemon = os.path.join(self.smh, "daemon")
        os.makedirs(daemon, mode=0o700, exist_ok=True)
        with open(os.path.join(daemon, "org.json"), "w") as f:
            json.dump(org, f)
        with open(os.path.join(daemon, "identity.json"), "w") as f:
            json.dump({"org": "live-check-org", "hub": "http://127.0.0.1:9", "name": name, "former": {},
                       "ref": "ref-live", "enrolled": "2026-12-13T00:00:00.000Z",
                       "cutover": "2026-12-13T00:00:01.000Z", "build": "live"}, f)
        # devcloud as the person runs it, each call logged.
        self.calls = os.path.join(self.root, "devcloud.calls")
        wrapper = os.path.join(self.root, "devcloud")
        real_devcloud = os.path.join(LB.PLUGIN_ROOT, "..", "devcloud", "bin", "devcloud")
        with open(wrapper, "w") as f:
            f.write("#!/bin/sh\necho \"$*\" >> %s\nHOME=%s exec %s \"$@\"\n"
                    % (shlex.quote(self.calls), shlex.quote(REAL_HOME), shlex.quote(os.path.realpath(real_devcloud))))
        os.chmod(wrapper, 0o755)
        with open(self.envfile, "a") as f:
            f.write("export SMINOS_DEVCLOUD=%s\n" % shlex.quote(wrapper))

    def devcloud_calls(self):
        try:
            with open(self.calls) as f:
                return [line.strip() for line in f if line.strip()]
        except OSError:
            return []

    def requests(self):
        d = os.path.join(self.smh, "spawns")
        return sorted(n for n in os.listdir(d) if n.endswith(".json")) if os.path.isdir(d) else []

    def run(self):
        self.setup()
        self.start_session()
        sock_dir = os.path.join(self.smh, "bridge")
        found = wait_for("the bridge's socket", 90, lambda: [n for n in os.listdir(sock_dir)
                                                             if n.endswith(".sock") and not n.startswith(".")]
                         if os.path.isdir(sock_dir) else None)
        self.session = found[0][:-5]
        wait_for("the endpoint to answer", 20, self.status)
        threading.Thread(target=self.subscribe_forever, daemon=True).start()
        wait_for("the subscription", 10, lambda: self.subscriptions > 0)
        LT.LP.Peer.idle(self)
        wait_for("the session in its project", 60, lambda: self.row(LB.NAME))
        self.refused("mini", "t5", ["mini is a machine of the org that devcloud has no VM for, another Mac",
                                    "this version starts no thread on another Mac",
                                    "from a session on mini", "or from the desk's spawn on mini"],
                     "A12: sminos:thread@mini is refused: Macs are not supported yet, and how to start one by hand")
        self.check("A12: for mini, devcloud was asked where it is and nothing was run there",
                   self.devcloud_calls() == ["vm ls --json"], repr(self.devcloud_calls()))
        accepted = self.requests()
        self.refused(self.retired, "t6", ["%s is retired in the org's directory" % self.retired],
                     "A12: a retired machine is refused, saying why")
        self.refused("no-such-machine-42", "t7", ["no machine of the org is named no-such-machine-42"],
                     "A12: an unknown machine is refused, saying why")
        before = len(self.devcloud_calls())
        self.refused("dc-linux171-1e68", "t8", ['isolation "remote" name different places'],
                     'A12: a host with isolation "remote" is refused', isolation="remote")
        self.check('A12: ... before anything is made (devcloud not run)', len(self.devcloud_calls()) == before,
                   repr(self.devcloud_calls()[before:]))
        self.check("the call's own refusals (retired, unknown, with remote) accepted no request",
                   self.requests() == accepted, repr(self.requests()))
        self.check("no seat made for any of them", not any(self.row(a) for a in ("t5", "t6", "t7", "t8")), "")

    def refused(self, host, alias, words, what, isolation=""):
        """The call refused with `words`, in the call or, for what needs devcloud (the worker's), as the outcome
        message of its own accepted request: every reading scoped to rows after this prompt."""
        since = len(self.rows())
        extra = ', isolation "%s"' % isolation if isolation else ""
        self.turn('Call the Agent tool exactly once: subagent_type "sminos:thread@%s", name "%s", model "haiku"%s, '
                  'description "host check", prompt "Say hi." Then reply with the exact text of the tool\'s result.'
                  % (host, alias, extra), seconds=240)

        def mine(word):
            return [json.dumps(r.get("message")) for r in self.rows()[since:] if r.get("type") == "user"
                    and word in json.dumps(r.get("message"))]
        texts = mine("the thread was not started")
        accepted = [re.search(r"Accepted thread request ([0-9a-f]{16})", x) for x in mine("Accepted thread request")]
        if not texts and accepted and accepted[0]:
            mark = "[sminos: thread request %s]" % accepted[0].group(1)
            texts = wait_for("the refusal by message", 120, lambda: [x for x in mine(mark) if "was not started" in x])
        hit = [x for x in texts if all(w.replace('"', '\\"') in x or w in x for w in words)]
        self.check(what, bool(hit), repr([x[-400:] for x in texts[-1:]]))


def main():
    live = Hosts("--keep" in sys.argv[1:])
    print("live thread hosts check (%s):" % live.root, flush=True)
    try:
        live.run()
    except Exception as e:  # noqa: BLE001 — a check that cannot go on is a failed check
        live.check("the check ran to its end", False, "%s: %s" % (type(e).__name__, e))
        print("  pane at the failure:\n" + "\n".join("    " + l for l in live.pane().rstrip().splitlines()[-25:]))
    finally:
        live.cleanup()
    failed = [r for r in live.results if not r[1]]
    print("%s: %d of %d checks passed" % ("FAILED" if failed else "passed", len(live.results) - len(failed),
                                         len(live.results)))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()

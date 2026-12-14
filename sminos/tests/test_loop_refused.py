#!/usr/bin/env python3
"""A refusal the bridge keeps after the delivery settled reaches its `failed`
outcome on `daemon run`'s loop by its own fact (M3 of
docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md, the branch
review's finding 13): the bridge's kept file is in the waiter's scope, and
its fact gives each hub project of the session a log turn, whose delivery
reports it (sminos_outcomes.report_refused). In a project with no further
traffic, the loop's pass is half a minute away: the budget here is item 4's,
well under a second.

Against the real bridge child and a real `daemon run`, on
test_policy_requests' rig (its hermetic HOME and SMINOS_HOME).
Run: python3 -B sminos/tests/test_loop_refused.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import signal
import subprocess
import sys
import time
import unittest

import test_policy_requests as tpr  # noqa: E402 — first: it makes this run's HOME and SMINOS_HOME
from test_policy_requests import Bridge, Session, hub_human, make_project, member_of, project_of, wait_for  # noqa

sminos, outcomes = tpr.sminos, tpr.outcomes
DAEMON = os.path.join(tpr.tsp.SCRIPTS, "sminos.py")
BUDGET = 1.0


class RefusalOnTheLoop(unittest.TestCase):

    def setUp(self):
        self.root, self.pid = make_project("loopref")
        self.live = Session(self.root)
        self.addCleanup(self.live.end)
        self.sid = self.live.sid
        self.bridge = Bridge(self.sid)
        self.addCleanup(self.bridge.stop)
        self.project = project_of(self.root)
        sminos.reconcile(self.project)
        self.alias = member_of(self.project, self.sid).alias
        env = dict(os.environ, SMINOS_SWEEP_EVERY="30", SMINOS_DERIVE_EVERY="0")
        env.pop("SMINOS_DAEMON_LOOP", None)
        self.out = open(os.path.join(tpr.T, "loopref-daemon.out"), "a")
        self.addCleanup(self.out.close)
        self.daemon = subprocess.Popen([sys.executable, "-B", DAEMON, "daemon", "run", "--interval", "5"], env=env,
                                       stdout=self.out, stderr=subprocess.STDOUT)
        self.addCleanup(self.stop)
        self.assertTrue(wait_for(lambda: self.figures().get("startMs") is not None, 60), self.log())

    def stop(self):
        if self.daemon.poll() is None:
            self.daemon.send_signal(signal.SIGTERM)
            try:
                self.daemon.wait(25)
            except subprocess.TimeoutExpired:
                self.daemon.kill()
                self.daemon.wait()

    def figures(self):
        try:
            with open(os.path.join(os.environ["SMINOS_HOME"], "daemon", "waiter.json")) as f:
                return json.load(f).get("loop") or {}
        except (OSError, ValueError):
            return {}

    def log(self):
        try:
            with open(os.path.join(os.environ["SMINOS_HOME"], "daemon.log")) as f:
                return f.read()[-3000:]
        except OSError:
            return ""

    def outcomes_of(self, e):
        return [o["outcome"] for o in outcomes.Outbox(self.project).read()
                if o["event"] == {"writer": e["writer"], "seq": e["seq"]} and o["session"] == self.sid]

    def test_a_refusal_kept_after_the_delivery_settled_is_reported_within_the_budget(self):
        e = hub_human(self.sid, self.alias, "taken, then dropped", 1)
        with open(sminos.writer_path(self.project, e["writer"]), "a") as f:
            f.write(json.dumps(e) + "\n")   # as an import lands: appended, no poke
        self.assertTrue(wait_for(lambda: self.outcomes_of(e) == ["delivered"], 10), self.log())
        self.assertIn("taken, then dropped", self.bridge.texts())
        time.sleep(2.0)   # the delivery's own turns and deadlines past: nothing else moves in the project
        t0 = time.time()
        self.bridge.post({"type": "delivered", "key": {"project": self.pid, "writer": e["writer"], "seq": e["seq"]},
                          "outcome": "refused", "reason": "a Stop hook stands"})
        self.assertTrue(wait_for(lambda: "failed" in self.outcomes_of(e), 5, every=0.005), self.log())
        took = time.time() - t0
        print("a kept refusal to its failed outcome: %.0f ms" % (1000 * took), file=sys.stderr)
        self.assertLess(took, BUDGET)
        self.assertEqual(self.outcomes_of(e), ["delivered", "failed"])


if __name__ == "__main__":
    unittest.main(verbosity=1)

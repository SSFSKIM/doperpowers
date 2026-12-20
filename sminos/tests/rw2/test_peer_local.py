"""Scratch, one attempt per private controller. No real agents, accounts or relay."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

import contract

HERE = Path(__file__).resolve().parent


def slot(scene):
    return "a" * 32 + ":peer/" + scene + ":local#3"


def arm(barrier):
    return dict(op="arm", version=contract.VERSION, barrier=barrier)


class LocalPeer(unittest.TestCase):
    def pipe(self, *requests, script=""):
        data = "".join(json.dumps(dict(r, id=i)) + "\n" for i, r in enumerate(requests))
        argv = [HERE / "peer_local.py"]
        if script:
            argv = ["-c", f"import sys; sys.path.insert(0, {str(HERE)!r}); import peer_local as control\n" + script]
        proc = subprocess.run([sys.executable, "-B", *argv], cwd="/",
                              input=data, text=True, capture_output=True, timeout=90,
                              env=dict(PATH=os.defpath, HOME="/nonexistent", PYTHONNOUSERSITE="1"))
        self.assertEqual(proc.stderr, "")
        self.assertNotIn(contract.record(3, 0).strip(), proc.stdout)
        self.assertNotIn("/tmp", proc.stdout)
        replies = [json.loads(s) for s in proc.stdout.splitlines()]
        self.assertEqual([r["id"] for r in replies], list(range(len(requests))))
        return replies

    def test_reject_nonlocal_nonpeer_and_invalid_slots_before_setup(self):
        for r in (arm(slot("open")), arm(slot("deliver").replace("local", "linux/relay/quick")),
                  arm(slot("stop") + "0\n"), arm(slot("wake").replace("#3", "#40")),
                  dict(arm(slot("spawn")), version="wrong"), dict(op="trigger", barrier=slot("spawn"))):
            with self.subTest(r=r):
                self.assertFalse(self.pipe(r)[0]["ok"])

    def test_wrong_release_cannot_start_work_and_eof_closes(self):
        ready, error = self.pipe(arm(slot("busy-stop")), dict(op="trigger", barrier=slot("stop")))
        self.assertTrue(ready["ready"])
        self.assertFalse(error["ok"])
        self.assertNotIn("trial", error)
        self.assertTrue(self.pipe(arm(slot("stop")))[0]["ready"])

    def test_recheck_daemon_at_release_and_dispose_profile(self):
        # End only this test's owned daemon between arm and release.
        barrier = slot("busy-query")
        ready, error = self.pipe(arm(barrier), dict(op="trigger", barrier=barrier), script="""
start = control.Local.setup
def arm_then_stop(local):
    global home
    start(local)
    home = local.profile.home
    assert not (local.state / 'barrier').exists()
    control.runner.stop(local.daemon, group=True)
control.Local.setup = arm_then_stop
control.main()
assert not home.parent.exists()
""")
        self.assertTrue(ready["ok"])
        self.assertFalse(error["ok"])
        self.assertNotIn("trial", error)

    def test_no_return_leg_keeps_verified_prefix_only(self):
        barrier = slot("deliver")
        _, result, _ = self.pipe(arm(barrier), dict(op="trigger", barrier=barrier), dict(op="close"), script="""
invoke = control.Local.cli
def no_answer(local, sid, *args, **kwargs):
    if sid == local.sid:
        raise OSError('no response leg')
    return invoke(local, sid, *args, **kwargs)
control.Local.cli = no_answer
control.main()
""")
        trial = result["trial"]
        self.assertEqual(trial["outcome"], "failed")
        self.assertEqual(trial["executor"]["result"], "entered")
        self.assertIn(trial["sender"]["result"], ("submitted", "entered"))
        self.assertNotIn("answered", dict(trial["sender"]["marks"]))

    def exercise(self, scene, confirmed=True):
        barrier = slot(scene)
        row, _ = contract.trial(barrier)
        ready, result, closed = self.pipe(arm(barrier), dict(op="trigger", barrier=barrier), dict(op="close"))
        self.assertEqual(ready, dict(id=0, version=contract.VERSION, barrier=barrier, ok=True, ready=True))
        self.assertEqual(closed, dict(id=2, ok=True))
        self.assertTrue(result["ok"])
        trial = result["trial"]
        sender, host = trial["sender"], trial["executor"]
        self.assertEqual(set(trial), {"sender", "executor", "probe", "end", "outcome", "violations"})
        self.assertEqual(trial["probe"], dict(barrier=barrier, path="local", rtt=[], ageMs=0))
        self.assertEqual((host["barrier"], sender["barrier"]), (barrier, barrier))
        self.assertEqual(host["hops"]["daemon"], "real")
        self.assertEqual(host["hops"]["inbox"], "real" if row["hops"]["inbox"] else "na")
        self.assertEqual(host["hops"]["uplink"], "na")
        self.assertEqual(trial["violations"], [])
        self.assertEqual([m for m, _ in host["marks"]], row["host"], trial)
        self.assertEqual(host["result"], row["scene"]["effect"])
        self.assertEqual(sender["bytes"], row["scene"]["bytes"])
        self.assertEqual(trial["outcome"] == "ok", confirmed)
        if confirmed:
            self.assertEqual(sender["result"], host["result"])
            self.assertEqual([m for m, _ in sender["marks"]], row["scene"]["marks"])
        else:
            self.assertEqual(sender["result"], "unknown")
            self.assertNotIn("reported", dict(sender["marks"]))
        return trial

    def test_presence_and_lifecycle(self):
        for scene in ("discover", "spawn", "stop", "retire", "busy-stop", "busy-query"):
            with self.subTest(scene=scene):
                self.exercise(scene)

    def test_actual_answer_and_held_debt(self):
        self.assertGreater(self.exercise("deliver")["executor"]["wireBytes"], 256)
        # No inbox for held, but the daemon executor exchange is real local traffic.
        self.assertGreater(self.exercise("held")["executor"]["wireBytes"], 0)

    def test_a_push_or_recovered_log_event_cannot_confirm_entry_to_sender(self):
        self.exercise("wake", confirmed=False)
        lost = self.exercise("lost-reply", confirmed=False)
        self.assertIn("recovering", dict(lost["sender"]["marks"]))
        self.assertGreaterEqual(lost["end"], 2000)
        self.assertGreaterEqual(lost["sender"]["interventions"]["stalls"], 1)


if __name__ == "__main__":
    unittest.main()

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

    def fault(self, scene, script):
        barrier = slot(scene)
        _, result, _ = self.pipe(arm(barrier), dict(op="trigger", barrier=barrier), dict(op="close"),
                                 script=script + "\ncontrol.main()")
        return result["trial"]

    def test_wake_prices_only_an_idle_exit(self):
        trial = self.fault("wake", """
invoke = control.peer.Rig.invoke
def no_halt(rig, verb, **kwargs):
    assert verb != 'stop'
    return invoke(rig, verb, **kwargs)
control.peer.Rig.invoke = no_halt
""")
        self.assertEqual(trial["executor"]["result"], "entered")

    def test_ordinary_deliberate_halt_is_still_auto_woken_not_explicit_resume(self):
        # Characterize the legacy gap off-clock; never publish this as idle exit.
        reply, = self.pipe(arm(slot("deliver")), script="""
start = control.Local.setup
def deliberate(local):
    start(local)
    local.rig.invoke("stop", mode="halt", sid=local.sid)
    local.seat(local.sid, "child", stopped=True)
    assert not local.s.hold_now(local.sid)
    local.deadline = control.time.monotonic() + 20
    result = local.cli(local.caller, "say", "--json", "--to", "@child", "halt probe")
    assert not result["recipients"][0].get("held")
    local.seat(local.sid, "child")
    event = local.event(local.caller, local.sid, "halt probe")
    local.wait(lambda: local.s.frame_landed(local.project, local.sid, event))
control.Local.setup = deliberate
control.main()
""")
        self.assertTrue(reply["ok"])

    def test_real_policy_hold_requires_daemon_decision(self):
        trial = self.fault("held", """
start = control.Local.setup
def held(local):
    start(local)
    assert local.s.hold_now(local.sid) == 'mode'
    assert not (local.state / 'fail-job').exists()
control.Local.setup = held
def withheld(local, event):
    local.deadline = 0  # no need to wait a minute to prove refusal
    return []
control.Local.stamps = withheld
""")
        self.assertNotEqual(trial["outcome"], "ok")
        self.assertNotIn("verified", dict(trial["executor"]["marks"]))
        self.assertEqual(trial["executor"]["hops"]["daemon"], "failed")

    def test_lost_reply_recovers_at_cut_plus_two_without_waiting_for_entry(self):
        trial = self.fault("lost-reply", """
queried = control.threading.Event()
entered, invoke = control.Local.entered, control.Local.cli
def delayed_entry(local, sid, event):
    if not queried.wait(6):
        raise OSError("sender waited for the target")
    return entered(local, sid, event)
def query(local, sid, *args, **kwargs):
    if args[0] == "chat":
        control.require(control.time.monotonic() - local.cut >= 2)
    report = invoke(local, sid, *args, **kwargs)
    if args[0] == "chat":
        queried.set()
    return report
control.Local.entered, control.Local.cli = delayed_entry, query
""")
        self.assertEqual(trial["outcome"], "unknown", trial)
        self.assertEqual(trial["executor"]["reads"], 1)
        self.assertEqual(trial["executor"]["result"], "entered")
        self.assertEqual(trial["sender"]["result"], "unknown")
        self.assertNotIn("reported", dict(trial["sender"]["marks"]))

    def test_lost_reply_requires_the_same_claim(self):
        trial = self.fault("lost-reply", """
invoke = control.Local.cli
def other(local, sid, *args, **kwargs):
    report = invoke(local, sid, *args, **kwargs)
    return dict(report, seq=report["seq"] + 1) if args[0] == "chat" else report
control.Local.cli = other
""")
        self.assertEqual(trial["outcome"], "failed")
        self.assertEqual(trial["executor"]["result"], "entered")

    def test_answer_is_observed_while_responder_status_is_pending(self):
        for status, expected in (("return report", "ok"), ("raise ValueError('lost output')", "failed")):
            with self.subTest(status=status):
                trial = self.fault("deliver", f"""
observed = control.threading.Event()
entered, invoke = control.Local.entered, control.Local.cli
def entry(local, sid, event):
    row = entered(local, sid, event)
    if sid == local.caller:
        observed.set()
    return row
def slow_status(local, sid, *args, **kwargs):
    report = invoke(local, sid, *args, **kwargs)
    if sid == local.sid:
        if not observed.wait(4):
            raise OSError("reply observation waited for responder status")
        {status}
    return report
control.Local.entered, control.Local.cli = entry, slow_status
""")
                self.assertEqual(trial["outcome"], expected, trial)
                self.assertEqual(trial["executor"]["result"], "answered")
                self.assertEqual(trial["sender"]["result"], "answered")

    def test_reply_precedes_failed_sender_return(self):
        trial = self.fault("deliver", """
invoke = control.Local.cli
def missing_status(local, sid, *args, **kwargs):
    result = invoke(local, sid, *args, **kwargs)
    if sid == local.caller:
        until = control.time.monotonic() + 4
        while not (local.state / 'inputs' / sid).exists() and control.time.monotonic() < until:
            control.time.sleep(.01)
        control.time.sleep(.1)
        raise OSError('sender status lost after dispatch')
    return result
control.Local.cli = missing_status
""")
        self.assertEqual(trial["outcome"], "failed")
        self.assertEqual(trial["executor"]["result"], "answered")
        self.assertEqual(trial["sender"]["result"], "answered")
        self.assertLess(dict(trial["sender"]["marks"])["answered"], trial["end"])

    def test_late_extra_request_during_failed_trial_is_not_hidden(self):
        trial = self.fault("deliver", """
deliver = control.Local.delivery
def duplicate(local):
    deliver(local)
    body = next(e['text'] for e in local.s.log_read(local.project) if e['kind'] == 'say')
    local.cli(local.caller, "say", "--json", "--to", "@child", body)
    raise OSError('late failure')
control.Local.delivery = duplicate
""")
        self.assertEqual(trial["outcome"], "failed")
        self.assertIn("duplicate", trial["violations"])

    def test_measured_lifecycle_budget_and_worker_prefix(self):
        trial = self.fault("spawn", """
run = control.runner.run
def interrupt(args, **kwargs):
    reply = run(args, **kwargs)
    data = control.json.loads(kwargs.get("input") or b"{}")
    if data.get("verb") == "spawn" and data.get("alias") == "child":
        assert 30 < kwargs["timeout"] <= 60
        raise control.subprocess.TimeoutExpired(args, kwargs["timeout"], output=b''.join(reply.stdout.splitlines(True)[:2]))
    return reply
control.runner.run = interrupt
""")
        self.assertNotEqual(trial["outcome"], "ok")
        self.assertEqual(list(dict(trial["executor"]["marks"])), ["receive", "admit"])
        self.assertEqual(trial["sender"]["marks"], [])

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

"""The sender's milestone must be backed by the right effect on the right seat."""
import json
import unittest
from unittest.mock import patch

import contract
import peer


class Journeys(unittest.TestCase):
    def exercise(self, scene, path="macos/relay/quick"):
        barrier = "5" * 32 + ":peer/" + scene + ":" + path + "#2"
        row, _ = contract.trial(barrier)
        result = peer.run(barrier)
        host, sender = result["executor"], result["sender"]
        self.assertEqual((host["barrier"], sender["barrier"]), (barrier, barrier))
        self.assertEqual(result["outcome"], "ok", result)
        self.assertEqual([x for x, _ in sender["marks"]], row["scene"]["marks"])
        self.assertEqual([x for x, _ in host["marks"]], row["host"])
        self.assertEqual((host["result"], sender["result"]), (row["scene"]["effect"],) * 2)
        self.assertEqual(sender["bytes"], row["scene"]["bytes"])
        self.assertEqual(host["hops"]["bridge"], "na")
        self.assertEqual(host["hops"]["endpoint"], "na" if path == "local" else "standin")
        self.assertEqual(sender["hops"]["route"], "na" if path == "local" else "standin")
        self.assertNotIn("/tmp", json.dumps(result))
        self.assertNotIn(contract.record(2, 0).strip(), json.dumps(result))
        if scene == "lost-reply":
            self.assertGreaterEqual(sender["interventions"]["stalls"], 1)
        return result["diagnostics"]

    def test_projected_readiness_changes_before_listenv_finds_target(self):
        self.assertTrue(self.exercise("discover")["readinessChanged"])

    def test_spawn_and_end_do_not_take_a_relay_ack_for_success(self):
        self.assertTrue(self.exercise("spawn")["live"])
        self.assertTrue(self.exercise("retire")["ended"])
        self.assertFalse(self.exercise("stop")["ended"])

    def test_second_connection_waits_for_a_distinct_held_spawn(self):
        for scene in ("busy-stop", "busy-query"):
            with self.subTest(scene=scene):
                diag = self.exercise(scene)
                self.assertGreaterEqual(diag["holdMs"], 2000)
                self.assertGreater(diag["slotWaitMs"], 0)

    def test_reply_requires_inbox_entry_and_real_return_delivery(self):
        for path in ("local", "macos/relay/quick"):
            with self.subTest(path=path):
                diag = self.exercise("deliver", path)
                self.assertEqual((diag["entries"], diag["replies"]), (1, 1))

    def test_held_is_owed_not_entered_and_wake_resumes_exactly_once(self):
        held = self.exercise("held")
        self.assertEqual((held["entries"], held["owed"]), (0, 1))
        woke = self.exercise("wake")
        self.assertEqual((woke["entries"], woke["resumes"]), (1, 1))

    def test_lost_project_reply_is_not_a_second_delivery_or_a_peer_rpc(self):
        diag = self.exercise("lost-reply")
        self.assertEqual((diag["entries"], diag["replies"]), (1, 1))
        self.assertTrue(diag["restartedSender"])
        self.assertGreaterEqual(diag["cutMs"], 2000)

    def test_local_controls_need_no_hub_or_self_rpc(self):
        for scene in ("discover", "spawn", "stop", "retire", "busy-query", "busy-stop",
                      "held", "wake", "lost-reply"):
            with self.subTest(scene=scene):
                self.exercise(scene, "local")

    def test_lane_b_hold_survives_until_same_engine_reacquired(self):
        result = peer.release_probe()
        self.assertEqual((result["held"], result["entries"], result["owedAfter"]), (1, 1, 0))
        self.assertTrue(result["cleared"])
        self.assertNotIn("executor", result)

    def test_no_leak_or_claim_of_success_when_armed_worker_fails(self):
        with patch.object(peer.Rig, "invoke", side_effect=RuntimeError("private scratch detail")):
            result = peer.run("5" * 32 + ":peer/spawn:local#0")
        self.assertNotIn("private scratch detail", json.dumps(result))
        self.assertEqual(result["outcome"], "failed")
        self.assertEqual(result["sender"]["marks"], [])
        self.assertEqual(result["executor"]["result"], "unknown")

    def test_setup_stop_is_not_entry_evidence_when_the_wake_fails(self):
        original = peer.Profile.call

        def missing(profile, verb, **fields):
            if verb == "delivery":
                raise RuntimeError("no-target-witness")
            return original(profile, verb, **fields)

        with patch.object(peer.Profile, "call", missing):
            result = peer.run("5" * 32 + ":peer/wake:macos/relay/quick#0")
        self.assertEqual(result["outcome"], "failed")
        self.assertEqual(result["executor"]["marks"], [])
        self.assertEqual(result["executor"]["result"], "unknown")

    def test_failed_delivery_keeps_only_verified_target_milestones(self):
        original = peer.Profile.call

        def fault(profile, verb, **fields):
            if verb == "delivery" and fields["kind"] == "deliver":
                if stage == "entered":
                    (profile.engine / "no-reply").touch()
                else:
                    # The transcript will have the frame, but the inbox is ambiguous.
                    inputs = profile.engine / "inputs"
                    inputs.mkdir(exist_ok=True)
                    (inputs / fields["sid"]).write_text(fields["mid"] + "\n")
            return original(profile, verb, **fields)

        for stage in ("submitted", "entered"):
            with self.subTest(stage=stage), patch.object(peer.Profile, "call", fault):
                result = peer.run("5" * 32 + ":peer/deliver:local#0")
                self.assertEqual(result["outcome"], "failed")
                self.assertEqual((result["sender"]["result"], result["sender"]["marks"]), ("unknown", []))
                expected = ["receive", "admit", "submitted"] + (["entered"] if stage == "entered" else [])
                host = result["executor"]
                self.assertEqual(([name for name, _ in host["marks"]], host["result"]), (expected, stage))

    def test_cannot_price_native_peer_open(self):
        with self.assertRaises(ValueError):
            peer.run("5" * 32 + ":peer/open:local#0")


if __name__ == "__main__":
    unittest.main()

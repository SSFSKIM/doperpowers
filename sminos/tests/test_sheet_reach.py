#!/usr/bin/env python3
"""The question sheet's reach (MAWS's docs/doperpowers/plans/2026-12-01-question-sheet-c6-4-reach.md, M1's Proves:
§S1's version-2 registration, §S3's readers, facts, probe and step).

- Both registrations' reader (`surfaces`, `suiting`) on the shared vectors (sheet_reach_vectors.py): the published
  version-2 example taken, each malformed neighbour passed over and not counted alive, and R9's table case by case,
  the facts read at most once and only where a version-2 registration is the next candidate.
- `reach_facts`: a record's access; an unreadable record, binding, pending launch (a dangling one
  included) or stream catalogue unknown; with
  no record a pending launch's access (only while bound to this session or none), else a predecessor's, else
  private where its own stream is catalogued, else not; a join override over the launch directory; a session in no
  project; a MAWS launch with no record unknown; it establishes nothing; a read past its bound is unknown and the
  probe still answers; the id it gives a hub project's session is the uplink's (K12's half).
- The probe and the step: `remotes`, `facts` only when read, no facts for a record that holds work, the view's
  surface and the call's no-surface sentence by the same rule, the event's `cwd` and `launch` checked.

Hermetic: HOME and SMINOS_HOME are temporary, fresh for each test (test_threads.Machine).
Run: python3 -B sminos/tests/test_sheet_reach.py   (ends `test_sheet_reach: N passed`)
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import shutil
import sys
import time
import unittest
import uuid
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from test_threads import BASE, Machine, records, sminos  # noqa: E402
import sheet_reach_vectors as V  # noqa: E402
import sminos_rl10 as rl10  # noqa: E402
import sminos_uplink as uplink  # noqa: E402

sheet = sminos.sibling_module("sminos_sheet")
step_module = sminos.sibling_module("sminos_sheet_step")
NO_SURFACE = step_module.NO_SURFACE
CARDS_URL = "https://desk.example/cards/mref-0000000000000001"
ORG = "org-1"


def never(*_a, **_k):
    raise AssertionError("the facts were read")


class Reach(Machine):
    """A machine whose `work` repository is a project, and the registrations this test writes."""

    def surfaces_dir(self):
        d = os.path.join(os.environ["SMINOS_HOME"], "sheet", "surfaces")
        os.makedirs(d, exist_ok=True)
        return d

    def register(self, reg, file=None):
        with open(os.path.join(self.surfaces_dir(), (file or reg["name"]) + ".json"), "w") as f:
            json.dump(reg, f)

    def cards(self, projects, name="mawsd-cards"):
        """A live version-2 registration (§S1)."""
        reg = {"v": 2, "name": name, "pid": os.getpid(), "url": CARDS_URL, "reach": "remote",
               "heartbeatAt": sheet._now_ms(), "projects": list(projects)}
        self.register(reg)
        return reg

    def page(self, name="mawsd"):
        """A live version-1 local registration."""
        self.register({"v": 1, "name": name, "pid": os.getpid(), "url": "http://sheet.localhost:47590",
                       "reach": "local", "heartbeatAt": sheet._now_ms()})

    def facts(self, sid, cwd=None, launch=""):
        sminos.forget_caches()
        try:
            return sheet.reach_facts(sid, self.root if cwd is None else cwd, launch)
        finally:
            sminos.forget_caches()

    def establish(self, sid, **policy):
        records.establish(sid, dict(records.default_provenance("hook"), **policy))

    def step(self, sid, event):
        sminos.forget_caches()
        try:
            return sheet.run_step(sid, json.dumps(dict({"runner": "terminal"}, **event)).encode())
        finally:
            sminos.forget_caches()


# ------------------------------------------------------------------ the readers, on the shared vectors


class Readers(Reach):
    def write_all(self, files):
        shutil.rmtree(self.surfaces_dir())
        for file, reg in files.items():
            with open(os.path.join(self.surfaces_dir(), file), "w") as f:
                json.dump(reg, f)

    def test_the_published_example_is_taken(self):
        self.write_all({"mawsd-cards.json": dict(V.EXAMPLE, pid=1)})
        regs = sheet.surfaces(V.NOW)
        self.assertEqual(regs, [dict(V.EXAMPLE, pid=1, alive=True)])
        self.assertEqual(sheet.suiting(regs, True, lambda: V.REACHED)[0]["name"], "mawsd-cards")

    def test_each_malformed_neighbour_is_passed_over_and_not_counted_alive(self):
        for why, reg in V.neighbours():
            with self.subTest(neighbour=why):
                self.write_all({"mawsd-cards.json": reg})
                regs = sheet.surfaces(V.NOW)
                self.assertEqual(regs, [])
                self.assertEqual(sheet.suiting(regs, True, lambda: V.REACHED), (None, 0))

    def test_r9_case_by_case(self):
        for c in V.cases():
            with self.subTest(case=c["why"]):
                self.write_all(c["files"])
                asked = []

                def facts():
                    asked.append(1)
                    return c["facts"]
                surface, _ = sheet.suiting(sheet.surfaces(V.NOW), c["remote"], facts)
                self.assertEqual(None if surface is None else surface["name"], c["surface"])
                self.assertEqual(len(asked), 1 if c["read"] else 0, "the facts read at most once, only when due")

    def test_without_facts_no_version_2_registration_suits(self):
        self.write_all({"mawsd-cards.json": dict(V.EXAMPLE, pid=1)})
        self.assertEqual(sheet.suiting(sheet.surfaces(V.NOW), False), (None, 1))

    def test_the_listing_prints_a_version_2_registration_with_its_fields(self):
        reg = self.cards(["p1"])
        code, out = self.cli("sheet", "surfaces", "--json")
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["surfaces"], [dict(reg, alive=True)])
        code, out = self.cli("sheet", "surfaces")
        self.assertEqual(out, "mawsd-cards  %s  remote  alive\n" % CARDS_URL)


# ------------------------------------------------------------------ the facts (R10)


class Facts(Reach):
    def test_a_record_says_whether_the_session_is_private(self):
        sid, listed = str(uuid.uuid4()), str(uuid.uuid4())
        self.establish(sid, access="private", shares=[])
        self.establish(listed)
        self.assertEqual(self.facts(sid), {"project": self.p.id, "private": True})
        self.assertEqual(self.facts(listed), {"project": self.p.id, "private": False})

    def test_an_unreadable_record_file_is_unknown(self):
        sid = str(uuid.uuid4())
        os.makedirs(records.records_dir(), exist_ok=True)
        with open(records.record_path(sid), "w") as f:
            f.write("{not a record")
        self.assertIsNone(self.facts(sid))

    def test_no_record_and_nothing_else_is_the_default(self):
        self.assertEqual(self.facts(str(uuid.uuid4())), {"project": self.p.id, "private": False})

    def test_no_record_a_pending_launch_bound_to_it_or_to_none(self):
        sid, other = str(uuid.uuid4()), str(uuid.uuid4())
        launch = records.new_launch()
        records.write_pending(launch, dict(records.default_provenance("launch"), access="private", shares=[]))
        self.assertEqual(self.facts(sid, launch=launch)["private"], True, "bound to none yet")
        self.assertEqual(self.facts(sid)["private"], False, "no launch id given: not read")
        records.bind(launch, other)
        self.assertEqual(self.facts(sid, launch=launch)["private"], False, "bound to another: not read")
        self.assertEqual(self.facts(other, launch=launch)["private"], True, "bound to it")
        self.assertTrue(os.path.exists(records.pending_path(launch)), "never claimed")
        self.assertIsNone(records.read(other), "no record made")

    def test_an_unreadable_binding_or_pending_launch_is_unknown(self):
        sid = str(uuid.uuid4())
        launch = records.new_launch()
        records.write_pending(launch, dict(records.default_provenance("launch")))
        with open(records.binding_path(launch), "w") as f:
            f.write("not a session\n")
        self.assertIsNone(self.facts(sid, launch=launch))
        os.unlink(records.binding_path(launch))
        with open(records.pending_path(launch), "w") as f:
            f.write("{}")
        self.assertIsNone(self.facts(sid, launch=launch), "a pending file that is no provenance")

    def test_a_dangling_pending_launch_is_unknown_and_takes_no_version_2_surface(self):
        """A pending file that is a symlink to nothing is there to lstat and fails its open as a claimed one would:
        present and unreadable, so unknown, never the default a claim falls through to."""
        sid = str(uuid.uuid4())
        launch = records.new_launch()
        os.makedirs(os.path.dirname(records.pending_path(launch)), exist_ok=True)
        os.symlink(os.path.join(self.home, "nowhere.json"), records.pending_path(launch))
        self.cards([self.p.id])
        sminos.forget_caches()
        out = sheet.probe(sid, remote=True, cwd=self.root, launch=launch)
        self.assertEqual((out["surface"], out["remotes"], out["facts"]), (None, 1, None))

    def test_no_record_its_predecessors(self):
        sid, old = str(uuid.uuid4()), str(uuid.uuid4())
        self.establish(old, access="private", shares=[])
        with mock.patch.object(sminos, "lineage_of", return_value=[old]):
            self.assertEqual(self.facts(sid)["private"], True)
        self.assertIsNone(records.read(sid), "no record made")

    def test_no_record_private_where_its_own_stream_is_catalogued(self):
        sid = str(uuid.uuid4())
        with mock.patch.object(sminos, "has_own_stream", return_value=True):
            self.assertEqual(self.facts(sid)["private"], True)
        with mock.patch.object(sminos, "has_own_stream", return_value=False):
            self.assertEqual(self.facts(sid)["private"], False)

    def test_a_stream_catalogue_that_cannot_be_read_is_unknown(self):
        path = sminos.audience_module().streams_path(self.p)
        with open(path, "w") as f:
            f.write("{not json")
        self.assertIsNone(self.facts(str(uuid.uuid4())))

    def test_a_join_override_wins_over_the_launch_directory(self):
        sid = str(uuid.uuid4())
        other = self.project_of(self.repo("other"))
        sminos.write_override(sid, other.id)
        self.assertEqual(self.facts(sid)["project"], other.id)

    def test_a_session_in_no_project_and_one_whose_directory_tells_nothing(self):
        plain = os.path.join(self.home, "plain")
        os.makedirs(plain)
        self.assertEqual(self.facts(str(uuid.uuid4()), cwd=plain), {"project": None, "private": False})
        self.assertIsNone(self.facts(str(uuid.uuid4()), cwd=""), "no transcript and no directory")

    def test_a_maws_launch_with_no_record_is_unknown(self):
        sid = str(uuid.uuid4())
        launched = json.dumps({"appSessionId": "app-1", "member": "m-1", "device": "d-1", "opId": "op-1",
                               "proofFile": "/nowhere"})
        with mock.patch.object(sminos, "member_mark", return_value=True), \
                mock.patch.dict(os.environ, {records.LAUNCHED_ENV: launched}):
            self.assertIsNone(self.facts(sid))
            self.establish(sid)
            self.assertEqual(self.facts(sid)["private"], False, "its record, once it has one")

    def test_it_establishes_nothing(self):
        sid = str(uuid.uuid4())
        d = os.path.join(os.environ["HOME"], ".claude", "projects", "p-work")
        os.makedirs(d)
        with open(os.path.join(d, sid + ".jsonl"), "w") as f:
            f.write(json.dumps({"type": "user", "sessionId": sid, "cwd": self.root}) + "\n")
        plain = os.path.join(self.home, "plain")
        os.makedirs(plain)

        def files():
            out = {}
            for top in (records.records_dir(), sminos.projects_root(), os.path.join(sminos.root(), "sessions"),
                        os.path.join(sminos.root(), "sheet")):
                for dirpath, _, names in os.walk(top):
                    for n in names:
                        with open(os.path.join(dirpath, n), "rb") as fh:
                            out[os.path.join(dirpath, n)] = fh.read()
            return out
        before = files()
        self.assertEqual(self.facts(sid, cwd=plain), {"project": self.p.id, "private": False},
                         "the transcript's launch directory, not the fallback")
        self.assertEqual(files(), before, "no record, binding, pending launch, override or log line")

    def test_a_read_past_its_bound_is_unknown_and_the_probe_answers(self):
        sid = str(uuid.uuid4())
        self.cards([self.p.id])

        def slow(*_):
            time.sleep(5)
            return {"project": self.p.id, "private": False}
        with mock.patch.object(sheet, "REACH_FACTS_S", 0.2), mock.patch.object(sheet, "_reach_facts", slow):
            t = time.monotonic()
            self.assertIsNone(sheet.reach_facts(sid, self.root))
            out = sheet.probe(sid, remote=True, cwd=self.root)
            self.assertLess(time.monotonic() - t, 3)
        self.assertEqual((out["surface"], out["remotes"], out["facts"]), (None, 1, None))

    def test_a_claim_between_the_two_reads_is_the_records(self):
        """The session's SessionStart claims its pending launch (a rename into its record) after the record was read
        and before the pending launch is: the record read again is the launch's, and a private launch does not
        take the version-2 surface."""
        sid = str(uuid.uuid4())
        launch = records.new_launch()
        records.write_pending(launch, dict(records.default_provenance("launch"), access="private", shares=[]))
        records.bind(launch, sid)
        self.cards([self.p.id])
        real, claimed = sheet._pending, []

        def claims_first(lid):
            claimed.append(records.claim(lid, sid))
            return real(lid)
        sminos.forget_caches()
        with mock.patch.object(sheet, "_pending", claims_first):
            out = sheet.probe(sid, remote=True, cwd=self.root, launch=launch)
        self.assertTrue(claimed and claimed[0] is not None, "a real claim, before the pending launch was read")
        self.assertFalse(os.path.exists(records.pending_path(launch)))
        self.assertEqual((out["surface"], out["facts"]), (None, {"project": self.p.id, "private": True}))

    def test_the_bound_expires_inside_a_resolver_that_catches_exception(self):
        """peer_records catches Exception around each engine record it reads: an alarm inside it is still the
        facts' bound. A FIFO among the records blocks its open until the alarm."""
        sid = str(uuid.uuid4())
        os.mkfifo(os.path.join(os.environ["HOME"], ".claude", "sessions", "99999.json"))
        with mock.patch.object(sheet, "REACH_FACTS_S", 0.3):
            t = time.monotonic()
            self.assertIsNone(self.facts(sid))
            self.assertLess(time.monotonic() - t, 3)

    def test_a_file_of_its_own_that_cannot_be_reached_is_unknown_not_absent(self):
        """The session record, the launch's binding and pending file, and a stream catalogue: a stat that fails
        other than for a missing file (a directory that cannot be searched) is unknown."""
        sid = str(uuid.uuid4())
        launch = records.new_launch()
        real = os.lstat

        def refusing(*paths):
            def lstat(path, *a, **k):
                if str(path) in paths:
                    raise PermissionError(13, "Permission denied", str(path))
                return real(path, *a, **k)
            return mock.patch.object(os, "lstat", lstat)
        self.assertEqual(self.facts(sid, launch=launch), {"project": self.p.id, "private": False}, "all absent")
        for why, path in (("the record", records.record_path(sid)), ("the binding", records.binding_path(launch)),
                          ("the pending launch", records.pending_path(launch)),
                          ("a stream catalogue", sminos.audience_module().streams_path(self.p))):
            with self.subTest(file=why), refusing(path):
                self.assertIsNone(self.facts(sid, launch=launch))

    def test_a_hub_projects_session_reads_the_id_its_uplink_says_hello_for(self):
        """K12's half: the id reach_facts gives is a key of sminos_uplink.hub_projects."""
        os.makedirs(os.path.dirname(rl10.identity_path()), mode=0o700, exist_ok=True)
        sminos.write_json(rl10.identity_path(), {
            "org": ORG, "hub": "http://127.0.0.1:9", "name": "testhost", "former": {}, "ref": "machine-ref-1",
            "enrolled": "2026-11-10T00:00:00.000Z", "cutover": "2026-11-10T00:00:01.000Z", "build": "b"}, mode=0o600)
        root = self.repo("hubbed")
        with open(os.path.join(root, sminos.SMNS), "w") as f:
            json.dump({"project": "2a000001-0000-4000-8000-0000000000c1", "name": "hubbed", "hub": {"org": ORG}}, f)
        self.project_of(root)
        got = self.facts(str(uuid.uuid4()), cwd=root)
        self.assertEqual(got["project"], "2a000001-0000-4000-8000-0000000000c1")
        sminos.forget_caches()
        self.assertIn(got["project"], uplink.hub_projects({"org": ORG, "hub": "http://127.0.0.1:9",
                                                           "machine": "testhost", "key": None}))


# ------------------------------------------------------------------ the probe and the step (§S3)


class Probe(Reach):
    def test_no_registration_no_facts(self):
        sid = str(uuid.uuid4())
        with mock.patch.object(sheet, "reach_facts", never):
            self.assertEqual(sheet.probe(sid, remote=True, cwd=self.root),
                             {"record": False, "open": 0, "pending": 0, "queued": 0, "surface": None, "surfaces": 0,
                              "remotes": 0})

    def test_a_reached_session_takes_the_cards_registration_with_its_facts(self):
        sid = str(uuid.uuid4())
        self.cards(["other", self.p.id])
        out = sheet.probe(sid, remote=True, cwd=self.root)
        self.assertEqual(out["surface"], {"name": "mawsd-cards", "url": CARDS_URL, "reach": "remote"})
        self.assertEqual((out["surfaces"], out["remotes"], out["facts"]), (1, 1, {"project": self.p.id,
                                                                                   "private": False}))

    def test_through_the_command(self):
        sid = str(uuid.uuid4())
        self.cards([self.p.id])
        code, out = self.cli("sheet", "probe", "--session", sid, "--remote", "--cwd", self.root)
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["facts"], {"project": self.p.id, "private": False})
        code, out = self.cli("sheet", "probe", "--session", sid, "--remote", "--launch", "not-a-launch")
        self.assertNotEqual(code, 0, out)

    def test_a_record_with_an_open_question_answers_without_the_facts(self):
        sid = str(uuid.uuid4())
        self.assertTrue(self.step(sid, {"event": "start", "start": {"source": "startup"}})["ok"])
        call = {"callId": "toolu_r1", "asker": "main", "entries": [{"question": "Ship?"}], "withdraw": []}
        self.assertTrue(self.step(sid, {"event": "call", "call": call})["ok"])
        self.cards([self.p.id])
        with mock.patch.object(sheet, "reach_facts", never):
            out = sheet.probe(sid, remote=True, cwd=self.root)
        self.assertEqual((out["record"], out["open"], out["surface"], out["remotes"]), (True, 1, None, 1))
        self.assertNotIn("facts", out)

    def test_a_local_registration_suits_first_and_the_facts_are_not_read(self):
        sid = str(uuid.uuid4())
        self.page()
        self.cards([self.p.id], name="a-cards")
        with mock.patch.object(sheet, "reach_facts", never):
            out = sheet.probe(sid, remote=False, cwd=self.root)
        self.assertEqual((out["surface"]["name"], out["surfaces"], out["remotes"]), ("mawsd", 2, 1))
        self.assertNotIn("facts", out)


class Step(Reach):
    def call(self, sid, n, remote, **f):
        call = {"callId": "toolu_s%d" % n, "asker": "main", "entries": [{"question": "Q%d?" % n}], "withdraw": []}
        return self.step(sid, dict({"event": "call", "call": call, "remote": remote}, **f))

    def test_the_view_and_the_result_follow_the_same_rule(self):
        sid = str(uuid.uuid4())
        self.cards([self.p.id])
        out = self.step(sid, {"event": "start", "start": {"source": "startup"}, "remote": True, "cwd": self.root})
        self.assertEqual(out["view"]["surface"]["name"], "mawsd-cards")
        self.assertEqual(out["view"]["facts"], {"project": self.p.id, "private": False})
        out = self.call(sid, 1, True, cwd=self.root)
        self.assertFalse(out["effects"]["result"].rstrip().endswith(NO_SURFACE), out["effects"]["result"])
        self.cards(["other"])
        out = self.call(sid, 2, True, cwd=self.root)
        self.assertIsNone(out["view"]["surface"])
        self.assertEqual(out["view"]["facts"], {"project": self.p.id, "private": False})
        self.assertTrue(out["effects"]["result"].rstrip().endswith(NO_SURFACE), out["effects"]["result"])

    def test_a_version_1_remote_registration_suits_no_step_under_ssh(self):
        sid = str(uuid.uuid4())
        self.register({"v": 1, "name": "far", "pid": os.getpid(), "url": "http://far.localhost:1", "reach": "remote",
                       "heartbeatAt": sheet._now_ms()})
        with mock.patch.object(sheet, "reach_facts", never):
            out = self.step(sid, {"event": "start", "start": {"source": "startup"}, "remote": True})
            self.assertIsNone(out["view"]["surface"])
            out = self.call(sid, 1, True)
        self.assertTrue(out["effects"]["result"].rstrip().endswith(NO_SURFACE), out["effects"]["result"])
        self.assertNotIn("facts", out["view"])

    def test_a_local_registration_reads_no_facts(self):
        sid = str(uuid.uuid4())
        self.page()
        self.cards([self.p.id])
        with mock.patch.object(sheet, "reach_facts", never):
            out = self.step(sid, {"event": "start", "start": {"source": "startup"}, "cwd": self.root})
        self.assertEqual(out["view"]["surface"]["name"], "mawsd")
        self.assertNotIn("facts", out["view"])

    def test_the_events_cwd_and_launch_are_checked(self):
        sid = str(uuid.uuid4())
        start = {"event": "start", "start": {"source": "startup"}}
        for bad in ({"cwd": 5}, {"cwd": "/" + "a" * 4096}, {"launch": "not-a-launch"}, {"launch": 7}):
            with self.subTest(event=bad):
                out = self.step(sid, dict(start, **bad))
                self.assertEqual((out["ok"], out.get("code")), (False, "bad-event"), out)
        self.assertTrue(self.step(sid, dict(start, cwd="/" + "a" * 4095, launch=records.new_launch()))["ok"])


if __name__ == "__main__":
    try:
        r = unittest.main(exit=False, verbosity=1).result
    finally:
        shutil.rmtree(BASE, ignore_errors=True)
    ok = r.wasSuccessful()
    print("test_sheet_reach: %d %s" % (r.testsRun, "passed" if ok else "run, %d failed" % (len(r.failures) + len(r.errors))))
    sys.exit(0 if ok else 1)

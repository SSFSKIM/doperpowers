#!/usr/bin/env python3
"""The spawn edge as it leaves a machine (MAWS's
docs/doperpowers/specs/2026-12-04-peer-sessions-design.md §13, S1's parts
(a) to (c)):

- a seat another machine asked for, with the spawner's whole session id,
  records that id and the spawner's machine (`remoteSpawner`, beside the
  origin); its `joined` publishes both as `origin.spawnerSession` and
  `by_machine`, withheld together;
- a spawner on another machine has an audience only once this machine's
  endpoint has said it (sminos_audience.known_audience_of): until then the
  edge is null on the `joined`, in `list --org` and in the member frame the
  endpoint signs from; once it has, the restatement publishes it;
- `list --org` gives a local row's spawner as its `joined` would publish it
  now, and `list` without it keeps the record's;
- `first_joined`, the first `joined` of a row's thread, which a restatement
  does not move.

Each test is a fresh machine (test_words.Machine), enrolled as `testhost`
of org-1 and cut over to its endpoint; the endpoint's word is kept as the
uplink keeps it.

Run: python3 -B sminos/tests/test_spawn_edge.py
"""

import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_words as tw  # noqa: E402 — its machine: HOME, SMINOS_HOME, the enrollment, sessions

import endpoint_standin  # noqa: E402
import sminos  # noqa: E402
import sminos_audience as au  # noqa: E402
import sminos_hublog as hublog  # noqa: E402
import sminos_records as records  # noqa: E402
import sminos_uplink as uplink  # noqa: E402

SCRIPTS = tw.SCRIPTS
A, B, C = "a" * 32, "b" * 32, "c" * 32          # member ids
S = "6d0000a1-0000-4000-8000-0000000000a1"      # a local session, a spawner
T = "6d0000a2-0000-4000-8000-0000000000a2"      # a local session, the seat
U = "6d0000a3-0000-4000-8000-0000000000a3"      # a third local session
M = "12345678-0000-4000-8000-0000000000b1"      # the Mac's session, the spawner of a seat here
MAC = "mac"
# origin/main before S1: an older sminos on the same machine, by its whole id (a shallow CI clone fetches it so)
BEFORE = "00b07ca832f2305464933efdcd01712e62be04a6"


def older_scripts():
    """The scripts directory of the sminos before S1, extracted once (as test_channels_say.extracted does; that
    module is not imported here, since importing its neighbours re-points HOME and SMINOS_HOME mid-test)."""
    if not hasattr(older_scripts, "dir"):
        top = subprocess.run(["git", "-C", HERE, "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                             check=True).stdout.strip()
        if subprocess.run(["git", "-C", top, "cat-file", "-e", BEFORE + "^{commit}"], capture_output=True).returncode:
            subprocess.run(["git", "-C", top, "fetch", "-q", "--depth=1", "origin", BEFORE], check=True)
        dest = tempfile.mkdtemp(dir=tw.BASE)
        archive = subprocess.run(["git", "-C", top, "archive", BEFORE, "sminos"], capture_output=True,
                                 check=True).stdout
        subprocess.run(["tar", "-x", "-C", dest], input=archive, check=True)
        older_scripts.dir = os.path.join(dest, "sminos", "skills", "sminos", "scripts")
    return older_scripts.dir


def next_ms():
    t = sminos.now(ms=True)
    while sminos.now(ms=True) == t:
        time.sleep(0.0002)


class Edge(tw.Machine):
    def setUp(self):
        super().setUp()
        self.cut_over()
        self.p = self.project("work", hub=True)

    # ---- the endpoint's word, as the uplink keeps it

    def capable(self, caps=("access", "reach")):
        au.keep_capabilities(list(caps))

    def audience(self, sid, owners, members=None, rev=0):
        self.assertTrue(au.keep_audience({"t": "audience", **endpoint_standin.audience_frame(sid, owners, members, rev)}))

    def private(self, sid, members):
        """The session's record made private, and the endpoint's audience for it given."""
        rec, _ = records.set_policy(sid, lambda _a, s: ("private", s))
        self.audience(sid, [A], members, rec["policyRev"])

    def seat_of(self, spawner, machine=None, sid=T, source="launch"):
        """A seat of this machine with a record naming `spawner` as a spawn writes it: a spawner of another
        machine (`machine`) as a spawn another machine asked for records it (spawn_provenance)."""
        if machine:
            by = {"alias": "boss", "short": spawner[:8], "project": "p", "project_name": "repo", "machine": machine,
                  "session": spawner}
            prov = {**sminos.spawn_provenance(None, "/x", terminal=True, spawner=by), "owners": [A]}
        else:
            prov = {**records.default_provenance("launch"), "owners": [A],
                    "origin": {"kind": "sminos-spawn", "spawnerSession": spawner}}
        if source != "launch":
            prov = {**prov, "source": source, "basis": source}
        return records.establish(sid, prov)[0]

    def joined(self, sid=T):
        return sminos.lifecycle(self.p, sid, "joined", **sminos.joined_fields(sid[:4], "derived", self.p.root))[0]

    def row(self, sid=T, org=True):
        sminos.forget_caches()
        return next(sminos.member_json(m, self.p, private=not org) for m in sminos.project_rows(self.p)
                    if m.session == sid)

    def edge(self, d):
        return (d.get("origin") or {}).get("spawnerSession"), d.get("by_machine")

    # ---- (a) and (b): a spawner on another machine

    def test_a_spawner_on_another_machine_is_published_only_once_its_audience_is_known(self):
        self.capable()
        self.seat_of(M, MAC)
        self.audience(T, [A], None, 0)

        self.assertEqual(self.edge(sminos.published_provenance(T)), (None, None),
                         "no audience of the spawner given: withheld, not the whole org's")
        first = self.joined()
        self.assertEqual(self.edge(first), (None, None), "the joined carries both null")
        self.assertEqual(self.edge(self.row()), (None, None), "and so does list --org")
        self.assertEqual(self.edge(self.row(org=False)), (M, MAC), "the person at the machine reads the record")

        self.audience(M, [B], None, 3)   # listed: the whole org
        self.assertEqual(self.edge(sminos.published_provenance(T)), (M, MAC))
        next_ms()
        again = sminos.publish_owners(self.p, T)
        self.assertEqual([self.edge(e) for e in again], [(M, MAC)], "the restatement publishes both")
        self.assertEqual(self.edge(self.row()), (M, MAC))

    def test_an_audience_that_does_not_hold_the_seat_s_keeps_both_null(self):
        self.capable()
        self.seat_of(M, MAC)
        self.audience(T, [A], None, 0)
        self.audience(M, [B], [B], 2)   # private, the seat being listed
        self.assertEqual(self.edge(sminos.published_provenance(T)), (None, None))
        self.joined()
        self.assertEqual(self.edge(self.row()), (None, None))

    def test_a_private_seat_within_the_spawner_s_audience_names_it(self):
        self.capable()
        self.seat_of(M, MAC)
        self.private(T, [A, B])
        self.assertEqual(self.edge(sminos.published_provenance(T)), (None, None), "the spawner's audience unknown")
        self.audience(M, [B], [A, B, C], 1)
        self.assertEqual(self.edge(sminos.published_provenance(T)), (M, MAC))

    def test_the_member_frame_carries_the_spawner_only_as_published(self):
        """The endpoint signs the member's origin into the event's attestation, and takes a spawner whose audience
        it does not know as the whole org's: so sminos sends it null while it is unknown here."""
        self.capable()
        rec = self.seat_of(M, MAC)
        self.audience(T, [A], None, 0)
        m = sminos.Member(session=T, short=T[:8], alias="w", name_source="seat", machine="testhost", local=True,
                          state="idle", state_age=None, charge="", charge_source="", status="", by="", worktree="",
                          seat=None, record=rec)
        frame = uplink.member_frame(self.p.id, m, visibility=True)
        self.assertEqual(frame["origin"], {"kind": "sminos-spawn", "spawnerSession": None})
        self.assertNotIn("by_machine", frame, "the endpoint's frame takes no machine")
        self.audience(M, [B], None, 3)
        self.assertEqual(uplink.member_frame(self.p.id, m, visibility=True)["origin"],
                         {"kind": "sminos-spawn", "spawnerSession": M})

    def test_a_kept_member_frame_follows_the_endpoint_s_word_with_its_record_unchanged(self):
        """The uplink keeps a member's frame until its record moves; the spawner's audience arrives with no change
        to the record, and the frame it publishes next names the spawner."""
        self.capable()
        self.session(self.p, T, name="w")
        self.seat_of(M, MAC)
        self.audience(T, [A], None, 0)
        link = self.link()
        link.serves_channels = False
        sminos.forget_caches()
        row = next(m for m in sminos.view_of(self.p).members if m.session == T)
        self.assertIsNone(link.fresh_frame(self.p.id, row)["origin"]["spawnerSession"])
        self.audience(M, [B], None, 3)
        self.assertEqual(link.fresh_frame(self.p.id, row)["origin"]["spawnerSession"], M)

    def test_another_machine_s_seat_reads_as_its_joined_published_it(self):
        """A row of another machine takes its spawner and its machine from the joined that machine published."""
        seat = "77777777-0000-4000-8000-0000000000c1"
        for seq, (spawner, machine) in enumerate(((None, None), (M, "testhost")), 1):
            e = {"ts": "2026-12-04T01:00:0%d.000Z" % seq, "writer": "vm-1/" + seat, "seq": seq, "kind": "joined",
                 "session": seat, "alias": "far", "name_source": "seat", "machine": "vm-1", "cwd": "/w",
                 "worktree": "", "role": "", "seat": seat, "by": "", "session_kind": "seat",
                 "origin": {"kind": "sminos-spawn", "spawnerSession": spawner}, "by_machine": machine,
                 "verified": {"signer": {"kind": "machine", "ref": "ref-v", "name": "vm-1", "keyId": "k"}}}
            self.assertEqual(hublog.append_verbatim(self.p, e), "appended")
            self.assertEqual(self.edge(self.row(seat)), (spawner, machine))


    # ---- the review's findings

    def test_an_older_sminos_on_the_machine_publishes_no_remote_spawner(self):
        """The record keeps another machine's spawner where a copy before S1 does not look: its member frame and
        its joined, which take an unknown remote audience as the whole org's, name no spawner."""
        self.capable()
        rec = self.seat_of(M, MAC)
        self.assertNotIn("spawnerSession", rec["origin"], "the origin an older copy reads names none")
        self.audience(T, [A], None, 0)
        code = ("import json, sys; sys.path.insert(0, sys.argv[1]); import sminos, sminos_uplink as u\n"
                "rec = sminos.session_record(sys.argv[2])\n"
                "m = sminos.Member(session=sys.argv[2], short='x', alias='w', name_source='seat', machine='testhost',"
                " local=True, state='idle', state_age=None, charge='', charge_source='', status='', by='',"
                " worktree='', seat=None, record=rec)\n"
                "print(json.dumps([sminos.published_provenance(sys.argv[2]), u.member_frame('p', m, visibility=True)]))")
        got = subprocess.run([sys.executable, "-B", "-c", code, older_scripts(), T], capture_output=True, text=True,
                             timeout=60, env=dict(os.environ))
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertNotIn(M, got.stdout)
        self.assertEqual(self.edge(sminos.published_provenance(T)), (None, None), "this copy withholds it too")
        self.audience(M, [B], None, 3)
        self.assertEqual(self.edge(sminos.published_provenance(T)), (M, MAC), "and names it once it is known")

    def test_a_withdrawal_newer_than_the_kept_audience_makes_it_unknown(self):
        self.capable()
        self.seat_of(M, MAC)
        self.audience(T, [A], None, 0)
        self.audience(M, [B], None, 1)
        self.assertEqual(self.edge(sminos.published_provenance(T)), (M, MAC))
        writer = "%s/%s~%s" % (MAC, M, sminos.audience_digest([A]))
        hl = hublog.HubLog(self.p, {"key": None, "machine": "testhost"})
        self.assertEqual(hl.take([{"event": {
            "ts": "2026-12-04T01:00:00.000Z", "writer": writer, "seq": 1, "kind": "unlisted", "session": M,
            "policyRev": 2, "audience": [A]},
            "signer": {"kind": "machine", "ref": "ref-m", "name": MAC, "keyId": "k"}}]), (1, []),
            "the notice as the endpoint hands it down, verified")
        sminos.forget_caches()
        self.assertEqual(self.edge(sminos.published_provenance(T)), (None, None),
                         "the listed audience at 1 is older than the withdrawal at 2")
        self.audience(M, [B], None, 2)
        self.assertEqual(self.edge(sminos.published_provenance(T)), (M, MAC), "an audience as recent confirms it")

    def withdrawal(self, rev=2, seq=1):
        """Another machine's spawner M's own `unlisted` notice at `rev`, as the log holds it once verified."""
        return {"ts": "2026-12-04T01:00:00.000Z", "writer": "%s/%s~%s" % (MAC, M, sminos.audience_digest([A])),
                "seq": seq, "kind": "unlisted", "session": M, "policyRev": rev, "audience": [A],
                "verified": {"signer": {"kind": "machine", "ref": "ref-m", "name": MAC, "keyId": "k"}}}

    def test_a_withdrawal_in_the_log_that_no_copy_of_this_version_took_still_counts(self):
        """An older daemon took the notice, or this one stopped between appending it and anything after: the log
        holds it, and the kept audience older than it is not taken as known."""
        self.capable()
        self.seat_of(M, MAC)
        self.audience(T, [A], None, 0)
        self.audience(M, [B], None, 1)
        self.assertEqual(self.edge(sminos.published_provenance(T)), (M, MAC))
        self.assertEqual(hublog.append_verbatim(self.p, self.withdrawal()), "appended")
        sminos.forget_caches()
        self.assertEqual(self.edge(sminos.published_provenance(T)), (None, None))
        self.audience(M, [B], None, 2)
        self.assertEqual(self.edge(sminos.published_provenance(T)), (M, MAC))

    def test_a_joined_queued_before_a_withdrawal_goes_up_naming_no_spawner(self):
        """A `joined` appended while the spawner's audience held the session's, uploaded after a withdrawal and
        before any audience replaces the one kept: it goes up with the spawner and its machine null, the member
        frame beside it too, and the endpoint's echo of it reads the stored event."""
        self.capable()
        rec = self.seat_of(M, MAC)
        self.audience(T, [A], None, 0)
        self.audience(M, [B], None, 1)
        queued = self.joined()
        self.assertEqual(self.edge(queued), (M, MAC), "appended while the spawner was listed")
        self.assertEqual(hublog.append_verbatim(self.p, self.withdrawal()), "appended")
        sminos.forget_caches()
        hl = hublog.HubLog(self.p, {"key": None, "machine": "testhost"})
        hl.have = {}
        sent = []
        while (got := hl.next_upload()) is not None:
            sent += got[0]["events"]
            hl.took(got[1])
        up = next(e for e in sent if e["writer"] == queued["writer"] and e["seq"] == queued["seq"])
        self.assertEqual(self.edge(up), (None, None))
        self.assertEqual(up["origin"], {"kind": "sminos-spawn", "spawnerSession": None})
        m = sminos.Member(session=T, short=T[:8], alias="w", name_source="seat", machine="testhost", local=True,
                          state="idle", state_age=None, charge="", charge_source="", status="", by="", worktree="",
                          seat=None, record=rec)
        self.assertIsNone(uplink.member_frame(self.p.id, m, visibility=True)["origin"]["spawnerSession"])
        stored = next(e for e in hublog.read_events(sminos.writer_path(self.p, queued["writer"]))
                      if e["seq"] == queued["seq"])
        self.assertEqual(self.edge(stored), (M, MAC), "the log keeps what was written")
        echo = {**up, "created": "2026-12-04T01:00:01.000Z", "sig": "s", "attest": {}}
        self.assertTrue(hublog.same_uncoded(stored, echo, own=True), "its echo is the stored event")
        self.assertFalse(hublog.same_uncoded(stored, {**echo, "origin": {"kind": "sminos-spawn",
                                                                        "spawnerSession": S}}, own=True))

    def test_a_spawner_named_with_no_machine_and_no_record_here_is_named_to_no_one(self):
        """An older copy's continuation of another machine's joined records its spawner bare, its machine dropped:
        a spawner with no machine is this machine's only with a record of it here."""
        self.capable()
        self.seat_of(M)   # bare, as from_joined before S1 wrote it; M has no record here
        self.audience(T, [A], None, 0)
        self.assertEqual(self.edge(sminos.published_provenance(T)), (None, None))
        records.establish(M, {**records.default_provenance("launch"), "owners": [A]})
        self.assertEqual(self.edge(sminos.published_provenance(T)), (M, None), "one of this machine's is named")

    def test_an_older_publisher_beside_this_one_grows_the_log_by_one_joined_at_most(self):
        """An older copy (a session's hook or CLI started before the update) reconciles beside this one: it reads
        no remoteSpawner and restates the joined without the spawner. This copy takes that statement as current
        rather than restating over it, so the two never alternate: the remote edge waits for the record's next
        change."""
        self.capable()
        self.seat_of(M, MAC)
        self.audience(T, [A], None, 0)
        self.audience(M, [B], None, 1)
        self.joined()
        code = ("import json, sys; sys.path.insert(0, sys.argv[1]); import sminos\n"
                "print(len(sminos.publish_owners(sminos.known_project(sys.argv[3]), sys.argv[2])))")

        def joins():
            sminos.forget_caches()
            return sum(1 for e in sminos.log_read(self.p) if e["kind"] == "joined" and e.get("session") == T)
        counts = []
        for _ in range(3):
            sminos.forget_caches()
            sminos.publish_owners(self.p, T)
            got = subprocess.run([sys.executable, "-B", "-c", code, older_scripts(), T, self.p.id],
                                 capture_output=True, text=True, timeout=60, env=dict(os.environ))
            self.assertEqual(got.returncode, 0, got.stderr)
            counts.append(joins())
        self.assertLessEqual(counts[-1] - 1, 1, counts)
        self.assertEqual(counts[1], counts[-1], "no joined once each has read the other's: %s" % counts)

    def test_a_local_row_whose_record_is_not_final_names_no_spawner_under_org(self):
        self.capable()
        records.establish(S, {**records.default_provenance("launch"), "owners": [A]})
        self.audience(S, [A], None, 0)
        self.seat_of(S, source="default")   # provisional: its joined publishes nothing of it
        self.audience(T, [A], None, 0)
        self.joined()
        self.assertEqual(self.edge(self.row()), (None, None))
        self.assertEqual(self.edge(self.row(org=False)), (S, None), "without --org the record's value")

    def test_a_continuation_whose_spawner_is_this_machines_takes_the_local_path(self):
        here = sminos.host_name()
        joined = {"owners": [A], "origin": {"kind": "sminos-spawn", "spawnerSession": S}, "by_machine": here,
                  "machine": "vm-1", "writer": "vm-1/" + T}
        prov = records.from_joined(joined, [T])
        self.assertEqual(prov["origin"], {"kind": "sminos-spawn", "spawnerSession": S})
        self.assertNotIn("remoteSpawner", prov, "a spawner of this machine is no remote one")
        records.establish(U, {**prov, "source": "lineage"})
        self.capable()
        records.establish(S, {**records.default_provenance("launch"), "owners": [A]})
        self.audience(U, [A], None, 0)
        self.assertEqual(self.edge(sminos.published_provenance(U)), (S, None),
                         "its record's policy decides (listed), with no word of the endpoint needed, and no machine")
        self.private(S, [A])
        self.assertEqual(self.edge(sminos.published_provenance(U)), (None, None), "private, the seat listed")

    # ---- (b): a local row under --org

    def test_a_local_row_under_org_reads_null_once_its_spawner_is_private_and_the_id_once_they_agree(self):
        self.capable()
        records.establish(S, {**records.default_provenance("launch"), "owners": [A]})
        self.audience(S, [A], None, 0)
        self.seat_of(S)
        self.audience(T, [A], None, 0)
        self.joined()
        self.assertEqual(self.edge(self.row()), (S, None), "a spawner on its own machine: no by_machine")

        self.private(S, [A])   # made private after the spawn
        self.assertEqual(self.edge(self.row()), (None, None))
        self.assertEqual(self.edge(self.row(org=False)), (S, None), "without --org the record's value")
        self.private(T, [A])
        self.assertEqual(self.edge(self.row()), (S, None), "within the spawner's audience again")

    def test_list_org_json_is_the_published_edge(self):
        """The command itself, as MAWS runs it."""
        self.capable()
        records.establish(S, {**records.default_provenance("launch"), "owners": [A]})
        self.private(S, [A])
        self.seat_of(S)
        self.audience(T, [A], None, 0)
        self.joined()
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_SESSION_ID"}

        def listed(*flags):
            got = subprocess.run([sys.executable, "-B", str(SCRIPTS / "sminos.py"), "list", "--json", *flags],
                                 cwd=self.p.root, env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(got.returncode, 0, got.stderr)
            return next(r for r in json.loads(got.stdout) if r["session"] == T)
        self.assertEqual(self.edge(listed("--org")), (None, None))
        self.assertEqual(self.edge(listed()), (S, None))
        self.assertEqual(self.edge(listed("--here")), (S, None))

    # ---- (c): first_joined

    def test_first_joined_is_the_thread_s_first_and_a_restatement_does_not_move_it(self):
        self.capable()
        for sid in (S, T):
            records.establish(sid, {**records.default_provenance("launch"), "owners": [A]})
        first = self.joined(S)
        next_ms()
        second = self.joined(T)
        next_ms()
        own = sminos.own_events_of(self.p, S)
        again = sminos.lifecycle(self.p, S, "joined", **sminos.joined_again(own, S))[0]
        self.assertGreater(again["ts"], second["ts"], "S's latest joined is after T's")
        rs, rt = self.row(S), self.row(T)
        self.assertEqual((rs["first_joined"], rt["first_joined"]), (first["ts"], second["ts"]))
        self.assertLess(rs["first_joined"], rt["first_joined"])

    def test_a_row_with_no_joined_has_no_first_joined(self):
        self.assertIsNone(sminos.member_json(sminos.vacant_member({
            "alias": "v", "cwd": self.p.root, "worktree": "", "now": "", "seat_id": "s1", "status": "vacant",
            "current": "", "group": "g"}), self.p)["first_joined"])


class Provenance(tw.Machine):
    """The spawner's machine travels with its session through every record that copies the origin."""

    def test_a_spawn_another_machine_asked_for_records_the_session_and_its_machine(self):
        by = {"alias": "boss", "short": M[:8], "project": "p", "project_name": "repo", "machine": MAC, "session": M}
        prov = sminos.spawn_provenance(None, "/x", terminal=True, spawner=by)
        self.assertEqual((prov["origin"], prov["remoteSpawner"]), ({"kind": "sminos-spawn"}, {"session": M, "machine": MAC}))
        self.assertEqual({k: prov[k] for k in ("owners", "principal", "source")},
                         {k: records.default_provenance("launch")[k] for k in ("owners", "principal", "source")},
                         "everything else a terminal spawn's")
        older = {k: v for k, v in by.items() if k != "session"}
        prov = sminos.spawn_provenance(None, "/x", terminal=True, spawner=older)
        self.assertEqual(prov["origin"], {"kind": "sminos-spawn"})
        self.assertNotIn("remoteSpawner", prov, "a request with no whole id records what it records today")

    def test_the_machine_is_kept_by_a_claim_a_continuation_and_a_joined(self):
        pair = {"session": M, "machine": MAC}
        prov = {**records.default_provenance("launch"), "owners": [A], "origin": {"kind": "sminos-spawn"},
                "remoteSpawner": pair}
        records.write_pending("a" * 32, prov)
        records.bind("a" * 32, T)
        self.assertEqual(records.claim("a" * 32, T)["remoteSpawner"], pair)
        self.assertEqual(records.inherited(records.read(T), [T])["remoteSpawner"], pair)
        joined = {"owners": [A], "origin": {"kind": "sminos-spawn", "spawnerSession": M}, "by_machine": MAC,
                  "machine": "vm-1", "writer": "vm-1/" + T}
        got = records.from_joined(joined, [T])
        self.assertEqual((got["origin"], got["remoteSpawner"]), ({"kind": "sminos-spawn"}, pair))
        moved = {"owners": [A], "origin": {"kind": "sminos-spawn", "spawnerSession": S}, "machine": MAC,
                 "writer": "%s/%s" % (MAC, T)}
        self.assertEqual(records.from_joined(moved, [T])["remoteSpawner"], {"session": S, "machine": MAC},
                         "a joined of another machine naming no machine: its spawner is that machine's")
        here = {**moved, "machine": sminos.host_name(), "writer": "%s/%s" % (sminos.host_name(), T)}
        self.assertNotIn("remoteSpawner", records.from_joined(here, [T]))


if __name__ == "__main__":
    unittest.main()

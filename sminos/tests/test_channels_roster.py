#!/usr/bin/env python3
"""The roster, the listing and the pool (CH1's M5:
docs/doperpowers/plans/2026-11-21-sminos-channels-ch1.md, the milestone's
"Proves"; Interfaces §5's roster and answers, §2's `channel-env`, §8's
listing and `channel show`).

- The roster: each row its thread's own row in its own project's view, two
  projects spanned, an ended row absent, a row a reader may no longer read
  (a narrowing's notice) absent, an ended thread back in it once reopened;
  read only by the listing and `channel show` (a thread in no channel reads
  none).
- `list`: a bare list from a thread prints its project's section as before,
  the `+N hidden` line under it, then a `# <name>` section for each channel
  of its set by name, stopped and gone members shown there and folded in
  the project's section; two members of one alias labelled apart;
  `--channel` with `--machine`, `--state` and words, in text and in
  `--json`; `--org` ending with a section for each channel that has a
  member and none for one whose last member left; `--json` carrying
  `channels` on a row in one and on no other.
- What became of a request (answers, answer_of): several requests for one
  target, an answer followed by a restatement, an answer left in a project
  the thread then moved from, an unrelated thread's statement naming the
  same channel and id, and a statement with the request's thread stamp
  under a writer that thread never had, neither taken; a request whose id
  another writer used first shown as not carried out; `channel show` with
  each of applied, refused and pending, an expired request not shown.
- The pool: its counts, a machine added and removed by hand, and an env
  event from a writer no longer in the roster, one whose thread id is
  another thread's and one with none under a session's writer, each
  ignored; `channel env` refused before anything is written without the
  capability, from a thread not in the channel and for a machine the org
  does not list.
- The person's pin (FV3's M1: docs/doperpowers/plans/2026-12-03-fleet-view-fv3-channel-act.md,
  §6 and §8; A2 and A6): `channel env` at a terminal writes a `channel-env`
  with no `thread` under `<machine>/human`, which `channel show`, its
  `--json` and `say --notice --pools` honour, here and from another
  machine's human writer as an import leaves it; a person's unpin after a
  member's pin and the other way round, the last by merge order holding; the
  form under an audience stream, `hub/…`, `legacy/…` or a session's writer
  honoured by no reader; refused, nothing written, on a machine whose name
  no reader would honour, while the human writer waits for its head, and
  for a rename under the writer's lock; given an id, a pin found by it
  appends nothing, after a later unpin or with the machine gone from the
  directory, and an unreadable writer file leaves it unanswered. The copy
  of sminos at b5401558b prints the pool without the person's pin and
  fails at nothing. `channel show --json`'s `pins` (the last honoured event
  of each machine, an unpin included, with its writer, seq, ts and the
  person's id) and each request's `mine` (its receipt, or its own queue;
  an imported one false), every field it gave before as it was.
- A VM in the pool (EN.G2's M2: docs/doperpowers/plans/2026-11-23-sminos-environments-en-g2.md,
  Interfaces §3): devcloud asked once, for every machine but this one, and
  not at all for a pool of one, whose text and `--json` are the merge base's
  byte for byte; a VM's line with its owner, age and cost, an adopted
  machine's, a Mac's unchanged; the owner after a handover, one no thread
  answers to, none, a creator label that is no short id, and after a
  refill across projects the thread's row the roster keeps; the lines of partial coverage (an account not listed,
  not reached in time, never used by this profile; two hosts of one name);
  and for devcloud unavailable or failed, one line, with the members, the
  requests, the counts and the exit what they were, in both renderers.

The same verbs through the launcher are test-channels.sh's.
Hermetic: test_channels_requests.Requests (test_threads.Machine, the machine
cut over to an endpoint that is never run, its kept welcome listing
`channels`); another machine's members are its writers' events in a hub
project's log, as an import leaves them.
Run: python3 -B sminos/tests/test_channels_roster.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import atexit
import contextlib
import glob
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import uuid as uuidlib
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from test_channels_requests import O, Requests  # noqa: E402
from test_channels_say import extracted  # noqa: E402
from test_channels_store import DESK, HUB, LOBBY, ROOM, SCRIPTS, sminos, threads  # noqa: E402
import sminos_audience as audience  # noqa: E402
import sminos_channels as channels  # noqa: E402

APP = "7d2b9c40-1f3e-4a6b-8c5d-9e0f1a2b3c4d"   # a hub project (version 4)


def logs(home):
    """Every log file under every project here, with its bytes: what a refusal must leave as it was."""
    out = {}
    for path in glob.glob(os.path.join(home, "projects", "*", "log", "*.jsonl")):
        with open(path, "rb") as f:
            out[path] = f.read()
    return out


class Roster(Requests):
    """Requests, with a hub project `app` beside the machine's own, and another machine's members staged in
    its log as an import leaves them."""

    def setUp(self):
        super().setUp()
        self.app_root = os.path.join(self.home, "app")
        os.makedirs(self.app_root)
        with open(os.path.join(self.app_root, ".smns"), "w") as f:
            json.dump({"project": APP, "name": "app", "hub": {"org": HUB["org"]}}, f)
        self.app = self.project_of(self.app_root)
        self.assertEqual(self.app.id, APP)

    def far(self, alias, state="idle", chans=(DESK,), machine="beta", p=None, rev=None):
        """Another machine's thread, a member of `p` (app) by its own writer's events there: (thread, session,
        writer)."""
        p = p or self.app
        sid, tid = str(uuidlib.uuid4()), str(uuidlib.uuid4())
        w = "%s/%s" % (machine, sid)
        sminos.log_append(p, w, "joined", session=sid, alias=alias, name_source="user", machine=machine, cwd="/w",
                          worktree="", role="", seat="", by="", session_kind="interactive", thread=tid,
                          **({"policyRev": rev} if rev else {}))
        if state:
            sminos.log_append(p, w, "state", session=sid, state=state, machine=machine)
        if chans is not None:
            self.state(p, w, sid, tid, list(chans))
        sminos.forget_caches()
        return tid, sid, w

    def state(self, p, w, sid, tid, chans, **more):
        """A statement under `w`, as its machine writes one."""
        e = sminos.log_append(p, w, "channels", session=sid, thread=tid, op=os.urandom(8).hex(), channels=chans,
                              **more)
        sminos.forget_caches()
        return e

    def placed(self, tid, sid, *cids):
        for cid in cids:
            self.assertEqual(channels.change(tid, cid, "add", sid).state, "applied")
        sminos.forget_caches()

    def as_session(self, sid, *argv, cwd=None):
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": sid}):
            return self.cli(*argv, cwd=cwd)

    def sessions_of(self, cid):
        sminos.forget_caches()
        return [(p.id, m.session) for p, m in channels.roster(self.chan(cid))]

    def org(self, *machines):
        sminos.write_json(os.path.join(os.environ["SMINOS_HOME"], "daemon", "org.json"), {
            "projects": [], "machines": [{"name": n} for n in machines], "at": sminos.now(ms=True)})
        sminos.forget_caches()


# ------------------------------------------------------------ the roster (§5)


class Rows(Roster):
    def test_a_row_is_the_threads_own_row_in_its_own_project_across_projects(self):
        tid, sid, _ = self.human()                       # in the machine's project
        here_t, here_s, _ = self.human(root=self.app_root)   # in app
        self.placed(tid, sid, DESK)
        self.placed(here_t, here_s, DESK, LOBBY)
        far_t, far_s, _ = self.far("faraway", state="stopped")
        self.far("gone-off", chans=(LOBBY,))
        rows = channels.rosters()
        self.assertEqual(sorted((p.id, m.session) for p, m in rows[DESK]),
                         sorted([(self.p.id, sid), (APP, here_s), (APP, far_s)]), "each row in its own project")
        self.assertEqual({m.state for p, m in rows[DESK] if m.session == far_s}, {"stopped"}, "a stopped one there")
        self.assertNotIn(ROOM, rows, "a channel no row states has no roster")
        self.assertEqual([m.alias for _, m in channels.roster(self.chan(DESK))],
                         sorted(m.alias for _, m in rows[DESK]), "by alias")
        self.assertEqual(set(self.sessions_of(LOBBY)), {(APP, here_s), (APP, self.far_sid_of("gone-off"))})

    def far_sid_of(self, alias):
        sminos.forget_caches()
        return next(m.session for m in sminos.view_of(self.app).members if m.alias == alias)

    def test_an_ended_row_is_absent_and_a_row_the_reader_may_no_longer_read_leaves(self):
        far_t, far_s, w = self.far("faraway", rev=1)
        gone_t, gone_s, gw = self.far("retiring")
        self.assertEqual({s for _, s in self.sessions_of(DESK)}, {far_s, gone_s})
        sminos.log_append(self.app, gw, "retired", session=gone_s, reason="retire", by="", thread=gone_t)
        sminos.forget_caches()
        self.assertEqual({s for _, s in self.sessions_of(DESK)}, {far_s}, "an ended thread is in no roster")
        # It went private: the hub serves the notice to the readers its change withdrew, at a policyRev past the
        # snapshot this reader holds; it is none of the project's members to this reader, nor of the roster.
        sminos.log_append(self.app, w, "unlisted", session=far_s, policyRev=2)
        sminos.forget_caches()
        self.assertEqual(self.sessions_of(DESK), [], "a thread this reader may no longer read is absent")

    def test_an_ended_thread_leaves_the_roster_and_is_back_in_it_reopened(self):
        tid, sid, proc = self.human()
        self.placed(tid, sid, DESK)
        self.assertEqual(self.sessions_of(DESK), [(self.p.id, sid)])
        self.ended_by_its_process(sid, proc)
        self.assertTrue(threads.record_ended(threads.get(tid)))
        self.assertEqual(self.sessions_of(DESK), [], "ended: out of the roster")
        self.assertEqual(threads.get(tid)["channels"], [DESK], "its record keeps the set")
        self.session(sid=sid)   # its human reopens it
        self.reconcile()
        self.assertFalse(threads.record_ended(threads.get(tid)))
        self.assertEqual(self.sessions_of(DESK), [(self.p.id, sid)], "reopened, in the channels it was in")

    def test_the_roster_is_kept_for_the_views_it_read_and_read_again_once_one_is_dropped(self):
        tid, sid, _ = self.human()
        self.placed(tid, sid, DESK)
        sminos.forget_caches()
        first = channels.rosters()
        self.assertIs(channels.rosters(), first, "the same views, the same roster")
        channels.change(tid, DESK, "remove", sid)   # a lifecycle append drops that project's view
        self.assertNotIn(DESK, channels.rosters())


# ------------------------------------------------------------ list (§8)


class Listing(Roster):
    def caller(self):
        """A live thread its human opened in app, in DESK and LOBBY (LOBBY first), and app's other rows."""
        tid, sid, _ = self.human(root=self.app_root)
        self.placed(tid, sid, LOBBY, DESK)
        self.far("stopper", state="stopped")
        self.far("ghost", state="gone", machine="gamma")
        return tid, sid

    def test_a_bare_list_prints_its_project_then_each_channel_by_name(self):
        tid, sid = self.caller()
        _, mine, _ = self.human()   # in the machine's project, in DESK
        self.placed(threads.thread_of(mine)["thread"], mine, DESK)
        code, out = self.as_session(sid, "list", cwd=self.app_root)
        self.assertEqual(code, 0, out)
        lines = out.splitlines()
        self.assertEqual(lines[0], "app", out)
        hidden = next(i for i, l in enumerate(lines) if l.startswith("+2 hidden"))
        desk, lobby = lines.index("# desk"), lines.index("# lobby")
        you = next(i for i, l in enumerate(lines) if l.startswith("you: "))
        self.assertLess(hidden, desk, "the project's +N hidden line stays directly under its rows")
        self.assertTrue(all(not l.startswith("#") for l in lines[1:hidden]))
        self.assertLess(desk, lobby, "by name, not by the order added")
        self.assertLess(lobby, you)
        project_rows = "\n".join(lines[1:hidden])
        self.assertNotIn("stopper", project_rows, "folded in the project's section")
        section = lines[desk + 1:lobby]
        self.assertEqual(len(section), 4, out)
        for alias, word in (("stopper", "stopped"), ("ghost", "gone")):
            row = next(l for l in section if alias in l)
            self.assertIn(word, row, "shown in the channel's section")
            self.assertIn("app", row.split(), "with its project's column")
        self.assertIn(sminos.host_name(), "\n".join(section))
        mine_row = next(l for l in section if mine[:8] in l)
        self.assertIn(" %s " % self.p.name, mine_row, "a row of another project, with its project")
        self.assertEqual([l for l in lines[lobby + 1:you] if l.strip()], [lines[lobby + 1]], "lobby: the caller")

    def test_a_thread_in_no_channel_reads_no_roster_and_prints_what_it_printed(self):
        tid, sid, _ = self.human(root=self.app_root)
        self.far("stopper", state="stopped", chans=())
        _, before = self.as_session(sid, "list", cwd=self.app_root)
        with mock.patch.object(channels, "rosters", side_effect=AssertionError("a roster was read")), \
                mock.patch.object(channels, "roster", side_effect=AssertionError("a roster was read")):
            code, out = self.as_session(sid, "list", cwd=self.app_root)
            self.assertEqual(code, 0, out)
            self.assertEqual(out, before)
            code, out = self.as_session(sid, "list", "--json", cwd=self.app_root)
        self.assertEqual(code, 0, out)
        self.assertTrue(all("channels" not in r for r in json.loads(out)), "no row carries the key")
        self.assertFalse([l for l in before.splitlines() if l.startswith("#")], "no section")

    def test_two_members_of_one_alias_are_labelled_apart(self):
        _, a, _ = self.far("twin")
        _, b, _ = self.far("twin", machine="gamma")
        code, out = self.cli("channel", "show", "desk")
        self.assertEqual(code, 0, out)
        self.assertIn("twin [%s]" % a[:8], out)
        self.assertIn("twin [%s]" % b[:8], out)

    def test_channel_filters_with_machine_state_and_words(self):
        tid, sid = self.caller()
        far_t, far_s, w = self.far("seeker", machine="beta")
        sminos.log_append(self.app, w, "status", session=far_s, text="hunting the needle")
        sminos.forget_caches()
        code, out = self.cli("list", "--channel", "desk")
        self.assertEqual(code, 0, out)
        self.assertEqual(out.splitlines()[0], "# desk")
        for alias in ("stopper", "ghost", "seeker", sid[:8]):
            self.assertIn(alias, out, "every row of the roster, none folded")
        self.assertNotIn("hidden", out, "nothing folded, nothing said hidden")
        code, out = self.cli("list", "--channel", "desk", "--machine", "beta")
        self.assertEqual(code, 0, out)
        self.assertIn("seeker", out)
        self.assertIn("stopper", out)
        self.assertNotIn("ghost", out)
        code, out = self.cli("list", "--channel", "desk", "--state", "gone")
        self.assertEqual(code, 0, out)
        self.assertIn("ghost", out)
        self.assertNotIn("stopper", out)
        code, out = self.cli("list", "app", "needle", "--channel", "desk")   # a first word names a project, as today
        self.assertEqual(code, 0, out)
        self.assertIn("seeker", out)
        self.assertNotIn("ghost", out)
        code, out = self.cli("list", "--channel", "desk", "--channel", "lobby")
        self.assertEqual(code, 0, out)
        self.assertLess(out.index("# desk"), out.index("# lobby"), "one section per channel named")
        code, out = self.cli("list", "--channel", "desk", "--channel", "lobby", "--json")
        self.assertEqual(code, 0, out)
        rows = json.loads(out)
        self.assertEqual(sorted(r["session"] for r in rows), sorted(set(r["session"] for r in rows)),
                         "a flat list: a row in both once")
        self.assertIn(sid, [r["session"] for r in rows])
        self.assertTrue(all(DESK in r["channels"] or LOBBY in r["channels"] for r in rows))
        code, out = self.cli("list", "--channel", "nowhere")
        self.assertEqual(code, 4, out)

    def test_org_ends_with_a_section_for_each_channel_with_a_member(self):
        tid, sid, _ = self.human(root=self.app_root)
        self.placed(tid, sid, DESK)
        code, out = self.cli("list", "--org")
        self.assertEqual(code, 0, out)
        self.assertIn("# desk", out)
        self.assertNotIn("# lobby", out, "a channel with no member has no section")
        self.assertNotIn("# room", out)
        self.assertGreater(out.index("# desk"), out.index(sid[:8]), "after today's table")
        code, out = self.cli("list", "--org", "--json")
        self.assertEqual(code, 0, out)
        self.assertEqual([r["channels"] for r in json.loads(out) if r["session"] == sid], [[DESK]])
        channels.change(tid, DESK, "remove", sid)
        code, out = self.cli("list", "--org")
        self.assertEqual(code, 0, out)
        self.assertNotIn("# desk", out, "its last member left")
        code, out = self.cli("list", "--org", "app")
        self.assertNotIn("#", out.replace(sid[:8], ""))

    def test_list_json_carries_channels_only_on_a_row_in_one(self):
        tid, sid, _ = self.human(root=self.app_root)
        _, other, _ = self.human(root=self.app_root)
        self.placed(tid, sid, DESK, LOBBY)
        code, out = self.cli("list", "--json", cwd=self.app_root)
        self.assertEqual(code, 0, out)
        rows = {r["session"]: r for r in json.loads(out)}
        self.assertEqual(rows[sid]["channels"], [DESK, LOBBY], "in the order added")
        self.assertNotIn("channels", rows[other])
        code, out = self.as_session(sid, "list", "--json", cwd=self.app_root)
        self.assertEqual(len(json.loads(out)), 2, "the sections add nothing to it")


# ------------------------------------------------------------ what became of a request (§5's answers)


class Answers(Roster):
    def test_several_requests_for_one_target_each_answered_by_its_own_statement(self):
        tid, sid, _ = self.human()
        first = self.request(DESK, "add", sid, tid)
        second = self.request(LOBBY, "add", sid, tid)
        third = self.request(DESK, "remove", sid, tid)
        self.carry(DESK)
        self.carry(LOBBY)
        sminos.forget_caches()
        got = {r["id"]: (channels.answer_of(self.chan(c), r) or {}).get("answers") for c, r in
               ((DESK, first), (LOBBY, second), (DESK, third))}
        self.assertEqual(got, {first["id"]: {"channel": DESK, "id": first["id"]},
                               second["id"]: {"channel": LOBBY, "id": second["id"]},
                               third["id"]: {"channel": DESK, "id": third["id"]}})
        self.assertEqual(len(channels.answers()[(DESK, first["id"])]), 1)

    def test_an_answer_stands_after_a_restatement_and_a_move(self):
        tid, sid, _ = self.human()
        e = self.request(DESK, "add", sid, tid)
        self.assertEqual(self.carry(DESK), {e["id"]: O("applied")})
        self.placed(tid, sid, LOBBY)    # a restatement: the statement in effect no longer answers it
        self.assertNotIn("answers", self.statements(sid)[-1])
        sminos.forget_caches()
        self.assertEqual(channels.answer_of(self.chan(DESK), e)["result"], "applied")
        code, out = self.as_session(sid, "join", "app")
        self.assertEqual(code, 0, out)
        self.reconcile(self.app)
        sminos.forget_caches()
        self.assertFalse(threads.member(self.own(sid)), "it left the project its answer lies in")
        a = channels.answer_of(self.chan(DESK), e)
        self.assertIsNotNone(a, "an answer left in a project the thread moved from")
        self.assertEqual(a["writer"], sminos.writer_id(sid))
        code, out = self.cli("channel", "show", "desk")
        self.assertRegex(out, r"add +%s#%s +by .+ +applied" % (r"\S+", sid[:8]))

    def test_neither_another_threads_statement_nor_the_stamp_under_another_writer_answers(self):
        tid, sid, _ = self.human()
        e = self.remote(DESK, "add", sid, tid)   # pending: the endpoint's word
        self.assertEqual(self.carry(DESK), {e["id"]: O("pending", "endpoint")})
        answer = {"answers": {"channel": DESK, "id": e["id"]}, "result": "applied"}
        other_t, other_s, ow = self.far("bystander", chans=())
        self.state(self.app, ow, other_s, other_t, [DESK], **answer)             # its own thread's stamp
        forger_t, forger_s, fw = self.far("forger", chans=())
        self.state(self.app, fw, forger_s, tid, [DESK], **answer)                # the target's stamp, its writer
        self.assertEqual(len(channels.answers()[(DESK, e["id"])]), 2, "both are in the index")
        self.assertIsNone(channels.answer_of(self.chan(DESK), e), "neither answers the request")
        code, out = self.cli("channel", "show", "desk", "--json")
        self.assertEqual([r["state"] for r in json.loads(out)["requests"]], ["pending"])
        self.carry(DESK, words=self.words(DESK, e, "deliver", sid))
        sminos.forget_caches()
        self.assertEqual(channels.answer_of(self.chan(DESK), e)["writer"], sminos.writer_id(sid))

    def test_a_request_under_an_id_another_writer_used_first_reads_not_carried_out(self):
        tid, sid, _, other = self.two()
        self.request(DESK, "add", sid, tid, rid="5a" * 16)
        self.request(DESK, "remove", sid, tid, writer=sminos.writer_id(other), rid="5a" * 16)
        self.carry(DESK)
        code, out = self.cli("channel", "show", "desk", "--json")
        self.assertEqual(code, 0, out)
        self.assertEqual([(r["op"], r["state"]) for r in json.loads(out)["requests"]],
                         [("add", "applied"), ("remove", "duplicate")])
        code, out = self.cli("channel", "show", "desk")
        self.assertIn("not carried out: another request in this channel used its id first", out)

    def test_show_prints_the_roster_across_projects_each_outcome_and_the_pool(self):
        tid, sid, _ = self.human()
        here_t, here_s, _ = self.human(root=self.app_root)
        self.placed(here_t, here_s, DESK)
        applied = self.request(DESK, "add", sid, tid)
        refused_t, refused_s, _ = self.human()
        refused = self.remote(DESK, "add", refused_s, refused_t)
        pending_t, pending_s, _ = self.human()
        pending = self.remote(DESK, "add", pending_s, pending_t)
        far_t, far_s, _ = self.far("faraway", chans=())
        elsewhere = self.request(DESK, "add", far_s, far_t)
        self.request(DESK, "add", pending_s, pending_t, ts="2026-11-01T00:00:00.000Z")   # expired: not shown
        self.carry(DESK, words=self.words(DESK, refused, "refuse", refused_s))
        code, out = self.cli("channel", "show", "desk")
        self.assertEqual(code, 0, out)
        lines = out.splitlines()
        self.assertEqual(lines[0], "# desk  %s" % DESK)
        self.assertEqual([l for l in lines if not l.startswith(" ")], ["# desk  %s" % DESK, "members", "requests",
                                                                        "pool"])
        members = lines[lines.index("members") + 1:lines.index("requests")]
        self.assertEqual(len(members), 2, out)
        self.assertTrue(any(self.p.name in l.split() and sid[:8] in l for l in members), out)
        self.assertTrue(any("app" in l.split() and here_s[:8] in l for l in members), out)
        requests = lines[lines.index("requests") + 1:lines.index("pool")]
        self.assertEqual(len(requests), 4, "the expired one is not shown")
        words = {r: next(l for l in requests if s[:8] in l) for r, s in
                 (("applied", sid), ("refused", refused_s), ("pending", pending_s), ("elsewhere", far_s))}
        self.assertTrue(words["applied"].endswith("applied"), (words, out))
        self.assertTrue(words["refused"].endswith("refused: its machine does not let you message it"), words)
        self.assertIn("pending on %s since %s" % (sminos.host_name(), pending["ts"][:19]), words["pending"])
        self.assertIn("pending on beta since %s" % elsewhere["ts"][:19], words["elsewhere"])
        self.assertEqual(lines[lines.index("pool") + 1:], ["  %s  2 live, 0 stopped" % sminos.host_name()])
        code, out = self.cli("channel", "show", "desk", "--json")
        self.assertEqual(code, 0, out)
        shown = json.loads(out)
        self.assertEqual((shown["id"], shown["name"]), (DESK, "desk"))
        self.assertEqual(sorted((m["project"], m["session"]) for m in shown["members"]),
                         sorted([(self.p.name, sid), ("app", here_s)]))
        self.assertEqual([(r["id"], r["state"], r["reason"], r["machine"]) for r in shown["requests"]],
                         [(applied["id"], "applied", None, None), (refused["id"], "refused", "not-reachable", None),
                          (pending["id"], "pending", None, sminos.host_name()),
                          (elsewhere["id"], "pending", None, "beta")])
        self.assertEqual(set(shown["requests"][0]), {"id", "op", "thread", "session", "target", "by", "ts", "state",
                                                     "reason", "machine", "mine"})   # `mine`: FV3's §8
        self.assertEqual(shown["pool"], [{"machine": sminos.host_name(), "live": 2, "stopped": 0, "by_hand": False}])
        code, out = self.cli("channel", "show", "room")
        self.assertEqual(code, 0, out)
        self.assertIn("members\n  (none)\nrequests\n  (none)\npool\n  (none)", out)
        code, out = self.cli("channel", "show", "app")
        self.assertEqual(code, 4, out)


# ------------------------------------------------------------ the pool and channel env (§2, §8)


class Pooled(Roster):
    """Roster, with an org directory of five machines and the pool read as tuples; no tests of its own."""

    def setUp(self):
        super().setUp()
        self.org(sminos.host_name(), "beta", "gamma", "delta", "epsilon")

    def pool(self):
        sminos.forget_caches()
        return [(r["machine"], r["live"], r["stopped"], r["by_hand"]) for r in channels.pool(self.chan(DESK))]


class Pool(Pooled):
    def test_counts_and_a_machine_added_and_removed_by_hand(self):
        tid, sid, _ = self.human(root=self.app_root)
        self.placed(tid, sid, DESK)
        self.far("one", machine="beta")
        self.far("two", state="stopped", machine="beta")
        self.far("three", state="gone", machine="gamma")
        self.far("waiter", state="waiting", machine="gamma")
        host = sminos.host_name()
        self.assertEqual(self.pool(), [("beta", 1, 1, False), ("gamma", 1, 1, False), (host, 1, 0, False)])
        code, out = self.as_session(sid, "channel", "env", "add", "desk", "delta", cwd=self.app_root)
        self.assertEqual(code, 0, out)
        [env] = [e for e in sminos.view_of(self.chan(DESK)).events if e["kind"] == "channel-env"]
        self.assertEqual({k: env[k] for k in ("op", "machine", "thread")}, {"op": "add", "machine": "delta",
                                                                           "thread": tid})
        self.assertEqual(env["writer"], sminos.own_stream(self.chan(DESK), sid)[0], "its own stream there")
        self.assertEqual(self.pool(), [("beta", 1, 1, False), ("delta", 0, 0, True), ("gamma", 1, 1, False),
                                       (host, 1, 0, False)])
        code, out = self.cli("channel", "show", "desk")
        self.assertIn("  delta  0 live, 0 stopped, added by hand", out)
        self.as_session(sid, "channel", "env", "add", "desk", "beta", cwd=self.app_root)
        self.as_session(sid, "channel", "env", "remove", "desk", "delta", cwd=self.app_root)
        self.assertEqual(self.pool(), [("beta", 1, 1, True), ("gamma", 1, 1, False), (host, 1, 0, False)])

    def test_an_env_event_whose_writer_left_names_another_thread_or_none_is_ignored(self):
        tid, sid, _ = self.human(root=self.app_root)
        self.placed(tid, sid, DESK)
        left_t, left_s, left_w = self.far("leaver", machine="beta")
        other_t, other_s, other_w = self.far("other", machine="gamma")
        c = self.chan(DESK)
        sminos.log_append(c, left_w, "channel-env", op="add", machine="delta", thread=left_t)
        sminos.forget_caches()
        self.assertIn(("delta", 0, 0, True), self.pool(), "honoured while its writer is in the roster")
        self.state(self.app, left_w, left_s, left_t, [])   # it left the channel
        self.assertNotIn("delta", [m for m, *_ in self.pool()], "its writer no longer in the roster")
        sminos.log_append(c, other_w, "channel-env", op="add", machine="epsilon", thread=tid)   # another's thread
        sminos.log_append(c, other_w, "channel-env", op="add", machine="epsilon")              # none
        sminos.log_append(c, other_w, "channel-env", op="add", machine="epsilon", thread="")
        sminos.forget_caches()
        self.assertNotIn("epsilon", [m for m, *_ in self.pool()], "each ignored")

    def test_env_is_refused_before_anything_is_written(self):
        tid, sid, _ = self.human(root=self.app_root)
        self.placed(tid, sid, DESK)
        _, outsider, _ = self.human(root=self.app_root)
        before = logs(os.environ["SMINOS_HOME"])
        cases = {
            "a machine the org does not list": (sid, ("add", "desk", "zeta"), 1, "zeta"),
            "from a thread not in the channel": (outsider, ("add", "desk", "beta"), 1, "is not in desk"),
            "an unknown channel": (sid, ("add", "nowhere", "beta"), 4, "nowhere"),
        }
        for why, (who, argv, want, words) in cases.items():
            with self.subTest(why):
                code, out = self.as_session(who, "channel", "env", *argv, cwd=self.app_root)
                self.assertEqual(code, want, out)
                self.assertIn(words, out)
                if want == 1:
                    self.assertIn("nothing was written", out)
        audience.keep_capabilities([])
        sminos.forget_caches()
        code, out = self.as_session(sid, "channel", "env", "add", "desk", "beta", cwd=self.app_root)
        self.assertEqual(code, 1, out)
        self.assertIn(channels.CAPABILITY_REFUSAL, out)
        self.assertEqual(logs(os.environ["SMINOS_HOME"]), before, "no log file changed")
        code, out = self.cli("channel", "show", "desk")
        self.assertEqual(code, 0, "show is a read: no capability is needed")


# ------------------------------------------------------------ the person's pin (FV3's M1, §6 and §8)


ID_RE = re.compile(r"[0-9a-f]{32}")


class PersonsPin(Pooled):
    """`channel env` with no session: a `channel-env` with no `thread` under this machine's human writer."""

    def envs(self, cid=DESK):
        sminos.forget_caches()
        return [e for e in sminos.log_read(self.chan(cid)) if e["kind"] == "channel-env"]

    def shown(self, cid="desk"):
        code, out = self.cli("channel", "show", cid, "--json")
        self.assertEqual(code, 0, out)
        return json.loads(out)

    def pins(self, cid="desk"):
        return [(p["machine"], p["op"], p["writer"]) for p in self.shown(cid)["pins"]]

    def person(self, op, machine, writer=None, cid=DESK, **more):
        """A person's `channel-env` (no `thread`) under `writer`, as an import leaves another machine's."""
        time.sleep(0.002)   # the merged log's order is by time
        e = sminos.log_append(self.chan(cid), writer or sminos.writer_id(), "channel-env", op=op, machine=machine,
                              **more)
        sminos.forget_caches()
        return e

    def env_in_process(self, op, machine, event_id, cid=DESK):
        """channels.env from no session with an event id, as the door (M2) calls it: (exit, what it printed)."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = channels.env(self.chan(cid), op, machine, "", event_id=event_id)
            except SystemExit as e:
                code = e.code
        sminos.forget_caches()
        return code, out.getvalue() + err.getvalue()

    def test_a_terminal_pins_a_machine_under_the_human_writer_and_every_reader_honours_it(self):
        tid, sid, _ = self.human(root=self.app_root)
        self.placed(tid, sid, DESK)
        code, out = self.cli("channel", "env", "add", "desk", "Delta", cwd=self.app_root)
        self.assertEqual((code, out.strip()), (0, "delta is in the pool of desk, added by hand"))
        [e] = self.envs()
        self.assertEqual(e["writer"], sminos.writer_id(), "this machine's plain human writer")
        self.assertNotIn("thread", e)
        self.assertEqual({k: e[k] for k in ("op", "machine")}, {"op": "add", "machine": "delta"},
                         "the machine as the org's directory lists it")
        self.assertTrue(ID_RE.fullmatch(e["id"]), e)
        host = sminos.host_name()
        self.assertEqual(self.pool(), [("delta", 0, 0, True), (host, 1, 0, False)])
        code, out = self.cli("channel", "show", "desk")
        self.assertIn("  delta  0 live, 0 stopped, added by hand", out)
        self.assertEqual([p["machine"] for p in self.shown()["pool"] if p["by_hand"]], ["delta"])
        # Another machine's person, as an import leaves its event: honoured with no roster association.
        self.person("add", "gamma", writer="beta/human", id=os.urandom(16).hex())
        self.assertIn(("gamma", 0, 0, True), self.pool())
        code, out = self.cli("channel", "show", "desk")
        self.assertIn("  gamma  0 live, 0 stopped, added by hand", out)
        # say --notice --pools: channels whose pool holds this machine by a person's pin alone, one imported from
        # another machine (this home only imported the event) and one written here.
        self.far("faraway", chans=(LOBBY, ROOM))
        self.person("add", host, writer="beta/human", cid=LOBBY, id=os.urandom(16).hex())
        self.assertFalse(channels.unsent(self.chan(ROOM)), "nothing of this machine's in room yet")
        code, out = self.cli("channel", "env", "add", "room", host, cwd=self.app_root)
        self.assertEqual(code, 0, out)
        self.assertTrue(channels.unsent(self.chan(ROOM)), "the pin keeps the log open here until it has gone up")
        code, out = self.cli("say", "--notice", "devcloud", "--pools", "idle 3d", cwd=self.app_root)
        self.assertEqual(code, 0, out)
        self.assertIn("in lobby", out)
        self.assertIn("in room", out)
        sminos.forget_caches()
        for cid in (LOBBY, ROOM):
            self.assertEqual([e["text"] for e in sminos.log_read(self.chan(cid)) if e.get("notice")], ["idle 3d"])

    def test_a_second_home_that_only_imported_the_pin_honours_it_in_every_reader(self):
        """A2 on another machine: a home with no member and no write of its own in the channel, holding the
        terminal-written pin only as an import leaves it, takes the machine it names as pinned in `channel show`,
        its `--json` and `say --notice --pools`."""
        code, out = self.cli("channel", "env", "add", "desk", "beta", cwd=self.app_root)
        self.assertEqual(code, 0, out)
        [pin] = self.envs()
        second = tempfile.mkdtemp(dir=self.home)
        with mock.patch.dict(os.environ, HOME=os.path.join(second, "h"), SMINOS_HOME=os.path.join(second, "s")):
            os.makedirs(os.path.join(os.environ["HOME"], ".claude", "sessions"))
            os.makedirs(os.environ["SMINOS_HOME"])
            sminos.forget_caches()
            self.identity("beta")   # the second home is the machine the pin names
            sminos.register_if_absent(sminos.make_project(DESK, "desk", "", "", HUB))
            audience.keep_capabilities(["channels"])
            sminos.forget_caches()
            self.assertEqual(sminos.host_name(), "beta")
            imported(self.chan(DESK), pin["writer"], **{k: v for k, v in pin.items() if k not in ("writer", "seq")})
            code, out = self.cli("channel", "show", "desk", cwd=second)
            self.assertEqual(code, 0, out)
            self.assertIn("  beta  0 live, 0 stopped, added by hand", out)
            code, out = self.cli("channel", "show", "desk", "--json", cwd=second)
            self.assertEqual(code, 0, out)
            self.assertEqual(json.loads(out)["pool"], [{"machine": "beta", "live": 0, "stopped": 0, "by_hand": True}])
            code, out = self.cli("say", "--notice", "devcloud", "--pools", "idle 3d", cwd=second)
            self.assertEqual(code, 0, out)
            self.assertIn("in desk", out)
            sminos.forget_caches()
            self.assertEqual([(e["writer"], e["text"]) for e in sminos.log_read(self.chan(DESK)) if e.get("notice")],
                             [("beta/human", "idle 3d")])
        sminos.forget_caches()

    def test_the_last_honoured_event_of_a_machine_holds_whichever_form_it_has(self):
        tid, sid, _ = self.human(root=self.app_root)
        self.placed(tid, sid, DESK)
        member = sminos.own_stream(self.chan(DESK), sid)[0]
        human = sminos.writer_id()
        self.as_session(sid, "channel", "env", "add", "desk", "delta", cwd=self.app_root)
        self.assertIn(("delta", 0, 0, True), self.pool())
        time.sleep(0.002)
        code, out = self.cli("channel", "env", "remove", "desk", "delta", cwd=self.app_root)
        self.assertEqual((code, out.strip()), (0, "delta is no longer in the pool of desk by hand"))
        self.assertNotIn("delta", [m for m, *_ in self.pool()], "a person's unpin undoes a member's pin")
        self.assertEqual(self.pins(), [("delta", "remove", human)], "one entry a machine: the unpin")
        time.sleep(0.002)
        self.as_session(sid, "channel", "env", "add", "desk", "delta", cwd=self.app_root)
        self.assertIn(("delta", 0, 0, True), self.pool(), "a member's pin after a person's unpin brings it back")
        self.assertEqual(self.pins(), [("delta", "add", member)])

    def test_the_persons_form_under_any_other_writer_is_honoured_by_no_reader(self):
        tid, sid, _ = self.human(root=self.app_root)
        self.placed(tid, sid, DESK)
        _, far_s, far_w = self.far("faraway")
        for writer in ("beta/human~" + "0" * 16, "hub/m-owner", "hub/human", "Hub/human", "legacy/human",
                       far_w, "beta/human/x", "/human", "be ta/human"):
            with self.subTest(writer=writer):
                self.person("add", "delta", writer=writer, id=os.urandom(16).hex())
                self.assertNotIn("delta", [m for m, *_ in self.pool()])
                self.assertEqual(self.shown()["pins"], [])
        self.person("add", "delta", writer="beta/human", thread=None)
        self.assertNotIn("delta", [m for m, *_ in self.pool()], "a `thread` key, null: no form of §6")

    def test_refusals_write_nothing(self):
        tid, sid, _ = self.human(root=self.app_root)
        self.placed(tid, sid, DESK)
        home, host = os.environ["SMINOS_HOME"], sminos.host_name()
        before = logs(home)
        code, out = self.cli("channel", "env", "add", "desk", "zeta", cwd=self.app_root)
        self.assertEqual(code, 1, out)
        self.assertIn("no machine zeta is listed in the org's directory: nothing was written", out)
        # A machine whose name no reader would honour a person's pin under.
        self.identity("hub")
        sminos.forget_caches()
        code, out = self.cli("channel", "env", "add", "desk", "beta", cwd=self.app_root)
        self.assertEqual(code, 1, out)
        self.assertIn(channels.ENV_UNMARKED % "hub", out)
        self.identity(host)
        sminos.forget_caches()
        # The human writer waits for its head after an enrolment: refused, nothing queued.
        plain = sminos.writer_id()
        sminos.mark_enrolled(sminos.host_name(), "2026-11-10T00:00:00.000Z")
        sminos.keep_headed(self.chan(DESK), [plain])
        sminos.forget_caches()
        self.assertTrue(sminos.waits_for_head(self.chan(DESK), plain))
        code, out = self.cli("channel", "env", "add", "desk", "beta", cwd=self.app_root)
        self.assertEqual(code, 1, out)
        self.assertIn(channels.ENV_WAITS % "desk", out)
        self.assertEqual(glob.glob(os.path.join(self.chan(DESK).home, sminos.QUEUED, "*.jsonl")), [], "nor queued")
        self.assertEqual(logs(home), before, "no log file changed")

    def rename(self):
        rl10 = sminos.sibling_module("sminos_rl10")
        with open(rl10.identity_path()) as f:
            ident = json.load(f)
        ident["name"] = "renamed-host"
        sminos.write_json(rl10.identity_path(), ident, mode=0o600)

    def test_a_refusal_after_the_checks_writes_nothing_on_a_first_pin(self):
        """Fix round 1: a rename, or a head wait, that begins after env read the machine's name and before the
        writer's locks are taken refuses the first pin this machine writes into the channel with no writer file
        left behind (the human writer has none here before it)."""
        tid, sid, _ = self.human(root=self.app_root)
        self.placed(tid, sid, DESK)
        host, plain = sminos.host_name(), sminos.writer_id()
        path = sminos.store_path(self.chan(DESK), "log", plain)
        real_locks = sminos.writer_locks

        def renamed_first(path, *a, **kw):
            self.rename()
            return real_locks(path, *a, **kw)

        def waits_first(path, *a, **kw):
            sminos.mark_enrolled(host, "2026-11-10T00:00:00.000Z")
            sminos.keep_headed(self.chan(DESK), [plain])
            return real_locks(path, *a, **kw)
        for why, meanwhile, words in (("a rename", renamed_first, channels.ENV_RENAMED % (host, "renamed-host")),
                                      ("a head wait", waits_first, channels.ENV_WAITS % "desk")):
            with self.subTest(why):
                self.assertFalse(os.path.exists(path), "no writer file of the human writer yet")
                before = logs(os.environ["SMINOS_HOME"])
                with mock.patch.object(sminos, "writer_locks", meanwhile):
                    code, out = self.cli("channel", "env", "add", "desk", "beta", cwd=self.app_root)
                self.assertEqual(code, 1, out)
                self.assertIn(words, out)
                self.assertFalse(os.path.exists(path), "no empty writer file left")
                self.assertEqual(logs(os.environ["SMINOS_HOME"]), before)
                self.assertEqual(glob.glob(os.path.join(self.chan(DESK).home, sminos.QUEUED, "*.jsonl")), [])
                self.identity(host)   # the rename undone; the head wait is the last case
                sminos.forget_caches()

    def test_a_rename_inside_the_append_writes_nothing_on_a_first_pin(self):
        """The guard under the writer's lock reads the name once more: a rename there refuses, and the writer
        file the append opened for it is taken away again."""
        tid, sid, _ = self.human(root=self.app_root)
        self.placed(tid, sid, DESK)
        host, real = sminos.host_name(), sminos._append
        path = sminos.store_path(self.chan(DESK), "log", sminos.writer_id())

        def append(project, writer, events, **kw):
            self.rename()
            return real(project, writer, events, **kw)
        before = logs(os.environ["SMINOS_HOME"])
        with mock.patch.object(sminos, "_append", append):
            code, out = self.cli("channel", "env", "add", "desk", "beta", cwd=self.app_root)
        self.assertEqual(code, 1, out)
        self.assertIn(channels.ENV_RENAMED % (host, "renamed-host"), out)
        self.assertFalse(os.path.exists(path), "no empty writer file left")
        self.assertEqual(logs(os.environ["SMINOS_HOME"]), before)

    def test_a_keyed_append_that_fails_raises_and_a_terminals_is_refused(self):
        """Fix round 1: with an id (the door's call) a failed write is no proof that nothing reached the log, so
        it raises and the door keeps no verdict; from a terminal it is refused in words, as before."""
        tid, sid, _ = self.human(root=self.app_root)
        self.placed(tid, sid, DESK)

        def broken(*a, **kw):
            raise OSError(5, "Input/output error")
        with mock.patch.object(sminos, "_append", broken):
            with self.assertRaises(OSError):
                self.env_in_process("add", "beta", os.urandom(16).hex())
            code, out = self.cli("channel", "env", "add", "desk", "beta", cwd=self.app_root)
        self.assertEqual(code, 1, out)
        self.assertIn("the pool of desk was not changed: [Errno 5] Input/output error: nothing was written", out)

    def test_a_writer_path_that_cannot_be_made_is_refused_from_a_terminal_and_raised_when_keyed(self):
        """Fix round 2: resolving the writer's file (its directory, the registration) is inside the append's
        failure handling: a terminal's call is refused in words, the door's raises."""
        tid, sid, _ = self.human(root=self.app_root)
        self.placed(tid, sid, DESK)

        def broken(*a, **kw):
            raise OSError(28, "No space left on device")
        with mock.patch.object(sminos, "store_path", broken):
            with self.assertRaises(OSError):
                self.env_in_process("add", "beta", os.urandom(16).hex())
            code, out = self.cli("channel", "env", "add", "desk", "beta", cwd=self.app_root)
        self.assertEqual(code, 1, out)
        self.assertIn("the pool of desk was not changed: [Errno 28] No space left on device: nothing was written", out)

    def test_given_an_id_a_pin_found_by_it_is_said_again_and_nothing_appended(self):
        """K9 for the pin (M2's door passes the id): the log is looked through for a person's event of that id
        before any other check; found, nothing is appended, whatever holds now."""
        tid, sid, _ = self.human(root=self.app_root)
        self.placed(tid, sid, DESK)
        key = os.urandom(16).hex()
        code, out = self.env_in_process("add", "delta", key)
        self.assertEqual((code, out.strip()), (0, "delta is in the pool of desk, added by hand"))
        [e] = self.envs()
        self.assertEqual(e["id"], key)
        self.person("remove", "delta", id=os.urandom(16).hex())   # someone's later unpin
        self.org(sminos.host_name(), "beta")                     # and delta gone from the directory
        before = logs(os.environ["SMINOS_HOME"])
        code, out = self.env_in_process("add", "delta", key)
        self.assertEqual((code, out.strip()), (0, "delta is in the pool of desk, added by hand"), "as it said")
        self.assertEqual(logs(os.environ["SMINOS_HOME"]), before, "nothing appended")
        self.assertNotIn("delta", [m for m, *_ in self.pool()], "the later unpin stays in force")
        code, out = self.env_in_process("add", "delta", os.urandom(16).hex())
        self.assertEqual(code, 1, "a new id finds nothing and goes on to the checks")
        self.assertIn("no machine delta is listed", out)

    def unreadable(self, writer):
        """The writer's file of the channel's log with its mode cleared, restored after the test."""
        path = sminos.writer_path(self.chan(DESK), writer)
        os.chmod(path, 0)
        self.addCleanup(os.chmod, path, 0o600)
        return path

    def test_given_an_id_a_miss_with_a_file_that_cannot_be_read_answers_nothing(self):
        """K10: the id may be in the file that cannot be read, so a miss is no answer. The store's file cache is
        warm (read before the mode was cleared, and forget_caches keeps it), as in a process that showed the
        channel first: the lookup reads the disk, never that cache."""
        tid, sid, _ = self.human(root=self.app_root)
        self.placed(tid, sid, DESK)
        self.person("add", "gamma", writer="beta/human", id=os.urandom(16).hex())
        self.assertIn(("gamma", 0, 0, True), self.pool(), "the cache now holds beta/human's file")
        path = self.unreadable("beta/human")
        sminos.forget_caches()
        self.assertIn(path, sminos._LOG_FILES, "still held: a chmod moves no key the cache is read by")
        with self.assertRaises(sminos.PositionsUnread):
            self.env_in_process("add", "delta", os.urandom(16).hex())
        os.chmod(path, 0o600)
        self.assertEqual([e["machine"] for e in self.envs()], ["gamma"], "nothing appended")

    def test_given_an_id_a_match_is_found_beside_a_file_that_cannot_be_read(self):
        """K9: a pin found by its id is the answer, whatever else of the log could not be read."""
        tid, sid, _ = self.human(root=self.app_root)
        self.placed(tid, sid, DESK)
        key = os.urandom(16).hex()
        self.assertEqual(self.env_in_process("add", "delta", key)[0], 0)
        self.person("add", "gamma", writer="beta/human", id=os.urandom(16).hex())
        before = logs(os.environ["SMINOS_HOME"])   # taken while every file still reads
        path = self.unreadable("beta/human")
        code, out = self.env_in_process("add", "delta", key)
        os.chmod(path, 0o600)
        self.assertEqual((code, out.strip()), (0, "delta is in the pool of desk, added by hand"))
        self.assertEqual(logs(os.environ["SMINOS_HOME"]), before, "nothing appended")

    def test_given_an_id_a_dangling_symlink_in_the_log_is_no_absence(self):
        """Fix round 2: a writer file listed in the log that opens with FileNotFoundError because it is a symlink
        to nothing is still there (_gone's lstat): a miss beside it answers nothing; a match still wins."""
        tid, sid, _ = self.human(root=self.app_root)
        self.placed(tid, sid, DESK)
        key = os.urandom(16).hex()
        self.assertEqual(self.env_in_process("add", "delta", key)[0], 0)
        before = logs(os.environ["SMINOS_HOME"])   # taken before the link, which the helper cannot open
        link = os.path.join(self.chan(DESK).home, "log", "gamma.human.jsonl")
        os.symlink(os.path.join(self.home, "nowhere.jsonl"), link)
        with self.assertRaises(sminos.PositionsUnread):
            self.env_in_process("add", "delta", os.urandom(16).hex())
        code, out = self.env_in_process("add", "delta", key)
        self.assertEqual((code, out.strip()), (0, "delta is in the pool of desk, added by hand"), "a match wins")
        os.unlink(link)
        self.assertEqual(logs(os.environ["SMINOS_HOME"]), before, "nothing appended")

    def test_show_json_says_each_pin_s_event_and_each_request_s_mine(self):
        tid, sid, _ = self.human(root=self.app_root)
        self.placed(tid, sid, DESK)
        member = sminos.own_stream(self.chan(DESK), sid)[0]
        self.as_session(sid, "channel", "env", "add", "desk", "beta", cwd=self.app_root)   # a member's pin
        time.sleep(0.002)
        self.cli("channel", "env", "add", "desk", "Delta", cwd=self.app_root)             # a person's pin
        time.sleep(0.002)
        self.as_session(sid, "channel", "env", "add", "desk", "gamma", cwd=self.app_root)
        time.sleep(0.002)
        self.cli("channel", "env", "remove", "desk", "gamma", cwd=self.app_root)          # a person's unpin
        events = {(e["machine"], e["op"]): e for e in self.envs()}
        mine = self.request(DESK, "add", sid, tid)
        other_t, other_s, _ = self.far("faraway")
        imported = self.remote(DESK, "add", other_s, other_t)
        # One queued behind the human writer's head: this machine's, with no position yet.
        sminos.mark_enrolled(sminos.host_name(), "2026-11-10T00:00:00.000Z")
        sminos.keep_headed(self.chan(DESK), [sminos.writer_id()])
        sminos.forget_caches()
        queued = sminos.log_append(self.chan(DESK), sminos.writer_id(), "channel-request", op="add", session=other_s,
                                   thread=other_t, id=os.urandom(16).hex())
        self.assertIsNone(queued["seq"])
        shown = self.shown()

        def pin(machine, op, with_id):
            e = events[(machine, op)]
            return {"machine": machine, "op": op, "writer": e["writer"], "seq": e["seq"], "ts": e["ts"],
                    **({"id": e["id"]} if with_id else {})}
        self.assertEqual(shown["pins"], [pin("beta", "add", False), pin("delta", "add", True),
                                         pin("gamma", "remove", True)])
        self.assertEqual(shown["pins"][0]["writer"], member)
        self.assertEqual(sorted(p["machine"] for p in shown["pool"] if p["by_hand"]), ["beta", "delta"],
                         "by_hand is true exactly where the pin's op is add")
        self.assertEqual({r["id"]: r["mine"] for r in shown["requests"]},
                         {mine["id"]: True, imported["id"]: False, queued["id"]: True})
        self.assertNotIn("lead_event", shown, "no lead event in the log")

    def test_an_imported_request_under_this_machines_writer_name_is_not_mine(self):
        """`mine` is appended_here's (its receipt), never the writer's name: an event under this machine's name
        that came back from the hub after the name was reused has no receipt."""
        tid, sid, _ = self.human(root=self.app_root)
        self.placed(tid, sid, DESK)
        w = sminos.writer_id()
        imported(self.chan(DESK), w, ts=sminos.now(ms=True), kind="channel-request", op="add", session=sid,
                 thread=tid, id=os.urandom(16).hex())
        self.assertEqual([r["mine"] for r in self.shown()["requests"]], [False])


BEFORE_FV3 = "b5401558b690b3aea664ef3df44a0dfa9e08f84b"   # the composite's pin when FV3 was written (sminos 1.77.1)


class OlderCopy(Roster):
    """A2's second half: the copy of sminos at BEFORE_FV3 over a store holding a person's pin skips it."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(dir=BASE_DIR)
        cls.base = extracted(BEFORE_FV3, cls.tmp)

    def older(self, *argv):
        done = subprocess.run([self.base, *argv], cwd=self.app_root, capture_output=True, text=True, timeout=120,
                              env={k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_SESSION_ID"})
        return done.returncode, done.stdout, done.stderr

    def test_the_older_copy_prints_the_pool_without_the_persons_pin_and_fails_at_nothing(self):
        self.org(sminos.host_name(), "beta", "delta")
        self.far("faraway", chans=(DESK, LOBBY))
        code, out = self.cli("channel", "env", "add", "desk", "delta", cwd=self.app_root)
        self.assertEqual(code, 0, out)
        code, out = self.cli("channel", "env", "add", "lobby", sminos.host_name(), cwd=self.app_root)
        self.assertEqual(code, 0, out)
        code, out, err = self.older("channel", "show", "desk")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("  beta  1 live, 0 stopped", out)
        self.assertNotIn("delta", out)
        code, out, err = self.older("channel", "show", "desk", "--json")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual([p["machine"] for p in json.loads(out)["pool"]], ["beta"])
        code, out, err = self.older("say", "--notice", "devcloud", "--pools", "idle 3d")
        self.assertEqual((code, out.strip()), (0, channels.POOLS_NONE), err)
        code, out = self.cli("channel", "show", "desk")
        self.assertIn("  delta  0 live, 0 stopped, added by hand", out, "this copy honours it")


# ------------------------------------------------------------ fix round 1


WEB = "7d2b9c41-1f3e-4a6b-8c5d-9e0f1a2b3c4d"   # a second hub project


class TwoHubs(Roster):
    """Roster, with a second hub project `web` and an org directory listing this machine, beta and gamma."""

    def setUp(self):
        super().setUp()
        sminos.register_if_absent(sminos.make_project(WEB, "web", "", "", HUB))
        sminos.forget_caches()
        self.web = sminos.known_project(WEB)
        self.org(sminos.host_name(), "beta", "gamma")


class Round1(TwoHubs):
    def test_env_refused_with_a_reconciliation_due_writes_nothing(self):
        tid, sid, _ = self.human(root=self.app_root)
        self.placed(tid, sid, DESK)
        _, outsider, _ = self.human(root=self.app_root)
        # The record holds LOBBY too, which its log does not state yet: the next reconciliation restates it.
        self.raw(tid, lambda r: (r.update(channels=[DESK, LOBBY]), r["began"].update({LOBBY: {}})))
        before = logs(os.environ["SMINOS_HOME"])
        for who, argv, words in ((sid, ("add", "desk", "zeta"), "zeta"),
                                 (sid, ("add", "lobby", "beta"), "is not in lobby"),
                                 (outsider, ("add", "desk", "beta"), "is not in desk")):
            with self.subTest(argv=argv):
                code, out = self.as_session(who, "channel", "env", *argv, cwd=self.app_root)
                self.assertEqual(code, 1, out)
                self.assertIn(words, out)
                self.assertEqual(logs(os.environ["SMINOS_HOME"]), before, "nothing was written, nor reconciled")
        self.reconcile(self.app)
        self.assertEqual(self.statements(sid, self.app)[-1]["channels"], [DESK, LOBBY], "a restatement was due")

    def moved(self, retired_first):
        """Another machine's thread in DESK moves from app to web; the move's two halves are imported in either
        order (the destination's `joined` and statement ahead of the source's older `retired`, or after it)."""
        tid, sid, w = self.far("mover")
        sminos.forget_caches()
        time.sleep(0.005)
        retired_at = sminos.now(ms=True)
        time.sleep(0.005)

        def retire():
            # As an import leaves it (log_append's own `project` is the log's): the writer's next seq, its own ts.
            path = sminos.writer_path(self.app, w)
            with open(path) as f:
                seq = max(json.loads(line)["seq"] for line in f if line.strip()) + 1
            with open(path, "a") as f:
                f.write(json.dumps({"ts": retired_at, "writer": w, "seq": seq, "kind": "retired", "session": sid,
                                    "reason": "moved", "project": WEB, "by": ""}) + "\n")
            sminos.forget_caches()

        def join():
            sminos.log_append(self.web, w, "joined", session=sid, alias="mover", name_source="user", machine="beta",
                              cwd="/w", worktree="", role="", seat="", by="join", session_kind="interactive",
                              thread=tid)
            sminos.log_append(self.web, w, "state", session=sid, state="idle", machine="beta")
            self.state(self.web, w, sid, tid, [DESK])
        seen = []
        for step in ((retire, join) if retired_first else (join, retire)):
            step()
            seen.append(self.sessions_of(DESK))
            code, out = self.cli("list", "--channel", "desk", "--json")
            self.assertEqual(code, 0, out)
            ids = [r["session"] for r in json.loads(out)]
            self.assertEqual(len(ids), len(set(ids)), "one row a session: %s" % ids)
            code, out = self.cli("channel", "show", "desk", "--json")
            shown = json.loads(out)
            self.assertEqual(len(shown["members"]), len(seen[-1]))
            self.assertEqual(sum(e["live"] for e in shown["pool"]), len(seen[-1]), "counted once in the pool")
        return sid, seen

    def test_a_move_seen_across_two_logs_is_one_row_the_destination_imported_first(self):
        sid, seen = self.moved(retired_first=False)
        self.assertEqual(seen, [[(WEB, sid)], [(WEB, sid)]], "the newest membership in effect decides")

    def test_a_move_seen_across_two_logs_is_one_row_the_source_imported_first(self):
        sid, seen = self.moved(retired_first=True)
        self.assertEqual(seen, [[], [(WEB, sid)]])

    def test_a_malformed_refusal_answers_nothing(self):
        tid, sid, _ = self.human()
        e = self.remote(DESK, "add", sid, tid)   # pending: the endpoint's word
        self.carry(DESK)
        w = sminos.writer_id(sid)
        for reason in (["not-reachable"], None, "elsewhere"):
            more = {} if reason is None else {"reason": reason}
            sminos.log_append(self.p, w, "channels", session=sid, thread=tid, op=os.urandom(8).hex(), channels=[],
                              answers={"channel": DESK, "id": e["id"]}, result="refused", **more)
        sminos.forget_caches()
        self.assertEqual(channels.answers().get((DESK, e["id"])), None, "none is indexed")
        self.assertIsNone(channels.answer_of(self.chan(DESK), e))
        code, out = self.cli("channel", "show", "desk")
        self.assertEqual(code, 0, out)
        self.assertIn("pending on %s" % sminos.host_name(), out)
        code, out = self.cli("channel", "show", "desk", "--json")
        self.assertEqual([r["state"] for r in json.loads(out)["requests"]], ["pending"])

    def test_a_pending_request_keeps_the_machine_its_ended_target_was_last_seen_on(self):
        far_t, far_s, w = self.far("faraway", chans=(), rev=1)
        self.request(DESK, "add", far_s, far_t)
        sminos.log_append(self.app, w, "retired", session=far_s, reason="retire", by="", thread=far_t)
        sminos.forget_caches()
        self.assertEqual(self.sessions_of(DESK), [])
        code, out = self.cli("channel", "show", "desk", "--json")
        shown = json.loads(out)
        self.assertEqual([(r["state"], r["machine"], r["target"]) for r in shown["requests"]],
                         [("pending", "beta", "faraway#%s" % far_s[:8])])
        self.assertEqual(shown["members"], [], "its ended row is in no roster")
        sminos.log_append(self.app, w, "unlisted", session=far_s, policyRev=2)   # then it went private
        sminos.forget_caches()
        code, out = self.cli("channel", "show", "desk", "--json")
        self.assertEqual([r["machine"] for r in json.loads(out)["requests"]], [None],
                         "nothing read past a narrowing of what this reader may read")

    def test_a_row_of_a_retired_machine_carries_no_channels_and_a_gone_member_does(self):
        self.far("lost", machine="gamma")
        _, ghost, _ = self.far("ghost", state="gone", machine="beta")
        sminos.write_json(os.path.join(os.environ["SMINOS_HOME"], "daemon", "org.json"), {
            "projects": [], "machines": [{"name": "beta"}, {"name": "gamma", "retired": True}],
            "at": sminos.now(ms=True)})
        sminos.forget_caches()
        code, out = self.cli("list", "--org", "--json")
        rows = {r["alias"]: r for r in json.loads(out)}
        self.assertNotIn("channels", rows["lost"], "its machine retired: in no roster, so no key")
        self.assertEqual(rows["ghost"]["channels"], [DESK], "an ordinary gone member still belongs")
        self.assertEqual(self.sessions_of(DESK), [(APP, ghost)])


# ------------------------------------------------------------ fix round 2


def imported(p, w, **e):
    """An event in writer `w`'s file of `p`'s log as an import leaves it: its writer's next seq, its own ts
    (log_append stamps now, and its own `project` is the log's)."""
    path = sminos.writer_path(p, w)
    seq = 0
    if os.path.exists(path):
        with open(path) as f:
            seq = max((json.loads(line)["seq"] for line in f if line.strip()), default=0)
    with open(path, "a") as f:
        f.write(json.dumps({"ts": e.pop("ts"), "writer": w, "seq": seq + 1, **e}) + "\n")
    sminos.forget_caches()


class Round2(TwoHubs):
    def refilled(self, source_first):
        """Another machine's spawned thread in DESK, refilled: its session in app displaced (`retired`
        `replaced`), its replacement joined in web, stamped with the same thread; the halves imported in either
        order, the displacement older by its ts."""
        tid, old, w = self.far("filler")
        new = str(uuidlib.uuid4())
        nw = "beta/" + new
        time.sleep(0.005)
        displaced_at = sminos.now(ms=True)
        time.sleep(0.005)

        def displace():
            imported(self.app, w, ts=displaced_at, kind="retired", session=old, reason="replaced", by="", thread=tid)

        def fill():
            sminos.log_append(self.web, nw, "joined", session=new, alias="filler", name_source="seat",
                              machine="beta", cwd="/w", worktree="", role="", seat="", by="fill",
                              session_kind="bg", thread=tid)
            sminos.log_append(self.web, nw, "state", session=new, state="idle", machine="beta")
            self.state(self.web, nw, new, tid, [DESK])
        seen = []
        for step in ((displace, fill) if source_first else (fill, displace)):
            step()
            seen.append(self.sessions_of(DESK))
            code, out = self.cli("channel", "show", "desk", "--json")
            self.assertEqual(code, 0, out)
            shown = json.loads(out)
            threads_shown = [m["thread"] for m in shown["members"]]
            self.assertEqual(len(threads_shown), len(set(threads_shown)), "one row a thread: %s" % threads_shown)
            self.assertEqual(sum(e["live"] for e in shown["pool"]), len(seen[-1]), "counted once in the pool")
            code, out = self.cli("list", "--channel", "desk", "--json")
            self.assertEqual(len({r["thread"] for r in json.loads(out)}), len(json.loads(out)))
        return new, seen

    def test_a_refill_across_projects_is_one_row_the_replacement_imported_first(self):
        new, seen = self.refilled(source_first=False)
        self.assertEqual(seen, [[(WEB, new)], [(WEB, new)]], "the row its newest membership points to")

    def test_a_refill_across_projects_is_one_row_the_displacement_imported_first(self):
        new, seen = self.refilled(source_first=True)
        self.assertEqual(seen, [[], [(WEB, new)]])

    def test_env_refused_when_the_joined_in_effect_names_another_thread(self):
        tid, sid, _ = self.human(root=self.app_root)
        self.placed(tid, sid, DESK)
        # The session's own events now hold a `joined` in effect stamped with another thread, and a statement of
        # DESK after it; its record still names it as its thread's current session.
        self.write_own(sid, [self.old_joined(sid, thread="t-other"),
                             {"kind": "channels", "thread": "t-other", "op": "x1", "channels": [DESK]}], p=self.app)
        self.assertEqual(threads.get(tid)["current"], sid)
        before = logs(os.environ["SMINOS_HOME"])
        code, out = self.as_session(sid, "channel", "env", "add", "desk", "beta", cwd=self.app_root)
        self.assertEqual(code, 1, out)
        self.assertIn("is not in desk", out)
        self.assertEqual(logs(os.environ["SMINOS_HOME"]), before, "nothing was written, nor reconciled")

    def test_the_ended_row_kept_is_the_latest_end_across_projects(self):
        tid = str(uuidlib.uuid4())
        order = [p.id for p in sminos.known_projects() if p.id in (APP, WEB)]
        first, second = (self.app, self.web) if order[0] == APP else (self.web, self.app)
        ends = []
        for p, machine, alias in ((first, "beta", "earlier"), (second, "gamma", "later")):
            sid = str(uuidlib.uuid4())
            w = "%s/%s" % (machine, sid)
            sminos.log_append(p, w, "joined", session=sid, alias=alias, name_source="user", machine=machine,
                              cwd="/w", worktree="", role="", seat="", by="", session_kind="interactive", thread=tid)
            time.sleep(0.005)
            sminos.log_append(p, w, "retired", session=sid, reason="retire", by="", thread=tid)
            time.sleep(0.005)
            ends.append(sid)
        sminos.forget_caches()
        self.request(DESK, "add", ends[0], tid)
        code, out = self.cli("channel", "show", "desk", "--json")
        self.assertEqual([(r["machine"], r["target"].split("#")[0]) for r in json.loads(out)["requests"]],
                         [("gamma", "later")], "the latest visible end, not the first project's")


# ------------------------------------------------------------ a VM in the pool (EN.G2's M2)


BASE_DIR = os.path.realpath(tempfile.mkdtemp(prefix="smro."))
_BASE_PID = os.getpid()   # removed at exit by the process that made it, never a forked child
atexit.register(lambda: os.getpid() == _BASE_PID and shutil.rmtree(BASE_DIR, ignore_errors=True))
MERGE_BASE = "1b5b56f977cde0d79c9b42ba9ef5d5c2d6e9ba58"   # `git merge-base origin/main HEAD` when EN.G2 was built


def vm(name, creator, created, spent=None, currency=None, account="main", provider="hetzner"):
    return {"name": name, "account": account, "provider": provider, "creator": creator, "created": created,
            "spent": spent, "currency": currency}


def box(name, creator):
    return {"name": name, "account": "adopted", "provider": None, "adopted": True, "creator": creator,
            "created": None, "spent": None, "currency": None}


class Vms(Roster):
    """A pool of four: this machine (a thread here), beta (a VM, a thread of it), box-1 (an adopted machine a
    member added by hand) and gamma (a Mac, a thread of it)."""

    def setUp(self):
        super().setUp()
        os.environ.pop("SMINOS_DEVCLOUD_TIMEOUT", None)
        self.addCleanup(os.environ.pop, "SMINOS_DEVCLOUD_TIMEOUT", None)
        self.org(sminos.host_name(), "beta", "gamma", "box-1")
        self.tid, self.sid, _ = self.human(root=self.app_root)
        self.placed(self.tid, self.sid, DESK)
        self.far_t, self.far_s, _ = self.far("faraway", machine="beta")
        self.far("macside", machine="gamma")
        code, out = self.as_session(self.sid, "channel", "env", "add", "desk", "box-1", cwd=self.app_root)
        self.assertEqual(code, 0, out)
        self.me = "%s#%s" % (channels._alias_of(self.sid), self.sid[:8])
        self.up = time.time() - (3 * 86400 + 4 * 3600 + 30)

    def answer(self, hosts=(), unknown=(), unused=(), listed=("main",)):
        self.standin(stdout=json.dumps({"hosts": list(hosts), "unknown": list(unknown), "listed": list(listed),
                                        "unused": list(unused)}))

    def standin(self, **info):
        with open(os.path.join(os.environ["HOME"], "devcloud-standin.json"), "w") as f:
            json.dump({"info": info}, f)

    def asked(self):
        try:
            with open(os.path.join(os.environ["HOME"], "devcloud-standin.calls")) as f:
                return [json.loads(line)["argv"] for line in f if line.strip()]
        except OSError:
            return []

    def show(self, *more):
        code, out = self.cli("channel", "show", "desk", *more, cwd=self.app_root)
        self.assertEqual(code, 0, out)
        return out

    def steady(self, out):
        """`channel show`'s output less what moves with the clock: a member's age (its last activity)."""
        if out.startswith("{"):
            shown = json.loads(out)
            for m in shown["members"]:
                for k in [k for k in m if k.endswith("age")]:
                    del m[k]
            return shown
        return re.sub(r"· active \S+", "· active <age>", out)

    def pool_lines(self, out):
        lines = out.splitlines()
        return lines[lines.index("pool") + 1:]

    def test_each_machine_s_line_and_its_json(self):
        self.answer([vm("beta", "@" + self.sid[:8], self.up, 12.344, "EUR"), box("Box-1", "@" + self.far_s[:8])])
        out = self.show()
        host = sminos.host_name()
        self.assertEqual(self.pool_lines(out), sorted([
            "  beta  1 live, 0 stopped  vm owned by %s, up 3d4h, 12.34 EUR so far" % self.me,
            "  box-1  0 live, 0 stopped, added by hand  adopted, owned by faraway#%s" % self.far_s[:8],
            "  gamma  1 live, 0 stopped",
            "  %s  1 live, 0 stopped" % host], key=lambda l: l.split()[0].lower()), out)
        self.assertEqual(self.asked(), [["vm", "info", "--within", "15", "--", "beta", "box-1", "gamma"]],
                         "asked once, for every machine but this one")
        shown = json.loads(self.show("--json"))
        pool = {e["machine"]: e for e in shown["pool"]}
        self.assertEqual(pool["beta"]["vm"], {
            "adopted": False, "account": "main", "provider": "hetzner",
            "owner": {"creator": "@" + self.sid[:8], "thread": self.tid, "session": self.sid,
                      "alias": channels._alias_of(self.sid)},
            "created": self.up, "spent": 12.344, "currency": "EUR"})
        self.assertEqual(pool["box-1"]["vm"]["owner"], {"creator": "@" + self.far_s[:8], "thread": self.far_t,
                                                        "session": self.far_s, "alias": "faraway"})
        self.assertEqual((pool["box-1"]["vm"]["adopted"], pool["box-1"]["vm"]["created"]), (True, None))
        self.assertNotIn("vm", pool["gamma"])
        self.assertNotIn("vm", pool[host])
        self.assertEqual(set(pool["gamma"]), {"machine", "live", "stopped", "by_hand"}, "pool's own four keys")
        self.assertEqual(shown["devcloud"], {"state": "asked", "why": "", "coverage": "whole", "unknown": [],
                                             "unused": [], "ambiguous": []})

    def test_the_owner_after_a_handover_one_no_thread_answers_to_and_none(self):
        self.answer([vm("beta", "@" + self.far_s[:8], self.up, None, None), vm("gamma", "@deadbeef", self.up, 0.47),
                     box("box-1", None)])
        lines = self.pool_lines(self.show())
        self.assertIn("  beta  1 live, 0 stopped  vm owned by faraway#%s, up 3d4h" % self.far_s[:8], lines,
                      "the thread the host was handed to; no cost where devcloud read no price")
        self.assertIn("  gamma  1 live, 0 stopped  vm owned by @deadbeef, up 3d4h, 0.47 so far", lines)
        self.assertIn("  box-1  0 live, 0 stopped, added by hand  adopted", lines)
        pool = {e["machine"]: e for e in json.loads(self.show("--json"))["pool"]}
        self.assertEqual(pool["gamma"]["vm"]["owner"], {"creator": "@deadbeef", "thread": None, "session": None,
                                                        "alias": None})
        self.assertIsNone(pool["box-1"]["vm"]["owner"])
        self.answer([vm("beta", None, time.time() + 600, 0.0, "EUR")])
        self.assertIn("  beta  1 live, 0 stopped  vm, up 0m, 0.00 EUR so far", self.pool_lines(self.show()),
                      "no owner where the host holds none; an age never below 0m")

    def test_a_creator_label_that_is_no_short_id_is_the_owner_and_the_host_keeps_its_age_and_cost(self):
        self.answer([vm("beta", "@retired-worker", self.up, 1.0, "EUR"),
                     vm("gamma", "@" + self.far_s[:8], self.up, 0.5, "EUR")])
        lines = self.pool_lines(self.show())
        self.assertIn("  beta  1 live, 0 stopped  vm owned by @retired-worker, up 3d4h, 1.00 EUR so far", lines)
        self.assertIn("  gamma  1 live, 0 stopped  vm owned by faraway#%s, up 3d4h, 0.50 EUR so far"
                      % self.far_s[:8], lines, "the other hosts keep theirs")
        pool = {e["machine"]: e for e in json.loads(self.show("--json"))["pool"]}
        self.assertEqual(pool["beta"]["vm"]["owner"], {"creator": "@retired-worker", "thread": None,
                                                       "session": None, "alias": None})

    def test_the_owner_s_thread_for_an_older_writer_whose_joined_names_a_seat_unstamped(self):
        sid, seat = str(uuidlib.uuid4()), str(uuidlib.uuid4())
        w = "beta/%s" % sid
        sminos.log_append(self.app, w, "joined", session=sid, alias="elder", name_source="user", machine="beta",
                          cwd="/w", worktree="", role="", seat=seat, by="", session_kind="interactive")
        sminos.log_append(self.app, w, "state", session=sid, state="idle", machine="beta")
        sminos.forget_caches()
        self.answer([vm("beta", "@" + sid[:8], self.up, 1.0, "EUR")])
        self.assertIn("  beta  1 live, 0 stopped  vm owned by elder#%s, up 3d4h, 1.00 EUR so far" % sid[:8],
                      self.pool_lines(self.show()))
        pool = {e["machine"]: e for e in json.loads(self.show("--json"))["pool"]}
        self.assertEqual(pool["beta"]["vm"]["owner"], {"creator": "@" + sid[:8], "thread": seat, "session": sid,
                                                       "alias": "elder"}, "the seat its joined names is its thread")

    def test_partial_coverage_one_line_for_each_cause(self):
        self.answer([vm("beta", "@" + self.sid[:8], self.up, 1.0, "EUR"), vm("GAMMA", None, self.up),
                     vm("gamma", None, self.up, account="spare")],
                    unknown=[{"account": "spare", "provider": "gce", "failed": "listing", "reason": "list failed"},
                             {"account": "lab", "provider": "gce", "failed": "account", "reason": "no copy"},
                             {"account": "slow", "provider": "hetzner", "failed": "time", "reason": "timed out"}],
                    unused=["far"])
        out = self.show()
        pool = self.pool_lines(out)
        self.assertEqual(pool[-5:], [
            "(devcloud could not list spare: a VM there shows no owner, age or cost)",
            "(devcloud could not list lab: a VM there shows no owner, age or cost)",
            "(devcloud did not reach slow in time: a VM there shows no owner, age or cost)",
            "(devcloud did not ask far: this Mac's profile has never used it, so a VM another Mac made there shows "
            "no owner, age or cost)",
            "(devcloud holds more than one host named gamma: neither is shown)"], out)
        self.assertIn("  gamma  1 live, 0 stopped", pool, "neither host is shown")
        self.assertTrue(any(l.startswith("  beta  1 live, 0 stopped  vm owned by") for l in pool), "beta keeps it")
        shown = json.loads(self.show("--json"))
        self.assertEqual({k: shown["devcloud"][k] for k in ("state", "coverage", "unused", "ambiguous")},
                         {"state": "asked", "coverage": "partial", "unused": ["far"], "ambiguous": ["gamma"]})
        self.assertEqual([u["account"] for u in shown["devcloud"]["unknown"]], ["spare", "lab", "slow"])
        self.assertNotIn("vm", {e["machine"]: e for e in shown["pool"]}["gamma"])

    def test_unavailable_or_failed_one_line_and_nothing_else_changed(self):
        self.answer()
        whole, whole_json = self.steady(self.show()), self.steady(self.show("--json"))
        self.assertEqual(whole_json["devcloud"]["coverage"], "whole")
        del whole_json["devcloud"]
        older = os.path.join(self.home, "older", "bin", "devcloud")
        os.makedirs(os.path.dirname(older))
        with open(older, "w") as f:
            f.write("#!/bin/sh\ntouch %s\nexit 0\n" % os.path.join(self.home, "older-ran"))
        os.chmod(older, 0o755)
        os.makedirs(os.path.join(self.home, "older", ".claude-plugin"))
        with open(os.path.join(self.home, "older", ".claude-plugin", "plugin.json"), "w") as f:
            json.dump({"name": "devcloud", "version": "0.18.1"}, f)
        cases = [
            ("no CLI", lambda: mock.patch.object(threads, "find_devcloud", return_value=(None, "PATH (none)")), {},
             "unavailable", "(a VM's owner, age and cost are not shown here: no devcloud CLI was found here)"),
            ("0.18.1", lambda: mock.patch.object(threads, "find_devcloud", return_value=("PATH", older)), {},
             "unavailable", "(a VM's owner, age and cost are not shown here: the devcloud at %s is 0.18.1, older "
                            "than 0.19.0" % older),
            ("a devcloud host", None, {"exit": 6}, "unavailable",
             "(a VM's owner, age and cost are not shown here: devcloud's driver does not run on this machine"),
            ("no answer in time", None, {"hang": True}, "failed",
             "(a VM's owner, age and cost are not shown: devcloud vm info gave no answer within 1s, and was stopped)"),
            ("another exit", None, {"exit": 1, "stderr": "boom\n"}, "failed",
             "(a VM's owner, age and cost are not shown: devcloud vm info exited 1: boom)"),
            ("not the answer", None, {"stdout": '{"hosts": [{"name": "beta"}]}'}, "failed",
             "(a VM's owner, age and cost are not shown: devcloud vm info gave no whole answer)"),
            ("NaN", None, {"stdout": json.dumps({"hosts": [vm("beta", None, self.up, float("nan"))], "unknown": [],
                                                 "listed": [], "unused": []})}, "failed",
             "(a VM's owner, age and cost are not shown: devcloud vm info gave no whole answer)"),
            ("a host with no creator", None,
             {"stdout": json.dumps({"hosts": [{k: v for k, v in vm("beta", "@abcd1234", self.up, 1.0).items()
                                               if k != "creator"}], "unknown": [], "listed": [], "unused": []})},
             "failed", "(a VM's owner, age and cost are not shown: devcloud vm info gave no whole answer)"),
            ("an age past a float's range", None,
             {"stdout": json.dumps({"hosts": [vm("beta", "@abcd1234", 10 ** 400, 1.0)], "unknown": [], "listed": [],
                                    "unused": []})},
             "failed", "(a VM's owner, age and cost are not shown: devcloud vm info gave no whole answer)"),
        ]
        for why, patch, info, state, line in cases:
            with self.subTest(why):
                self.standin(**info)
                with mock.patch.dict(os.environ, {"SMINOS_DEVCLOUD_TIMEOUT": "1"}), \
                        (patch() if patch else mock.patch.dict(os.environ, {})):
                    out = self.steady(self.show())
                    shown = self.steady(self.show("--json"))
                self.assertEqual(out.splitlines()[:-1], whole.splitlines(), "the rest as it was")
                self.assertTrue(out.splitlines()[-1].startswith(line), out)
                got = shown.pop("devcloud")
                self.assertEqual(shown, whole_json, "the members, the requests and the pool as they were")
                self.assertEqual((got["state"], got["coverage"], got["unknown"], got["unused"], got["ambiguous"]),
                                 (state, "none", [], [], []))
                self.assertTrue(line.split(": ", 1)[1].startswith(got["why"][:20]), (line, got["why"]))
        self.assertFalse(os.path.exists(os.path.join(self.home, "older-ran")), "an older devcloud is not run")

    def test_the_owner_is_the_thread_s_row_in_the_roster_after_a_refill_across_projects(self):
        # beta's thread `faraway` refilled in a second hub project, web: its replacement joined there, stamped with
        # the thread; its displacement in app not seen yet, so both rows are there. The roster keeps the newer, and
        # the host's creator, the session that made it, is still a member's current id in app.
        sminos.register_if_absent(sminos.make_project(WEB, "web", "", "", HUB))
        sminos.forget_caches()
        self.web = sminos.known_project(WEB)
        new = str(uuidlib.uuid4())
        nw = "beta/" + new
        time.sleep(0.005)
        sminos.log_append(self.web, nw, "joined", session=new, alias="refill", name_source="seat", machine="beta",
                          cwd="/w", worktree="", role="", seat="", by="fill", session_kind="bg", thread=self.far_t)
        sminos.log_append(self.web, nw, "state", session=new, state="idle", machine="beta")
        self.state(self.web, nw, new, self.far_t, [DESK])
        self.assertIn(self.far_s, [m.session for m in sminos.members(self.app)], "the old row is seen too")
        self.assertIn((WEB, new), self.sessions_of(DESK))
        self.assertNotIn((APP, self.far_s), self.sessions_of(DESK))
        self.answer([vm("beta", "@" + self.far_s[:8], self.up, 1.0, "EUR")])
        self.assertIn("  beta  1 live, 0 stopped  vm owned by refill#%s, up 3d4h, 1.00 EUR so far" % new[:8],
                      self.pool_lines(self.show()))
        pool = {e["machine"]: e for e in json.loads(self.show("--json"))["pool"]}
        self.assertEqual(pool["beta"]["vm"]["owner"], {"creator": "@" + self.far_s[:8], "thread": self.far_t,
                                                       "session": new, "alias": "refill"})
        # The refill's destination retired by the org's directory: a project an org-wide name is not looked up in
        # (org_scope) gives no owner row; the creator's own row, in app, is shown.
        sminos.write_json(os.path.join(os.environ["SMINOS_HOME"], "daemon", "org.json"), {
            "projects": [{"id": WEB, "name": "web", "retired": True}],
            "machines": [{"name": n} for n in (sminos.host_name(), "beta", "gamma", "box-1")], "at": sminos.now(ms=True)})
        sminos.forget_caches()
        self.assertIn("  beta  1 live, 0 stopped  vm owned by faraway#%s, up 3d4h, 1.00 EUR so far" % self.far_s[:8],
                      self.pool_lines(self.show()))


class PoolOfOne(Roster):
    """A pool that holds this machine alone: devcloud never asked, and `channel show` as the merge base prints it."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(dir=BASE_DIR)
        cls.base = extracted(MERGE_BASE, cls.tmp)

    def test_text_and_json_are_the_merge_base_s_and_devcloud_is_not_asked(self):
        tid, sid, _ = self.human(root=self.app_root)
        self.placed(tid, sid, DESK)
        here = os.path.join(SCRIPTS, "sminos")
        for argv in (["channel", "show", "desk"], ["channel", "show", "desk", "--json"]):
            with self.subTest(argv=argv):
                mine, base = [subprocess.run([launcher] + argv, cwd=self.app_root, capture_output=True, text=True,
                                             timeout=120, env={k: v for k, v in os.environ.items()
                                                               if k != "CLAUDE_CODE_SESSION_ID"})
                              for launcher in (here, self.base)]
                got = mine.stdout
                if "--json" in argv:
                    # The members' summary (sminos 1.57.0, docs/doperpowers/specs/2026-11-23-sminos-session-search-
                    # design.md §1d) and the spawn edge's `by_machine` and `first_joined` (MAWS's peer-sessions
                    # spec §13) are member_json's since the merge base: every other byte is the base's.
                    rows = json.loads(got)
                    for m in rows["members"]:
                        self.assertEqual((m.pop("summary"), m.pop("summary_age")), (None, None))
                        # Who wrote the summary, the charge and the status (#765): added since too.
                        self.assertEqual((m.pop("summary_session"), m.pop("status_session")), (None, None))
                        self.assertIn(m.pop("charge_session"), (None, m["session"]))
                        self.assertIsNone(m.pop("by_machine"))
                        self.assertIsInstance(m.pop("first_joined"), str)
                    # `pins` (FV3's §8) is added since too; with no pin it is empty.
                    self.assertEqual(rows.pop("pins"), [])
                    got = json.dumps(rows, indent=2) + "\n"
                self.assertEqual((mine.returncode, got, mine.stderr), (base.returncode, base.stdout, base.stderr))
                self.assertIn(sid[:8], mine.stdout)
        self.assertFalse(os.path.exists(os.path.join(os.environ["HOME"], "devcloud-standin.calls")),
                         "devcloud never asked")


if __name__ == "__main__":
    unittest.main()

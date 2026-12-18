#!/usr/bin/env python3
"""A machine's notice (contract X8; EN.G1's plan, M1:
docs/doperpowers/plans/2026-11-21-sminos-environments-en-g1.md, Interfaces
§1 and §2), against the test engine:

- the marker: `notice_of` and `notice_sender`, what `owner_event` and the
  manager's reading of the owner's words make of a marked event;
- `say --notice <program>`: the field on every event it appends (a tag, a
  broadcast, an `--in` note), refused in a session and for a value outside
  the pattern; a project named by its id where two logs share a name;
- what a reader shows: the frame's first line, a retry's pointer, `sminos
  chat`, the TUI;
- the route: the inbox frame from `<program>@<machine>` with no reply line,
  never the bridge or a supervisor, for a verdict of `words`, of `peer` and
  for none; a receipt's marker first; a stopped thread woken for it;
- a guarded `send --session` pushing a queue that holds a
  notice as runs, each by its own route, settled as each lands;
- `say --exit-held`: exit 3 where a tagged recipient's line is a held one,
  on this machine and for another machine's published state.

Hermetic: test_wake.Engine (HOME, SMINOS_HOME and the engine's state
temporary, the engine first on PATH and checked to be).
Run: python3 -B sminos/tests/test_notice.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import contextlib
import json
import os
import re
import subprocess
import sys
import unittest
import uuid as uuidlib
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "skills", "manager", "scripts"))

from test_wake import line_of, wait_for  # noqa: E402
from test_wake_delivery import FLAGS, STARTING, WORDS, line  # noqa: E402
from test_wake_seat import SCRIPT, sminos, threads, wake  # noqa: E402
from test_wake_verbs import Verbs  # noqa: E402
import manager_window  # noqa: E402
import sminos_tui as tui  # noqa: E402

control = sminos.control_module()
outcomes = sminos.sibling_module("sminos_outcomes")
HUMAN = "testhost/human"
ENVELOPE_RE = re.compile(r'<cross-session-message from-name="([^"]*)">\n(.*)\n</cross-session-message>', re.S)


def event(writer=HUMAN, kind="human", **more):
    return {"ts": "2026-11-21T10:00:00.000Z", "writer": writer, "seq": 1, "kind": kind, "from": "human",
            "to": [{"session": str(uuidlib.uuid4()), "alias": "x"}], "text": "devcloud on vm: idle", **more}


def envelope(content):
    """(from-name, body) of an inbox's frame."""
    m = ENVELOPE_RE.fullmatch(content)
    return m.group(1), m.group(2)


# ------------------------------------------------------------ the marker


class Marker(unittest.TestCase):
    def test_a_human_event_under_a_machines_human_writer_or_its_stream_is_marked(self):
        self.assertEqual(sminos.notice_of(event(notice="devcloud")), "devcloud")
        self.assertEqual(sminos.notice_of(event("dc-x-0001/human~0123456789abcdef", notice="devcloud")), "devcloud")

    def test_the_field_on_any_other_kind_or_writer_or_empty_or_no_string_marks_nothing(self):
        for e in (event(kind="say", notice="devcloud"),
                  event("dc-x-0001/6d000001-0000-4000-8000-0000000000d1", notice="devcloud"),
                  event("hub/mem-1", notice="devcloud"), event(notice=""), event(notice=7), event(notice=["x"]),
                  event()):
            with self.subTest(e=e):
                self.assertEqual(sminos.notice_of(e), "")

    def test_only_a_machine_name_by_mawss_grammar_marks_and_never_hub_or_legacy(self):
        for machine in ("legacy", "Legacy", "Hub", "hub", "a machine", ".mac", "-mac", "_mac", "m" * 64, "a/b"):
            for stream in ("", "~0123456789abcdef"):
                with self.subTest(machine=machine, stream=stream):
                    e = event("%s/human%s" % (machine, stream), notice="devcloud")
                    self.assertEqual(sminos.notice_of(e), "")
                    self.assertTrue(sminos.owner_event(e), "read as today: a human event of that writer")
        for machine in ("m" * 63, "Mac-mini.local", "dc-x-0001", "a_b"):
            with self.subTest(machine=machine):
                self.assertEqual(sminos.notice_of(event("%s/human" % machine, notice="devcloud")), "devcloud")

    def test_the_sender_is_the_program_at_the_machine_its_writer_names(self):
        self.assertEqual(sminos.notice_sender(event("dc-x-0001/human", notice="devcloud")), "devcloud@dc-x-0001")
        self.assertEqual(sminos.notice_sender(event("dc-x-0001/human~0123456789abcdef", notice="devcloud")),
                         "devcloud@dc-x-0001", "from the stream's base writer")
        for odd in ("Devcloud", "a b", "x" * 33, "dev]cloud"):
            with self.subTest(notice=odd):
                self.assertEqual(sminos.notice_sender(event("dc-x-0001/human", notice=odd)), "notice@dc-x-0001")

    def test_a_marked_event_is_not_the_owners_words_and_the_same_event_without_the_field_is(self):
        self.assertFalse(sminos.owner_event(event(notice="devcloud")))
        self.assertTrue(sminos.owner_event(event()))
        self.assertTrue(sminos.owner_event(event("hub/mem-1", notice="devcloud")), "the field marks nothing there")

    def test_the_managers_reading_of_the_owners_words_leaves_it_out(self):
        sid = str(uuidlib.uuid4())
        plain = dict(event(text="do this"), to=[{"session": sid, "alias": "x"}])
        marked = dict(event(text="devcloud on vm: idle", notice="devcloud"), seq=2, to=[{"session": sid, "alias": "x"}])
        words = manager_window.OwnerWords([("p", "p-1", [plain, marked])], [sid])
        self.assertEqual(set(words.texts), {"do this"})


# ------------------------------------------------------------ the rig


class Notices(Verbs):
    def notice(self, sid, text, alias="x", program="devcloud"):
        """A machine's notice of this machine's operator writer, owed to the session and pushed by nobody yet."""
        return sminos.log_append(self.p, HUMAN, "human", **{"from": "human", "to": [{"session": sid, "alias": alias}],
                                                            "text": text, "notice": program})

    def say_notice(self, *argv, cwd=None):
        os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
        return self.cli("say", "--notice", "devcloud", *argv, cwd=cwd)

    def events(self, text, p=None):
        p = p or self.p
        d = sminos.project_path(p, "log")
        out = []
        for name in sorted(os.listdir(d)):
            if name.endswith(".jsonl"):
                with open(os.path.join(d, name)) as f:
                    out += [json.loads(x) for x in f if x.strip() and text in x]
        return out

    def settled(self, sid, writer=HUMAN):
        return sminos._delivery(sminos.delivered_load(self.p, sid), writer)["settled"]

    def bridge(self, took=True):
        """control.deliver recording (session, event, text); it takes each, or declines with None."""
        calls = []
        p = mock.patch.object(control, "deliver", side_effect=lambda session, project, e, text:
                              calls.append((session, e, text)) or (True if took else None))
        p.start()
        self.addCleanup(p.stop)
        return calls


# ------------------------------------------------------------ say --notice


class Say(Notices):
    def test_the_field_is_on_a_tagged_event_on_each_event_of_a_broadcast_and_on_an_in_note(self):
        sid, _ = self.session(name="live-a")
        other, _ = self.session(name="live-b")
        self.reconcile()
        code, out = self.say_notice("@%s tagged notice" % sid[:8])
        self.assertEqual(code, 0, out)
        [e] = self.events("tagged notice")
        self.assertEqual((e["kind"], e["writer"], e["notice"]), ("human", HUMAN, "devcloud"))
        code, out = self.say_notice("--project", self.p.id, "broadcast notice")
        self.assertEqual(code, 0, out)
        broadcast = self.events("broadcast notice")
        self.assertTrue(broadcast)
        self.assertEqual({x["notice"] for x in broadcast}, {"devcloud"})
        self.assertEqual(sorted(r["session"] for x in broadcast for r in x["to"]), sorted([sid, other]))
        code, out = self.say_notice("--in", self.p.id, "a note for later")
        self.assertEqual(code, 0, out)
        [e] = self.events("a note for later")
        self.assertEqual((e["to"], e["notice"]), ("*", "devcloud"))
        code, out = self.say("@%s no flag" % sid[:8])
        self.assertEqual(code, 0, out)
        self.assertNotIn("notice", self.events("no flag")[0], "no key without the flag")

    def test_a_session_is_refused_and_nothing_appended(self):
        sid = self.live_sender("sender-a")
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": sid}):
            code, out = self.cli("say", "--notice", "devcloud", "@%s from a session" % sid[:8])
        self.assertEqual(code, 2, out)
        self.assertIn("--notice marks a notice of a machine's own program, and a session is not one: drop it", out)
        self.assertEqual(self.events("from a session"), [])

    def test_a_value_outside_the_pattern_is_refused(self):
        sid = self.live_sender("sender-a")
        for value in ("DevCloud", "dev cloud", "x" * 33, "9x", "dev_cloud", ""):
            for session in ("", sid):
                with self.subTest(value=value, session=session):
                    text = "odd %r %s" % (value, session[:8])
                    env = {"CLAUDE_CODE_SESSION_ID": session} if session else {}
                    with mock.patch.dict(os.environ, env):
                        argv = ["--in", self.p.id] if not session else []
                        code, out = self.cli("say", "--notice", value, *argv, text)
                    self.assertEqual(code, 2, out)
                    self.assertIn("--notice names the program that speaks, as a lower-case word of letters, digits "
                                  "and hyphens (32 at most): %s" % value, out)
                    self.assertEqual(self.events(text), [], "nothing appended")

    def test_a_writer_notice_of_would_not_mark_is_refused_with_the_general_failure_and_nothing_appended(self):
        """A machine whose own name is outside the grammar, or reserved, would write a `human` event that
        notice_of rejects and owner_event accepts: a person's words. Refused with exit 1, the general failure a
        host's delivery reads as "this step failed, go on" (devcloudlib.notices); never 2, which it reads as an
        older sminos and answers by sending the same text unmarked."""
        sid, _ = self.session(name="live-a")
        self.reconcile()
        for machine in ("_mac", "m" * 64, "a machine", "hub", "Legacy"):
            for how in ("tag", "project", "in"):
                with self.subTest(machine=machine, how=how):
                    text = "unmarkable %d %s" % (len(machine), how)
                    argv = {"tag": ["@%s %s" % (sid[:8], text)], "project": ["--project", self.p.id, text],
                            "in": ["--in", self.p.id, text]}[how]
                    with mock.patch.object(sminos, "machine_identity", return_value=(machine, {})):
                        code, out = self.say_notice(*argv)
                    self.assertEqual(code, 1, out)
                    self.assertIn("sminos: --notice: this machine's name, %s, is not one a machine's notice is "
                                  "read under" % machine, out)
                    self.assertEqual(self.events(text), [], "nothing appended")
        with mock.patch.object(sminos, "machine_identity", return_value=("_mac", {})):
            code, out = self.say("@%s unmarked from _mac" % sid[:8])
        self.assertEqual(code, 0, "without the flag, as before: %s" % out)

    def test_a_project_named_by_its_id_where_two_logs_share_its_name(self):
        roots = []
        for d in ("twin-a", "twin-b"):
            root = self.repo(d)
            subprocess.run([sys.executable, "-B", SCRIPT, "project", "init", "--name", "twin"], cwd=root, check=True,
                           capture_output=True)
            roots.append(root)
        a, b = (self.project_of(r) for r in roots)
        self.assertEqual((a.name, b.name), ("twin", "twin"))
        self.assertNotEqual(a.id, b.id)
        self.session(root=roots[0], name="twin-live")
        self.reconcile(a)
        code, out = self.say_notice("--project", a.id, "to the id's log")
        self.assertEqual(code, 0, out)
        code, out = self.say_notice("--in", b.id, "a note in b")
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.events("to the id's log", a)), 1)
        self.assertEqual(self.events("to the id's log", b), [])
        self.assertEqual(len(self.events("a note in b", b)), 1)
        self.assertEqual(self.events("a note in b", a), [])


# ------------------------------------------------------------ what a reader shows


class Shown(Notices):
    def test_the_frames_first_line_names_the_notice_sender_and_one_ref(self):
        sid, _ = self.session()
        e = self.notice(sid, "devcloud on vm: idle 3d")
        first = sminos.frame_of(self.p, e, sminos.log_read(self.p), sid, {}).split("\n", 1)[0]
        m = re.fullmatch(r"\[sminos chat (\S+) (\S+) from devcloud@testhost → @you(?: \| unread \d+)?\]", first)
        self.assertIsNotNone(m, first)
        self.assertEqual(m.group(1), self.p.name)
        self.assertTrue(m.group(2).endswith(":%d" % e["seq"]), "one token ending :<seq>")

    def test_a_notice_carrying_a_msg_id_is_still_the_chat_frame_and_is_found_landed_as_one(self):
        sid, _ = self.session()
        e = sminos.log_append(self.p, HUMAN, "human", **{"from": "human", "to": [{"session": sid, "alias": "x"}],
                                                         "text": "devcloud on vm: with an id", "notice": "devcloud",
                                                         "msg_id": "abc12345"})
        frame = sminos.frame_of(self.p, e, sminos.log_read(self.p), sid, {})
        self.assertTrue(frame.startswith("[sminos chat %s %s from devcloud@testhost → @you"
                                         % (self.p.name, sminos.event_ref(e))), frame)
        self.assertNotIn("[sminos message from", frame)
        seen = []

        def holds(session, needle, match):
            seen.append(needle)
            return match(frame)
        with mock.patch.object(sminos, "_transcript_holds", holds):
            self.assertTrue(sminos.frame_landed(self.p, sid, e), "the chat frame, found by its head and its text")
        self.assertEqual(seen, [(" %s from " % sminos.event_ref(e)).encode()], "looked for as a chat frame")
        unmarked = dict(e, notice="")
        self.assertTrue(sminos.frame_of(self.p, unmarked, sminos.log_read(self.p), sid, {}).startswith(
            "[sminos message from human id=abc12345]"), "an unmarked one keeps a send's frame")

    def test_the_label_follows_the_sender_as_sender_labels_gives_it(self):
        sid, _ = self.session()
        e = self.notice(sid, "with a label")
        with mock.patch.object(sminos, "sender_labels", lambda project: lambda x: " (unverified)"):
            first = sminos.frame_of(self.p, e, sminos.log_read(self.p), sid, {}).split("\n", 1)[0]
        self.assertTrue(first.startswith("[sminos chat %s %s from devcloud@testhost (unverified) → @you"
                                         % (self.p.name, sminos.event_ref(e))), first)

    def test_a_retrys_pointer_chat_and_the_tui_name_the_same_sender(self):
        sid, _ = self.session()
        e = self.notice(sid, "devcloud on vm: shown")
        self.assertTrue(sminos.holder_wake(self.p, e).startswith(
            "[sminos chat %s %s from devcloud@testhost → @you, again]" % (self.p.name, sminos.event_ref(e))))
        self.assertIn(" %s devcloud@testhost → @x  devcloud on vm: shown" % sminos.event_ref(e), sminos.chat_line(e))
        code, out = self.cli("chat", "-n", "5")
        self.assertIn("devcloud@testhost → @x  devcloud on vm: shown", out)
        self.assertIn(" devcloud@testh ", tui.chat_row(e), "the panel's column, cut to its width as any sender")
        head = tui.overlay_lines({"overlay": ("message", e)}, 80)[0]
        self.assertIn(" · devcloud@testhost → @x · ", head)
        plain = dict(e, notice="")
        self.assertIn(" human → @x ", sminos.chat_line(plain), "an unmarked one as before")
        self.assertIn(" · human → ", tui.overlay_lines({"overlay": ("message", plain)}, 80)[0])


class LiveAlone(Notices):
    """The Task Board's notice for the live alone to one recipient (board_notice): the mark an @all carries, with a
    `to` of one, and a mark of its own (`addressed`). Its frame and its chat line name its recipient as an
    addressed event's do, never `@all`; an @all, a broadcast's scope, a notice to several, and any `say --notice
    <program> '@all …'` with one live member (`tasks` as the program included) are read as before."""

    def test_board_notices_notice_for_the_live_alone_reads_as_addressed(self):
        sid, _ = self.session(name="live-a")
        self.reconcile()
        how, _ = sminos.board_notice(sid, self.p.id, "for whoever runs", True)
        self.assertEqual(how, "sent")
        [e] = self.events("for whoever runs")
        self.assertEqual((e.get("wake"), e.get("addressed"), e["notice"]), (True, True, "tasks"))
        first = sminos.frame_of(self.p, e, sminos.log_read(self.p), sid, {}).split("\n", 1)[0]
        self.assertIn(" from tasks@testhost → @you", first)
        alias = e["to"][0]["alias"]
        self.assertEqual(sminos.target_label(e), "@" + alias)
        self.assertIn(" tasks@testhost → @%s  for whoever runs" % alias, sminos.chat_line(e))

    def test_an_at_all_a_scope_and_a_notice_to_several_are_broadcasts_as_before(self):
        sid, _ = self.session()
        one = [{"session": sid, "alias": "x"}]
        two = one + [{"session": str(uuidlib.uuid4()), "alias": "y"}]
        for fields, label in (({"to": one}, "@all"), ({"to": two, "notice": "tasks", "addressed": True}, "@all"),
                              ({"to": one, "notice": "devcloud"}, "@all"), ({"to": one, "notice": "tasks"}, "@all"),
                              ({"to": one, "notice": "devcloud", "scope": {"here": "testhost"}}, "@all on testhost")):
            with self.subTest(fields=fields):
                e = dict(event(**{"wake": True, **fields}))
                self.assertEqual(sminos.target_label(e), label)
                frame = sminos.frame_of(self.p, e, [e], sid, {})
                self.assertIn(" → %s" % label, frame.split("\n", 1)[0])

    def test_say_notice_at_all_with_one_live_member_reads_at_all_as_before(self):
        sid, _ = self.session(name="live-a")
        self.reconcile()
        for program in ("devcloud", "tasks"):
            with self.subTest(program=program):
                text = "%s on vm: for whoever runs" % program
                os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
                code, out = self.cli("say", "--notice", program, "@all " + text)
                self.assertEqual(code, 0, out)
                [e] = self.events(text)
                self.assertEqual((e.get("wake"), [r["session"] for r in e["to"]], e.get("scope"), e["notice"]),
                                 (True, [sid], None, program), "an unscoped notice for the live alone, to one")
                self.assertNotIn("addressed", e, "no verb of say writes board_notice's mark")
                self.assertEqual(sminos.target_label(e), "@all")
                frame = sminos.frame_of(self.p, e, sminos.log_read(self.p), sid, {})
                self.assertIn(" → @all", frame.split("\n", 1)[0])
                code, out = self.cli("chat", "-n", "5")
                self.assertIn("%s@testhost → @all  @all %s" % (program, text), out)


# ------------------------------------------------------------ the route


class Route(Notices):
    def setUp(self):
        super().setUp()
        self.supervised = []
        for name, fake in (("supervisor_reply", lambda short, text, session: self.supervised.append(text) or True),
                           ("bg_job", lambda peer: "abcd1234")):
            p = mock.patch.object(control, name, side_effect=fake)
            p.start()
            self.addCleanup(p.stop)

    def push(self, sid, e, words):
        frame = sminos.frame_of(self.p, e, sminos.log_read(self.p), sid, {})
        control.push_live(sminos.peer_for_session(sid), sid, frame, e, self.p.id, words=words)
        return frame

    def test_a_notice_takes_the_inbox_for_every_verdict_and_never_the_bridge_or_a_supervisor(self):
        took = self.bridge()
        for words in (True, False, None):
            with self.subTest(words=words):
                sid = str(uuidlib.uuid4())
                received = self.terminal(sid)
                e = self.notice(sid, "devcloud on vm: %s" % words)
                frame = self.push(sid, e, words)
                [got] = self.received(received)
                name, body = envelope(got)
                self.assertEqual(name, "devcloud@testhost")
                self.assertEqual(body, frame, "the frame and no reply line")
                self.assertNotIn("[To reply", got)
        self.assertEqual((took, self.supervised), ([], []), "neither the bridge nor a supervisor")

    def test_the_same_event_unmarked_takes_the_bridge_as_before(self):
        took = self.bridge()
        sid = str(uuidlib.uuid4())
        received = self.terminal(sid)
        e = sminos.log_append(self.p, HUMAN, "human", **{"from": "human", "to": [{"session": sid, "alias": "x"}],
                                                         "text": "the owner's words"})
        self.push(sid, e, True)
        self.assertEqual([c[1]["seq"] for c in took], [e["seq"]])
        self.assertEqual(self.received(received), [])

    def test_a_receipts_marker_goes_first_then_the_notice_frame(self):
        sid = str(uuidlib.uuid4())
        received = self.terminal(sid)
        e = self.notice(sid, "devcloud on vm: with a receipt")
        frame = sminos.frame_of(self.p, e, sminos.log_read(self.p), sid, {})
        marker = sminos.holder_module().marker("a" * 24 + "." + "b" * 16, 1)
        control.push_live(sminos.peer_for_session(sid), sid, frame, e, self.p.id, words=True, marker=marker)
        [got] = self.received(received)
        name, body = envelope(got)
        self.assertEqual((name, body), ("devcloud@testhost", marker + "\n" + frame))

    def test_an_addressed_notice_wakes_a_stopped_thread_and_its_frame_carries_the_wakes_line(self):
        took = self.bridge()
        tid, sid = self.human_thread()
        code, out = self.say_notice("@%s devcloud on vm: idle 3d" % sid[:8])
        self.assertEqual(code, 0, out)
        self.assertEqual(self.shown(out, sid), ["sent (woken)"])
        self.assertEqual(self.resumes(sid), [FLAGS], "one wake")
        [got] = self.frames(sid)
        name, _ = envelope(got)
        self.assertEqual(name, "devcloud@testhost")
        pushed, said = line_of(got)
        self.assertTrue(pushed.startswith("[sminos chat %s " % self.p.name) and " from devcloud@testhost → @you"
                        in pushed.split("\n", 1)[0], pushed)
        self.assertTrue(said.startswith(wake.LINE_HEAD), "the wake's line after the frame")
        self.assertNotIn("[To reply", got)
        self.assertEqual((took, self.supervised), ([], []))
        self.assertEqual(self.owed(sid), [])


# ------------------------------------------------------------ a direct send's runs


class Runs(Notices):
    """On a machine not cut over: an operator's verb goes by the bridge as the owner's words, and a notice its
    writer still owes the same session goes ahead of it as a push of its own, from devcloud@testhost."""

    def test_send_to_a_live_session_pushes_the_notice_then_the_verb_each_once(self):
        took = self.bridge()
        sid = str(uuidlib.uuid4())
        received = self.terminal(sid)
        e = self.notice(sid, "devcloud on vm: owed")
        code, out = self.cli("send", "--session", sid, sid[:8], "the operator's send")
        self.assertEqual(code, 0, out)
        [got] = self.received(received)
        self.assertEqual(envelope(got)[0], "devcloud@testhost")
        self.assertIn("devcloud on vm: owed", got)
        self.assertNotIn("the operator's send", got)
        [(_, routed, text)] = took
        self.assertIn("the operator's send", text)
        self.assertNotIn("devcloud on vm: owed", text)
        [mine] = self.logged("the operator's send")
        self.assertEqual(routed["seq"], mine["seq"])
        self.assertLess(e["seq"], mine["seq"])
        self.assertEqual(self.settled(sid), mine["seq"], "settled past both once both landed")
        self.assertEqual(self.owed(sid), [])

    def test_notices_of_two_programs_go_as_two_pushes_each_under_its_own_sender(self):
        """A run is cut wherever the sender changes (§1): two programs' notices are never one envelope naming
        the last of them (G8)."""
        took = self.bridge()
        sid = str(uuidlib.uuid4())
        received = self.terminal(sid)
        self.notice(sid, "devcloud on vm: the first")
        self.notice(sid, "backup on vm: the second", program="backup")
        self.notice(sid, "backup on vm: the third", program="backup")
        code, out = self.cli("send", "--session", sid, sid[:8], "the operator's send")
        self.assertEqual(code, 0, out)
        got = self.received(received)
        self.assertEqual([envelope(g)[0] for g in got], ["devcloud@testhost", "backup@testhost"])
        self.assertIn("devcloud on vm: the first", got[0])
        self.assertNotIn("backup on vm", got[0])
        self.assertIn("backup on vm: the second", got[1])
        self.assertIn("backup on vm: the third", got[1], "one program's neighbours stay one run")
        [(_, _, text)] = took
        self.assertIn("the operator's send", text)
        self.assertEqual(self.owed(sid), [])

    def test_a_second_push_that_fails_leaves_the_notice_settled_and_the_verb_owed(self):
        self.bridge()
        sid = str(uuidlib.uuid4())
        self.terminal(sid)
        e = self.notice(sid, "devcloud on vm: first run")
        real, seen = control.push_live, []

        def push_live(peer, session, text, event=None, *a, **k):
            seen.append(event["seq"])
            if len(seen) == 2:
                raise sminos.SendFailed("before", "the session went away")
            return real(peer, session, text, event, *a, **k)
        with mock.patch.object(control, "push_live", push_live):
            code, out = self.cli("send", "--session", sid, sid[:8], "never handed over")
        self.assertEqual(code, 4, out)
        self.assertEqual(self.settled(sid), e["seq"], "the notice's alone")
        self.assertEqual(self.owed(sid), ["never handed over"])

    def uncertain_at(self, n):
        """control.push_live failing after its write at the n-th push of this call."""
        real, seen = control.push_live, []

        def push_live(peer, session, text, event=None, *a, **k):
            seen.append(event["seq"])
            real(peer, session, text, event, *a, **k)
            if len(seen) == n:
                raise sminos.SendFailed("after", "the close-out failed")
        return mock.patch.object(control, "push_live", push_live)

    def test_an_uncertain_notice_run_names_itself_and_leaves_the_verb_queued(self):
        self.bridge()
        sid = str(uuidlib.uuid4())
        self.terminal(sid)
        e = self.notice(sid, "devcloud on vm: uncertain")
        with self.uncertain_at(1):
            code, out = self.cli("send", "--session", sid, sid[:8], "still queued")
        self.assertEqual(code, 1, out)
        [mine] = self.logged("still queued")
        self.assertIn("is UNCERTAIN for %s, pushed ahead of this message" % sminos.event_ref(e), out)
        self.assertIn("This message (id=%s) was not pushed: it stays queued, and the daemon delivers it"
                      % mine["msg_id"], out)
        self.assertNotIn("do not blindly re-send", out)
        self.assertEqual(self.settled(sid), e["seq"], "the uncertain run settled, never pushed again")
        self.assertEqual(self.owed(sid), ["still queued"])

    def test_an_uncertain_last_run_says_what_it_said_before(self):
        self.bridge()
        sid = str(uuidlib.uuid4())
        self.terminal(sid)
        self.notice(sid, "devcloud on vm: lands")
        with self.uncertain_at(2):
            code, out = self.cli("send", "--session", sid, sid[:8], "the verb itself")
        self.assertEqual(code, 1, out)
        self.assertIn("the frame was written but the close-out failed (the close-out failed); do not blindly re-send",
                      out)
        self.assertNotIn("pushed ahead of this message", out)
        self.assertEqual(self.owed(sid), [])

    def test_a_guarded_send_pushes_both_and_reports_its_own_message_id(self):
        took = self.bridge(took=False)
        code, out = self.cli("spawn", "w", "the task")
        self.assertEqual(code, 0, out)
        s = next(x for x in sminos.seats() if x["alias"] == "w")
        sid = s["current"]
        self.assertTrue(wait_for(lambda: self.record(sid) is not None))
        self.assertTrue(wait_for(lambda: self.record(sid)["status"] == "idle", timeout=30))
        before = len(self.frames(sid))
        e = self.notice(sid, "devcloud on vm: before the send", alias="w")
        code, out = self.cli("send", "--session", sid, "w", "sent directly")
        self.assertEqual(code, 0, out)
        [mine] = self.logged("sent directly")
        self.assertIn("id: %s" % mine["msg_id"], out)
        self.assertTrue(wait_for(lambda: len(self.frames(sid)) >= before + 2))
        frames = self.frames(sid)[before:]
        self.assertEqual([envelope(f)[0] for f in frames], ["devcloud@testhost", "human"], "two pushes, in order")
        self.assertIn("devcloud on vm: before the send", frames[0])
        self.assertIn("id=%s" % mine["msg_id"], frames[1])
        self.assertEqual([c[1]["seq"] for c in took], [mine["seq"]], "the bridge offered the verb's alone")
        self.assertEqual(self.settled(sid), mine["seq"])
        self.assertLess(e["seq"], mine["seq"])

    def test_a_send_to_a_stopped_seat_wakes_it_once_and_pushes_both(self):
        took = self.bridge()
        s = self.seat()
        sid = s["current"]
        launched = self.launches()
        e = self.notice(sid, "devcloud on vm: while stopped", alias="w")
        code, out = self.cli("send", "--session", sid, "w", "start over")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.launches(), launched + 1, "one wake")
        self.assertTrue(wait_for(lambda: self.frames(sid)))
        notices = [f for f in self.frames(sid) if "devcloud on vm: while stopped" in f]
        self.assertEqual(len(notices), 1)
        self.assertEqual(envelope(notices[0])[0], "devcloud@testhost")
        self.assertNotIn("start over", "".join(self.frames(sid)))
        [(_, routed, text)] = took
        self.assertIn("start over", text)
        self.assertNotIn("while stopped", text)
        self.assertEqual(self.settled(sid), routed["seq"])
        self.assertLess(e["seq"], routed["seq"])

    def test_a_held_thread_pushes_nothing_marks_both_and_reports_why(self):
        tid, sid = self.human_thread("plan")
        e = self.notice(sid, "devcloud on vm: held too")
        code, out = self.cli("send", "--session", sid, sid[:8], "held send")
        self.assertEqual(code, 0, out)
        self.assertIn(line("mode"), out)
        [mine] = self.logged("held send")
        self.assertEqual(self.marked(sid), {(mine["writer"], mine["seq"]): tid})
        self.tick()   # A guarded send marks its own hold; the daemon also processes the outstanding notice.
        self.assertEqual(self.marked(sid), {(ev["writer"], ev["seq"]): tid for ev in (e, mine)})
        self.assertEqual(self.frames(sid), [])
        self.assertEqual(self.resumes(sid), [])

    def test_with_no_notice_queued_each_send_makes_its_one_push(self):
        took = self.bridge()
        sid = str(uuidlib.uuid4())
        received = self.terminal(sid)
        code, out = self.cli("send", "--session", sid, sid[:8], "alone")
        self.assertEqual(code, 0, out)
        self.assertEqual(len(took), 1)
        self.assertEqual(self.received(received), [])
        s = self.seat()
        code, out = self.cli("send", "--session", s["current"], "w", "alone again")
        self.assertEqual(code, 0, out)
        self.assertEqual(len(took), 2)
        self.assertIn("alone again", took[1][2])


# ------------------------------------------------------------ say --exit-held


class ExitHeld(Notices):
    def held_case(self, why):
        """A local thread held for `why`; its session."""
        if why == "failed":
            tid, sid = self.human_thread()
            self.switch("fail-job")
            return sid
        mode = "plan" if why == "mode" else "auto"
        tid, sid = self.human_thread(mode)
        if why == "cwd":
            self.edit(tid, launch={"cwd": os.path.join(self.home, "gone"), "at": sminos.now()})
        elif why == "transcript":
            os.unlink(sminos.transcript_now(sid))
        elif why == "config":
            self.foreign(sid)
        elif why == "protected":
            self.edit(tid, launch={"cwd": self.vault(), "at": sminos.now()})
        sminos.forget_caches()
        return sid

    def both(self, tag, text):
        """(exit, out) with --exit-held, then without it, of one tagged say each."""
        flagged = self.cli("say", "--exit-held", "%s %s (flag)" % (tag, text))
        plain = self.cli("say", "%s %s (plain)" % (tag, text))
        return flagged, plain

    def test_a_local_thread_held_for_each_reason_exits_3_with_the_line_unchanged(self):
        for why in ("config", "transcript", "cwd", "protected", "mode", "failed"):
            with self.subTest(why=why):
                sid = self.held_case(why)
                (code, out), (plain_code, plain_out) = self.both("@%s" % sid[:8], "held for %s" % why)
                self.assertEqual(code, 3, out)
                self.assertEqual(self.shown(out, sid), [line(why)])
                self.assertEqual((plain_code, self.shown(plain_out, sid)), (0, [line(why)]), "without it: as today")
                self.assertTrue(self.owes(sid, "held for %s (flag)" % why), "recorded")
                if why == "failed":
                    os.unlink(os.path.join(self.state, "fail-job"))

    def test_a_hold_that_passes_a_live_one_and_a_woken_one_exit_0(self):
        tid, sid = self.human_thread()
        self.switch("late-inbox", 5)
        code, out = self.cli("say", "--exit-held", "@%s soon" % sid[:8])
        self.assertEqual(code, 0, out)
        self.assertEqual(self.shown(out, sid), [STARTING])
        os.unlink(os.path.join(self.state, "late-inbox"))
        tid, woken = self.human_thread()
        code, out = self.cli("say", "--exit-held", "@%s wake up" % woken[:8])
        self.assertEqual((code, self.shown(out, woken)), (0, ["sent (woken)"]), out)
        live = str(uuidlib.uuid4())
        self.terminal(live)
        code, out = self.cli("say", "--exit-held", "@%s you run" % live[:8])
        self.assertEqual((code, self.shown(out, live)), (0, ["sent"]), out)

    def remote(self, wake_value, why=None):
        sid = str(uuidlib.uuid4())
        w = "elsewhere/%s" % sid
        sminos.log_append(self.p, w, "joined", session=sid, alias="far", name_source="user", machine="elsewhere",
                          cwd="/w", worktree="", role="", seat="", by="", session_kind="interactive",
                          thread=str(uuidlib.uuid4()))
        sminos.log_append(self.p, w, "state", session=sid, state="stopped", machine="elsewhere",
                          **({"wake": wake_value} if wake_value else {}), **({"why": why} if why else {}))
        sminos.forget_caches()
        return sid

    def test_another_machines_published_hold_exits_3_and_woken_or_nothing_0(self):
        cases = [(("held", why), 3) for why in list(WORDS) + ["read-only", None]]
        cases += [(("woken", None), 0), ((None, None), 0)]
        for (value, why), want in cases:
            with self.subTest(wake=value, why=why):
                sid = self.remote(value, why)
                (code, out), (plain_code, plain_out) = self.both("@far#%s" % sid[:8], "far away")
                self.assertEqual(code, want, out)
                self.assertEqual(plain_code, 0, plain_out)
                self.assertEqual(out.splitlines()[1:], plain_out.splitlines()[1:], "the same line for it")

    def test_an_ended_thread_and_no_member_exit_4_with_nothing_recorded(self):
        tid, sid = self.human_thread()
        code, out = self.cli("retire", sid[:8])
        self.assertEqual(code, 0, out)
        for tag in ("@%s" % sid[:8], "@nobody-here"):
            for flag in (["--exit-held"], []):
                with self.subTest(tag=tag, flag=flag):
                    code, out = self.cli("say", *flag, "%s gone %s" % (tag, flag))
                    self.assertEqual(code, 4, out)
                    self.assertEqual(self.logged("%s gone %s" % (tag, flag)), [])

    def test_two_recipients_one_held_exits_3(self):
        held = self.held_case("mode")
        live = str(uuidlib.uuid4())
        self.terminal(live)
        code, out = self.cli("say", "--exit-held", "@%s @%s both of you" % (held[:8], live[:8]))
        self.assertEqual(code, 3, out)
        code, out = self.cli("say", "--exit-held", "@%s just you" % live[:8])
        self.assertEqual(code, 0, out)

    def test_untagged_the_flag_changes_nothing(self):
        code, out = self.cli("say", "--exit-held", "--in", self.p.id, "a note")
        self.assertEqual(code, 0, out)


# ------------------------------------------------------------ a notice's receipt (the Task Board's B10)


STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z")


class ReceiptRig(Notices):
    """Wherever sminos's delivery settles a notice of the board's (`notice: "tasks"`) for a session, it keeps what
    became of it, in its own word, and when, in delivered/<session>.notices.json, written after the settlement:
    a push, a settlement with nothing pushed, a failure given up, a refusal, a thread's end, a revocation, and
    each event of a grouped send. Nothing else leaves one, and a receipt that cannot be written changes nothing."""

    def board(self, sid, text, alias="x", **more):
        """A notice of the board's, owed to the session and pushed by nobody yet."""
        return sminos.log_append(self.p, HUMAN, "human", **{"from": "human", "to": [{"session": sid, "alias": alias}],
                                                            "text": text, "notice": "tasks", **more})

    def path(self, sid):
        return os.path.join(self.p.home, "delivered", sid + ".notices.json")

    def receipts(self, sid):
        try:
            with open(self.path(sid)) as f:
                return json.load(f)
        except FileNotFoundError:
            return None

    def receipt(self, sid, e):
        """The receipt's entry for the event: {outcome, at}, or None."""
        got = self.receipts(sid) or {"notices": {}}
        return (got["notices"].get(e["writer"]) or {}).get(str(e["seq"]))

    def word(self, sid, e):
        r = self.receipt(sid, e)
        return r["outcome"] if r else None

    def live_member(self):
        sid = str(uuidlib.uuid4())
        received = self.terminal(sid)
        self.reconcile()
        return sid, received

    def deliver(self, sid, due=True):
        return sminos.deliver_next(self.p, self.member(sid), due=due)



class Receipts(ReceiptRig):
    def test_a_push_to_a_running_session_is_sent_with_the_time_of_its_settlement(self):
        sid, received = self.live_member()
        e = self.board(sid, "[tasks v2] pushed at once")
        before = sminos.now(ms=True)
        got = self.deliver(sid)
        self.assertEqual([o for _, o in got["outcomes"]], ["sent"])
        r = self.receipt(sid, e)
        self.assertEqual(r["outcome"], "sent")
        self.assertRegex(r["at"], STAMP)
        self.assertGreaterEqual(r["at"], before)
        self.assertEqual(self.receipts(sid), {"v": 1, "notices": {HUMAN: {str(e["seq"]): r}}})
        self.assertEqual(len(self.received(received)), 1, "pushed once")

    def test_a_notice_that_wakes_a_stopped_thread_is_woken(self):
        _, sid = self.human_thread()
        e = self.board(sid, "[tasks v2] wakes it")
        got = self.deliver(sid)
        [(_, outcome)] = got["outcomes"]
        self.assertIn(outcome, ("woken", "woken?"))
        self.assertEqual(self.word(sid, e), outcome)

    def test_one_for_the_live_alone_whose_session_no_process_holds_is_recorded(self):
        _, sid = self.human_thread()
        e = self.board(sid, "[tasks v2] for the live alone", wake=True, addressed=True)
        self.assertEqual([o for _, o in self.deliver(sid)["outcomes"]], ["recorded"])
        self.assertEqual(self.word(sid, e), "recorded")
        self.assertEqual(self.resumes(sid), [], "nothing started")

    def test_a_failure_given_up_is_its_word_and_one_under_the_limit_leaves_none_until_then(self):
        sid, _ = self.live_member()
        e = self.board(sid, "[tasks v2] fails")
        with mock.patch.object(sminos, "holder_push", return_value="failed:the inbox is gone"), \
                mock.patch.object(sminos, "DELIVERY_ATTEMPTS", 2):
            self.deliver(sid)
            self.assertIsNone(self.receipts(sid), "owed still: no receipt")
            self.deliver(sid)
        self.assertEqual(self.word(sid, e), "failed:the inbox is gone")
        self.assertEqual(self.settled(sid), e["seq"])

    def test_a_hold_and_an_awaited_admission_leave_none_and_the_pass_that_settles_writes_it(self):
        _, sid = self.human_thread("plan")
        e = self.board(sid, "[tasks v2] held")
        [(_, outcome)] = self.deliver(sid)["outcomes"]
        self.assertTrue(outcome.startswith("held:"), outcome)
        self.assertIsNone(self.receipts(sid))
        live, _ = self.live_member()
        e2 = self.board(live, "[tasks v2] awaits its admission")
        with mock.patch.object(sminos, "holder_push", return_value=sminos.HOLDER_AWAITING):
            self.deliver(live)
        self.assertIsNone(self.receipts(live))
        self.deliver(live)
        self.assertEqual(self.word(live, e2), "sent", "the pass that settled it")
        self.assertIsNone(self.receipt(sid, e))

    def test_a_refusal_as_read_only_is_its_word(self):
        sid = str(uuidlib.uuid4())
        e = self.board(sid, "[tasks v2] refused")
        self.assertEqual(outcomes.refuse_owed(self.p, sid, [e], {}), 1)
        self.assertEqual(self.word(sid, e), "refused-read-only")

    def test_a_threads_end_settles_it_recorded_or_refused_as_the_end_reports(self):
        _, sid = self.human_thread()
        e = self.board(sid, "[tasks v2] its thread ended")
        self.assertTrue(outcomes.settle_ended(self.p, sid))
        self.assertEqual((self.settled(sid), self.word(sid, e)), (e["seq"], "recorded"))
        _, other = self.human_thread()
        e2 = self.board(other, "[tasks v2] from outside, on a read-only machine")
        policy = sminos.sibling_module("sminos_policy")
        with mock.patch.object(policy, "outside_origin", return_value=True), \
                mock.patch.object(policy, "read_only", return_value=True):
            self.assertTrue(outcomes.settle_ended(self.p, other))
        self.assertEqual(self.word(other, e2), "refused-read-only")

    def test_a_threads_end_keeps_a_push_that_was_noted_or_admitted(self):
        _, sid = self.human_thread()
        e = self.board(sid, "[tasks v2] pushed, not settled")
        with sminos.flocked(sminos.project_path(self.p, "delivered", sid + ".lock")):
            sminos.delivered_pushed(self.p, sid, HUMAN, e["seq"], "sent?")
        self.assertTrue(outcomes.settle_ended(self.p, sid))
        self.assertEqual(self.word(sid, e), "sent?", "the push's own word, not the end's")
        _, other = self.human_thread()
        e2 = self.board(other, "[tasks v2] admitted, not settled")
        hd = sminos.holder_module()
        admitted = "2026-12-01T09:00:00.000Z"
        with mock.patch.object(hd, "admitted_at", return_value=admitted), \
                mock.patch.object(hd, "admitted", return_value=True):
            self.assertTrue(outcomes.settle_ended(self.p, other))
        self.assertEqual(self.receipt(other, e2), {"outcome": "sent", "at": admitted})

    def test_a_threads_end_reads_the_admission_before_its_settlement_is_published(self):
        _, sid = self.human_thread()
        e = self.board(sid, "[tasks v2] admitted, swept as it settles")
        hd = sminos.holder_module()
        admitted = "2026-12-01T09:00:00.000Z"
        swept = []
        real = sminos.delivered_settle

        def then_swept(*a, **k):
            real(*a, **k)
            swept.append(True)
        with mock.patch.object(hd, "admitted_at", side_effect=lambda *a, **k: None if swept else admitted), \
                mock.patch.object(hd, "admitted", side_effect=lambda *a, **k: not swept), \
                mock.patch.object(sminos, "delivered_settle", side_effect=then_swept):
            self.assertTrue(outcomes.settle_ended(self.p, sid))
        self.assertEqual(self.receipt(sid, e), {"outcome": "sent", "at": admitted})

    def test_a_threads_end_asks_the_policy_only_once_both_push_checks_missed(self):
        """For an outside-origin event of a hub project, the board's or not: a noted push or an admitted receipt is
        its word with no read of the policy, as before B10."""
        policy = sminos.sibling_module("sminos_policy")
        hub = self.p._replace(hub={"url": "http://127.0.0.1:9", "org": "org-1"})
        for board in (False, True):
            with self.subTest(board=board):
                _, sid = self.human_thread()
                text = "pushed, not settled (%s)" % board
                e = self.board(sid, text) if board else self.notice(sid, text, program="backup")
                with sminos.flocked(sminos.project_path(self.p, "delivered", sid + ".lock")):
                    sminos.delivered_pushed(self.p, sid, HUMAN, e["seq"], "sent")
                with mock.patch.object(policy, "outside_origin", return_value=True), \
                        mock.patch.object(policy, "read_only", side_effect=AssertionError("the policy was read")), \
                        mock.patch.object(outcomes.Outbox, "record", return_value=None):
                    self.assertTrue(outcomes.settle_ended(hub, sid))
                self.assertEqual(self.settled(sid), e["seq"])
                self.assertEqual(self.word(sid, e), "sent" if board else None)

    def test_a_revocation_is_refused_revoked_by_each_of_its_two_callers(self):
        sid, _ = self.live_member()
        e = self.board(sid, "[tasks v2] signed by a revoked key")
        rl10 = sminos.sibling_module("sminos_rl10")
        with mock.patch.object(rl10, "event_revoked", return_value=True):
            marked = sminos.revoke_owed(self.p, self.member(sid), {"devices": ["d"]})
        self.assertEqual([x["seq"] for x in marked], [e["seq"]])
        self.assertEqual(self.word(sid, e), "refused-revoked")
        e2 = dict(self.board(sid, "[tasks v2] verified, revoked"), verified={"signer": {"kind": "device"}})
        gate = sminos.WordsGate(self.p)
        with mock.patch.object(gate, "revoked", return_value={"devices": ["d"]}), \
                mock.patch.object(rl10, "event_revoked", return_value=True), \
                sminos.flocked(sminos.project_path(self.p, "delivered", sid + ".lock")):
            self.assertEqual(gate.held(e2, sid), "revoked")
        self.assertEqual(self.word(sid, e2), "refused-revoked")

    def test_a_session_maws_runs_is_delivered_at_its_admission_not_at_the_later_pass(self):
        sid, _ = self.live_member()
        hd = sminos.holder_module()
        pid = self.record(sid)["pid"]
        self.assertEqual(hd.activate(pid, "launch-1", sid)["mode"], "gate")
        e = self.board(sid, "[tasks v2] to a gate process")
        self.assertEqual([o for _, o in self.deliver(sid)["outcomes"]], [sminos.HOLDER_AWAITING])
        self.assertIsNone(self.receipts(sid), "owed until a model request takes it")
        path = hd._receipt_path(hd.key_hash(self.p.id, sid, e["writer"], e["seq"]))
        with open(path) as f:
            rid = json.load(f)["id"]
        self.assertEqual(hd.admit([rid], pid, sid)["receipts"][rid], "admitted")
        with open(path) as f:
            at = json.load(f)["admitted"]["at"]
        with mock.patch.object(sminos, "now", side_effect=lambda ms=False: "2026-12-31T23:00:00.000Z"):
            self.assertEqual([o for _, o in self.deliver(sid)["outcomes"]], ["sent"])
        self.assertEqual(self.receipt(sid, e), {"outcome": "sent", "at": at})
        self.assertFalse(os.path.exists(path), "the holder's receipt removed after")

    def test_an_admission_read_before_the_settlement_survives_the_holders_sweep_in_between(self):
        """The holder's sweep removes a receipt the prefix has passed, with no delivery lock: interleaved right
        after the settlement is published, the receipt still says when the model request took the notice."""
        sid, _ = self.live_member()
        hd = sminos.holder_module()
        pid = self.record(sid)["pid"]
        hd.activate(pid, "launch-1", sid)
        e = self.board(sid, "[tasks v2] swept in between")
        self.deliver(sid)
        path = hd._receipt_path(hd.key_hash(self.p.id, sid, e["writer"], e["seq"]))
        with open(path) as f:
            rid = json.load(f)["id"]
        hd.admit([rid], pid, sid)
        with open(path) as f:
            at = json.load(f)["admitted"]["at"]
        real = sminos.delivered_settle

        def then_swept(*a, **k):
            real(*a, **k)
            os.unlink(path)   # as the sweep does once the prefix has passed the event
        with mock.patch.object(sminos, "delivered_settle", side_effect=then_swept), \
                mock.patch.object(sminos, "now", side_effect=lambda ms=False: "2026-12-31T23:00:00.000Z"):
            self.assertEqual([o for _, o in self.deliver(sid)["outcomes"]], ["sent"])
        self.assertEqual(self.receipt(sid, e), {"outcome": "sent", "at": at})

    def test_only_the_boards_notices_leave_one(self):
        sid, _ = self.live_member()
        sender, _ = self.live_member()
        cases = [("a session's say", lambda: self.say("@%s from a session" % sid[:8], sender=sender)),
                 ("an @all", lambda: self.say("@all to everyone", sender=sender)),
                 ("another program's notice", lambda: self.say_notice("@%s devcloud on vm" % sid[:8])),
                 ("an owed notice of another program", lambda: self.notice(sid, "backup on vm", program="backup"))]
        for what, act in cases:
            with self.subTest(what=what):
                act()
                self.deliver(sid)
                self.assertEqual(sminos.owed(self.p, self.member(sid)), [])
                self.assertFalse(os.path.exists(self.path(sid)))
                self.assertFalse(os.path.exists(self.path(sender)))
        e = self.board(sid, "[tasks v2] the board's own")
        self.deliver(sid)
        kept = self.receipts(sid)
        with open(self.path(sid), "rb") as f:
            raw = f.read()
        st = os.stat(self.path(sid))
        self.say("@%s and after it" % sid[:8], sender=sender)
        self.deliver(sid)
        with open(self.path(sid), "rb") as f:
            self.assertEqual(f.read(), raw, "a message of another kind changes none that is there")
        self.assertEqual((os.stat(self.path(sid)).st_ino, os.stat(self.path(sid)).st_mtime_ns),
                         (st.st_ino, st.st_mtime_ns), "not replaced either")
        self.assertEqual(list(kept["notices"][HUMAN]), [str(e["seq"])])

    def test_a_message_of_another_kind_reads_and_writes_no_file_more(self):
        sid, _ = self.live_member()
        self.board(sid, "[tasks v2] one the board sent")
        self.deliver(sid)
        sender, _ = self.live_member()
        touched = []
        real_open = open

        def watching(path, *a, **k):
            if str(path).endswith(".notices.json"):
                touched.append(path)
            return real_open(path, *a, **k)
        with mock.patch("builtins.open", side_effect=watching), \
                mock.patch.object(sminos, "notice_receipts", side_effect=AssertionError("read")):
            self.say("@%s a plain say" % sid[:8], sender=sender)
            self.deliver(sid)
        self.assertEqual(touched, [])

    def test_a_receipt_that_cannot_be_written_fails_nothing_and_pushes_once(self):
        for also_the_log in (False, True):
            with self.subTest(also_the_log=also_the_log):
                sid, received = self.live_member()
                e = self.board(sid, "[tasks v2] its receipt fails")
                real = sminos.write_json

                def failing(path, *a, **k):
                    if path.endswith(".notices.json"):
                        raise OSError("the disk is full")
                    return real(path, *a, **k)
                with contextlib.ExitStack() as stack:
                    stack.enter_context(mock.patch.object(sminos, "write_json", side_effect=failing))
                    if also_the_log:
                        stack.enter_context(mock.patch.object(sminos, "daemon_log",
                                                              side_effect=OSError("no log either")))
                    got = self.deliver(sid)
                self.assertEqual([o for _, o in got["outcomes"]], ["sent"])
                self.assertEqual(self.settled(sid), e["seq"])
                self.assertIsNone(self.receipts(sid))
                self.assertEqual(len(self.received(received)), 1)
                self.deliver(sid)
                self.assertEqual(len(self.received(received)), 1, "never pushed again")
                if not also_the_log:
                    self.assertIn("the receipt of", self.daemon_log())

    def test_a_file_holding_something_else_is_replaced_by_the_new_receipt(self):
        for held in (b"not json at all", b"[1, 2]", b'{"v": 1, "notices": {"w": 7}}'):
            with self.subTest(held=held):
                sid, _ = self.live_member()
                os.makedirs(os.path.dirname(self.path(sid)), exist_ok=True)
                with open(self.path(sid), "wb") as f:
                    f.write(held)
                e = self.board(sid, "[tasks v2] over another shape")
                self.assertEqual([o for _, o in self.deliver(sid)["outcomes"]], ["sent"])
                self.assertEqual(list(self.receipts(sid)["notices"]), [HUMAN])
                self.assertEqual(self.word(sid, e), "sent")

    def test_a_file_that_cannot_be_read_is_left_as_it_is_and_the_delivery_settles(self):
        sid, _ = self.live_member()
        kept = {"v": 1, "notices": {HUMAN: {"1": {"outcome": "sent", "at": "2026-12-01T09:00:00.000Z"}}}}
        os.makedirs(os.path.dirname(self.path(sid)), exist_ok=True)
        with open(self.path(sid), "w") as f:
            json.dump(kept, f)
        e = self.board(sid, "[tasks v2] its file unreadable")
        real = sminos.json_at

        def refused(path):
            if path.endswith(".notices.json"):
                raise PermissionError("not permitted")
            return real(path)
        with mock.patch.object(sminos, "json_at", side_effect=refused):
            self.assertEqual([o for _, o in self.deliver(sid)["outcomes"]], ["sent"])
        self.assertEqual(self.settled(sid), e["seq"])
        self.assertEqual(self.receipts(sid), kept, "nothing kept was replaced")
        self.assertIn("the receipt of %s" % sminos.event_ref(e), self.daemon_log())

    def test_an_entry_whose_time_does_not_read_is_passed_over(self):
        sid, _ = self.live_member()
        bad = {"1": {"outcome": "sent", "at": "yesterday"}, "2": {"outcome": "sent", "at": "2026-13-01T00:00:00.000Z"},
               "3": {"outcome": "sent", "at": "2026-02-30T00:00:00.000Z"},
               "4": {"outcome": "sent", "at": "2026-12-01T09:00:00Z"},
               "5": {"outcome": "sent", "at": "2026-12-01T09:00:00.000Z"}}
        os.makedirs(os.path.dirname(self.path(sid)), exist_ok=True)
        with open(self.path(sid), "w") as f:
            json.dump({"v": 1, "notices": {HUMAN: bad}}, f)
        self.assertEqual(sminos.notice_receipts(self.p.id, sid), {HUMAN: {"5": bad["5"]}})

    def test_the_file_holds_at_most_receipts_max_the_oldest_by_time_dropped(self):
        sid, _ = self.live_member()
        notices = {HUMAN + "~old": {str(n): {"outcome": "sent", "at": "2026-01-01T00:00:%02d.%03dZ" % (n // 1000,
                                                                                                    n % 1000)}
                                    for n in range(1, sminos.RECEIPTS_MAX + 1)}}
        os.makedirs(os.path.dirname(self.path(sid)), exist_ok=True)
        with open(self.path(sid), "w") as f:
            json.dump({"v": 1, "notices": notices}, f)
        e = self.board(sid, "[tasks v2] the 513th")
        self.deliver(sid)
        got = self.receipts(sid)["notices"]
        self.assertEqual(sum(len(x) for x in got.values()), sminos.RECEIPTS_MAX)
        self.assertNotIn("1", got[HUMAN + "~old"], "the oldest dropped")
        self.assertIn("2", got[HUMAN + "~old"])
        self.assertEqual(self.word(sid, e), "sent")


class GroupedReceipts(ReceiptRig):
    """An operator's `send` drains what its writer owes the session: each notice of the board's it carried has the
    run's word, each it skipped `recorded`, and a frame that failed none."""

    def test_a_send_that_wakes_the_session_carries_one_and_skips_the_one_for_the_live_alone(self):
        self.bridge()
        s = self.seat()
        sid = s["current"]
        carried = self.board(sid, "[tasks v2] addressed", alias="w")
        skipped = self.board(sid, "[tasks v2] for the live alone", alias="w", wake=True, addressed=True)
        code, out = self.cli("send", "--session", sid, "w", "start over")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.word(sid, carried), "woken", "the run that woke it")
        self.assertEqual(self.word(sid, skipped), "recorded")

    def test_a_send_to_a_live_session_carries_both_sent_and_its_uncertain_write_sent_q(self):
        self.bridge()
        sid, _ = self.live_member()
        first = self.board(sid, "[tasks v2] first")
        second = self.board(sid, "[tasks v2] second", wake=True, addressed=True)
        code, out = self.cli("send", "--session", sid, sid[:8], "the operator's send")
        self.assertEqual(code, 0, out)
        self.assertEqual((self.word(sid, first), self.word(sid, second)), ("sent", "sent"))
        other, _ = self.live_member()
        e = self.board(other, "[tasks v2] uncertain")
        with Runs.uncertain_at(self, 1):
            code, out = self.cli("send", "--session", other, other[:8], "still queued")
        self.assertEqual(code, 1, out)
        self.assertEqual(self.word(other, e), "sent?")

    def test_a_send_whose_frame_fails_settles_a_stale_one_recorded_and_leaves_the_failed_owed(self):
        self.bridge()
        sid, _ = self.live_member()
        stale = self.board(sid, "[tasks v2] held for a thread it no longer fills")
        with sminos.flocked(sminos.project_path(self.p, "delivered", sid + ".lock")):
            sminos.delivered_held(self.p, sid, HUMAN, stale["seq"], str(uuidlib.uuid4()))
        failed = self.board(sid, "[tasks v2] its write fails")

        def push_live(*a, **k):
            raise sminos.SendFailed("before", "the session went away")
        with mock.patch.object(control, "push_live", push_live):
            code, out = self.cli("send", "--session", sid, sid[:8], "never handed over")
        self.assertEqual(code, 4, out)
        self.assertEqual(self.word(sid, stale), "recorded")
        self.assertIsNone(self.receipt(sid, failed))
        self.assertEqual(self.settled(sid), stale["seq"], "the failed frame stays owed")


if __name__ == "__main__":
    unittest.main()

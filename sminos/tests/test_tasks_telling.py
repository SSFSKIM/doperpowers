#!/usr/bin/env python3
"""Telling the asker now (the execution document docs/doperpowers/plans/2026-11-27-task-board-b1.md, M2's Proves;
§3's table and §5's sending), against the test engine:

- the door's decision for each row of §3's table, each kind and class, and each of `wake` true, false and null;
- each notice's form, and that none holds the title, the body, an agent's comment, the human's note, an alias or
  a subagent's name;
- a running session's notice in its inbox; a notice that may wake waking a stopped thread once; a held thread's
  answer kept as given; one for the live alone whose recipient stopped before the push, at the door and with the
  push delayed to the daemon, starting nothing; a session in no project `none`, `not-addressable`, the verdict
  still `now`;
- the tell: queued by the stand-in bridge with no notice; refused, with no socket, and unanswered, each going on
  to the subagent's-thread form; never tried for a MAWS-run session, an outcome not sent, a successor or a session
  a hand-off went on in;
- a door killed after its replace: the sending due, resolved once the minute has passed by the same line again,
  by another task's act, by the hourly duty; a refusal not tried again;
- the ended line: in the project the thread ended in, naming no session, once; `endedLine` null when nothing could
  be appended;
- the hourly duty: the prune of closed tasks and of keys, the pairs bound and pruned, the daemon's call;
- the door's tell for a session MAWS runs, brought up after the act: the notice sent and the outcome retold; a second
  tell reopening nothing sent; a sending that finds the session gone again, `none` and retold, and a later tell
  sending it; `not-running` kept and a new key asking again; `not-addressable`; `not-target`; a no-wake outcome, a
  key of another task passed over; a shown outcome still sent; the engine read afresh for a process up since the call began; a session
  at the door;
- a resolution recording only over the `due` it read;
- another session's done and reopen (B8's L28, L42): the fifth and the sixth form from the closing session's own
  process under the machine's writer, a stopped asker woken once for a blocking task's done and never for a reopen,
  a running subagent told through the bridge, nothing the session wrote in any event of the log.

Hermetic: test_wake.Engine (HOME, SMINOS_HOME and the engine's state temporary, the engine first on PATH and
checked to be); bridges are bridge_standin.py's.
Run: python3 -B sminos/tests/test_tasks_telling.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import contextlib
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

from test_threads import SCRIPTS, Killed  # noqa: E402
from test_wake import wait_for  # noqa: E402
from test_wake_delivery import FLAGS, Deliveries  # noqa: E402
from test_wake_seat import INBOX, sminos, threads  # noqa: E402
import bridge_standin  # noqa: E402
import sheet_schema  # noqa: E402

tasks = sminos.sibling_module("sminos_tasks")
CLI = os.path.join(SCRIPTS, "sminos")
SET = os.path.join(os.path.dirname(HERE), "types", "tasks")
TITLE, BODY = "Log in to the console", "Open the console and sign in."
NOTE, COMMENT, NAME = "logged in with account B", "an agent's own words", "the-reviewer"
AGENT = "a1b2c3d4e5f60718"
DAY = 86400


class Stdin:
    def __init__(self, data):
        self.buffer = io.BytesIO(data)

    def isatty(self):
        return False


class Board(Deliveries):
    """The test engine's machine with the Task Board's verbs run in this process."""

    def t(self, *argv, session=None, stdin=""):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {}), mock.patch.object(sys, "stdin", Stdin(stdin.encode())), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
            if session:
                os.environ["CLAUDE_CODE_SESSION_ID"] = session
            sminos.forget_caches()
            try:
                sminos.main(["task"] + list(argv))
                code = 0
            except SystemExit as e:
                code = e.code or 0
            finally:
                sminos.forget_caches()
        return code, out.getvalue(), err.getvalue()

    def ok(self, *argv, **kw):
        code, out, err = self.t(*argv, **kw)
        self.assertEqual(code, 0, err)
        return out

    def assign(self, session, cls="blocking", agent=False):
        more = ["--asker-agent", AGENT, "--asker-name", NAME] if agent else []
        out = self.ok("assign", "--class", cls, "--title", TITLE, "--body-file", "-", *more, session=session,
                      stdin=BODY + "\n")
        return out.split()[0]

    def act(self, verb, tid, *more, expect=0):
        code, out, err = self.t(verb, tid, *more)
        self.assertEqual(code, expect, err)
        self.assertEqual([x for x in err.splitlines() if not x.startswith("key ")], [], "nothing else said")
        return json.loads(out)

    def store(self):
        with open(tasks.state_path()) as f:
            return json.load(f)

    def outcome(self, tid="t1", n=0):
        return self.store()["tasks"][tid]["outcomes"][n]

    def notices(self, p=None):
        if p is None:
            return [e for e in self.log() if e.get("notice") == "tasks"]
        d = sminos.project_path(p, "log")
        out = []
        for name in sorted(os.listdir(d)):
            if name.endswith(".jsonl"):
                with open(os.path.join(d, name)) as f:
                    out += [json.loads(x) for x in f if x.strip()]
        return [e for e in out if e.get("notice") == "tasks"]

    def live(self, name="term-a", sid=None):
        """A terminal's process holding a session with an inbox, joined: (session, process, the inbox's file)."""
        sid = sid or str(uuidlib.uuid4())
        sid, proc = self.session(sid=sid, kind="interactive", name=name)
        sock = os.path.join(self.home, "t-%s.sock" % sid[:8])
        received = sock + ".received"
        open(received, "a").close()
        server = subprocess.Popen([sys.executable, "-B", INBOX, sock, received])
        self.addCleanup(lambda: (server.kill(), server.wait()))
        wait_for(lambda: sminos.socket_ok(sock))
        self.peer_set(proc, messagingSocketPath=sock, nameSource="user")
        self.reconcile()
        return sid, proc, received

    def asked(self, cls="blocking", agent=False):
        """A running session's task, t1: (session, process, inbox)."""
        sid, proc, received = self.live()
        self.assertEqual(self.assign(sid, cls, agent), "t1")
        return sid, proc, received

    def bridge(self, sid, **kw):
        """The session's bridge: the real child, the stand-in its mod. A Unix socket's path is bounded (104 bytes on
        macOS), so the home is named through a short link from here on, as test_sheet_contract.py names it."""
        if not os.environ["SMINOS_HOME"].startswith("/tmp/"):
            link = os.path.join(tempfile.mkdtemp(prefix="smt.", dir="/tmp"), "s")
            os.symlink(os.environ["SMINOS_HOME"], link)
            self.addCleanup(shutil.rmtree, os.path.dirname(link))
            p = mock.patch.dict(os.environ, {"SMINOS_HOME": link})
            p.start()
            self.addCleanup(p.stop)
            sminos.forget_caches()
        standin = bridge_standin.StandIn(CLI, sid, ops=["tell"], env=dict(os.environ), **kw)
        self.addCleanup(standin.stop)
        self.assertTrue(wait_for(lambda: os.path.exists(os.path.join(sminos.root(), "bridge", sid + ".sock"))))
        return standin

    def told(self, standin):
        return [c for c in standin.commands if c.get("op") == "tell"]

    def later(self, seconds):
        """tasks.clock moved on by `seconds` for the rest of the test."""
        real = time.time
        p = mock.patch.object(tasks, "clock", side_effect=lambda: real() + seconds)
        p.start()
        self.addCleanup(p.stop)

    CLAUSE = {"A": "a task you assigned",
              "B": "a task assigned by the conversation this one replaced at a /clear",
              "C": "a task your subagent %s assigned" % AGENT}

    def form(self, letter, word, tid="t1", words=""):
        """The second form (§24), written out: the human's words one JSON string, none for a done with no note."""
        said = ": %s." % json.dumps(words, ensure_ascii=False) if words else "."
        return "[tasks v2] The human %s, %s%s The task whole: sminos task show %s" % (word, self.CLAUSE[letter],
                                                                                     said, tid)

    def form1(self, letter, word, tid="t1"):
        """The first form, B1's, word for word: an outcome made before the set's version 6."""
        return "[tasks v1] The human %s, %s. Read it: sminos task show %s" % (word, self.CLAUSE[letter], tid)

    def png(self, more=b""):
        """A picture's bytes in a file of the test's: a PNG's signature and a few bytes more."""
        path = os.path.join(self.home, "shot-%s.png" % uuidlib.uuid4().hex[:8])
        with open(path, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + more)
        return path

    def assertClean(self, text, *also):
        """Nothing an agent wrote: no title, body, agent's comment, subagent's name or alias."""
        for words in (TITLE, BODY, COMMENT, NAME, "term-a", "alpha", *also):
            self.assertNotIn(words, text)


# ------------------------------------------------------------ the decision (§3's table)


def target(state, runner="terminal", project="1c0de000-0000-5000-8000-0000000000aa"):
    return {"session": "s", "thread": "t", "project": project, "state": state, "runner": runner, "wake": None,
            "why": "", "via": "self"}


class Decision(unittest.TestCase):
    def test_each_row_for_each_kind_and_class_and_each_wake(self):
        for act in ("done", "decline", "comment"):
            for cls in ("blocking", "needed", "optional"):
                for asked in (True, False, None):
                    wake = asked if asked is not None else cls == "blocking"
                    urgent = act != "decline" or cls == "blocking" or asked is True
                    rows = {
                        ("running", "terminal", True): "now" if urgent else "next-start",
                        ("running", "maws", True): "now" if urgent else "next-start",
                        ("running", "terminal", False): "now" if urgent else "next-start",
                        ("stopped", "terminal", True): "wake" if wake else "next-start",
                        ("stopped", "terminal", False): "next-start",
                        ("gone", "maws", True): "maws" if wake else "next-start",
                        ("gone", "terminal", True): "next-start",
                        ("ended", "terminal", True): "ended",
                        ("unknown", "terminal", True): "next-start",
                    }
                    for (state, runner, addressable), told in rows.items():
                        with self.subTest(act=act, cls=cls, wake=asked, state=state, runner=runner,
                                          addressable=addressable):
                            got = tasks.told_of(target(state, runner, "p" if addressable else None),
                                                {"class": cls}, {"act": act, "wake": asked}, {"wake": wake})
                            self.assertEqual(got, told)


# ------------------------------------------------------------ the notice


class Notice(Board):
    def test_a_done_reaches_a_running_session_now_in_form_a_with_its_note_and_nothing_an_agent_wrote(self):
        sid, _, received = self.asked()
        self.ok("comment", "t1", COMMENT, session=sid)
        v = self.act("done", "t1@1", "--note", NOTE)
        self.assertEqual(v["told"], "now")
        [frame] = self.received(received)
        self.assertIn(" from tasks@testhost → @you", frame.split("\n", 2)[1])
        self.assertIn(self.form("A", "marked t1 done", words=NOTE), frame)
        self.assertClean(frame)
        [e] = self.notices()
        self.assertEqual((e["kind"], e["text"], e["to"], e.get("wake")),
                         ("human", self.form("A", "marked t1 done", words=NOTE),
                          [{"session": sid, "alias": e["to"][0]["alias"]}], None),
                         "addressed, able to wake: the task is blocking")
        send = self.outcome()["send"]
        self.assertEqual({k: send[k] for k in ("state", "how", "session", "agent", "liveOnly", "answer")},
                         {"state": "sent", "how": "notice", "session": sid, "agent": None, "liveOnly": False,
                          "answer": "sent"})
        self.assertEqual(send["project"], self.p.id)
        shown = self.ok("show", "t1").splitlines()
        at = next(i for i, x in enumerate(shown) if x.strip().startswith("done ") and NOTE in x)
        delivery = json.loads(self.ok("show", "t1", "--json"))["task"]["outcomes"][0]["delivery"]
        self.assertEqual((delivery["state"], delivery["answer"]), ("delivered", "sent"))
        self.assertEqual(shown[at + 1].strip(), "a notice to [%s] that may wake: delivered %s"
                         % (sid[:8], tasks.local_time(delivery["at"])),
                         "what was sent and what became of it, beneath the act (B10: pushed at its sending)")

    def test_a_comment_with_a_file_and_no_words_is_told_in_the_third_form_quoting_nothing(self):
        sid, _, received = self.asked()
        self.act("comment", "t1", "--attach", self.png())
        want = ("[tasks v3] The human commented on t1, a task you assigned. They attached 1 file. The task whole: "
                "sminos task show t1")
        [frame] = self.received(received)
        self.assertIn(want, frame)
        self.assertNotIn("(1 file)", frame)
        [e] = self.notices()
        self.assertEqual(e["text"], want)

    def test_an_act_with_no_files_is_told_in_the_second_form_as_before(self):
        sid, _, received = self.asked()
        self.act("comment", "t1", "which one?")
        [e] = self.notices()
        self.assertEqual(e["text"], self.form("A", "commented on t1", words="which one?"))

    def test_each_kind_has_its_word_and_an_act_that_does_not_ask_is_for_the_live_alone(self):
        sid, _, received = self.live()
        for cls in ("needed", "optional", "needed"):
            self.assign(sid, cls)
        self.assertEqual(self.act("done", "t1")["told"], "now")
        self.assertEqual(self.act("comment", "t2", NOTE)["told"], "now")
        self.assertEqual(self.act("decline", "t3", "--reason", NOTE)["told"], "next-start")
        self.assertEqual(self.act("decline", "t2", "--reason", NOTE, "--wake")["told"], "now")
        self.assertEqual([e["text"] for e in self.notices()],
                         [self.form("A", "marked t1 done"), self.form("A", "commented on t2", "t2", NOTE),
                          self.form("A", "declined t2", "t2", NOTE)])
        self.assertEqual([e.get("wake") for e in self.notices()], [True, True, None],
                         "for the live alone unless the act asked for a wake")
        self.assertEqual([self.outcome("t2", n)["send"]["liveOnly"] for n in (0, 1)], [True, False])
        self.assertIsNone(self.outcome("t3")["send"], "nothing sent for a needed task's decline")
        self.assertEqual(len(self.received(received)), 3)

    def test_a_notice_that_may_wake_wakes_a_stopped_thread_once(self):
        _, sid = self.human_thread()
        self.assign(sid)
        self.assign(sid, "needed")
        v = self.act("done", "t1")
        self.assertEqual(v["told"], "wake")
        self.assertEqual(self.resumes(sid), [FLAGS], "one wake")
        [frame] = self.frames(sid)
        self.assertIn(self.form("A", "marked t1 done"), frame)
        self.assertIn(self.outcome()["send"]["answer"], ("woken", "woken?"))
        self.stop(sid)
        self.assertEqual(self.act("done", "t2")["told"], "next-start", "a needed task's act asks no wake")
        self.assertEqual(self.resumes(sid), [FLAGS], "nothing started again")

    def test_a_held_threads_answer_is_kept_as_given(self):
        _, sid = self.human_thread(mode="plan")
        self.assign(sid)
        self.assertIn("stopped, held: mode", self.ok("list"))
        self.assertEqual(self.act("done", "t1")["told"], "wake")
        self.assertEqual(self.outcome()["send"]["answer"], "held:mode")
        self.assertEqual(self.resumes(sid), [])

    def test_a_notice_for_the_live_alone_whose_recipient_stopped_before_the_push_starts_nothing(self):
        _, sid = self.human_thread()
        sid, proc, _ = self.live(sid=sid)
        self.assign(sid, "needed")
        real = tasks.send

        def stopped_first(tid, key, memo=None):
            self.end(proc)
            return real(tid, key, memo)
        with mock.patch.object(tasks, "send", side_effect=stopped_first):
            self.assertEqual(self.act("done", "t1")["told"], "now")
        send = self.outcome()["send"]
        self.assertEqual((send["liveOnly"], send["answer"]), (True, "recorded"))
        self.assertEqual(self.resumes(sid), [], "nothing started")
        self.assertEqual(self.owed(sid), [])

    def test_with_its_push_delayed_to_the_daemon_too(self):
        _, sid = self.human_thread()
        sid, proc, _ = self.live(sid=sid)
        self.assign(sid, "needed")
        with mock.patch.object(sminos, "deliver_next", return_value={"delivered": 0, "pending": 1, "outcomes": []}):
            self.assertEqual(self.act("done", "t1")["told"], "now")
        self.assertEqual(self.outcome()["send"]["answer"], "owed")
        self.end(proc)
        self.assertEqual(len(self.owed(sid)), 1, "owed to it when it stopped")
        self.tick()
        self.assertEqual(self.resumes(sid), [], "the daemon's push started nothing")
        self.assertEqual(self.owed(sid), [], "settled, recorded")

    def test_a_session_in_no_project_is_not_addressable_and_the_verdict_still_says_now(self):
        sid, _ = self.session()
        self.assign(sid)
        self.assertEqual(self.act("done", "t1")["told"], "now")
        send = self.outcome()["send"]
        self.assertEqual((send["state"], send["why"]), ("none", "not-addressable"))
        self.assertEqual(self.notices(), [])
        self.assertIn("  not sent: not-addressable", self.ok("show", "t1"))

    def test_a_machine_whose_name_no_notice_is_read_under_is_no_writer(self):
        sid, _, received = self.asked()
        with mock.patch.object(sminos, "writer_id", side_effect=lambda s=None: "_mac/%s" % (s or "human")):
            self.assertEqual(self.act("done", "t1")["told"], "now")
        self.assertEqual(self.outcome()["send"]["why"], "no-writer")
        self.assertEqual((self.notices(), self.received(received)), ([], []))


# ------------------------------------------------------------ the tell


class Tell(Board):
    def test_a_tell_the_bridge_queues_writes_no_notice(self):
        sid, _, received = self.asked(agent=True)
        standin = self.bridge(sid, results={"tell": {"sent": True}})
        self.assertEqual(self.act("done", "t1", "--note", NOTE)["told"], "now")
        [c] = self.told(standin)
        self.assertEqual((c["agentId"], c["resolvedAgentId"], c["text"]),
                         (AGENT, AGENT, self.form("A", "marked t1 done", words=NOTE)),
                         "the asker's clause, in the outcome's form")
        send = self.outcome()["send"]
        self.assertEqual({k: send[k] for k in ("state", "how", "session", "agent", "liveOnly", "answer")},
                         {"state": "sent", "how": "tell", "session": sid, "agent": AGENT, "liveOnly": True,
                          "answer": "queued"})
        self.assertEqual((self.notices(), self.received(received)), ([], []))
        self.assertIn("  told its subagent %s: queued" % AGENT, self.ok("show", "t1"))

    def test_a_running_subagent_is_told_in_the_outcomes_form_the_third_among_them(self):
        sid, _, received = self.asked(agent=True)
        self.assign(sid, agent=True)
        standin = self.bridge(sid, results={"tell": {"sent": True}})
        self.act("done", "t1", "--note", NOTE, "--attach", self.png())
        self.act("comment", "t2", "--attach", self.png())
        self.assertEqual([c["text"] for c in self.told(standin)], [
            '[tasks v3] The human marked t1 done, a task you assigned: "%s". They attached 1 file. The task whole: '
            'sminos task show t1' % NOTE,
            "[tasks v3] The human commented on t2, a task you assigned. They attached 1 file. The task whole: "
            "sminos task show t2"])
        self.assertEqual((self.notices(), self.received(received)), ([], []))

    def not_taken(self, answers=None):
        """A tell that did not take (`answers`: the stand-in's for `tell`; None: no bridge, no socket): the notice
        in the subagent's-thread form, by the table as the target then stands."""
        sid, _, received = self.asked(agent=True)
        standin = self.bridge(sid, answers={"tell": answers}) if answers is not None else None
        with mock.patch.object(tasks, "TELL_WAIT_MS", 300):
            self.assertEqual(self.act("done", "t1")["told"], "now")
        if standin is not None:
            self.assertEqual(len(self.told(standin)), 1)
        [frame] = self.received(received)
        self.assertIn(self.form("C", "marked t1 done"), frame)
        self.assertClean(frame)
        self.assertEqual(self.outcome()["send"]["how"], "notice")

    def test_a_refused_tell_goes_on_to_the_threads_form(self):
        self.not_taken({"refuse": ["unknown-agent", "agent %s is not running" % AGENT]})

    def test_an_unanswered_tell_goes_on_to_the_threads_form(self):
        self.not_taken({"unanswered": True})

    def test_a_tell_with_no_socket_goes_on_to_the_threads_form(self):
        self.not_taken()

    def test_no_tell_for_a_maws_session_or_an_outcome_not_sent(self):
        sid, _, received = self.asked(agent=True)
        self.assign(sid, "needed", agent=True)
        standin = self.bridge(sid, results={"tell": {"sent": True}})
        self.assertEqual(self.act("decline", "t2", "--reason", NOTE)["told"], "next-start")
        path = os.path.join(sminos.root(), "session-records", sid + ".json")
        # The bridge states the session's lane on its record once: over the one written here, this session would be
        # lane A's.
        self.assertTrue(wait_for(lambda: (sminos.json_at(path) or {}).get("controller")))
        sminos.write_json(path, {"owners": ["@machine"], "origin": {"kind": "maws"}, "source": "hook", "basis": "hook"})
        self.assertEqual(self.act("done", "t1")["told"], "now")
        self.assertEqual(self.told(standin), [])
        self.assertIn(self.form("C", "marked t1 done"), self.received(received)[0])

    def test_a_successor_gets_form_b_and_a_hand_off_form_c_and_no_subagent_there_is_told(self):
        s1, proc, _ = self.asked(agent=True)
        self.assign(s1, agent=True)
        tid = threads.current_record(s1)["thread"]
        self.end(proc)
        s2, _, got2 = self.live(name="term-b")
        st = self.store()
        st["successors"][s1] = {"session": s2, "thread": threads.current_record(s2)["thread"],
                                "at": tasks.stamp(time.time() - 5)}
        tasks._replace(st)
        there = self.bridge(s2, results={"tell": {"sent": True}})
        self.assertEqual(self.act("done", "t1")["told"], "now")
        [frame] = self.received(got2)
        self.assertIn(self.form("B", "marked t1 done"), frame)
        st = self.store()
        del st["successors"][s1]
        tasks._replace(st)
        s3, _, got3 = self.live(name="term-c")
        self.edit(tid, current=s3, sessions=[s1, s3])
        here = self.bridge(s3, results={"tell": {"sent": True}})
        self.assertEqual(self.act("done", "t2")["told"], "now")
        [frame] = self.received(got3)
        self.assertIn(self.form("C", "marked t2 done", "t2"), frame)
        self.assertEqual((self.told(there), self.told(here)), ([], []), "a subagent's id is its own session's")


# ------------------------------------------------------------ a sending left due


class Due(Board):
    def killed(self, cls="blocking"):
        """t1 of a running session, its done's door killed after its replace: (session, inbox, the line)."""
        sid, _, received = self.asked(cls)
        line = json.dumps({"v": 1, "key": str(uuidlib.uuid4()), "act": "done", "task": "t1", "revision": 1,
                           "text": "", "wake": None}) + "\n"
        with mock.patch.object(tasks, "send", side_effect=Killed):
            with self.assertRaises(Killed):
                self.t("act", stdin=line)
        self.assertEqual(self.outcome()["send"]["state"], "due")
        return sid, received, line

    def test_the_same_line_again_answers_the_verdict_and_resolves_the_sending_once_the_minute_has_passed(self):
        sid, received, line = self.killed()
        first = self.ok("act", stdin=line)
        self.assertEqual(json.loads(first)["told"], "now")
        self.assertEqual(self.outcome()["send"]["state"], "due", "not before the minute")
        self.assertEqual(self.received(received), [])
        self.later(61)
        self.assertEqual(self.ok("act", stdin=line), first, "the stored verdict")
        self.assertEqual(self.outcome()["send"]["state"], "sent")
        self.assertEqual(len(self.received(received)), 1)
        self.ok("act", stdin=line)
        self.assertEqual(len(self.received(received)), 1, "resolved once")

    def test_another_tasks_act_resolves_it(self):
        sid, received, _ = self.killed()
        self.assign(sid, "needed")
        self.later(61)
        self.act("decline", "t2", "--reason", NOTE)
        self.assertEqual(self.outcome()["send"]["state"], "sent")
        self.assertIn(self.form("A", "marked t1 done"), self.received(received)[0])

    def test_the_hourly_duty_resolves_it_with_no_act(self):
        sid, received, _ = self.killed()
        self.assertEqual(tasks.hourly(), [])
        self.assertEqual(self.outcome()["send"]["state"], "due", "not before the minute")
        self.later(61)
        self.assertEqual(tasks.hourly(), [])
        self.assertEqual(self.outcome()["send"]["state"], "sent")
        self.assertEqual(len(self.received(received)), 1)

    def test_a_refusal_resolves_to_none_and_is_not_tried_again(self):
        sid, _ = self.session()
        self.assign(sid)
        self.act("done", "t1")
        refused = self.outcome()["send"]
        self.assertEqual(refused["state"], "none")
        self.reconcile()
        self.later(3600)
        self.assertEqual(tasks.hourly(), [])
        self.assertEqual(self.outcome()["send"], refused)
        self.assertEqual(self.notices(), [])


    def test_a_resolver_records_only_over_the_due_it_read(self):
        """Two resolvers read one due sending; the other records first, a tell reopens it: the first records nothing
        over the reopened sending, which is the tell's."""
        sid, received, _ = self.killed()
        first = self.outcome()["send"]
        self.assertIn("seq", first, "a due carries its step's seq")
        reopened = {"state": "due", "since": tasks.stamp(time.time() + 1), "seq": self.store()["seq"] + 1}
        real = tasks._notice

        def meanwhile(task, o, target):
            st = self.store()
            st["tasks"]["t1"]["outcomes"][0].update(send=reopened, retold=reopened["since"])
            tasks._replace(st)
            return real(task, o, target)
        with mock.patch.object(tasks, "_notice", side_effect=meanwhile):
            self.assertFalse(tasks.send("t1", "t1.1"))
        self.assertEqual(self.outcome()["send"], reopened)

    def test_a_late_resolution_to_a_thread_ended_since_sends_no_notice_and_writes_its_ended_line(self):
        sid, received, line = self.killed()
        first = self.ok("act", stdin=line)
        self.edit(threads.current_record(sid)["thread"],
                  ended={"at": sminos.now(), "reason": "ended", "by": "", "pid": None})   # its process still there
        self.later(61)
        self.assertEqual(tasks.hourly(), [])
        send = self.outcome()["send"]
        self.assertEqual((send["state"], send["why"]), ("none", "not-addressable"))
        self.assertEqual(self.received(received), [], "nothing in the ended session's inbox")
        [e] = self.notices()
        self.assertEqual((e["to"], e["text"].split(";")[0]), ("*", "tasks: t1 was completed"))
        self.assertIsNotNone(self.outcome()["endedLine"])
        self.assertEqual(self.ok("act", stdin=line), first, "the verdict untouched")
        self.assertEqual(len(self.notices()), 1)

    def test_a_late_resolution_to_a_stopped_thread_whose_act_asked_no_wake_sends_nothing(self):
        _, sid = self.human_thread()
        sid, proc, _ = self.live(sid=sid)
        self.assign(sid, "needed")
        with mock.patch.object(tasks, "send", side_effect=Killed):
            with self.assertRaises(Killed):
                self.t("done", "t1")
        self.end(proc)
        self.later(61)
        self.assertEqual(tasks.hourly(), [])
        self.assertEqual(self.outcome()["send"]["why"], "not-addressable")
        self.assertEqual((self.notices(), self.resumes(sid)), ([], []))

    def test_the_acts_own_sending_reads_a_clear_written_since_its_step(self):
        s1, _, got1 = self.asked()
        s2, _, got2 = self.live(name="term-b")
        real = tasks.send

        def cleared_first(tid, key, memo=None):
            st = self.store()
            st["successors"][s1] = {"session": s2, "thread": threads.current_record(s2)["thread"],
                                    "at": tasks.stamp(time.time())}
            tasks._replace(st)
            return real(tid, key, memo)
        with mock.patch.object(tasks, "send", side_effect=cleared_first):
            self.assertEqual(self.act("done", "t1")["told"], "now")
        self.assertEqual(self.received(got1), [], "not the session left behind")
        [frame] = self.received(got2)
        self.assertIn(self.form("B", "marked t1 done"), frame)

    def test_a_store_of_a_newer_version_is_sent_nothing_however_often_it_is_tried(self):
        sid, received, line = self.killed()
        st = self.store()
        st["version"] = tasks.VERSION + 1
        tasks._replace(st)
        self.later(61)
        for _ in range(2):
            [why] = tasks.hourly()
            self.assertIn("newer than this sminos writes", why)
            code, _, err = self.t("act", stdin=line)
            self.assertEqual(code, 1)
            self.assertIn("nothing is sent", err)
        self.assertEqual((self.notices(), self.received(received)), ([], []))
        self.assertEqual(self.outcome()["send"]["state"], "due")

    def test_a_delivery_that_fails_once_the_notice_is_appended_is_owed_never_appended_again(self):
        sid, received = self.asked()[0], None
        with mock.patch.object(sminos, "deliver_next", side_effect=OSError("the delivery record")):
            self.assertEqual(self.act("done", "t1")["told"], "now")
        send = self.outcome()["send"]
        self.assertEqual((send["state"], send["answer"]), ("sent", "owed"))
        self.later(61)
        self.assertEqual(tasks.hourly(), [])
        self.assertEqual(len(self.notices()), 1, "sminos retries what it holds")


# ------------------------------------------------------------ telling again: the door's tell


class Retell(Board):
    """A session the MAWS app runs, its process gone at the human's act (told `maws`, nothing sent), brought up again
    by MAWS, which then asks the door to send what it could not (`tell`)."""

    def maws_gone(self, cls="blocking"):
        """t1 assigned by a session MAWS runs, its process gone, then done: (session, the inbox's file)."""
        sid, proc, received = self.live()
        d = os.path.join(sminos.root(), "session-records")
        os.makedirs(d, exist_ok=True)
        sminos.write_json(os.path.join(d, sid + ".json"),
                          {"owners": ["@machine"], "origin": {"kind": "maws"}, "source": "hook", "basis": "hook"})
        self.assertEqual(self.assign(sid, cls), "t1")
        self.end(proc)
        self.assertEqual(self.act("done", "t1")["told"], "maws" if cls == "blocking" else "next-start")
        self.assertIsNone(self.outcome()["send"])
        return sid, received

    def up(self, sid):
        """MAWS brings the session up: a process holds it again, with an inbox."""
        return self.live(sid=sid)[2]

    def tell(self, sid, keys=("t1.1",), key=None):
        line = {"v": 1, "key": key or str(uuidlib.uuid4()), "act": "tell", "task": "t1", "session": sid,
                "keys": list(keys)}
        out = self.ok("act", stdin=json.dumps(line) + "\n")
        return json.loads(out), line

    def waiting(self):
        return json.loads(self.ok("waiting", "--json"))["waiting"]

    def test_a_tell_once_the_session_runs_sends_the_notice_and_marks_it_retold(self):
        sid, _ = self.maws_gone()
        self.assertEqual([r["retold"] for r in self.waiting()], [None], "a waiting row says it was not retold")
        received = self.up(sid)
        v, _ = self.tell(sid)
        self.assertEqual((v["verdict"], v["told"], v["keys"]), ("applied", "now", ["t1.1"]))
        o = self.outcome()
        self.assertEqual({k: o["send"][k] for k in ("state", "how", "session", "liveOnly")},
                         {"state": "sent", "how": "notice", "session": sid, "liveOnly": False},
                         "a notice that may wake, as the outcome asked")
        self.assertIsNotNone(o["retold"])
        [frame] = self.received(received)
        self.assertIn(self.form("A", "marked t1 done"), frame)
        self.assertClean(frame)
        [row] = self.waiting()
        self.assertEqual(row["retold"], o["retold"])
        shown = json.loads(self.ok("show", "t1", "--json"))["task"]["outcomes"][0]
        self.assertEqual(shown["retold"], o["retold"])

    def test_a_second_tell_under_a_new_key_reopens_nothing(self):
        sid, _ = self.maws_gone()
        received = self.up(sid)
        self.tell(sid)
        before = self.outcome()
        v, _ = self.tell(sid)
        self.assertEqual((v["verdict"], v["keys"]), ("applied", []))
        self.assertEqual(self.outcome(), before)
        self.assertEqual(len(self.received(received)), 1)

    def test_a_tell_whose_sending_finds_the_session_gone_again_is_none_and_retold_and_may_be_told_later(self):
        sid, _ = self.maws_gone()
        sid, proc, _ = self.live(sid=sid)
        real = tasks.send

        def gone_first(tid, key, memo=None):
            self.end(proc)
            return real(tid, key, memo)
        with mock.patch.object(tasks, "send", side_effect=gone_first):
            v, _ = self.tell(sid)
        self.assertEqual(v["keys"], ["t1.1"])
        o = self.outcome()
        self.assertEqual((o["send"]["state"], o["send"]["why"]), ("none", "not-addressable"))
        self.assertIsNotNone(o["retold"])
        self.assertEqual(self.waiting()[0]["retold"], o["retold"], "the waker reads a telling again was made")
        self.assertEqual(self.notices(), [])
        start = self.ok("remind", "--session", sid)
        self.assertEqual(start.splitlines()[0], "t1.1", "the start line still names it")
        received = self.up(sid)
        self.assertEqual(self.tell(sid)[0]["keys"], ["t1.1"], "nothing was appended: a later tell may send it")
        self.assertEqual(len(self.received(received)), 1)

    def test_not_running_is_refused_and_kept_and_a_new_key_asks_again(self):
        sid, _ = self.maws_gone()
        v, line = self.tell(sid)
        self.assertEqual((v["verdict"], v["reason"]), ("refused", "not-running"))
        self.assertIsNone(self.outcome()["send"])
        self.assertNotIn("retold", self.outcome())
        received = self.up(sid)
        again = self.ok("act", stdin=json.dumps(line) + "\n")
        self.assertEqual(json.loads(again), v, "the same key answers its kept verdict")
        self.assertEqual(self.received(received), [])
        v2, _ = self.tell(sid)
        self.assertEqual(v2["keys"], ["t1.1"])
        self.assertEqual(len(self.received(received)), 1)

    def test_a_running_session_in_no_project_is_refused_not_addressable_and_kept(self):
        sid, _ = self.maws_gone()
        self.session(sid=sid)        # a process holds it, and it has not joined a project yet
        with mock.patch.object(tasks, "_membership", return_value=(None, None)):
            v, line = self.tell(sid)
        self.assertEqual((v["verdict"], v["reason"]), ("refused", "not-addressable"))
        self.assertIsNone(self.outcome()["send"])
        self.assertNotIn("retold", self.outcome(), "nothing spent on a telling that could not be addressed")
        self.assertEqual(json.loads(self.ok("act", stdin=json.dumps(line) + "\n")), v, "kept by its key")

    def test_an_outcome_whose_act_asked_no_wake_is_passed_over(self):
        sid, received = self.maws_gone("needed")      # a needed task's done: no wake, told next-start, send null
        received = self.up(sid)
        v, _ = self.tell(sid)
        self.assertEqual((v["verdict"], v["keys"]), ("applied", []))
        self.assertIsNone(self.outcome()["send"])
        self.assertEqual(self.received(received), [])

    def test_the_session_brought_up_after_the_call_began_is_read_for_the_tell_and_its_sending(self):
        """The call's start reads the engine's records before the lines; a process that comes up between is read."""
        sid, _ = self.maws_gone()
        line = json.dumps({"v": 1, "key": str(uuidlib.uuid4()), "act": "tell", "task": "t1", "session": sid,
                           "keys": ["t1.1"]}) + "\n"
        got = {}

        class Late(Stdin):
            def __init__(self, test):
                super().__init__(line.encode())
                real = self.buffer.read

                def read(*a):
                    stale = sminos._PEERS           # what the call's start read: no process holds the session
                    got["inbox"] = test.up(sid)
                    sminos._PEERS = stale           # as a separate process's reading would stay
                    return real(*a)
                self.buffer.read = read
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "stdin", Late(self)), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
            sminos.forget_caches()
            try:
                sminos.main(["task", "act"])
            finally:
                sminos.forget_caches()
        self.assertEqual(json.loads(out.getvalue())["keys"], ["t1.1"], err.getvalue())
        self.assertEqual(len(self.received(got["inbox"])), 1)

    def test_another_session_is_refused_not_target(self):
        sid, _ = self.maws_gone()
        self.up(sid)
        other, _, got = self.live(name="term-b")
        v, _ = self.tell(other)
        self.assertEqual((v["verdict"], v["reason"]), ("refused", "not-target"))
        self.assertIsNone(self.outcome()["send"])
        self.assertEqual(self.received(got), [])

    def test_a_key_not_the_tasks_is_passed_over(self):
        sid, _ = self.maws_gone()
        received = self.up(sid)
        self.assertEqual(self.tell(sid, keys=("t1.9", "t2.1"))[0]["keys"], [])
        self.assertEqual(self.received(received), [])

    def test_an_outcome_its_start_hook_marked_shown_first_is_still_sent(self):
        """MAWS's launch runs the start hook, which names the act and marks it shown before MAWS's tell: the start
        line is context and starts no turn, so the tell still sends the notice (the act read twice, as D9 allows)."""
        sid, _ = self.maws_gone()
        received = self.up(sid)
        self.assertEqual(self.ok("remind", "--session", sid).splitlines()[0], "t1.1")
        self.ok("shown", "--session", sid, "--keys", "t1.1")
        self.assertIsNotNone(self.outcome()["shown"])
        v, _ = self.tell(sid)
        self.assertEqual(v["keys"], ["t1.1"])
        self.assertEqual(self.outcome()["send"]["state"], "sent")
        self.assertEqual(len(self.received(received)), 1)
        self.assertEqual(self.tell(sid)[0]["keys"], [], "sent: never again")

    def test_a_session_at_the_door_is_refused(self):
        sid, _ = self.maws_gone()
        self.up(sid)
        line = {"v": 1, "key": str(uuidlib.uuid4()), "act": "tell", "task": "t1", "session": sid, "keys": ["t1.1"]}
        code, out, err = self.t("act", session=sid, stdin=json.dumps(line) + "\n")
        self.assertEqual((code, out), (3, ""), err)
        self.assertIsNone(self.outcome()["send"])


    def test_a_tell_of_an_outcome_made_before_version_6_tells_it_in_the_first_form(self):
        sid, _ = self.maws_gone()
        st = self.store()
        o = st["tasks"]["t1"]["outcomes"][0]
        del o["form"]
        o["text"] = st["tasks"]["t1"]["closed"]["text"] = NOTE
        tasks._replace(st)
        received = self.up(sid)
        v, _ = self.tell(sid)
        self.assertEqual(v["keys"], ["t1.1"])
        [frame] = self.received(received)
        self.assertIn(self.form1("A", "marked t1 done"), frame)
        self.assertNotIn(NOTE, frame)
        self.assertEqual([e["text"] for e in self.notices()], [self.form1("A", "marked t1 done")])

    def test_a_tell_and_its_sending_move_no_time(self):
        sid, _ = self.maws_gone()
        before = self.store()["tasks"]["t1"]["updatedAt"]
        self.up(sid)
        self.later(120)
        v, _ = self.tell(sid)
        self.assertEqual((v["keys"], self.outcome()["send"]["state"]), (["t1.1"], "sent"), "told again and sent")
        self.assertEqual(self.store()["tasks"]["t1"]["updatedAt"], before)


# ------------------------------------------------------------ the notice's forms and the human's reopen (B6's M1)


def with_files(o, n):
    """The outcome carrying n files' records."""
    o["files"] = [{"id": "%064x" % i, "name": "f%d.png" % i, "kind": "image/png", "bytes": 10} for i in range(n)]
    return o


def made(kind, text, form=2):
    """An outcome as the composer reads it: its kind, the human's words, and the form its door marked (None: none,
    as a door before the set's version 6 left it)."""
    o = {"kind": kind, "text": text}
    if form is not None:
        o["form"] = form
    return o


class Words(unittest.TestCase):
    """§24's one composer: the form is the outcome's (W8, W9)."""
    CLAUSES = (("asker", None, "a task you assigned"),
               ("successor", None, "a task assigned by the conversation this one replaced at a /clear"),
               ("subagent", AGENT, "a task your subagent %s assigned" % AGENT))
    WHOLE = " The task whole: sminos task show t7"

    def test_each_kind_and_clause_in_the_second_form_and_a_done_with_no_note(self):
        for kind, word, text in (("done", "marked t7 done", "logged in with account B"),
                                 ("declined", "declined t7", "that key is not mine to rotate"),
                                 ("comment", "commented on t7", "which one, March or April?")):
            for clause, agent, says in self.CLAUSES:
                with self.subTest(kind=kind, clause=clause):
                    self.assertEqual(tasks.notice_text(clause, "t7", made(kind, text), agent),
                                     '[tasks v2] The human %s, %s: "%s".%s' % (word, says, text, self.WHOLE))
        self.assertEqual(tasks.notice_text("asker", "t5", made("done", "")),
                         "[tasks v2] The human marked t5 done, a task you assigned. The task whole: sminos task show t5")

    def test_an_outcome_not_marked_form_2_is_told_in_the_first_form_byte_for_byte(self):
        for form in (None, 1, 4, "2", "3", True, 2.5, 3.0):
            with self.subTest(form=form):
                self.assertEqual(tasks.notice_text("asker", "t3", made("done", "logged in", form)),
                                 "[tasks v1] The human marked t3 done, a task you assigned. Read it: sminos task show t3")
        self.assertEqual(tasks.notice_text("subagent", "t4", made("comment", "which?", None), AGENT),
                         "[tasks v1] The human commented on t4, a task your subagent %s assigned. Read it: sminos task "
                         "show t4" % AGENT)

    def test_the_third_form_for_each_kind_and_clause_says_how_many_files_and_names_none(self):
        """B7's §30: the second form with one sentence more, for an outcome marked 3 whose files read."""
        for kind, word, text in (("done", "marked t8 done", "the console looks like this now"),
                                 ("declined", "declined t8", "not this one"),
                                 ("comment", "commented on t8", "this is what I see")):
            for clause, agent, says in self.CLAUSES:
                with self.subTest(kind=kind, clause=clause):
                    self.assertEqual(tasks.notice_text(clause, "t8", with_files(made(kind, text, 3), 1), agent),
                                     '[tasks v3] The human %s, %s: "%s". They attached 1 file. The task whole: '
                                     'sminos task show t8' % (word, says, text))
        for n, says in ((2, "2 files"), (8, "8 files")):
            self.assertEqual(tasks.notice_text("asker", "t8", with_files(made("done", "", 3), n)),
                             "[tasks v3] The human marked t8 done, a task you assigned. They attached %s. The task "
                             "whole: sminos task show t8" % says)

    def test_section_30s_examples_word_for_word(self):
        self.assertEqual(tasks.notice_text("subagent", "t4", with_files(made("comment", "this is what I see", 3), 1),
                                           "a1b2c3d4e5f60718"),
                         '[tasks v3] The human commented on t4, a task your subagent a1b2c3d4e5f60718 assigned: '
                         '"this is what I see". They attached 1 file. The task whole: sminos task show t4')
        self.assertEqual(tasks.notice_text("asker", "t4", with_files(made("comment", "", 3), 1)),
                         "[tasks v3] The human commented on t4, a task you assigned. They attached 1 file. The task "
                         "whole: sminos task show t4", "a comment with no words quotes nothing")
        long = "x" * 1600
        self.assertEqual(tasks.notice_text("successor", "t9", with_files(made("declined", long, 3), 1)),
                         '[tasks v3] The human declined t9, a task assigned by the conversation this one replaced at '
                         'a /clear: "%s…". They attached 1 file. Their words are cut here; the rest is in the task: '
                         'sminos task show t9' % ("x" * 1499))

    def test_a_third_form_outcome_whose_files_do_not_read_is_told_in_the_second(self):
        """Its files not a list of 1 to 8 records, each a record's shape (an id, a name, a kind and a size of their
        forms): within 1 to 8, one malformed record is enough."""
        good = {"id": "a" * 64, "name": "proof.png", "kind": "image/png", "bytes": 10}
        malformed = [{}, dict(good, id="A" * 64), dict(good, id="a" * 63), dict(good, name=""),
                     dict(good, name="a/b.png"), dict(good, name=None), dict(good, kind="text/plain"),
                     dict(good, bytes="10"), dict(good, bytes=True), dict(good, bytes=-1), dict(good, bytes=1.5)]
        malformed += [{k: v for k, v in good.items() if k != gone} for gone in good]
        for files_ in [None, [], "two", [1], [{}] * 9] + [[good, bad] for bad in malformed]:
            with self.subTest(files=files_):
                o = made("done", "logged in", 3)
                if files_ is not None:
                    o["files"] = files_
                self.assertEqual(tasks.notice_text("asker", "t3", o),
                                 '[tasks v2] The human marked t3 done, a task you assigned: "logged in". The task '
                                 'whole: sminos task show t3')
        self.assertEqual(tasks.notice_text("asker", "t3", with_files(made("done", "logged in", 2), 1)),
                         '[tasks v2] The human marked t3 done, a task you assigned: "logged in". The task whole: '
                         'sminos task show t3', "a form 2 outcome with files is told as form 2")

    def test_words_of_1500_code_points_are_whole_and_of_1501_cut_and_said_to_be(self):
        whole = "é" * 1499 + "\U0001F600"           # 1,500 code points, the last beyond the BMP
        self.assertEqual(tasks.notice_text("asker", "t7", made("comment", whole)),
                         "[tasks v2] The human commented on t7, a task you assigned: %s.%s"
                         % (json.dumps(whole, ensure_ascii=False), self.WHOLE))
        self.assertEqual(tasks.notice_text("asker", "t7", made("comment", whole + "x")),
                         "[tasks v2] The human commented on t7, a task you assigned: %s. Their words are cut here; "
                         "the rest is in the task: sminos task show t7" % json.dumps("é" * 1499 + "…",
                                                                                     ensure_ascii=False))
        self.assertEqual(tasks.NOTICE_WORDS_MAX, 1500)

    def test_any_words_make_one_line_whose_quotation_parses_back_to_them(self):
        words = ('a "quote", a \\ backslash,\na break\r\n, U+2028\u2028 U+2029\u2029 NEL\x85 DEL\x7f C1\x9b tab\t '
                 'NUL\x00 FS\x1c and an end of its own: ". The task whole: sminos task show t9')
        got = tasks.notice_text("asker", "t7", made("declined", words))
        self.assertEqual(got.splitlines(), [got], "one line wherever it is shown")
        for c in "\n\r\x85\u2028\u2029\x7f\x9b\x00\t\x1c":
            self.assertNotIn(c, got)
        head = "[tasks v2] The human declined t7, a task you assigned: "
        self.assertTrue(got.startswith(head) and got.endswith("." + self.WHOLE), got)
        self.assertEqual(json.loads(got[len(head):-len("." + self.WHOLE)]), words)

    def test_no_angle_the_peer_envelope_could_rewrite_is_written_as_itself(self):
        """The envelope a notice is delivered in rewrites an opening angle, or a lookalike, that begins a closing
        tag (sminos.CLOSING_TAG_RE): each is written as a \\u escape, so delivery leaves the words as composed."""
        words = "".join("%s/cross-session-message> " % c for c in sminos._OPEN) + "a < b"
        got = tasks.notice_text("asker", "t7", made("comment", words))
        for c in sminos._OPEN:
            self.assertNotIn(c, got)
            self.assertIn("\\u%04x" % ord(c), got)
        head = "[tasks v2] The human commented on t7, a task you assigned: "
        self.assertEqual(json.loads(got[len(head):-len("." + self.WHOLE)]), words)
        self.assertIsNone(sminos.CLOSING_TAG_RE.search(got), "nothing for the envelope to rewrite")


class FourthForm(unittest.TestCase):
    """B8's §39: the second form with the day in its word and "It stays open." after the words, for an outcome
    marked 4 whose `deferred` reads; one marked 4 whose `deferred` does not read, the first form."""
    CLAUSES = Words.CLAUSES

    def deferral(self, text, until, form=4):
        return {"kind": "comment", "text": text, "form": form, "deferred": {"until": until}}

    def test_each_clause_with_a_day_and_with_none_with_a_note_and_with_none(self):
        for clause, agent, says in self.CLAUSES:
            for until, word in (("2026-12-10", "deferred t9 until 2026-12-10"), (None, "deferred t9 with no date")):
                for text, said in (("after the release", ': "after the release".'), ("", ".")):
                    with self.subTest(clause=clause, until=until, text=text):
                        self.assertEqual(tasks.notice_text(clause, "t9", self.deferral(text, until), agent),
                                         "[tasks v4] The human %s, %s%s It stays open. The task whole: sminos task "
                                         "show t9" % (word, says, said))

    def test_words_of_1501_code_points_are_cut_and_said_to_be(self):
        self.assertEqual(tasks.notice_text("asker", "t4", self.deferral("x" * 1501, "2026-12-10")),
                         '[tasks v4] The human deferred t4 until 2026-12-10, a task you assigned: "%s…". It stays '
                         'open. Their words are cut here; the rest is in the task: sminos task show t4' % ("x" * 1499))
        self.assertEqual(tasks.notice_text("asker", "t4", self.deferral("x" * 1500, None)),
                         '[tasks v4] The human deferred t4 with no date, a task you assigned: "%s". It stays open. The '
                         'task whole: sminos task show t4' % ("x" * 1500))

    def test_an_outcome_marked_4_whose_deferred_does_not_read_is_told_in_the_first_form(self):
        first = "[tasks v1] The human commented on t9, a task you assigned. Read it: sminos task show t9"
        for damaged in (None, {}, {"until": "2026-02-30"}, {"until": "soon"}, {"until": 20261210}, "2026-12-10",
                        [None], {"untl": None}):
            with self.subTest(deferred=damaged):
                o = {"kind": "comment", "text": "after the release", "form": 4}
                if damaged is not None:
                    o["deferred"] = damaged
                self.assertEqual(tasks.notice_text("asker", "t9", o), first)
        self.assertEqual(tasks.notice_text("asker", "t9", self.deferral("x", None, form=2)),
                         '[tasks v2] The human commented on t9, a task you assigned: "x". The task whole: sminos task '
                         'show t9', "a deferred member on an outcome not marked 4 changes nothing of its form")


class Deferral(Board):
    """A deferral told by D5's table: a running asker now, for the live alone unless the line asked for the wake; a
    stopped one at its next start unless it asked; an ended one by the ended line; a running subagent by a tell."""

    def v4(self, letter, tid="t1", until=None, words=""):
        said = ": %s." % json.dumps(words, ensure_ascii=False) if words else "."
        when = "until %s" % until if until else "with no date"
        return "[tasks v4] The human deferred %s %s, %s%s It stays open. The task whole: sminos task show %s" % (
            tid, when, self.CLAUSE[letter], said, tid)

    def test_a_running_asker_is_told_now_for_the_live_alone_unless_the_line_asked(self):
        sid, _, received = self.live()
        self.assign(sid, "needed")
        self.assign(sid, "blocking")
        self.assertEqual(self.act("defer", "t1", "--until", "2099-12-10", "--note", NOTE)["told"], "now")
        self.assertEqual(self.act("defer", "t2", "--wake")["told"], "now")
        self.assertEqual([e["text"] for e in self.notices()],
                         [self.v4("A", "t1", "2099-12-10", NOTE), self.v4("A", "t2")])
        self.assertEqual([e.get("wake") for e in self.notices()], [True, None],
                         "the log's mark as for any act: set on the notice for the live alone")
        self.assertEqual([self.outcome(t)["send"]["liveOnly"] for t in ("t1", "t2")], [True, False],
                         "a deferral that did not ask is for the live alone, a blocking task's among them")
        frames = self.received(received)
        self.assertEqual(len(frames), 2)
        self.assertIn(self.v4("A", "t1", "2099-12-10", NOTE), frames[0])
        self.assertClean(frames[0])

    def test_one_for_the_live_alone_whose_asker_stopped_before_the_push_starts_nothing(self):
        _, sid = self.human_thread()
        sid, proc, _ = self.live(sid=sid)
        self.assign(sid, "blocking")
        real = tasks.send

        def stopped_first(tid, key, memo=None):
            self.end(proc)
            return real(tid, key, memo)
        with mock.patch.object(tasks, "send", side_effect=stopped_first):
            self.assertEqual(self.act("defer", "t1")["told"], "now")
        self.assertTrue(self.outcome()["send"]["liveOnly"])
        self.assertEqual(self.resumes(sid), [], "nothing started")

    def test_a_stopped_asker_reads_it_at_its_next_start_unless_the_line_asked(self):
        _, sid = self.human_thread()
        self.assign(sid)
        self.assign(sid)
        self.assertEqual(self.act("defer", "t1")["told"], "next-start", "a blocking task's deferral asks no wake")
        self.assertIsNone(self.outcome("t1")["send"])
        self.assertEqual(self.resumes(sid), [])
        self.assertEqual(self.act("defer", "t2", "--until", "2099-12-10", "--wake")["told"], "wake")
        self.assertEqual(self.resumes(sid), [FLAGS], "one wake, asked for")
        [frame] = self.frames(sid)
        self.assertIn(self.v4("A", "t2", "2099-12-10"), frame)

    def test_an_ended_asker_gets_the_ended_line(self):
        sid, proc, _ = self.asked("needed")
        tid = threads.current_record(sid)["thread"]
        self.end(proc)
        self.edit(tid, ended={"at": sminos.now(), "reason": "ended", "by": "", "pid": None})
        self.assertEqual(self.act("defer", "t1", "--until", "2099-12-10")["told"], "ended")
        [e] = self.notices()
        self.assertEqual(e["text"], "tasks: t1 was deferred; the conversation that assigned it has ended. It is on "
                                    "the board: sminos task show t1")

    def test_a_running_subagent_is_told_in_the_fourth_form_by_a_tell(self):
        sid, _, received = self.asked(agent=True)
        standin = self.bridge(sid, results={"tell": {"sent": True}})
        self.act("defer", "t1", "--until", "2099-12-10", "--note", NOTE)
        self.assertEqual([c["text"] for c in self.told(standin)], [self.v4("A", "t1", "2099-12-10", NOTE)],
                         "the asker's clause in the fourth form")
        self.assertEqual((self.notices(), self.received(received)), ([], []))

    def test_an_undefer_tells_nobody(self):
        sid, _, received = self.asked("needed")
        self.act("defer", "t1", "--until", "2099-12-10")
        before = (len(self.notices()), len(self.received(received)))
        self.assertEqual(self.act("undefer", "t1")["verdict"], "applied")
        self.assertEqual((len(self.notices()), len(self.received(received))), before)


class SessionClosing(Board):
    """B8's L28 and L42 against the test engine: another session's done and reopen are told from that session's own
    process (its CLAUDE_CODE_SESSION_ID set) by the door's sending, written under the machine's writer as the
    human's acts are, quoting nothing the session wrote; a reopen never wakes and never starts a stopped thread."""

    SAID = "a session's own words: rotate the key at 03:00"

    def v5(self, tid, letter="A"):
        return "[tasks v5] Another session marked %s done, %s. Its note is in the task: sminos task show %s" % (
            tid, self.CLAUSE[letter], tid)

    def v6(self, tid, letter="A"):
        return "[tasks v6] Another session reopened %s, %s. Its comment is in the task: sminos task show %s" % (
            tid, self.CLAUSE[letter], tid)

    def by_another(self, verb, tid):
        """`verb` (done or reopen) of `tid` by a session that neither asked it nor runs: (its output, its errors)."""
        more = ["--note", self.SAID] if verb == "done" else ["--comment", self.SAID]
        code, out, err = self.t(verb, tid, *more, session=str(uuidlib.uuid4()))
        self.assertEqual(code, 0, err)
        return out, err

    def assertNothingSaid(self):
        self.assertEqual([e for e in self.log() if self.SAID in json.dumps(e, ensure_ascii=False)], [],
                         "the session's words are in no event of the log")

    def test_another_sessions_done_reaches_a_running_asker_as_the_machines_notice_in_the_fifth_form(self):
        sid, _, received = self.asked()
        self.assign(sid, "needed")
        self.assign(sid, "needed")
        self.assertEqual(self.by_another("done", "t1"), ("t1 done\n", ""))
        self.assertEqual(self.by_another("done", "t2"), ("t2 done\n", ""))
        self.act("done", "t3")
        notices = self.notices()
        self.assertEqual([e["text"] for e in notices],
                         [self.v5("t1"), self.v5("t2"), self.form("A", "marked t3 done", "t3")])
        self.assertEqual([e.get("wake") for e in notices], [None, True, True],
                         "a blocking task's may wake; a needed task's is for the live alone")
        self.assertEqual(len({e["writer"] for e in notices}), 1, "the machine's writer, as for the human's done")
        frames = self.received(received)
        self.assertEqual(len(frames), 3)
        self.assertIn(" from tasks@testhost → @you", frames[0].split("\n", 2)[1])
        self.assertIn(self.v5("t1"), frames[0])
        self.assertClean(frames[0], self.SAID)
        self.assertEqual([self.outcome(t)["send"]["liveOnly"] for t in ("t1", "t2")], [False, True])
        self.assertNothingSaid()

    def test_a_stopped_asker_is_woken_once_for_a_blocking_tasks_done_and_not_for_a_needed_ones(self):
        _, sid = self.human_thread()
        self.assign(sid)
        self.assign(sid, "needed")
        self.by_another("done", "t1")
        self.assertEqual(self.resumes(sid), [FLAGS], "one wake")
        [frame] = self.frames(sid)
        self.assertIn(self.v5("t1"), frame)
        self.assertFalse(self.outcome("t1")["send"]["liveOnly"])
        self.stop(sid)
        self.by_another("done", "t2")
        self.assertIsNone(self.outcome("t2")["send"], "a needed task's done is read at the next start")
        self.assertEqual(self.resumes(sid), [FLAGS], "nothing started again")
        self.assertNothingSaid()

    def test_a_running_subagent_is_told_through_the_bridge_in_the_askers_clause(self):
        sid, _, received = self.asked(agent=True)
        standin = self.bridge(sid, results={"tell": {"sent": True}})
        self.by_another("done", "t1")
        self.assertEqual([c["text"] for c in self.told(standin)], [self.v5("t1")])
        self.assertEqual((self.notices(), self.received(received)), ([], []))

    def test_where_the_bridge_refuses_the_thread_is_sent_the_subagents_clause(self):
        sid, _, received = self.asked(agent=True)
        standin = self.bridge(sid, answers={"tell": {"refuse": ["unknown-agent", "agent %s is not running" % AGENT]}})
        with mock.patch.object(tasks, "TELL_WAIT_MS", 300):
            self.by_another("done", "t1")
        self.assertEqual(len(self.told(standin)), 1)
        [frame] = self.received(received)
        self.assertIn(self.v5("t1", "C"), frame)
        self.assertClean(frame, self.SAID)

    def test_another_sessions_reopen_is_sent_to_a_running_asker_for_the_live_alone(self):
        sid, _, received = self.asked()
        self.act("done", "t1")
        self.assertEqual(self.by_another("reopen", "t1"), ("t1 reopened: revision 2\n", ""))
        e = self.notices()[-1]
        self.assertEqual((e["text"], e.get("wake")), (self.v6("t1"), True))
        frames = self.received(received)
        self.assertEqual(len(frames), 2)
        self.assertIn(self.v6("t1"), frames[1])
        self.assertClean(frames[1], self.SAID)
        self.assertTrue(self.outcome("t1", 1)["send"]["liveOnly"])
        self.assertNothingSaid()

    def test_another_sessions_reopen_starts_no_stopped_asker(self):
        _, sid = self.human_thread()
        self.assign(sid)
        self.act("done", "t1")
        self.assertEqual(self.resumes(sid), [FLAGS], "the human's done of a blocking task woke it")
        self.stop(sid)
        self.by_another("reopen", "t1")
        o = self.outcome("t1", 1)
        self.assertEqual((o["form"], o["wake"], o["send"]), (6, False, None))
        self.assertEqual(self.resumes(sid), [FLAGS], "nothing started")

    def test_a_reopens_notice_whose_asker_stopped_before_the_push_starts_nothing(self):
        _, sid = self.human_thread()
        sid, proc, _ = self.live(sid=sid)
        self.assign(sid, "needed")
        self.act("done", "t1")
        real = tasks.send

        def stopped_first(tid, key, memo=None):
            self.end(proc)
            return real(tid, key, memo)
        with mock.patch.object(tasks, "send", side_effect=stopped_first):
            self.by_another("reopen", "t1")
        send = self.outcome("t1", 1)["send"]
        self.assertEqual((send["state"], send.get("why")), ("none", "not-addressable"),
                         "the sending reads the target as it stands then: stopped, and the outcome asks no wake")
        self.assertEqual(self.resumes(sid), [], "nothing started")
        self.assertEqual(self.owed(sid), [])


class Forms(Board):
    """W9: an outcome a door before the set's version 6 made is told in the first form, whoever sends it and
    whenever, and its note goes into no event of the log."""

    def old_due(self):
        """t1 of a running session done with a note, its door killed after its replace, then the outcome as an
        older door would have made it (no `form`): (session, inbox)."""
        sid, _, received = self.asked()
        with mock.patch.object(tasks, "send", side_effect=Killed):
            with self.assertRaises(Killed):
                self.t("done", "t1", "--note", NOTE)
        st = self.store()
        self.assertEqual(st["tasks"]["t1"]["outcomes"][0].pop("form"), 2, "this door marks its outcomes")
        tasks._replace(st)
        return sid, received

    def assertOnlyTheFirstForm(self, received):
        [frame] = self.received(received)
        self.assertIn(self.form1("A", "marked t1 done"), frame)
        [e] = self.notices()
        self.assertEqual(e["text"], self.form1("A", "marked t1 done"), "byte for byte what B1's composer writes")
        self.assertEqual([x for x in self.log() if NOTE in json.dumps(x, ensure_ascii=False)], [],
                         "the note is in no event of the log")
        self.assertNotIn(NOTE, frame)

    def test_by_the_doors_next_call(self):
        sid, received = self.old_due()
        self.assign(sid, "needed")
        self.later(61)
        self.act("decline", "t2", "--reason", "not now")
        self.assertEqual(self.outcome()["send"]["state"], "sent")
        self.assertOnlyTheFirstForm(received)

    def test_by_the_hourly_duty(self):
        sid, received = self.old_due()
        self.later(61)
        self.assertEqual(tasks.hourly(), [])
        self.assertOnlyTheFirstForm(received)


class Reopened(Board):
    """R19, W2 to W4: the human's reopen makes no outcome, tells nobody and recalls nothing."""

    def keys_and_sendings(self):
        return {tid: [(o["key"], o["send"], o["shown"], o.get("retold")) for o in t["outcomes"]]
                for tid, t in self.store()["tasks"].items()}

    def test_a_reopen_makes_no_outcome_and_no_notice_and_the_done_still_waits(self):
        _, sid = self.human_thread()
        self.assign(sid, "needed")
        self.assign(sid)
        self.assertEqual(self.act("done", "t2")["told"], "wake", "a notice in the project's log beforehand")
        self.stop(sid)
        self.assertEqual(self.act("done", "t1", "--note", NOTE)["told"], "next-start")
        before, notices = self.keys_and_sendings(), [(e["writer"], e["seq"]) for e in self.notices()]
        resumes = self.resumes(sid)
        self.assertEqual(len(notices), 1)
        code, out, _ = self.t("reopen", "t1", "--reason", "the old key still works")
        self.assertEqual((code, json.loads(out)["verdict"]), (0, "applied"))
        line = {"v": 1, "key": str(uuidlib.uuid4()), "act": "reopen", "task": "t2", "revision": 1, "text": ""}
        v = json.loads(self.ok("act", stdin=json.dumps(line) + "\n"))
        self.assertEqual(sorted(v), ["act", "key", "revision", "state", "task", "v", "verdict"], "no outcome, no told")
        self.assertEqual(self.keys_and_sendings(), before, "the keys they had and no other, each sending as it was")
        self.assertEqual([(e["writer"], e["seq"]) for e in self.notices()], notices, "no tasks notice it did not hold")
        self.assertEqual(self.resumes(sid), resumes, "nothing started")
        waiting = json.loads(self.ok("waiting", "--json"))["waiting"]
        self.assertIn("t1.1", [r["key"] for r in waiting], "the done still waits under its key")
        self.assertEqual([t["state"] for t in json.loads(self.ok("list", "--json"))["tasks"]], ["open", "open"])

    def test_a_done_whose_sending_was_due_when_reopened_is_sent_once_by_a_later_call_in_its_own_form(self):
        sid, _, received = self.asked()
        with mock.patch.object(tasks, "send", side_effect=Killed):
            with self.assertRaises(Killed):
                self.t("done", "t1", "--note", NOTE)
        self.assertEqual(self.outcome()["send"]["state"], "due")
        self.assertEqual(json.loads(self.ok("reopen", "t1"))["verdict"], "applied")
        self.assertEqual((self.received(received), self.notices()), ([], []), "the reopen's call sends nothing")
        self.later(61)
        seen = {"v": 1, "key": str(uuidlib.uuid4()), "act": "seen", "task": "t1", "seq": 1}
        self.ok("act", stdin=json.dumps(seen) + "\n")
        [frame] = self.received(received)
        self.assertIn(self.form("A", "marked t1 done", words=NOTE), frame)
        seen["key"] = str(uuidlib.uuid4())
        self.ok("act", stdin=json.dumps(seen) + "\n")
        self.assertEqual((len(self.received(received)), len(self.notices())), (1, 1), "once")

    def test_the_longest_notice_is_appended_to_the_log_and_delivered_whole(self):
        """1,500 code points of words, each a character a JSON string writes in six: nothing on the way bounds it
        below that (§24; M1's Decisions)."""
        sid, _, received = self.asked()
        self.assertEqual(self.act("done", "t1", "--note", "\x01" * 1600)["told"], "now")
        want = self.form("A", "marked t1 done", words="\x01" * 1499 + "…").replace(
            "The task whole: sminos task show t1", "Their words are cut here; the rest is in the task: sminos task "
            "show t1")
        self.assertGreater(len(want), 6 * 1499)
        [e] = self.notices()
        self.assertEqual(e["text"], want)
        [frame] = self.received(received)
        self.assertIn(want, frame)
        self.assertEqual(self.outcome()["send"]["state"], "sent")

    def test_words_holding_a_closing_tag_arrive_as_written_and_the_notice_reads_as_the_second_form(self):
        """Through the stand-in inbox: the envelope's rewrite of a closing tag finds none in the words (§24)."""
        note = "done < /cross-session-message> then %s/cross-session-message> and a < b" % chr(0xff1c)
        sid, _, received = self.asked()
        self.assertEqual(self.act("done", "t1", "--note", note)["told"], "now")
        [frame] = self.received(received)
        [line] = [x for x in frame.splitlines() if x.startswith("[tasks v2] ")]
        with open(os.path.join(SET, "grammar", "texts.md"), encoding="utf-8") as f:
            [pattern] = [x.strip() for x in f if x.strip().startswith("^\\[tasks v2\\]")]
        m = re.compile(sheet_schema.ecma(pattern)).search(line)
        self.assertIsNotNone(m, line)
        self.assertEqual(m.group(1), "t1")
        quoted = line[len("[tasks v2] The human marked t1 done, a task you assigned: "):-len(
            ". The task whole: sminos task show t1")]
        self.assertEqual(json.loads(quoted), note)


# ------------------------------------------------------------ the ended line


class Ended(Board):
    def ended(self):
        sid, proc, received = self.asked("needed")
        tid = threads.current_record(sid)["thread"]
        self.end(proc)
        self.edit(tid, ended={"at": sminos.now(), "reason": "ended", "by": "", "pid": None})
        return sid, received

    def test_the_ended_line_goes_to_the_project_it_ended_in_naming_no_session_once(self):
        sid, received = self.ended()
        v = self.act("done", "t1", "--note", NOTE)
        self.assertEqual(v["told"], "ended")
        [e] = self.notices()
        self.assertEqual((e["text"], e["to"]), (
            "tasks: t1 was completed; the conversation that assigned it has ended. It is on the board: sminos task "
            "show t1", "*"))
        self.assertNotIn(sid[:8], json.dumps(e))
        self.assertIsNotNone(self.outcome()["endedLine"])
        self.assertIsNone(self.outcome()["send"])
        self.later(61)
        self.assertEqual(tasks.hourly(), [])
        self.assertEqual(len(self.notices()), 1, "once")
        self.assertEqual(self.resumes(sid), [])

    def successor_opens_in_another_project_first(self, s1):
        """A /clear's successor of s1, not alive (unbound, no process), opened in another project in the instant
        between the decision that the target ended and the ended line's append: (that project, the successor)."""
        other = self.repo("other")
        q = self.project_of(other)
        s2 = str(uuidlib.uuid4())
        st = self.store()
        st["successors"][s1] = {"session": s2, "thread": None, "at": tasks.stamp(time.time() - 5)}
        tasks._replace(st)
        real = tasks.write_ended_line

        def opened_first(*a):
            self.session(root=other, sid=s2, name="term-b")
            self.reconcile(q)
            return real(*a)
        p = mock.patch.object(tasks, "write_ended_line", side_effect=opened_first)
        p.start()
        self.addCleanup(p.stop)
        return q, s2

    def test_the_acts_ended_line_goes_to_the_project_of_the_target_that_decided_it(self):
        s1, _ = self.ended()
        q, _ = self.successor_opens_in_another_project_first(s1)
        self.assertEqual(self.act("done", "t1")["told"], "ended")
        self.assertEqual(len(self.notices()), 1, "in the project the conversation ended in")
        self.assertEqual(self.notices(q), [], "not the successor's, which opened after the decision")

    def test_a_late_resolutions_ended_line_goes_to_the_project_of_the_target_it_read(self):
        sid, proc, received = self.asked("needed")
        tid = threads.current_record(sid)["thread"]
        with mock.patch.object(tasks, "send", side_effect=Killed):
            with self.assertRaises(Killed):
                self.t("done", "t1")
        self.end(proc)
        self.edit(tid, ended={"at": sminos.now(), "reason": "ended", "by": "", "pid": None})
        q, _ = self.successor_opens_in_another_project_first(sid)
        self.later(61)
        self.assertEqual(tasks.hourly(), [])
        self.assertEqual(self.outcome()["send"]["why"], "not-addressable")
        self.assertEqual(len(self.notices()), 1)
        self.assertEqual(self.notices(q), [])
        self.assertIsNotNone(self.outcome()["endedLine"])

    def test_ended_line_stays_null_when_nothing_could_be_appended(self):
        self.ended()
        with mock.patch.object(sminos, "writer_id", side_effect=lambda s=None: "_mac/%s" % (s or "human")):
            self.assertEqual(self.act("done", "t1")["told"], "ended")
        self.assertIsNone(self.outcome()["endedLine"])
        self.assertEqual(self.notices(), [])


# ------------------------------------------------------------ the hourly duty


class Hourly(Board):
    def test_a_closed_task_past_30_days_goes_with_its_keys_unless_an_outcome_waits(self):
        sid, _ = self.session()
        self.assign(sid)
        self.assign(sid)
        self.act("done", "t1")
        self.act("done", "t2")
        shown = json.dumps({"v": 1, "key": str(uuidlib.uuid4()), "act": "shown", "task": "t1", "session": sid,
                            "keys": ["t1.1"]})
        self.assertEqual(json.loads(self.ok("act", stdin=shown + "\n"))["keys"], ["t1.1"])
        self.assertEqual(len(self.store()["applied"]), 3)
        self.later(29 * DAY)
        tasks.hourly()
        self.assertEqual(sorted(self.store()["tasks"]), ["t1", "t2"], "not yet 30 days")
        self.later(31 * DAY)
        tasks.hourly()
        s = self.store()
        self.assertEqual(sorted(s["tasks"]), ["t2"], "t2's outcome still waits")
        self.assertEqual([v["task"] for v in s["applied"].values()], ["t2"], "t1's keys, the shown's among them")

    def closed_and_shown(self):
        sid, _ = self.session()
        self.assign(sid)
        self.act("done", "t1")
        shown = json.dumps({"v": 1, "key": str(uuidlib.uuid4()), "act": "shown", "task": "t1", "session": sid,
                            "keys": ["t1.1"]})
        self.ok("act", stdin=shown + "\n")
        return sid

    def test_a_closed_task_whose_outcomes_do_not_read_stays_and_keeps_its_exemption(self):
        self.closed_and_shown()
        st = self.store()
        st["tasks"]["t1"]["outcomes"].append("not a record")
        tasks._replace(st)
        self.assertIn("could not be read", tasks.keeps("any", 3 * DAY))
        self.later(31 * DAY)
        tasks.hourly()
        self.assertIn("t1", self.store()["tasks"])
        self.assertIn("could not be read", tasks.keeps("any", 3 * DAY), "the exemption still holds")

    def test_a_closed_task_with_a_sending_still_due_stays(self):
        self.closed_and_shown()
        st = self.store()
        st["tasks"]["t1"]["outcomes"][0]["send"] = {"state": "due", "since": tasks.stamp(time.time())}
        tasks._replace(st)
        self.later(31 * DAY)
        with mock.patch.object(tasks, "send", side_effect=OSError("the log")):
            [why] = tasks.hourly()
        self.assertIn("left due", why)
        self.assertIn("t1", self.store()["tasks"])

    def test_an_unknown_ids_key_goes_after_30_days(self):
        sid, _ = self.session()
        self.assign(sid)
        self.act("done", "t9", expect=3)
        self.later(31 * DAY)
        self.act("done", "t8", expect=3)
        tasks.hourly()
        self.assertEqual(sorted(v["task"] for v in self.store()["applied"].values()), ["t8"])

    def test_pairs_are_bound_and_those_in_no_chain_go(self):
        s1, proc, _ = self.asked()
        self.end(proc)
        s2, _, _ = self.live(name="term-b")
        s8, s9 = str(uuidlib.uuid4()), str(uuidlib.uuid4())
        st = self.store()
        at = tasks.stamp(time.time() - 5)
        st["successors"][s1] = {"session": s2, "thread": None, "at": at}
        st["successors"][s8] = {"session": s9, "thread": None, "at": at}
        tasks._replace(st)
        self.assertEqual(tasks.hourly(), [])
        s = self.store()["successors"]
        self.assertEqual(sorted(s), [s1], "a pair no task's chain passes through goes")
        self.assertEqual(s[s1]["thread"], threads.current_record(s2)["thread"], "bound")
        self.assertEqual(self.ok("show", "t1", "--json").count('"via":"cleared"'), 1)

    def test_the_daemon_calls_it_hourly_and_says_a_failure_in_its_log(self):
        with mock.patch.object(tasks, "hourly", side_effect=OSError("the disk")), \
                mock.patch.object(self.daemon, "_OVERRIDES_SWEPT", 0):
            self.daemon.override_duty()
        self.assertIn("tasks: OSError: the disk", self.daemon_log())


if __name__ == "__main__":
    unittest.main(verbosity=1)

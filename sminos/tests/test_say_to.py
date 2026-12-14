#!/usr/bin/env python3
"""SendMessage's route into sminos, `say --to` (the sminos agent tools spec,
docs/doperpowers/specs/2026-12-12-sminos-agent-tools-design.md, B2 to B4 and
acceptance A1 to A5), against the test engine:

- the recipients apart from the text: every tag `say` takes, the agent
  address, the scope tokens and the log token, each refused whole before
  anything is sent when it is none of those; a body never read for an address;
- only a session says it, named whole; a call with none is refused, never
  the operator's;
- several recipients, each its own outcome: one retired is that one's refusal
  and the others are delivered;
- a subagent of a session: into its queue through the bridge (`peer-tell`),
  its label off, in peer form with a reply line naming the sender; a session
  woken first; a definite non-delivery (no bridge, the bridge refusing) to the
  main loop, labelled; a bridge that does not answer is not known, settled,
  sent by no other route; two subagents of one session two recipients; an
  address of a seat's earlier occupant stale; an older copy, which knows no
  subagents, delivering the labelled text to the main loop;
- a reply's address: a subagent's message answered into that subagent, by
  SendMessage first and by Bash on the reply line's last line (whose shape
  MAWS reads), the Bash form routed as SendMessage's is.

Hermetic: test_wake_delivery.Deliveries (test_wake.Engine: HOME,
SMINOS_HOME and the engine's state temporary, the engine first on PATH).
Run: python3 -B sminos/tests/test_say_to.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import re
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from test_wake_delivery import Deliveries  # noqa: E402
from test_wake_seat import sminos, threads  # noqa: E402
import sminos_control as control  # noqa: E402

AGENT, AGENT2 = "a50a3cc217bc7d7f2", "a7f00d1e2c3b4a596"
# MAWS's reading of the reply line (src/shared/engine/peer-envelope.ts, SMINOS_REPLY_LINE): the last line, whole.
MAWS_REPLY_LINE = re.compile(r'(?:^|\n)\[To reply, run in Bash: /[^\n"]*/sminos say "@[^\s"/]+/[^\s"/]+ '
                             r'<your reply>"\]$')


class Parse(unittest.TestCase):
    def kinds(self, to):
        return [(t["kind"], t["raw"]) for t in sminos.parse_to(to)]

    def test_each_token(self):
        sid = "0d2e7b6a-1111-4222-8333-444455556666"
        toks = sminos.parse_to('@rover @"a b" @rover#1a2b @1a2b3c4d @proj/rover @proj/%s.%s @%s.%s' % (
            sid, AGENT, sid, AGENT))
        self.assertEqual([t["kind"] for t in toks], ["tag"] * 7)
        self.assertEqual(toks[1]["name"], "a b")
        self.assertEqual((toks[2]["name"], toks[2]["short"]), ("rover", "1a2b"))
        self.assertEqual((toks[4]["project"], toks[4]["name"]), ("proj", "rover"))
        self.assertEqual((toks[5]["project"], toks[5]["session"], toks[5]["agent"]), ("proj", sid, AGENT))
        self.assertEqual((toks[6]["project"], toks[6]["session"], toks[6]["agent"]), ("", sid, AGENT))
        self.assertNotIn("agent", toks[0])
        self.assertEqual(self.kinds("@org @project:a @project:b @machine:mini @here @state:idle"),
                         [("scope", "@org"), ("scope", "@project:a"), ("scope", "@project:b"),
                          ("scope", "@machine:mini"), ("scope", "@here"), ("scope", "@state:idle")])
        self.assertEqual(sminos.parse_to("@log")[0]["channel"], "")
        self.assertEqual(sminos.parse_to("@log:desk")[0]["channel"], "desk")
        self.assertEqual(self.kinds("@all"), [("tag", "@all")])

    def test_anything_else_refuses_the_whole_call(self):
        for to in ("worker", "@rover worker", "worker @rover", "@", "@log @rover", "@org @rover", "@all @rover",
                   "@log:", "@project:", '@"open', "@rover,", "@a/b/c", ""):
            with self.subTest(to=to), self.assertRaises(ValueError):
                sminos.parse_to(to)

    def test_the_new_words_and_an_agent_addresses_shape_are_no_alias(self):
        for alias in ("org", "here", "log", "all", "human", "0d2e7b6a-1111-4222-8333-444455556666.a1"):
            self.assertTrue(sminos.alias_refused(alias), alias)
        self.assertEqual(sminos.alias_refused("rover"), "")

    def test_the_label_comes_off_where_it_stands(self):
        text = "[sminos chat p 1a:3 from x → @you]\n%s\nhello" % sminos.agent_label(AGENT)
        self.assertEqual(sminos.agent_body(text, AGENT), "[sminos chat p 1a:3 from x → @you]\nhello")
        self.assertEqual(sminos.agent_body("no label", AGENT), "no label")

    def test_the_reply_line_names_sendmessage_first_and_keeps_the_line_maws_reads(self):
        sid = "0d2e7b6a-1111-4222-8333-444455556666"
        plain = sminos.reply_line(sid, "proj")
        first, last = plain.split("\n")
        self.assertEqual(first, '[To reply with SendMessage: to "@proj/0d2e7b6a"]')
        self.assertRegex("\n" + last, MAWS_REPLY_LINE)
        agent = sminos.reply_line(sid, "proj", AGENT)
        self.assertEqual(agent.split("\n")[0], '[To reply with SendMessage: to "@proj/%s.%s"]' % (sid, AGENT))
        self.assertRegex("\n" + agent.split("\n")[1], MAWS_REPLY_LINE)


class Rig(Deliveries):
    def setUp(self):
        super().setUp()
        self.told = []        # each peer-tell the bridge was sent: (session, body)
        self.bridge = {}      # session: how its bridge answers (None: no bridge)
        real = control.post_command

        def post(path, body, wait_ms=control.COMMAND_WAIT_MS):
            if body.get("op") != "peer-tell":
                return real(path, body, wait_ms)
            session = os.path.basename(path)[:-len(".sock")]
            how = self.bridge.get(session)
            if how is None:
                return None
            self.told.append((session, body))
            if how == "silent":
                raise control.Unanswered("timed out")
            if how == "ok":
                return 200, {"ok": True, "result": {"sent": True}}
            if isinstance(how, tuple):   # an answer as given: (status, body)
                return how
            return 200, {"ok": False, "error": how, "code": "refused"}
        patcher = mock.patch.object(control, "post_command", post)
        patcher.start()
        self.addCleanup(patcher.stop)

    def to(self, to, text, sender, agent=""):
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": sender}):
            return self.cli("say", "--to", to, *(["--from-agent", agent] if agent else []), text)

    def live(self, name):
        """A live session its human opened, with an inbox: (session, its inbox's file)."""
        sid = str(__import__("uuid").uuid4())
        received = self.terminal(sid, name)
        self.reconcile()
        return sid, received

    def events(self, text):
        return [e for e in self.log() if text in str(e.get("text"))]

    def lines(self, out):
        return [ln for ln in out.splitlines() if ": " in ln and not ln.startswith(("recorded ", "copy ", "sminos:"))]


class Sessions(Rig):
    """A1, A2, A3: sessions, several recipients, scopes, the log and the body."""

    def test_the_hints_address_is_one_that_reaches_that_session_never_a_scope_or_the_log(self):
        # B2: the line the mod adds to the engine's refusal of a name sminos knows. A session its human opened may
        # hold an alias `say --to` reads as a broadcast or the log; the hint names it by an address read back.
        a = self.live_sender("sender-a")
        rover, _ = self.live("rover")
        org, obox = self.live("org")
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": a}):
            code, out = self.cli("who", "--address", "@rover")
            self.assertEqual((code, out.strip()), (0, "@rover"), out)
            code, out = self.cli("who", "--address", "@org")
        self.assertEqual(code, 0, out)
        self.assertEqual(out.strip(), "@%s/org" % self.p.id, "never @org, which is every session of the org")
        code, sent = self.to(out.strip(), "for org alone", a)
        self.assertEqual(code, 0, sent)
        self.assertEqual(len(self.received(obox)), 1)
        self.assertEqual(len(self.events("for org alone")), 1)

    def test_a_live_seat_gets_it_as_this_sessions_peer_message_with_a_sendmessage_reply_line(self):
        a = self.live_sender("sender-a")
        rover, box = self.live("rover")
        code, out = self.to("@rover", "look at this", a)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.lines(out), ["rover: sent"])
        [frame] = self.received(box)
        self.assertIn("look at this", frame)
        self.assertIn('[To reply with SendMessage: to "@%s/%s"]' % (self.p.id, a[:8]), frame)
        [e] = self.events("look at this")
        self.assertEqual((e["kind"], e["text"], e["from"]), ("say", "look at this", "sender-a"),
                         "this session's peer message, never the human's words, its text the body alone")
        self.assertNotIn("from_agent", e)

    def test_a_stopped_session_is_woken_by_it(self):
        a = self.live_sender("sender-a")
        tid, sid = self.human_thread()
        code, out = self.to("@%s" % sid[:8], "wake up", a)
        self.assertEqual(code, 0, out)
        [said] = self.lines(out)
        self.assertTrue(said.endswith(": sent (woken)"), out)
        self.assertEqual(len(self.frames(sid)), 1)

    def test_with_no_session_to_name_nothing_is_sent(self):
        rover, box = self.live("rover")
        os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
        code, out = self.cli("say", "--to", "@rover", "hi")
        self.assertEqual(code, sminos.EXIT_USAGE, out)
        self.assertIn("never taken as the operator's", out)
        self.assertEqual(self.received(box), [])
        self.assertEqual(self.events("hi"), [])

    def test_several_recipients_each_with_its_outcome_and_one_retired_refused_alone(self):
        a = self.live_sender("sender-a")
        rover, rbox = self.live("rover")
        scout, sbox = self.live("scout")
        code, out = self.to("@rover @scout", "to both", a)
        self.assertEqual(code, 0, out)
        self.assertEqual(sorted(self.lines(out)), ["rover: sent", "scout: sent"])
        self.assertEqual((len(self.received(rbox)), len(self.received(sbox))), (1, 1))
        code, out = self.cli("retire", "scout")
        self.assertEqual(code, 0, out)
        code, out = self.to("@rover @scout", "after the retire", a)
        self.assertEqual(code, sminos.EXIT_PARTIAL, "sent to one, refused for another: no whole-call claim\n" + out)
        self.assertIn("rover: sent", out)
        self.assertRegex(out, r"@scout: refused: .*scout")
        self.assertEqual(len(self.received(rbox)), 2)
        self.assertEqual(len(self.received(sbox)), 1)

    def test_a_list_that_mixes_a_native_name_refuses_before_anything_is_sent(self):
        a = self.live_sender("sender-a")
        rover, box = self.live("rover")
        for to in ("@rover worker", "@rover @log", "@org @rover"):
            code, out = self.to(to, "never", a)
            self.assertEqual(code, sminos.EXIT_USAGE, out)
            self.assertIn("nothing sent", out)
            self.assertIn(sminos.NOTHING_SENT, out.splitlines(), "said as the call's last word on stdout")
        self.assertEqual(self.received(box), [])
        self.assertEqual(self.events("never"), [])

    def test_a_scope_reaches_whom_say_with_the_same_flags_reaches(self):
        a = self.live_sender("sender-a")
        rover, rbox = self.live("rover")
        scout, sbox = self.live("scout")
        code, out = self.to("@here", "to the machine", a)
        self.assertEqual(code, 0, out)
        [e] = self.events("to the machine")
        self.assertEqual(sorted(r["alias"] for r in e["to"]), ["rover", "scout"], "every live session but the sender")
        self.assertEqual(e["scope"], {"here": sminos.host_name()})
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": a}):
            code, out = self.cli("say", "--here", "by the flag")
        [f] = self.events("by the flag")
        self.assertEqual(sorted(r["session"] for r in f["to"]), sorted(r["session"] for r in e["to"]))
        self.assertEqual((len(self.received(rbox)), len(self.received(sbox))), (2, 2))

    def test_a_subagents_scoped_message_names_its_agent_address_for_the_reply(self):
        a, abox = self.live("sender-a")
        rover, rbox = self.live("rover")
        code, out = self.to("@here", "scoped from a helper", a, agent=AGENT2)
        self.assertEqual(code, 0, out)
        [e] = self.events("scoped from a helper")
        self.assertEqual(e["from_agent"], AGENT2)
        [frame] = self.received(rbox)
        self.assertIn('[To reply with SendMessage: to "%s"]' % sminos.agent_address(self.p.id, a, AGENT2), frame)

    def test_an_append_that_fails_after_another_keeps_what_was_recorded_and_refuses_the_rest(self):
        a = self.live_sender("sender-a")
        rover, rbox = self.live("rover")
        scout, sbox = self.live("scout")
        real_streams, real_append = sminos.streams_for, sminos.log_append
        calls = []

        def streams(*args, **kw):   # each recipient its own audience: two appends for one say
            return [(w, aud, [r], text) for w, aud, rs, text in real_streams(*args, **kw) for r in rs]

        def append(project, writer, kind, **fields):
            calls.append(fields.get("text"))
            if len(calls) == 2:
                raise OSError("the disk is full")
            return real_append(project, writer, kind, **fields)
        with mock.patch.object(sminos, "streams_for", streams), mock.patch.object(sminos, "log_append", append):
            code, out = self.to("@rover @scout", "split in two", a)
        self.assertEqual(code, sminos.EXIT_PARTIAL, out)
        self.assertEqual(len(self.events("split in two")), 1, "the first append kept")
        [kept] = self.events("split in two")
        got, lost = ("rover", "scout") if kept["to"][0]["alias"] == "rover" else ("scout", "rover")
        self.assertIn("%s: sent" % got, out, "the recorded one delivered and said so")
        self.assertRegex(out, r"%s: refused: .*the disk is full" % lost)
        boxes = {"rover": rbox, "scout": sbox}
        self.assertEqual((len(self.received(boxes[got])), len(self.received(boxes[lost]))), (1, 0))
        self.assertNotIn(sminos.NOTHING_SENT, out.splitlines())

    def test_a_live_recipient_beside_a_held_one_is_no_whole_call_success(self):
        a = self.live_sender("sender-a")
        rover, box = self.live("rover")
        tid, sid = self.human_thread("plan")   # stopped, and held for its mode: not woken
        code, out = self.to("@rover @%s" % sid[:8], "one held", a)
        self.assertEqual(code, sminos.EXIT_PARTIAL, out)
        self.assertIn("rover: sent", out)
        self.assertIn("held", out)
        self.assertEqual(len(self.received(box)), 1)

    def test_a_settlement_or_a_pending_push_without_evidence_is_no_whole_call_success(self):
        a = self.live_sender("sender-a")
        rover, box = self.live("rover")
        quiet = mock.patch.object(sminos, "deliver_next", lambda *x, **k: {"outcomes": []})
        cases = [("settled, its frame unseen", True, False, sminos.EXIT_PARTIAL),
                 ("settled, its frame in the conversation", True, True, 0),
                 ("pending", False, False, sminos.EXIT_PARTIAL)]
        for text, settled, landed, want in cases:
            with self.subTest(text=text), quiet, \
                    mock.patch.object(sminos, "settled_already", lambda *x, **k: settled), \
                    mock.patch.object(sminos, "frame_landed", lambda *x, **k: landed):
                code, out = self.to("@rover", text, a)
                self.assertEqual(code, want, out)

    def test_the_log_token_records_a_note_that_prompts_no_one_even_one_opening_with_at_all(self):
        a = self.live_sender("sender-a")
        rover, box = self.live("rover")
        code, out = self.to("@log", "@all a note for the log", a)
        self.assertEqual(code, 0, out)
        [e] = self.events("a note for the log")
        self.assertEqual((e["to"], e["text"], e.get("wake")), ("*", "@all a note for the log", None))
        self.assertEqual(self.received(box), [])

    def test_a_body_opening_with_a_tag_reaches_the_given_recipient_only(self):
        a = self.live_sender("sender-a")
        rover, rbox = self.live("rover")
        scout, sbox = self.live("scout")
        code, out = self.to("@rover", "@scout this is for rover", a)
        self.assertEqual(code, 0, out)
        [e] = self.events("this is for rover")
        self.assertEqual([r["alias"] for r in e["to"]], ["rover"])
        self.assertEqual((len(self.received(rbox)), len(self.received(sbox))), (1, 0))


class Subagents(Rig):
    """A5 and B4: an agent address, the label, the bridge's peer-tell, the paths when it cannot be made, replies."""

    def address(self, sid, agent=AGENT):
        return sminos.agent_address(self.p.id, sid, agent)

    def test_into_the_subagent_unlabelled_in_peer_form_and_its_reply_goes_back_into_the_sender(self):
        a = self.live_sender("sender-a")
        rover, box = self.live("rover")
        self.bridge[rover] = "ok"
        code, out = self.to(self.address(rover), "for your helper", a)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.lines(out), ["rover (subagent %s): delivered into subagent %s" % (AGENT, AGENT)])
        self.assertEqual(self.received(box), [], "not the main loop")
        [(session, body)] = self.told
        self.assertEqual((session, body["agentId"]), (rover, AGENT))
        self.assertTrue(body["text"].startswith("[sminos chat "), "in peer form: the frame's header first")
        self.assertIn("from sender-a", body["text"].split("\n")[0])
        self.assertIn("for your helper", body["text"])
        self.assertNotIn("[sminos: this message is for your subagent", body["text"], "the label off")
        self.assertIn('[To reply with SendMessage: to "@%s/%s"]' % (self.p.id, a[:8]), body["text"])
        [e] = self.events("for your helper")
        self.assertEqual(e["to"], [{"session": rover, "alias": "rover", "agent": AGENT}])
        self.assertTrue(e["text"].startswith(sminos.agent_label(AGENT) + "\n"), "labelled by construction")

    def test_a_subagents_message_names_its_agent_address_for_the_reply_and_the_bash_form_goes_back_into_it(self):
        a, abox = self.live("sender-a")
        rover, box = self.live("rover")
        code, out = self.to("@rover", "from a helper", a, agent=AGENT2)
        self.assertEqual(code, 0, out)
        [frame] = self.received(box)
        back = self.address(a, AGENT2)
        self.assertIn('[To reply with SendMessage: to "%s"]' % back, frame)
        self.assertRegex(frame.rsplit("\n", 1)[0], MAWS_REPLY_LINE, "the last line MAWS reads, whole")
        [e] = self.events("from a helper")
        self.assertEqual(e["from_agent"], AGENT2)
        self.bridge[a] = "ok"
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": rover}):
            code, out = self.cli("say", "%s the answer" % back)
        self.assertEqual(code, 0, out)
        [(session, body)] = self.told
        self.assertEqual((session, body["agentId"]), (a, AGENT2))
        self.assertIn("the answer", body["text"])
        self.assertEqual(self.received(abox), [])

    def test_two_subagents_of_one_session_each_get_theirs(self):
        a = self.live_sender("sender-a")
        rover, box = self.live("rover")
        self.bridge[rover] = "ok"
        code, out = self.to("%s %s" % (self.address(rover), self.address(rover, AGENT2)), "each its own", a)
        self.assertEqual(code, 0, out)
        self.assertEqual(sorted(b["agentId"] for _, b in self.told), sorted([AGENT, AGENT2]))
        self.assertEqual(len(self.events("each its own")), 2, "one event a subagent: two recipients")

    def test_a_sessions_own_subagent_in_a_list_gets_it_too(self):
        a, abox = self.live("sender-a")
        rover, box = self.live("rover")
        self.bridge[a] = "ok"
        code, out = self.to("@rover %s" % self.address(a), "to rover and my helper", a)
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.received(box)), 1)
        [(session, body)] = self.told
        self.assertEqual((session, body["agentId"]), (a, AGENT))
        self.assertEqual(self.received(abox), [])

    def test_no_bridge_or_a_refusal_lands_in_the_main_loop_labelled(self):
        a = self.live_sender("sender-a")
        rover, box = self.live("rover")
        code, out = self.to(self.address(rover), "no bridge here", a)
        self.assertEqual(code, 0, out)
        self.assertIn("sent to its main loop, labelled for subagent %s" % AGENT, out)
        self.assertIn("no bridge", out)
        [frame] = self.received(box)
        self.assertIn(sminos.agent_label(AGENT), frame)
        self.bridge[rover] = 'Agent "%s" was stopped by the person' % AGENT
        code, out = self.to(self.address(rover), "a stopped agent", a)
        self.assertIn("its bridge refused it", out)
        self.assertEqual(len(self.received(box)), 2)
        self.assertIn(sminos.agent_label(AGENT), self.received(box)[1])

    def test_a_bridge_that_does_not_answer_is_not_known_settled_and_sent_once(self):
        a = self.live_sender("sender-a")
        rover, box = self.live("rover")
        self.bridge[rover] = "silent"
        code, out = self.to(self.address(rover), "maybe arrived", a)
        self.assertEqual(code, sminos.EXIT_PARTIAL, "not known: no whole-call success\n" + out)
        self.assertIn("rover (subagent %s): not known" % AGENT, out)
        self.assertEqual(len(self.told), 1)
        self.assertEqual(self.received(box), [], "no second hand-off to the main loop")
        self.assertEqual(self.owed(rover), [], "settled: no pass sends it again")
        self.tick()
        self.assertEqual((len(self.told), self.received(box)), (1, []))

    def test_an_answer_that_proves_no_handoff_goes_to_the_main_loop_and_any_other_is_not_known(self):
        # B3 rule 4: only a refusal made before the send, or the engine's own refusal, is a definite non-delivery.
        a = self.live_sender("sender-a")
        rover, box = self.live("rover")
        definite = {"an older bridge": (200, {"ok": False, "error": "unknown op: peer-tell"}),
                    "a malformed command": (400, {"error": "a command is an object with an op"}),
                    "an observer": (200, {"ok": False, "error": "observer", "code": "lane-b"})}
        for n, (why, answer) in enumerate(definite.items()):
            with self.subTest(why):
                self.bridge[rover] = answer
                code, out = self.to(self.address(rover), "definite %d" % n, a)
                self.assertIn("sent to its main loop, labelled for subagent %s" % AGENT, out)
                self.assertEqual(len(self.got(box, "definite %d" % n)), 1)
        uncertain = {"a 504": (504, {"error": "the session did not answer"}),
                     "an unreadable answer": (200, None),
                     "a throw inside the send": (200, {"ok": False, "error": "send blew up"}),
                     "a session gone mid-command": (503, {"error": "the session is gone"})}
        for n, (why, answer) in enumerate(uncertain.items()):
            with self.subTest(why):
                self.bridge[rover] = answer
                code, out = self.to(self.address(rover), "uncertain %d" % n, a)
                self.assertEqual(code, sminos.EXIT_PARTIAL, out)
                self.assertIn("rover (subagent %s): not known" % AGENT, out)
                self.assertEqual(self.got(box, "uncertain %d" % n), [], "no second hand-off to the main loop")
        self.tick()
        self.assertEqual([f for f in self.received(box) if "uncertain" in f], [], "settled: sent by no other route")

    def got(self, box, text):
        return [f for f in self.received(box) if text in f]

    def test_a_sessions_own_subagent_answers_its_main_loop_natively_and_a_siblings_by_its_address(self):
        # B4: a message from this session's main loop to one of its own subagents is answered to `main` (an @ address
        # of its own session is refused: you cannot tag yourself); one from a sibling subagent, by that one's address.
        a, abox = self.live("sender-a")
        rover, _ = self.live("rover")
        self.bridge[a] = "ok"
        code, out = self.to("@rover %s" % self.address(a), "from my main loop", a)
        self.assertEqual(code, 0, out)
        [(session, body)] = self.told
        self.assertIn('[To reply with SendMessage: to "main"]', body["text"])
        self.assertNotIn("@%s/%s" % (self.p.id, a[:8]), body["text"], "no address of its own session")
        code, out = self.to(self.address(a), "from my other helper", a, agent=AGENT2)
        self.assertEqual(code, 0, out)
        sibling = self.told[-1][1]["text"]
        self.assertIn('[To reply with SendMessage: to "%s"]' % self.address(a, AGENT2), sibling)

    def test_a_stopped_session_is_woken_and_the_message_goes_into_its_subagent(self):
        a = self.live_sender("sender-a")
        tid, sid = self.human_thread()
        self.bridge[sid] = "ok"
        code, out = self.to(self.address(sid), "after the wake", a)
        self.assertEqual(code, 0, out)
        self.assertIn("delivered into subagent %s (its session woken)" % AGENT, out)
        self.assertEqual(self.frames(sid), [])
        [(session, body)] = self.told
        self.assertEqual(session, sid)

    def test_an_address_of_a_seats_earlier_occupant_is_refused_as_stale(self):
        a = self.live_sender("sender-a")
        s = self.seat()
        first = s["current"]
        code, out = self.cli("fill", "w", "a fresh task")
        self.assertEqual(code, 0, out)
        sminos.forget_caches()
        self.assertNotEqual(sminos.reload_seat(s["seat_id"])["current"], first)
        code, out = self.to(self.address(first), "for the old one", a)
        self.assertEqual(code, sminos.EXIT_UNKNOWN, out)
        self.assertIn("stale", out)
        self.assertEqual(self.events("for the old one"), [])

    def test_an_older_copy_delivers_it_to_the_main_loop_labelled(self):
        a = self.live_sender("sender-a")
        rover, box = self.live("rover")
        self.bridge[rover] = "ok"
        with mock.patch.object(sminos, "deliver_say"):
            code, out = self.to(self.address(rover), "an older copy's", a)
        self.assertEqual(code, 0, out)
        with mock.patch.object(sminos, "agent_of", lambda e, session: ""):   # a copy that knows no subagent
            self.tick()
        self.assertEqual(self.told, [])
        [frame] = self.received(box)
        self.assertIn(sminos.agent_label(AGENT), frame)
        self.assertIn("an older copy's", frame)


def channel_cases():
    """A5's last case: a subagent's message said in a channel is answered in that channel, the subagent's session a
    member (in the channel's log, to its thread) or an outsider (in its own project, as `say --in` answers one), and
    the answer goes into that subagent, on test_channels_say.Say's machine."""
    from test_channels_delivery import reply_of
    from test_channels_life import DESK
    import test_channels_say as cs

    class Channel(cs.Say):
        def setUp(self):
            super().setUp()
            self.told = []
            real = control.post_command

            def post(path, body, wait_ms=control.COMMAND_WAIT_MS):
                if body.get("op") != "peer-tell":
                    return real(path, body, wait_ms)
                self.told.append((os.path.basename(path)[:-len(".sock")], body))
                return 200, {"ok": True, "result": {"sent": True}}
            patcher = mock.patch.object(control, "post_command", post)
            patcher.start()
            self.addCleanup(patcher.stop)

        def to(self, sid, to, text, agent="", cwd=None):
            return self.as_session(sid, "say", "--to", to, *(["--from-agent", agent] if agent else []), text, cwd=cwd)

        def test_a_members_subagent_is_answered_in_the_channel_into_that_subagent(self):
            rtid, rsid, received = self.live("reader")
            wtid, wsid, wreceived = self.live("writer")
            code, out = self.to(wsid, "@desk/reader", "a question from my helper", agent=AGENT)
            self.assertEqual(code, 0, out)
            [frame] = self.got(received, "a question from my helper")
            back = sminos.agent_address(DESK, wsid, AGENT)
            self.assertIn('[To reply with SendMessage: to "%s"]' % back, frame)
            self.assertEqual("@" + reply_of(frame), back)
            code, out = self.reply(rsid, frame, "the answer")
            self.assertEqual(code, 0, out)
            a = self.says()[-1]
            self.assertTrue(a["text"].endswith("the answer"), "said in the channel")
            self.assertEqual(a["to"], [{"session": wsid, "alias": "writer", "thread": wtid, "agent": AGENT}])
            [(session, body)] = self.told
            self.assertEqual((session, body["agentId"]), (wsid, AGENT))
            self.assertIn("the answer", body["text"])
            self.assertEqual(self.got(wreceived, "the answer"), [], "not its main loop")

        def test_a_channels_all_reaches_whom_say_in_the_channel_with_all_reaches(self):
            rtid, rsid, received = self.live("reader")
            wtid, wsid, wreceived = self.live("writer")
            code, out = self.to(wsid, "@desk/all", "to the whole desk")
            self.assertEqual(code, 0, out)
            e = self.says()[-1]
            self.assertEqual((e["text"], e.get("wake")), ("to the whole desk", True))
            self.assertEqual(len(self.got(received, "to the whole desk")), 1)
            self.assertEqual(self.got(wreceived, "to the whole desk"), [], "never the sender")
            code, out = self.as_session(wsid, "say", "--in", "desk", "@all by the door")
            self.assertEqual(code, 0, out)
            f = self.says()[-1]
            self.assertEqual(sorted(r["thread"] for r in e["to"]), sorted(r["thread"] for r in f["to"]))
            code, out = self.to(wsid, "@desk/all @desk/reader", "never")
            self.assertEqual(code, sminos.EXIT_USAGE, out)
            self.assertIn("stands alone", out)

        def test_a_members_own_subagent_said_in_the_channel_goes_into_it_alone_or_in_a_list(self):
            rtid, rsid, received = self.live("reader")
            wtid, wsid, wreceived = self.live("writer")
            mine = sminos.agent_address(DESK, wsid, AGENT)
            code, out = self.to(wsid, mine, "for my own helper")
            self.assertEqual(code, 0, out)
            self.assertIn("delivered into subagent %s" % AGENT, out)
            self.assertEqual([(s, b["agentId"]) for s, b in self.told], [(wsid, AGENT)])
            self.assertIn("for my own helper", self.told[0][1]["text"])
            self.assertEqual(self.got(wreceived, "for my own helper"), [], "not its main loop")
            code, out = self.to(wsid, "@desk/reader %s" % mine, "to reader and my helper")
            self.assertEqual(code, 0, out)
            self.assertEqual(len(self.got(received, "to reader and my helper")), 1)
            self.assertEqual([(s, b["agentId"]) for s, b in self.told][1:], [(wsid, AGENT)])
            self.cli("daemon", "tick")
            self.assertEqual(len(self.told), 2, "settled: no pass sends it again")

        def test_the_log_token_with_a_channel_records_a_note_in_its_log_that_prompts_no_one(self):
            rtid, rsid, received = self.live("reader")
            wtid, wsid, _ = self.live("writer")
            code, out = self.to(wsid, "@log:desk", "@all a note in the channel")
            self.assertEqual(code, 0, out)
            e = self.says()[-1]
            self.assertEqual((e["to"], e["text"]), ("*", "@all a note in the channel"))
            self.cli("daemon", "tick")
            self.assertEqual(self.got(received, "a note in the channel"), [])

        def test_an_outsiders_subagent_is_answered_in_its_own_project_into_that_subagent(self):
            rtid, rsid, received = self.live("reader")
            otid, osid, oreceived = self.outsider()
            code, out = self.to(osid, "@desk/reader", "from outside's helper", agent=AGENT, cwd=self.app_root)
            self.assertEqual(code, 0, out)
            [frame] = self.got(received, "from outside's helper")
            back = sminos.agent_address(cs.APP, osid, AGENT)
            self.assertEqual("@" + reply_of(frame), back)
            code, out = self.to(rsid, back, "answered there")
            self.assertEqual(code, 0, out)
            [(pid, e)] = [(pid, e) for pid, e in self.project_says() if "answered there" in e["text"]
                          and not e.get("copy")]
            self.assertEqual(pid, cs.APP, "in the outsider's own project")
            self.assertEqual(e["to"], [{"session": osid, "alias": e["to"][0]["alias"], "agent": AGENT}])
            [(session, body)] = self.told
            self.assertEqual((session, body["agentId"]), (osid, AGENT))
            self.assertEqual(self.got(oreceived, "answered there"), [])

    return Channel


ChannelCases = channel_cases()


if __name__ == "__main__":
    unittest.main()

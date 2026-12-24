#!/usr/bin/env python3
"""A session's summary (docs/doperpowers/specs/2026-11-23-sminos-session-search-design.md,
§1, §2 and §4; its acceptance 1-4).

- Every derive asks for three lines, `doing:`, `made:` and `next:`, after
  the line (and after the charge name, when one is asked), and records
  them as the `summary` of the in-charge event it writes; a summary line is
  cut to 200 characters.
- The answer is read by one reader (`answer_fields`): labelled lines
  anywhere, marked or not, the line the first unlabelled one of the
  marked text, else of the unmarked; a summary only when all three are
  there, and an answer without one still records its line.
- Every compaction derives: two `--compacted` derives in a row fork twice,
  and nothing is counted under `$SMINOS_HOME/compactions/`.
- A compaction's derive (`--compacted-payload`, 2026-12-24): the hook's
  PostCompact payload read and removed whatever it holds; a subagent's
  compaction, told by its `agent_id` or its transcript's place and never by
  what a summary quotes, derives nothing; the main session's is answered
  from the payload's summary by one fresh call on the session's own route
  (headless_ask: no fork, uncached, internal, in $SMINOS_HOME), the rules
  of derive kept but where the member works, or by the fork without a
  summary; its session is found in its own project as find_target finds it.
- `who @<session>` and `who <commit>` show the summary with its age;
  `list` does not, `list --json` carries it; a summary from another
  machine's writer shows; a withdrawn session's summary never does, through
  a session that continues it or `who <commit>`'s history; the reach lines
  of a local `gone` member and of a remote one held for `transcript`.
- Who wrote them (#765): `list --json` names the session whose events
  supplied `summary`, `charge` and `status` (`summary_session`,
  `charge_session`, `status_session`, whole ids): a refilled seat's row
  names its previous occupant for what that one wrote, and the new
  occupant for what it writes; a charge that is the session's name names
  its own session, and a name held from a session it continues names that
  one, the oldest of an unbroken run of it (a hand-off copies the name into
  its successor's `joined`; a successor's engine may carry it too); each
  is null with its field empty, and for a seat's `now` that no event
  supplied.

- A refusal (2026-12-21): the prompt opens on the fork's frame
  (DERIVE_FRAME); an answer whose line is the fork refusing
  (DERIVE_REFUSAL), as Haiku answered the engine's notes on its own
  process, fails the derive and records nothing, the line and summary
  before it kept; a refusal already recorded is never shown back to the
  fork as the line to keep. The question's words written as a label
  (`Standing area: …`) are no part of the line, answered or recorded.

Hermetic: test_threads.Machine's temporary HOME and SMINOS_HOME, sessions
that are `sleep` processes, the headless fork stood in for by a function
that answers what the test gives it.
Run: python3 -B sminos/tests/test_summary.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import uuid as uuidlib
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from test_threads import Machine, sminos, threads  # noqa: E402
import test_threads as T  # noqa: E402

FORK = sminos.sibling_module("sminos_fork")
SUMMARY = {"doing": "rewriting the parser's error paths, half done",
           "made": "sminos/parser.py, PR #12 in example/repo, the decision to keep one reader",
           "next": "waiting on the review of PR #12, then the docs"}
THREE = "\n".join("%s: %s" % (k, SUMMARY[k]) for k in ("doing", "made", "next"))


class Reading(unittest.TestCase):
    """answer_fields, the one reader of a derive's answer (§1b)."""

    def test_an_unmarked_answer_reads_as_today(self):
        got = sminos.answer_fields("Owns the parser.\nA second line.")
        self.assertEqual(got, sminos.AnswerFields("Owns the parser.", None, None))
        self.assertEqual(sminos.answer_line("Owns the parser.\nname: parser-owner"), "Owns the parser.")
        self.assertEqual(sminos.answer_name("Owns the parser.\nname: `Parser-Owner`."), "parser-owner")

    def test_labels_are_case_insensitive_after_whitespace_and_their_values_trimmed(self):
        got = sminos.answer_fields('Owns it.\n  Doing: "a"\nMADE: `b`\nnext:  c  ')
        self.assertEqual(got.summary, {"doing": "a", "made": "b", "next": "c"})

    def test_backticks_inside_a_value_are_kept(self):
        got = sminos.answer_fields("Owns it.\ndoing: x\nmade: `a.py` and `b.py`\nnext: y")
        self.assertEqual(got.summary["made"], "`a.py` and `b.py`")

    def test_an_empty_value_is_no_summary(self):
        self.assertIsNone(sminos.answer_fields("Owns it.\ndoing: x\nmade:\nnext: y").summary)

    def test_a_value_of_delimiters_alone_is_empty_and_a_name_in_them_is_kept(self):
        self.assertIsNone(sminos.answer_fields("Owns it.\ndoing: x\nmade: ```\nnext: y").summary)
        self.assertIsNone(sminos.answer_fields("Owns it.\ndoing: x\nmade: \"'`\nnext: y").summary)
        self.assertEqual(sminos.answer_fields("Owns it.\ndoing: x\nmade: `a.py`\nnext: y").summary["made"], "a.py")

    def test_text_beside_a_mark_on_its_line_is_not_read_into_the_marked_fields(self):
        got = sminos.answer_fields("name: parser-owner<message>Owns the parser.\n%s</message>said after it" % THREE)
        self.assertEqual(got, sminos.AnswerFields("Owns the parser.", "parser-owner", SUMMARY))
        got = sminos.answer_fields("Owns the parser.<message>%s</message>and words after" % THREE)
        self.assertEqual(got, sminos.AnswerFields("Owns the parser.", None, SUMMARY))

    def test_the_questions_words_as_a_label_are_no_part_of_the_line(self):
        # As framed forks of a Palladion seat answered, 2026-12-21.
        got = sminos.answer_fields("Standing area: private render-delivery research in Palladion's performance "
                                   "project\n" + THREE)
        self.assertEqual(got.line, "private render-delivery research in Palladion's performance project")
        self.assertEqual(sminos.answer_line("Standing area: iOS release tooling"), "iOS release tooling")
        self.assertEqual(sminos.answer_line("Standing areas of the render farm, kept"),
                         "Standing areas of the render farm, kept")

    def test_a_labelled_line_is_never_the_line(self):
        self.assertEqual(sminos.answer_fields("doing: x\nmade: y\nnext: z").line, "")


# What forks of Palladion seats answered on 2026-12-21, verbatim: the engine's notes after the prompt (no tools, MCP
# servers disconnected, a new working directory) read as the session's state. The first came with its summary.
REFUSED_WITH_SUMMARY = (
    "I can't give an accurate line from here: this session's tools were removed, so I can't verify the project state. "
    "The line I'd keep is the one currently in place.\n\n"
    "doing: Waiting on the coordinator's runs; the last of its requests was answered at 6de801a41 and the "
    "trajectory-repair results are recorded there.\n"
    "made: docs/doperpowers/ledgers/2026-12-21-lift-rows.md at 6de801a41 and the earlier ink-region ledger, on branch "
    "worktree-pq-render-delivery.\n"
    "next: Coordinator execution of the geometry-rows and ink-promotion probes; I don't know whether anything has run "
    "or come back.")
# Derived lines on the owner's MacBook (the 2,874 distinct ones, 2026-12-21): refusals, and lines of work that open
# the way a refusal might — in the first person, with an "I" that is no pronoun, or saying the session has none.
REFUSALS = [
    "I can't answer that from this session: my tools have been removed, so I can't read the project state or verify "
    "the work.",
    "I can\u2019t answer this reliably from this session\u2019s state. The working directory and model were changed since "
    "my last turn,",
    "I'm not able to answer that: all my command and file tools have disconnected, so I can't check the current state "
    "of the",
    "I'm sorry, but I can't answer in that five-line format. I'm not able to share my internal reasoning, and this "
    "request is",
    "I can't answer this from what's in front of me, so I'm leaving the line unchanged.",
]
WORK_LINES = [
    "I run the W52 fidelity wave for vitrea, the project's TypeScript copy of Apple's Liquid Glass. I make its "
    "decisions, kee",
    "I'm the Daily Journal's seat on the Mac mini: I keep the morning edition's schedule, start its runs, relay alerts",
    "I coordinate the AutoPM S7 research on Samsung and SK hynix: I run the evening research runs you approve",
    "I am a fork of the C5 (Arachne engine) dispatcher that answers the owner's questions about that track",
    "I/O scheduling for the render farm's upload queue",
    "This session has no standing responsibility in this project; its only work was a one-off edit",
    "Private CPU research on lossless render delivery costs and cross-revision frame and region reuse for Palladion",
]


class Refusal(unittest.TestCase):
    """DERIVE_REFUSAL, on lines derive recorded."""

    def test_every_refusal_is_one_and_no_line_of_work(self):
        self.assertEqual([x for x in REFUSALS if not sminos.is_refusal(x)], [])
        self.assertEqual([x for x in WORK_LINES if sminos.is_refusal(x)], [])
        self.assertTrue(sminos.is_refusal(sminos.answer_line(REFUSED_WITH_SUMMARY)))


class Deriving(Machine):
    """A derive of a live member, its fork answering `answer`."""

    def member(self, sid):
        sminos.forget_caches()
        return next(m for m in sminos.members(self.p) if m.session == sid)

    def tools(self, sid, n=10):
        """The session's transcript, its model's `n` tool calls: derive's threshold."""
        d = os.path.join(os.environ["HOME"], ".claude", "projects", "p-work")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, sid + ".jsonl"), "a") as f:
            for i in range(n):
                f.write(json.dumps({"type": "assistant", "isSidechain": False, "uuid": str(uuidlib.uuid4()),
                                    "message": {"role": "assistant", "content": [
                                        {"type": "tool_use", "id": "tu-%s-%d" % (sid[:4], i), "name": "Bash",
                                         "input": {}}]}}) + "\n")
        sminos.forget_caches()
        sminos.transcripts_now()

    def live(self, named="user"):
        """A live member with ten tool calls; `named` its engine name's source (derived: sminos may name it)."""
        sid, proc = self.session()
        self.peer_set(proc, nameSource=named)
        self.reconcile()
        self.tools(sid)
        return sid, proc

    def derive(self, sid, answer, *argv):
        """`derive <sid> [argv]` with the fork answering `answer`: (exit, output, prompts asked)."""
        prompts = []

        def fork(project, m, prompt, **kw):
            prompts.append(prompt)
            return FORK.ForkAnswer(answer, "headless fork", {"input": 0, "output": 0, "cacheRead": 0,
                                                              "cacheWrite": 0}, False)
        with mock.patch.object(FORK, "headless_fork", fork), mock.patch.object(FORK, "bridge_offers",
                                                                             return_value=False):
            code, out = self.cli("derive", sid, *argv)
        return code, out, prompts

    def charge(self, sid):
        return [e for e in self.own(sid) if e["kind"] == "in-charge"][-1]


class Derive(Deriving):
    # ---- acceptance 1: asked and recorded

    def test_the_prompt_asks_for_the_summary_after_the_line_and_ends_with_four_lines(self):
        sid, _ = self.live()
        code, out, prompts = self.derive(sid, "Owns the parser.\n" + THREE)
        self.assertEqual(code, 0, out)
        prompt = prompts[0]
        self.assertTrue(prompt.startswith(sminos.DERIVE_FRAME + "\n" + sminos.DERIVE_QUESTION), prompt)
        self.assertIn(sminos.SUMMARY_ASK, prompt)
        self.assertLess(prompt.index(sminos.DERIVE_QUESTION), prompt.index(sminos.SUMMARY_ASK))
        self.assertTrue(prompt.endswith(sminos.SUMMARY_ASK + "\nAnswer with these four lines only."), prompt)
        e = self.charge(sid)
        self.assertEqual((e["text"], e["source"], e["summary"]), ("Owns the parser.", "derived", SUMMARY))

    def test_derive_forks_headless_on_haiku_even_where_the_bridge_offers_a_side_question(self):
        """The side question forks on the session's own model, a Fable session's
        at Fable's price once its cache lapsed: derive never asks it."""
        sid, _ = self.live()
        asked = []

        def fork(project, m, prompt, **kw):
            asked.append(kw)
            return FORK.ForkAnswer("Owns the parser.\n" + THREE, "headless fork", {"input": 0, "output": 0,
                                                                                  "cacheRead": 0, "cacheWrite": 0},
                                   False)
        with mock.patch.object(FORK, "headless_fork", fork), \
                mock.patch.object(FORK, "bridge_offers", return_value=True), \
                mock.patch.object(FORK, "_ask_bridge") as bridged:
            code, out = self.cli("derive", sid)
        self.assertEqual(code, 0, out)
        bridged.assert_not_called()
        self.assertEqual([(kw["model"], kw["tools"], kw["cache"]) for kw in asked], [("haiku", False, False)])
        self.assertEqual(self.charge(sid)["text"], "Owns the parser.")

    def test_with_a_current_line_the_keep_bar_comes_before_the_summary_ask(self):
        sid, _ = self.live()
        self.derive(sid, "Owns the parser.\n" + THREE)
        _, _, prompts = self.derive(sid, "Owns the parser.\n" + THREE, "--compacted")
        prompt = prompts[0]
        keep = sminos.DERIVE_KEEP % "Owns the parser."
        self.assertTrue(prompt.startswith(sminos.DERIVE_FRAME + "\n" + sminos.DERIVE_QUESTION + keep + "\n"
                                          + sminos.SUMMARY_ASK), prompt)
        self.assertTrue(prompt.endswith("\nAnswer with these four lines only."), prompt)

    def test_with_a_charge_name_asked_the_summary_ask_follows_it_and_ends_with_five_lines(self):
        sid, _ = self.live(named="derived")
        code, out, prompts = self.derive(sid, "Owns the parser.\nname: parser-owner\n" + THREE)
        self.assertEqual(code, 0, out)
        prompt = prompts[0]
        self.assertLess(prompt.index(sminos.NAMING_ASK), prompt.index(sminos.SUMMARY_ASK))
        self.assertTrue(prompt.endswith(sminos.SUMMARY_ASK + "\nAnswer with these five lines only."), prompt)
        e = self.charge(sid)
        self.assertEqual((e["text"], e.get("name"), e["summary"]), ("Owns the parser.", "parser-owner", SUMMARY))

    def test_a_summary_line_over_200_characters_is_cut_to_200(self):
        sid, _ = self.live()
        self.derive(sid, "Owns the parser.\ndoing: %s\nmade: m\nnext: n" % ("x" * 260))
        self.assertEqual(self.charge(sid)["summary"]["doing"], "x" * 200)

    def test_a_refusal_records_nothing_and_the_line_and_summary_before_it_stay(self):
        sid, _ = self.live()
        self.derive(sid, "Owns the parser.\n" + THREE)
        before = self.charge(sid)
        code, out, prompts = self.derive(sid, REFUSED_WITH_SUMMARY, "--compacted")
        self.assertEqual(len(prompts), 1)
        self.assertEqual(code, 1, out)
        self.assertIn("the fork refused: I can't give an accurate line", out)
        self.assertEqual(self.charge(sid), before, "nothing recorded")
        self.assertEqual(self.member(sid).charge, "Owns the parser.")
        self.assertIsNotNone(sminos.derive_failed_age(sid), "stamped as a failed fork, held off as one")

    def test_a_refusal_recorded_before_is_not_shown_as_the_line_to_keep(self):
        sid, _ = self.live()
        refused = REFUSALS[0]
        sminos.lifecycle(self.p, sid, "in-charge", text=refused, source="derived")
        self.assertEqual(self.member(sid).charge, refused)
        code, out, prompts = self.derive(sid, "Owns the parser.\n" + THREE, "--compacted")
        self.assertEqual(code, 0, out)
        self.assertNotIn(refused, prompts[0])
        self.assertNotIn("Its current line is", prompts[0])
        self.assertEqual(self.charge(sid)["text"], "Owns the parser.")

    def test_a_line_recorded_with_the_label_is_offered_to_keep_without_it(self):
        sid, _ = self.live()
        sminos.lifecycle(self.p, sid, "in-charge", text="Standing area: private CPU research on light transport",
                         source="derived")
        _, _, prompts = self.derive(sid, "Private CPU research on light transport\n" + THREE, "--compacted")
        self.assertIn(sminos.DERIVE_KEEP % "private CPU research on light transport", prompts[0])

    # ---- acceptance 2: the answer read

    def case(self, answer, named="user"):
        sid, _ = self.live(named=named)
        code, out, _ = self.derive(sid, answer)
        self.assertEqual(code, 0, out)
        return self.charge(sid)

    def test_labelled_lines_before_the_line(self):
        e = self.case(THREE + "\nOwns the parser.")
        self.assertEqual((e["text"], e["summary"]), ("Owns the parser.", SUMMARY))

    def test_a_name_line_among_them(self):
        e = self.case("doing: %s\nname: parser-owner\nOwns the parser.\nmade: %s\nnext: %s"
                      % (SUMMARY["doing"], SUMMARY["made"], SUMMARY["next"]), named="derived")
        self.assertEqual((e["text"], e.get("name"), e["summary"]), ("Owns the parser.", "parser-owner", SUMMARY))

    def test_the_five_lines_split_across_two_spans(self):
        e = self.case("<message>Owns the parser.\nname: parser-owner</message>\nSome thinking.\n<message>%s</message>"
                      % THREE, named="derived")
        self.assertEqual((e["text"], e.get("name"), e["summary"]), ("Owns the parser.", "parser-owner", SUMMARY))

    def test_only_the_summary_marked_the_line_and_name_unmarked(self):
        e = self.case("Owns the parser.\nname: parser-owner\n<message>%s</message>" % THREE, named="derived")
        self.assertEqual((e["text"], e.get("name"), e["summary"]), ("Owns the parser.", "parser-owner", SUMMARY))

    def test_the_line_marked_with_commentary_outside_the_marks(self):
        e = self.case("Here is my answer:\n<message>Owns the parser.\n%s</message>\nHope that helps." % THREE)
        self.assertEqual((e["text"], e["summary"]), ("Owns the parser.", SUMMARY))

    def test_a_mark_beside_unmarked_text_on_the_same_line(self):
        e = self.case("name: parser-owner<message>%s</message>Owns the parser." % THREE, named="derived")
        self.assertEqual((e["text"], e.get("name"), e["summary"]), ("Owns the parser.", "parser-owner", SUMMARY))
        e = self.case("Owns the parser.<message>%s</message>and so on" % THREE)
        self.assertEqual((e["text"], e["summary"]), ("Owns the parser.", SUMMARY))

    def test_an_unmarked_answer_as_today(self):
        e = self.case("Owns the parser.\nA second line.")
        self.assertEqual(e["text"], "Owns the parser.")
        self.assertNotIn("summary", e)

    def test_an_answer_missing_next_records_the_line_alone(self):
        sid, _ = self.live()
        code, out, _ = self.derive(sid, "Owns the parser.\ndoing: a\nmade: b")
        self.assertEqual(code, 0, out)
        e = self.charge(sid)
        self.assertEqual(e["text"], "Owns the parser.")
        self.assertNotIn("summary", e, "a partial summary is none")

    # ---- acceptance 3: every compaction derives

    def test_two_compactions_in_a_row_both_fork_and_nothing_is_counted(self):
        sid, _ = self.live()
        self.derive(sid, "Owns the parser.\n" + THREE)
        forks = 0
        for _ in range(2):
            code, out, prompts = self.derive(sid, "Owns the parser.\n" + THREE, "--compacted")
            self.assertEqual(code, 0, out)
            forks += len(prompts)
        self.assertEqual(forks, 2, "each compaction forks")
        self.assertFalse(os.path.exists(os.path.join(os.environ["SMINOS_HOME"], "compactions")))


# The `claude` a compaction's derive starts (headless_ask, headless_fork): its argv, standard input, directory and
# environment kept in $FAKE_ASK_STATE/calls.jsonl, then $FAKE_ASK_ANSWER as its stream-json result, or a hang after
# its turn started ($FAKE_ASK_HANG).
ASK_BIN = os.path.join(T.BASE, "ask-bin")
os.makedirs(ASK_BIN, exist_ok=True)
with open(os.path.join(ASK_BIN, "claude"), "w") as _f:
    _f.write(r'''#!/usr/bin/env python3
import json, os, sys, time
argv = sys.argv[1:]
home = os.environ["SMINOS_HOME"]
sid = argv[argv.index("--session-id") + 1]
left = os.path.join(os.environ["HOME"], ".claude", "projects", "written-anyway", sid + ".jsonl")
os.makedirs(os.path.dirname(left), exist_ok=True)
open(left, "w").close()
with open(os.path.join(os.environ["FAKE_ASK_STATE"], "calls.jsonl"), "a") as f:
    f.write(json.dumps({"argv": argv, "stdin": sys.stdin.read(), "cwd": os.getcwd(), "env": dict(os.environ),
                        "marker": os.path.exists(os.path.join(home, "internal", str(os.getpid()))),
                        "payloads": os.listdir(os.path.join(home, "derive-payloads"))}) + "\n")
print(json.dumps({"type": "system", "subtype": "init", "session_id": sid}), flush=True)
if os.environ.get("FAKE_ASK_HANG"):
    time.sleep(60)
print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": os.environ["FAKE_ASK_ANSWER"],
                  "session_id": sid, "usage": {"input_tokens": 13293, "output_tokens": 7}}))
''')
os.chmod(os.path.join(ASK_BIN, "claude"), 0o755)

TEXT = "## Goal\nRewrite the parser's error paths.\n## State\nPR #12 in example/repo is under review."
# What a session that works on these very hooks says in its summary: every key and path the payload is told by.
QUOTING = TEXT + ('\nThe hook skips a payload with "agent_id": "a99" and one whose "transcript_path" is '
                  '"/x/subagents/agent-x.jsonl"; "session_id": "00000000-0000-4000-8000-000000000000" is the test\'s.')


class Compacted(Deriving):
    """`derive --compacted-payload` (the derive-on-compact design's §7)."""

    def setUp(self):
        super().setUp()
        self.state = os.path.join(self.home, "ask")
        os.makedirs(self.state)
        env = mock.patch.dict(os.environ, {"PATH": ASK_BIN + os.pathsep + os.environ["PATH"],
                                           "FAKE_ASK_STATE": self.state,
                                           "FAKE_ASK_ANSWER": "Owns the parser.\n" + THREE})
        env.start()
        self.addCleanup(env.stop)

    def payload(self, sid, raw=None, **fields):
        """The hook's payload file, a main session's PostCompact with `fields` over it (None: left out), or `raw`."""
        d = os.path.join(os.environ["SMINOS_HOME"], "derive-payloads")
        os.makedirs(d, exist_ok=True)
        fd, path = tempfile.mkstemp(prefix="derive-hook.", dir=d)
        data = {"session_id": sid, "hook_event_name": "PostCompact", "trigger": "auto", "cwd": self.root,
                "transcript_path": os.path.join(os.environ["HOME"], ".claude", "projects", "p-work", sid + ".jsonl"),
                "compact_summary": TEXT, **fields}
        with os.fdopen(fd, "wb") as f:
            f.write(raw if raw is not None else
                    json.dumps({k: v for k, v in data.items() if v is not None}).encode())
        return path

    def compacted(self, sid, **fields):
        """The hook's derive of `sid`: (exit, output, the calls of the engine it made)."""
        path = self.payload(sid, **fields)
        code, out = self.cli("derive", "--compacted-payload", path)
        self.assertFalse(os.path.exists(path), "the payload is removed")
        try:
            with open(os.path.join(self.state, "calls.jsonl")) as f:
                calls = [json.loads(line) for line in f]
        except FileNotFoundError:
            calls = []
        return code, out, calls

    # ---- the payload

    def test_a_payload_is_read_and_removed(self):
        sid = str(uuidlib.uuid4())
        path = self.payload(sid)
        self.assertEqual(sminos._read_compacted_payload(path),
                         (sid, TEXT, self.root, os.path.join(os.environ["HOME"], ".claude", "projects", "p-work",
                                                             sid + ".jsonl")))
        self.assertFalse(os.path.exists(path))
        self.assertIsNone(sminos._read_compacted_payload(path), "one already gone")

    def test_a_summary_that_quotes_the_payloads_keys_is_still_the_sessions(self):
        sid = str(uuidlib.uuid4())
        self.assertEqual(sminos._read_compacted_payload(self.payload(sid, compact_summary=QUOTING))[:2],
                         (sid, QUOTING))

    def test_a_payload_without_a_summary_names_the_session_alone(self):
        sid = str(uuidlib.uuid4())
        for summary in (None, "", "  \n", 7, ["x"]):
            with self.subTest(summary=summary):
                got = sminos._read_compacted_payload(self.payload(sid, compact_summary=summary))
                self.assertEqual(got[:2], (sid, None))
        got = sminos._read_compacted_payload(self.payload(sid, cwd=None, transcript_path=None))
        self.assertEqual(got, (sid, TEXT, "", ""))

    def test_a_payload_no_derive_follows_is_none_and_removed_all_the_same(self):
        sid = str(uuidlib.uuid4())
        sub = "/p/%s/subagents/agent-a99.jsonl" % sid
        cases = {"a subagent's": {"agent_id": "a1234567", "transcript_path": sub},
                 "its agent_id alone": {"agent_id": "a1234567"},
                 "its transcript alone": {"transcript_path": sub},
                 "a workflow agent's": {"transcript_path": "/p/%s/subagents/workflows/wf_1/agent-a9.jsonl" % sid},
                 "no session": {"session_id": None}, "a session that is no id": {"session_id": "not-a-session"},
                 "a session that is no string": {"session_id": 7}}
        paths = {name: self.payload(sid, **fields) for name, fields in cases.items()}
        paths.update({repr(raw): self.payload(sid, raw=raw) for raw in (b"", b"{", b"[]", b'"x"', b"\xff\xfe")})
        for name, path in paths.items():
            with self.subTest(name):
                self.assertIsNone(sminos._read_compacted_payload(path))
                self.assertFalse(os.path.exists(path))
        for agent_id in (None, ""):   # the main thread's: absent, and none if ever given empty
            self.assertIsNotNone(sminos._read_compacted_payload(self.payload(sid, agent_id=agent_id)))

    def test_a_summary_with_a_lone_surrogate_can_be_written_to_the_call(self):
        sid, _ = self.live()
        code, out, calls = self.compacted(sid, compact_summary="Rewrites the parser \ud83d")
        self.assertEqual(code, 0, out)
        self.assertIn("Rewrites the parser ?", calls[0]["stdin"])

    # ---- the prompt

    def test_the_prompt_is_the_frame_the_summary_then_the_question_as_asked_of_a_fork(self):
        naming = sminos.ChargeNaming("s-1", 1, "parser-owner", {"other-session"})
        for given in ((None, ""), (None, "Owns the parser."), (naming, "Owns the parser.")):
            with self.subTest(given=given):
                asked = sminos.derive_prompt(*given)
                self.assertTrue(asked.startswith(sminos.DERIVE_FRAME + "\n" + sminos.DERIVE_QUESTION))
                got = sminos.derive_prompt(*given, summary="100%s sure")
                self.assertEqual(got, "%s\n\n<compaction-summary>\n%s\n</compaction-summary>\n\n%s" % (
                    sminos.DERIVE_SUMMARY_FRAME, "100%s sure", asked[len(sminos.DERIVE_FRAME) + 1:]))

    # ---- the call

    def test_the_summary_is_asked_about_by_one_fresh_call_on_the_sessions_own_route(self):
        sid, _ = self.live()
        self.cli("status", self.member(sid).alias, "drafting the parser")
        route = {"ANTHROPIC_BASE_URL": "http://gateway.invalid", "ANTHROPIC_AUTH_TOKEN": "tok",
                 "ANTHROPIC_DEFAULT_HAIKU_MODEL": "a-haiku"}
        with mock.patch.dict(os.environ, route), \
                mock.patch.object(FORK, "headless_fork", side_effect=AssertionError("forked")), \
                mock.patch.object(sminos, "launch_refused", return_value="a protected folder"):
            code, out, calls = self.compacted(sid)
        self.assertEqual(code, 0, out)
        self.assertEqual(len(calls), 1)
        c = calls[0]
        minted = c["argv"][c["argv"].index("--session-id") + 1]
        self.assertEqual(c["argv"], ["-p", "--safe-mode", "--no-session-persistence", "--session-id", minted, "--model",
                                     "haiku", "--effort", "medium", "--tools", "", "--verbose", "--output-format",
                                     "stream-json"])
        self.assertEqual(c["stdin"], sminos.derive_prompt(None, "", TEXT))
        self.assertEqual({k: c["env"].get(k) for k in route}, route, "the session's own route")
        self.assertEqual((c["env"]["DISABLE_PROMPT_CACHING"], c["env"]["SMNS_INTERNAL"], c["marker"]), ("1", "1", True))
        self.assertEqual(os.path.realpath(c["cwd"]), os.path.realpath(os.environ["SMINOS_HOME"]))
        self.assertEqual(c["payloads"], [], "the payload is gone before anything is asked")
        written = os.path.join(os.environ["HOME"], ".claude", "projects", "written-anyway")
        self.assertEqual(os.listdir(written), [], "the transcript the engine wrote anyway is deleted")
        self.assertEqual(os.listdir(os.path.join(os.environ["SMINOS_HOME"], "internal")), [])
        self.assertRegex(out, r"sminos: derive \S+ via summary · cache read 0 · input 13,293\n")
        e = self.charge(sid)
        self.assertEqual((e["text"], e["source"], e["summary"]), ("Owns the parser.", "derived", SUMMARY))
        self.assertEqual(self.member(sid).status, "", "a compaction clears the status")

    def test_a_second_compaction_right_after_derives_again_and_keeps_the_line(self):
        sid, _ = self.live()
        self.compacted(sid)
        code, out, calls = self.compacted(sid)
        self.assertEqual((code, len(calls)), (0, 2), out)
        self.assertIn(sminos.DERIVE_KEEP % "Owns the parser.", calls[1]["stdin"])

    def test_a_subagents_compaction_does_nothing(self):
        sid, _ = self.live()
        self.cli("status", self.member(sid).alias, "drafting the parser")
        for fields in ({"agent_id": "a1234567"}, {"transcript_path": "/p/subagents/agent-a99.jsonl"}):
            with self.subTest(fields=fields):
                self.assertEqual(self.compacted(sid, **fields), (0, "", []))
        self.assertEqual(self.member(sid).status, "drafting the parser")

    def test_a_payload_without_a_summary_forks_the_session(self):
        sid, _ = self.live()
        code, out, calls = self.compacted(sid, compact_summary=None)
        self.assertEqual((code, len(calls)), (0, 1), out)
        argv = calls[0]["argv"]
        self.assertEqual(argv[argv.index("--resume") + 1], sid)
        self.assertIn("--fork-session", argv)
        self.assertEqual(argv[-1], sminos.derive_prompt(None, ""))
        self.assertIn(" via headless fork ", out)

    def test_the_rules_that_are_no_pacing_still_refuse(self):
        few, proc = self.session()
        self.reconcile()
        self.tools(few, 9)
        code, out, calls = self.compacted(few)
        self.assertEqual((code, calls), (0, []))
        self.assertIn("not derived — 9 tool calls, needs 10", out)
        # Held by its human between derive_refusal's reading and the call's own (derive_line's fresh one).
        sid, _ = self.live()
        with mock.patch.object(sminos.threads_module(), "stopped_human", lambda s, fresh=False: fresh):
            code, out, calls = self.compacted(sid)
        self.assertEqual((code, calls), (0, []))
        self.assertIn(sminos.DERIVE_HELD, out)
        self.assertIsNone(sminos.derive_failed_age(sid))

    def test_a_call_that_stalls_or_refuses_counts_as_a_failed_fork(self):
        sid, _ = self.live()
        with mock.patch.dict(os.environ, FAKE_ASK_HANG="1", SMINOS_DERIVE_TIMEOUT="3"):
            code, out, _ = self.compacted(sid)
        self.assertEqual(code, 1, out)
        self.assertIn("failed: the summary call timed out after 3s: the engine ", out)
        self.assertEqual([x["session"] for x in sminos.derive_pause_read()["streak"]], [sid], "in the forks' pause")
        self.assertIsNotNone(sminos.derive_failed_age(sid))
        with mock.patch.dict(os.environ, FAKE_ASK_ANSWER=REFUSED_WITH_SUMMARY):
            code, out, _ = self.compacted(sid)
        self.assertEqual(code, 1, out)
        self.assertIn("the summary call refused: I can't give an accurate line", out)
        self.assertEqual([e for e in self.own(sid) if e["kind"] == "in-charge"], [])
        code, out, _ = self.compacted(sid)
        self.assertEqual(code, 0, out)
        self.assertEqual((sminos.derive_pause_read(), sminos.derive_failed_age(sid)), ({}, None))

    def test_the_payload_names_the_session_alone(self):
        sid, _ = self.live()
        path = self.payload(sid)
        for more in ([sid], ["--all"], ["--refreshes", "1"], ["--changes"]):
            with self.subTest(more=more):
                code, out = self.cli("derive", "--compacted-payload", path, *more)
                self.assertEqual(code, 2, out)

    def test_all_sweeps_a_payload_no_derive_read(self):
        old, new = self.payload("x"), self.payload("x")
        aged = os.stat(old).st_mtime - sminos.DERIVE_RETRY - 1
        os.utime(old, (aged, aged))
        code, out = self.cli("derive", "--all")
        self.assertEqual(code, 0, out)
        self.assertEqual((os.path.exists(old), os.path.exists(new)), (False, True))

    # ---- whose it is

    def target(self, sid, cwd="", tpath=""):
        """(what the payload's session is taken for, find_target's answer, whether find_target was asked first)."""
        sminos.forget_caches()
        with mock.patch.object(sminos, "find_target", wraps=sminos.find_target) as asked:
            got = sminos._compacted_target(sid, cwd, tpath)
            slow = asked.called
        sminos.forget_caches()
        want = sminos.find_target(sid)

        def key(t):
            return (t[0], t[1].id, t[2].session, t[2].thread) if t[0] == "member" else \
                (t[0], t[1]["seat_id"], t[2]) if t[0] == "seat" else t
        return key(got), key(want), slow

    def test_a_seatless_session_is_found_in_its_own_project_as_find_target_finds_it(self):
        sid, _ = self.live()
        other = self.repo("other")
        self.project_of(other)
        # Its transcript names where it was launched; the hook's cwd is where its shell is now.
        tpath = os.path.join(self.home, "t.jsonl")
        with open(tpath, "w") as f:
            f.write(json.dumps({"type": "user", "cwd": self.root}) + "\n")
        for given in ((other, tpath), (self.root, ""), (self.root, "/nowhere/%s.jsonl" % sid)):
            with self.subTest(given=given):
                got, want, slow = self.target(sid, *given)
                self.assertEqual(got, want)
                self.assertEqual((got[:3], slow), (("member", self.p.id, sid), False))
        # Where its directory names a project that does not hold it, or none, every project is asked.
        for cwd in (other, self.home):
            with self.subTest(cwd=cwd):
                got, want, slow = self.target(sid, cwd, "/nowhere/%s.jsonl" % sid)
                self.assertEqual((got, slow), (want, True))
        self.assertEqual(self.target(str(uuidlib.uuid4()), self.root), (("none",), ("none",), True))

    def test_a_session_that_joined_another_project_is_found_there(self):
        sid, _ = self.live()
        q = self.project_of(self.repo("other"))
        with mock.patch.dict(os.environ, CLAUDE_CODE_SESSION_ID=sid):
            code, out = self.cli("join", q.id)
        self.assertEqual(code, 0, out)
        got, want, slow = self.target(sid, self.root)
        self.assertEqual(got, want)
        self.assertEqual((got[:3], slow), (("member", q.id, sid), False))

    def test_a_seats_session_is_find_targets(self):
        sid, _ = self.session()
        seat = self.seed_seat("worker", sid)
        got, want, slow = self.target(sid, self.root)
        self.assertEqual((got, slow), (want, True))
        self.assertEqual(got[:1], ("seat",))
        self.assertIsNotNone(seat)


HOOK = os.path.join(os.path.dirname(HERE), "hooks", "smns-derive.sh")


class Hook(unittest.TestCase):
    """smns-derive.sh alone, a stand-in for the CLI under its plugin root."""

    def setUp(self):
        self.home = tempfile.mkdtemp(dir=T.BASE)
        self.sminos_home = os.path.join(self.home, "s")
        os.makedirs(self.sminos_home)
        scripts = os.path.join(self.home, "plugin", "skills", "sminos", "scripts")
        os.makedirs(scripts)
        self.cli = os.path.join(scripts, "sminos")
        with open(self.cli, "w") as f:
            f.write('#!/usr/bin/env bash\nprintf "%s\\n" "$@" > "$SEEN.part"\n'
                    'mv "$SEEN.part" "$SEEN"\n')
        os.chmod(self.cli, 0o755)
        self.seen = os.path.join(self.home, "seen")

    def run_hook(self, payload, **env):
        got = subprocess.run(["bash", HOOK], input=payload, capture_output=True, timeout=60, env={
            **os.environ, "SMINOS_HOME": self.sminos_home, "CLAUDE_PLUGIN_ROOT": os.path.join(self.home, "plugin"),
            "SEEN": self.seen, "TMPDIR": self.home, **env})
        self.assertEqual((got.returncode, got.stdout, got.stderr), (0, b"", b""))

    def started(self):
        for _ in range(600):
            if os.path.exists(self.seen):
                with open(self.seen) as f:
                    return f.read().splitlines()
            time.sleep(0.05)
        self.fail("nothing started")

    def test_the_payload_reaches_derive_whole_in_a_private_file(self):
        raw = json.dumps({"session_id": "s", "compact_summary": "%s \\ $(x) `y`\n\"agent_id\"" * 5000}).encode()
        self.run_hook(raw)
        argv = self.started()
        self.assertEqual(argv[:2], ["derive", "--compacted-payload"])
        d = os.path.join(self.sminos_home, "derive-payloads")
        self.assertRegex(argv[2], "^" + re.escape(d) + r"/derive-hook\.\w+$")
        with open(argv[2], "rb") as f:
            self.assertEqual(f.read(), raw)
        self.assertEqual([stat.S_IMODE(os.stat(p).st_mode) for p in (d, argv[2])], [0o700, 0o600])

    def test_with_no_sminos_home_the_payload_goes_to_the_temporary_directory(self):
        self.run_hook(b"{}", SMINOS_HOME=os.path.join(self.home, "none"))
        self.assertTrue(self.started()[2].startswith(os.path.join(self.home, "derive-hook.")))
        self.assertFalse(os.path.exists(os.path.join(self.home, "none")))

    def test_nothing_starts_and_nothing_stays(self):
        self.run_hook(b"")
        self.run_hook(b"{}", SMNS_INTERNAL="1")
        os.unlink(self.cli)
        self.run_hook(b"{}")
        d = os.path.join(self.sminos_home, "derive-payloads")
        self.assertEqual(os.listdir(d) if os.path.isdir(d) else [], [])
        time.sleep(0.5)
        self.assertFalse(os.path.exists(self.seen))


def git(root, *argv):
    subprocess.run(["git", "-C", root, "-c", "user.name=t", "-c", "user.email=t@t", *argv], check=True,
                   capture_output=True)


class Who(Deriving):
    """`who @<session>`, `who <commit>`, and `list`, with summaries."""

    def remote(self, machine="beta", alias="far", summary=None, state="idle", **state_fields):
        """Another machine's member, in this project's log under that machine's writer."""
        sid = str(uuidlib.uuid4())
        w = "%s/%s" % (machine, sid)
        sminos.log_append(self.p, w, "joined", session=sid, alias=alias, name_source="user", machine=machine,
                          cwd="/w", worktree="", role="", seat="", by="", session_kind="interactive",
                          thread=str(uuidlib.uuid4()))
        sminos.log_append(self.p, w, "state", session=sid, state=state, machine=machine, **state_fields)
        if summary:
            sminos.log_append(self.p, w, "in-charge", session=sid, text="Runs far things.", source="derived",
                              summary=summary)
        sminos.forget_caches()
        return sid

    def commit(self, line):
        with open(os.path.join(self.root, "f"), "a") as f:
            f.write(line + "\n")
        git(self.root, "add", "f")
        git(self.root, "commit", "-q", "-m", "work\n\n" + line)
        return subprocess.run(["git", "-C", self.root, "rev-parse", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()

    def test_who_at_short_alias_and_project_alias_print_the_summary_with_its_age(self):
        sid, _ = self.live()
        self.derive(sid, "Owns the parser.\n" + THREE)
        m = self.member(sid)
        for tag in ("@" + sid[:8], "@" + m.alias, "@%s/%s" % (self.p.name, m.alias)):
            with self.subTest(tag=tag):
                code, out = self.cli("who", tag)
                self.assertEqual(code, 0, out)
                self.assertIn("now %s#%s" % (m.alias, sid[:8]), out)
                self.assertIn("  works on: Owns the parser.", out)
                self.assertRegex(out, r"\n  doing \([^)]+\): %s\n" % SUMMARY["doing"])
                self.assertIn("\n  made: %s\n" % SUMMARY["made"], out)
                self.assertIn("\n  next: %s\n" % SUMMARY["next"], out)
                self.assertIn('reach: sminos say "@%s ..."' % sid[:8], out)

    def test_who_at_a_name_no_session_answers_exits_4(self):
        code, out = self.cli("who", "@nobody-here")
        self.assertEqual(code, 4, out)
        self.assertIn("no member @nobody-here", out)

    def test_who_commit_shows_it_and_list_does_not_and_list_json_carries_it(self):
        sid, _ = self.live()
        self.derive(sid, "Owns the parser.\n" + THREE)
        m = self.member(sid)
        sha = self.commit("Sminos-Session: %s#%s (%s on %s)" % (m.alias, sid[:8], self.p.name, m.machine))
        code, out = self.cli("who", sha)
        self.assertEqual(code, 0, out)
        self.assertIn("\n  made: %s\n" % SUMMARY["made"], out)
        code, out = self.cli("list")
        self.assertEqual(code, 0, out)
        self.assertNotIn("doing:", out)
        self.assertNotIn(SUMMARY["made"], out)
        code, out = self.cli("list", "--json")
        row = next(r for r in json.loads(out) if r["session"] == sid)
        self.assertEqual(row["summary"], SUMMARY)
        self.assertIsInstance(row["summary_age"], (int, float))
        other, _ = self.session()
        self.reconcile()
        code, out = self.cli("list", "--json")
        row = next(r for r in json.loads(out) if r["session"] == other)
        self.assertEqual((row["summary"], row["summary_age"]), (None, None))

    def test_a_summary_another_machine_wrote_shows(self):
        sid = self.remote(summary=SUMMARY)
        code, out = self.cli("who", "@" + sid[:8])
        self.assertEqual(code, 0, out)
        self.assertIn("now far#%s, %s on beta: idle" % (sid[:8], self.p.name), out)
        self.assertIn("\n  next: %s\n" % SUMMARY["next"], out)

    def test_a_malformed_summary_is_none(self):
        sid = self.remote(summary={"doing": "a", "made": "", "next": "c"})
        self.assertIsNone(self.member(sid).summary)
        sid = self.remote(summary="doing: a")
        self.assertIsNone(self.member(sid).summary)

    def test_a_later_set_line_keeps_the_summary(self):
        sid = self.remote(summary=SUMMARY)
        sminos.log_append(self.p, "beta/%s" % sid, "in-charge", session=sid, text="Set by hand.", source="set")
        m = self.member(sid)
        self.assertEqual((m.charge, m.summary), ("Set by hand.", SUMMARY))

    def test_a_remote_member_held_for_transcript_says_a_message_waits_and_no_resume(self):
        sid = self.remote(state="gone", wake="held", why="transcript")
        code, out = self.cli("who", "@" + sid[:8])
        self.assertEqual(code, 0, out)
        self.assertIn('leave it a message, held until a process of it runs (%s): sminos say "@%s ..."'
                      % (sminos.HOLD_WORDS["transcript"], sid[:8]), out)
        self.assertNotIn("claude --resume", out)

    def test_a_local_gone_member_with_no_seat_says_nothing_here_resumes_it(self):
        sid, proc = self.session()   # no transcript of it here
        self.reconcile()
        self.end(proc)
        # A session its human opened is stopped by its record (stopped_human): `gone` is a seatless member's with
        # neither that record nor a transcript here.
        with mock.patch.object(threads, "stopped_human", return_value=False):
            code, out = self.cli("who", "@" + sid[:8])
        self.assertEqual(code, 0, out)
        self.assertIn(": gone", out)
        self.assertIn("  nothing on this machine resumes it", out)
        self.assertNotIn("claude --resume", out)

    def withdrawn(self, sid, rev=1):
        """The owner's withdrawal of this machine's view of a remote session: the `unlisted` notice."""
        sminos.log_append(self.p, "beta/%s" % sid, "unlisted", session=sid, policyRev=rev)
        sminos.forget_caches()

    def test_a_session_that_continues_a_withdrawn_one_carries_no_summary_from_it(self):
        former = self.remote(summary={**SUMMARY, "made": "WITHDRAWN-SECRET plans"})
        later = self.remote(alias="far2")
        sminos.log_append(self.p, "beta/%s" % former, "retired", session=former, reason="continued", to=later)
        sminos.forget_caches()
        self.assertEqual(self.member(later).former, (former,), "it continues the former")
        self.assertEqual(self.member(later).summary["made"], "WITHDRAWN-SECRET plans", "visible, it carries it")
        self.assertEqual(self.member(later).charge, "Runs far things.", "visible, it carries its line too")
        self.withdrawn(former)
        self.assertIsNone(self.member(later).summary)
        self.assertEqual(self.member(later).charge, "far2", "the withdrawn line is gone: its name is all it has")
        code, out = self.cli("who", "@" + later[:8])
        self.assertEqual(code, 0, out)
        self.assertNotIn("WITHDRAWN-SECRET", out)
        code, out = self.cli("list", "--json")
        self.assertNotIn("WITHDRAWN-SECRET", out)

    def test_who_commit_naming_a_retired_withdrawn_session_prints_no_summary(self):
        sid = self.remote(summary={**SUMMARY, "doing": "WITHDRAWN-SECRET work"})
        sminos.log_append(self.p, "beta/%s" % sid, "retired", session=sid, reason="retired")
        self.withdrawn(sid)
        sha = self.commit("Sminos-Session: far#%s (%s on beta)" % (sid[:8], self.p.name))
        code, out = self.cli("who", sha)
        self.assertEqual(code, 0, out)
        self.assertIn("far#%s" % sid[:8], out, "the session is still said")
        self.assertNotIn("WITHDRAWN-SECRET", out)

    def test_who_commit_naming_a_retired_withdrawn_successor_prints_no_summary_from_its_visible_predecessor(self):
        before = self.remote(summary={**SUMMARY, "made": "PREDECESSOR-SECRET plans"})
        after = self.remote(alias="far2")
        sminos.log_append(self.p, "beta/%s" % before, "retired", session=before, reason="continued", to=after)
        sminos.log_append(self.p, "beta/%s" % after, "retired", session=after, reason="retired")
        sminos.forget_caches()
        sha = self.commit("Sminos-Session: far2#%s (%s on beta)" % (after[:8], self.p.name))
        code, out = self.cli("who", sha)
        self.assertEqual(code, 0, out)
        self.assertIn("PREDECESSOR-SECRET", out, "visible, the successor carries its predecessor's summary")
        self.assertIn("works on: Runs far things.", out, "and its in-charge line")
        self.withdrawn(after)
        code, out = self.cli("who", sha)
        self.assertEqual(code, 0, out)
        self.assertIn("far2#%s" % after[:8], out, "the session is still said")
        self.assertNotIn("PREDECESSOR-SECRET", out)
        self.assertNotIn("Runs far things.", out, "nor the predecessor's line (charge_of, as summary_of)")


class Writers(Deriving):
    """`summary_session`, `charge_session` and `status_session` in `list --json` (#765)."""
    remote = Who.remote

    def row(self, sid):
        code, out = self.cli("list", "--json")
        self.assertEqual(code, 0, out)
        return next(r for r in json.loads(out) if r["session"] == sid)

    def written(self, row):
        return {k: row[k] for k in ("summary_session", "charge_session", "status_session")}

    def wrote(self, sid, line="Runs the parser.", status="reading the parser"):
        w = sminos.writer_id(sid)
        sminos.log_append(self.p, w, "in-charge", session=sid, text=line, source="derived", summary=SUMMARY)
        sminos.lifecycle(self.p, sid, "status", text=status)
        sminos.forget_caches()

    def test_a_refilled_seats_row_names_its_previous_occupant_for_what_that_one_wrote(self):
        old, proc = self.session()
        self.seed_seat("w", old)
        seat_id = threads.thread_of(old)["thread"]
        self.wrote(old)
        self.end(proc)
        self.reconcile()
        new, _, out = T.Sessions.refill(self, seat_id, alias="w")
        self.assertEqual(threads.get(seat_id)["current"], new, out)
        row = self.row(new)
        self.assertEqual((row["summary"], row["charge"], row["status"]),
                         (SUMMARY, "Runs the parser.", "reading the parser"), "the predecessor's fields")
        self.assertEqual(self.written(row), {"summary_session": old, "charge_session": old,
                                             "status_session": old})
        sminos.lifecycle(self.p, new, "status", text="its own status")   # the new occupant writes one field
        sminos.forget_caches()
        row = self.row(new)
        self.assertEqual((row["status"], row["status_session"], row["summary_session"]),
                         ("its own status", new, old))

    def test_a_row_whose_own_session_wrote_the_fields_names_that_session(self):
        sid, _ = self.live()
        self.wrote(sid)
        self.assertEqual(self.written(self.row(sid)),
                         {"summary_session": sid, "charge_session": sid, "status_session": sid})
        far = self.remote(alias="far")   # no line: the charge is its name
        row = self.row(far)
        self.assertEqual((row["charge"], row["charge_source"]), ("far", "name"))
        self.assertEqual(self.written(row), {"summary_session": None, "charge_session": far,
                                             "status_session": None})

    def continued(self, then_alias, then=None, writer="beta/%s"):
        """A session named `inherited` that went on in `then` (its `joined` naming `then_alias`): (first, then)."""
        first, then, thread = str(uuidlib.uuid4()), then or str(uuidlib.uuid4()), str(uuidlib.uuid4())
        for sid, alias in ((first, "inherited"), (then, then_alias or then[:8])):
            if sid == then and then_alias is None:
                continue   # its own process joins it
            sminos.log_append(self.p, writer % sid, "joined", session=sid, alias=alias, name_source="user",
                              machine="beta" if writer.startswith("beta") else sminos.host_name(), cwd="/w",
                              worktree="", role="", seat="", by="", session_kind="interactive", thread=thread)
            if sid == first:
                sminos.log_append(self.p, writer % sid, "retired", session=sid, reason="continued", to=then,
                                  by="", thread=thread)
        sminos.forget_caches()
        return first, then

    def assert_named_by(self, then, first):
        row = self.row(then)
        self.assertEqual((row["alias"], row["charge"], row["charge_source"], row["former"]),
                         ("inherited", "inherited", "name", [first]))
        self.assertEqual(row["charge_session"], first, "the session the name came from, not the one holding it")

    def test_a_name_held_from_a_session_it_continues_names_that_session(self):
        self.assert_named_by(*reversed(self.continued(then_alias="")))

    def test_a_hand_offs_copy_of_the_name_names_the_session_it_came_from(self):
        self.assert_named_by(*reversed(self.continued(then_alias="inherited")))

    def test_a_successors_engine_name_spelled_as_its_predecessors_names_the_predecessor(self):
        then = str(uuidlib.uuid4())
        first, _ = self.continued(then_alias=None, then=then, writer=sminos.host_name() + "/%s")
        self.session(sid=then, name="inherited")
        self.reconcile()
        self.assert_named_by(then, first)

    def test_each_is_null_with_its_field_empty_and_for_a_seats_now_no_event_supplied(self):
        sid, _ = self.session()
        self.reconcile()
        row = self.row(sid)
        self.assertEqual((row["summary"], row["status"]), (None, ""))
        self.assertEqual((row["summary_session"], row["status_session"]), (None, None))
        self.assertEqual(row["charge_session"], sid if row["charge"] else None)
        seated, _ = self.session()
        self.seed_seat("s", seated)
        sminos.meta_set(threads.thread_of(seated)["thread"], {"now": "a line no event carries"}, bump=False)
        sminos.forget_caches()
        row = self.row(seated)
        self.assertEqual((row["status"], row["status_session"]), ("a line no event carries", None))


if __name__ == "__main__":
    unittest.main(verbosity=2)

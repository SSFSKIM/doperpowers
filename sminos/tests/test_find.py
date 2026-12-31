#!/usr/bin/env python3
"""`sminos find "<question>"`, the org's search
(docs/doperpowers/specs/2026-11-23-sminos-session-search-design.md, §3;
its acceptance 5, 6 and 6a).

- The call: one internal process (`SMNS_INTERNAL=1`, its marker present
  while it runs), `claude -p --safe-mode --no-session-persistence --model
  haiku --tools ""`, never `--bare`, the corpus then the question on its
  standard input, from $SMINOS_HOME, on the caller's first-party login: no
  gateway variable, no ANTHROPIC_*, no provider switch reaches it, and
  CLAUDE_CODE_OAUTH_TOKEN and CLAUDE_CONFIG_DIR reach it unchanged.
- The corpus: list --org's rows, live and stopped, never the caller, a
  retired or ended member (but with --all), a project that has left this
  machine, or a session withdrawn from this machine's view; every field
  capped. One larger than a call's budget is asked in parts side by side,
  every session in exactly one, and those they name are ranked by one call
  more; past FIND_PARTS_MAX it is refused before any call.
- The answer: shorts checked against the corpus (an unknown one dropped and
  counted, a repeat dropped, five at most), each match its row, why,
  summary and reach lines; none is exit 4; a malformed answer, a crash or a
  timeout exit 1, in text and in --json.
- The gate (run_internal): a gate closed without its release starts
  nothing; a marker that cannot be written kills and reaps the child.

Hermetic: test_threads.Machine's temporary HOME and SMINOS_HOME, the
`claude` stand-in (fake_claude.py) first on PATH, or ask_model stood in for by a
function where only the answer matters.
Run: python3 -B sminos/tests/test_find.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import contextlib
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import tempfile
import time
import unittest
import uuid as uuidlib
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from test_threads import BASE, Machine, sminos  # noqa: E402

FORK = sminos.sibling_module("sminos_fork")
SUMMARY = {"doing": "moving the CI of three repositories onto one runner",
           "made": "ci-kit's gate list, PR #41 in example/ci-kit, the decision to pin runners",
           "next": "waiting on the runner image, then the docs"}

# The `claude` stand-in (fake_claude.py) first on PATH: a `-p` call's argv, environment, working directory,
# marker and standard input go to find-calls.log; it answers $FAKE_CLAUDE_FIND_RESULT, or crashes, errs or sleeps
# by $FAKE_CLAUDE_FIND_MODE.
FAKE_BIN = os.path.join(BASE, "find-bin")
FAKE = os.path.join(FAKE_BIN, "claude")
os.makedirs(FAKE_BIN, exist_ok=True)
if not os.path.lexists(FAKE):
    os.symlink(os.path.join(HERE, "fake_claude.py"), FAKE)

NONE = json.dumps({"matches": [], "note": ""})


class Finding(Machine):
    def setUp(self):
        super().setUp()
        state = os.path.join(self.home, "fake-claude")
        self.log = os.path.join(state, "find-calls.log")
        for k in ("CLAUDE_CODE_SESSION_ID", "FAKE_CLAUDE_FIND_MODE", "FAKE_CLAUDE_FIND_RESULT", "SMINOS_FIND_TIMEOUT",
                  "FAKE_CLAUDE_STATE"):
            self.addCleanup(os.environ.pop, k, None)
            os.environ.pop(k, None)
        os.environ["FAKE_CLAUDE_STATE"] = state
        path = os.environ["PATH"]
        self.addCleanup(os.environ.__setitem__, "PATH", path)
        os.environ["PATH"] = FAKE_BIN + os.pathsep + path

    def calls(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log) as f:
            return [json.loads(line) for line in f if line.strip()]

    def run_cli(self, *argv):
        """The CLI in this process: (exit, stdout, stderr)."""
        out, err = io.StringIO(), io.StringIO()
        here = os.getcwd()
        os.chdir(self.root)
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                try:
                    sminos.main(list(argv))
                    code = 0
                except SystemExit as e:
                    code = e.code or 0
        finally:
            os.chdir(here)
            sminos.forget_caches()
        return code, out.getvalue(), err.getvalue()

    def answered(self, text, *argv):
        """`find <argv>` with the model answering `text`, or text(prompt): (exit, stdout, stderr, the prompts it was
        asked)."""
        prompts = []

        def ask(prompt, **kw):
            prompts.append(prompt)
            return FORK.ForkAnswer(text(prompt) if callable(text) else text, "model", {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0}, False)
        with mock.patch.object(FORK, "ask_model", ask):
            code, out, err = self.run_cli("find", *argv)
        return code, out, err, prompts

    def remote(self, machine="beta", alias="far", summary=None, state="idle", charge="Runs far things.", p=None,
               branch="main", **state_fields):
        """Another machine's member, in the project's log under that machine's writer."""
        p = p or self.p
        sid = str(uuidlib.uuid4())
        w = "%s/%s" % (machine, sid)
        sminos.log_append(p, w, "joined", session=sid, alias=alias, name_source="user", machine=machine,
                          cwd="/w", worktree="", role="", seat="", by="", session_kind="interactive", repo="repo",
                          branch=branch, thread=str(uuidlib.uuid4()))
        sminos.log_append(p, w, "state", session=sid, state=state, machine=machine, **state_fields)
        if charge is not None:
            sminos.log_append(p, w, "in-charge", session=sid, text=charge, source="derived",
                              **({"summary": summary} if summary else {}))
        sminos.forget_caches()
        return sid


# ---------------------------------------------------------------- acceptance 5: the call


class Call(Finding):
    def test_one_internal_process_on_the_first_party_login_the_question_after_the_corpus(self):
        sid = self.remote(alias="ci-owner", summary=SUMMARY)
        gateway = os.path.join(self.home, "gateway-settings.json")
        with open(gateway, "w") as f:
            json.dump({"env": {"GATEWAY_ONLY_KEY": "g", "ANTHROPIC_BASE_URL": "http://gateway.invalid"}}, f)
        config = os.path.join(os.environ["HOME"], ".claude")
        caller = {"CLODEX_SETTINGS": gateway, "GATEWAY_ONLY_KEY": "g", "ANTHROPIC_BASE_URL": "http://gateway.invalid",
                  "ANTHROPIC_AUTH_TOKEN": "tok", "ANTHROPIC_API_KEY": "key", "ANTHROPIC_MODEL": "a-model",
                  "CLAUDE_CODE_USE_BEDROCK": "1", "CLAUDE_CODE_USE_VERTEX": "1", "CLAUDE_CODE_SUBAGENT_MODEL": "m",
                  "CLAUDE_CODE_USE_ANTHROPIC_AWS": "1", "CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD": "1",
                  "OTEL_EXPORTER_OTLP_ENDPOINT": "http://collector.invalid", "OTEL_LOGS_EXPORTER": "otlp",
                  "CLAUDE_CODE_ENABLE_TELEMETRY": "1",
                  "MAWS_LANE": "B", "CLAUDE_CODE_OAUTH_TOKEN": "first-party", "CLAUDE_CONFIG_DIR": config,
                  "FAKE_CLAUDE_FIND_RESULT": json.dumps({"matches": [{"short": sid[:8], "why": "owns the CI"}]})}
        with mock.patch.dict(os.environ, caller):
            code, out, err = self.run_cli("find", "who", "runs", "CI")
        self.assertEqual(code, 0, out + err)
        calls = self.calls()
        self.assertEqual(len(calls), 1, "one call")
        c = calls[0]
        argv = c["argv"]
        self.assertEqual(argv[0], "-p")
        for flags in (["--safe-mode"], ["--no-session-persistence"], ["--model", "haiku"], ["--effort", "medium"],
                      ["--tools", ""], ["--output-format", "json"]):
            at = argv.index(flags[0])
            self.assertEqual(argv[at:at + len(flags)], flags)
        for absent in ("--bare", "--resume", "--fork-session"):
            self.assertNotIn(absent, argv)
        self.assertEqual(c["env"]["internal"], "1")
        self.assertTrue(c["marker"], "its pid is marked internal while it runs")
        self.assertEqual(os.listdir(os.path.join(os.environ["SMINOS_HOME"], "internal")), [], "and unmarked after")
        self.assertEqual(os.path.realpath(c["cwd"]), os.path.realpath(os.environ["SMINOS_HOME"]))
        for gone in ("CLODEX_SETTINGS", "GATEWAY_ONLY_KEY", "ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN",
                     "ANTHROPIC_API_KEY", "ANTHROPIC_MODEL", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX",
                     "CLAUDE_CODE_SUBAGENT_MODEL", "MAWS_LANE", "CLAUDE_CODE_USE_ANTHROPIC_AWS",
                     "CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD", "OTEL_EXPORTER_OTLP_ENDPOINT", "OTEL_LOGS_EXPORTER",
                     "CLAUDE_CODE_ENABLE_TELEMETRY"):
            self.assertNotIn(gone, c["env"]["set"])
        self.assertEqual(c["env"]["set"], ["CLAUDE_CODE_OAUTH_TOKEN"], "of the transport and login variables, the token")
        self.assertEqual(c["env"]["oauth"], "first-party", "unchanged")
        self.assertEqual(c["env"]["config"], config)
        self.assertEqual(c["env"]["path"], os.environ["PATH"])
        stdin = c["stdin"]
        self.assertTrue(stdin.endswith("Question: who runs CI"), stdin[-200:])
        self.assertLess(stdin.index("[%s] ci-owner" % sid[:8]), stdin.index("Question: who runs CI"))
        self.assertTrue(stdin.startswith(sminos.FIND_PROMPT.split("%s")[0]), "the instructions first")
        self.assertIn("ci-owner [%s]" % sid[:8], out)

    def test_no_words_is_usage_and_the_old_flags_are_refused(self):
        for argv in (["find"], ["find", "  "], ["find", "x", "--stopped"], ["find", "x", "--bogus"]):
            with self.subTest(argv=argv):
                code, out, err = self.run_cli(*argv)
                self.assertEqual(code, 2, out + err)
        self.assertEqual(self.calls(), [], "nothing is asked")


# ---------------------------------------------------------------- acceptance 5: the corpus


class Corpus(Finding):
    def test_live_and_stopped_with_their_summaries_never_the_caller_retired_or_ended(self):
        live = self.remote(alias="live-one", summary=SUMMARY)
        stopped = self.remote(alias="stopped-one", state="stopped", wake="woken")
        ended = self.remote(alias="ended-one")
        sminos.log_append(self.p, "beta/%s" % ended, "retired", session=ended, reason="retire")
        retired_machine = self.remote(machine="gamma", alias="on-gamma")
        os.makedirs(os.path.join(os.environ["SMINOS_HOME"], "daemon"), exist_ok=True)
        sminos.write_json(os.path.join(os.environ["SMINOS_HOME"], "daemon", "org.json"), {
            "projects": [], "machines": [{"name": "beta"}, {"name": "gamma", "retired": True}], "at": sminos.now()})
        me, _ = self.session()
        self.reconcile()
        sminos.forget_caches()
        os.environ["CLAUDE_CODE_SESSION_ID"] = me
        code, out, err, prompts = self.answered(NONE, "anything")
        self.assertEqual(code, 4, out + err)
        prompt = prompts[0]
        self.assertIn("[%s] live-one" % live[:8], prompt)
        self.assertIn("doing (", prompt)
        self.assertIn("made: %s" % SUMMARY["made"], prompt)
        self.assertIn("[%s] stopped-one" % stopped[:8], prompt)
        for absent in (me, ended, retired_machine):
            self.assertNotIn("[%s]" % absent[:8], prompt)

        code, out, err, prompts = self.answered(NONE, "anything", "--all")
        prompt = prompts[0]
        self.assertIn("[%s] ended-one" % ended[:8], prompt, "a seatless ended thread, with --all")
        self.assertIn("[%s] on-gamma" % retired_machine[:8], prompt, "a retired machine's member, with --all")
        self.assertNotIn("[%s]" % me[:8], prompt, "never the caller")

    def test_a_project_that_has_left_this_machine_contributes_nothing(self):
        other = self.project_of(self.repo("other"))
        gone = self.remote(alias="left-behind", p=other)
        here = self.remote(alias="still-here")
        os.makedirs(os.path.dirname(sminos.leaving_path()), exist_ok=True)
        sminos.write_json(sminos.leaving_path(), {"counted": {}, "left": [other.id]})
        sminos.forget_caches()
        for argv in (("q",), ("q", "--all")):
            with self.subTest(argv=argv):
                _, _, _, prompts = self.answered(NONE, *argv)
                self.assertIn("[%s]" % here[:8], prompts[0])
                self.assertNotIn("[%s]" % gone[:8], prompts[0])

    def test_a_session_withdrawn_from_this_machine_never_reaches_the_model(self):
        withdrawn = self.remote(alias="private-one", summary={**SUMMARY, "made": "WITHDRAWN-SECRET"})
        kept = self.remote(alias="kept-one")
        sminos.log_append(self.p, "beta/%s" % withdrawn, "unlisted", session=withdrawn, policyRev=1)
        sminos.forget_caches()
        for argv in (("q",), ("q", "--all")):
            with self.subTest(argv=argv):
                _, _, _, prompts = self.answered(NONE, *argv)
                self.assertIn("[%s]" % kept[:8], prompts[0])
                self.assertNotIn(withdrawn[:8], prompts[0])
                self.assertNotIn("WITHDRAWN-SECRET", prompts[0])

    def test_a_withdrawn_predecessors_line_never_reaches_the_model_through_its_successor(self):
        before = self.remote(alias="earlier", charge="PREDECESSOR-LINE-SECRET")
        later = self.remote(alias="went-on", charge=None)
        sminos.log_append(self.p, "beta/%s" % before, "retired", session=before, reason="continued", to=later)
        sminos.forget_caches()
        _, _, _, prompts = self.answered(NONE, "q")
        self.assertIn("PREDECESSOR-LINE-SECRET", prompts[0], "visible, the successor carries its line")
        sminos.log_append(self.p, "beta/%s" % before, "unlisted", session=before, policyRev=1)
        sminos.forget_caches()
        _, _, _, prompts = self.answered(NONE, "q")
        self.assertIn("[%s] went-on" % later[:8], prompts[0])
        self.assertNotIn("PREDECESSOR-LINE-SECRET", prompts[0])

    def test_a_member_in_two_projects_is_one_entry_in_the_project_it_joined_last(self):
        """A move's dual membership: the row of the project it moved to, as a name resolves (one_per_session)."""
        other = self.project_of(self.repo("zz-destination"))
        sid = self.remote(alias="mover")
        time.sleep(0.01)
        w = "beta/%s" % sid
        sminos.log_append(other, w, "joined", session=sid, alias="mover", name_source="user", machine="beta",
                          cwd="/w", worktree="", role="", seat="", by="", session_kind="interactive")
        sminos.log_append(other, w, "state", session=sid, state="idle", machine="beta")
        sminos.forget_caches()
        _, _, _, prompts = self.answered(NONE, "q")
        self.assertEqual(prompts[0].count("[%s]" % sid[:8]), 1)
        self.assertIn("[%s] mover — %s on beta" % (sid[:8], other.name), prompts[0], "the destination's row")

    def test_a_thread_the_caller_has_left_is_in_the_corpus(self):
        """Only the caller's current thread is its own: the session that went on with a thread it left is not."""
        before = self.remote(alias="earlier")
        later = self.remote(alias="went-on")
        sminos.log_append(self.p, "beta/%s" % before, "retired", session=before, reason="continued", to=later)
        sminos.forget_caches()
        self.assertIn(before, next(m for m in sminos.members(self.p) if m.session == later).former)
        os.environ["CLAUDE_CODE_SESSION_ID"] = before
        _, _, _, prompts = self.answered(NONE, "q")
        self.assertIn("[%s] went-on" % later[:8], prompts[0])

    def test_every_field_is_capped_and_normalized(self):
        sid = self.remote(alias="long", branch="b" * 300, charge="x")
        sminos.log_append(self.p, "beta/%s" % sid, "in-charge", session=sid, text="L" * 5000, source="set")
        weird = self.remote(alias="weird", charge="line\x07 with\n\tbreaks   and  runs")
        sminos.forget_caches()
        _, _, _, prompts = self.answered(NONE, "q")
        prompt = prompts[0]
        self.assertIn("): " + "L" * 200 + "\n", prompt, "a 5,000-character set line reaches the corpus as 200")
        self.assertNotIn("L" * 201, prompt)
        self.assertIn("repo@" + "b" * 64 + ";", prompt, "a 300-character branch as 64")
        self.assertNotIn("b" * 65, prompt)
        self.assertIn("): line with breaks and runs\n", prompt)
        self.assertIn("[%s] weird" % weird[:8], prompt)
        entry = sminos.find_entry(self.p, next(m for m in sminos.members(self.p) if m.session == sid))
        self.assertTrue(entry.startswith("[%s] long — %s on beta; idle (interactive); repo@%s" % (
            sid[:8], self.p.name, "b" * 64)), entry)

    def in_parts(self, answer, calls=3, sessions=7):
        """find over `sessions` sessions with a budget that holds about sessions / calls of them a call."""
        sids = [self.remote(alias="worker-%d" % i) for i in range(sessions)]
        _, _, _, [whole] = self.answered(NONE, "q")
        rest = len(sminos.find_prompt([], "q"))
        with mock.patch.object(sminos, "FIND_PROMPT_MAX", rest + (len(whole) - rest) // calls + 40):
            got = self.answered(answer, "q")
            self.budget = sminos.FIND_PROMPT_MAX
        return sids, got

    @staticmethod
    def held(prompt, sids):
        return [s for s in sids if "[%s]" % s[:8] in prompt]

    def test_a_directory_over_the_budget_is_asked_in_parts_and_what_they_name_is_ranked_once(self):
        def answer(prompt):
            shorts = [line[1:9] for line in prompt.split("\n") if line.startswith("[")]
            # A part names its first two; the ranking call, asked over fewer than all, puts the last first.
            named = shorts[::-1] if len(shorts) > 3 else shorts[:2]
            return json.dumps({"matches": [{"short": "[%s]" % s, "why": "fits"} for s in named], "note": ""})
        sids, (code, out, err, prompts) = self.in_parts(answer)
        self.assertEqual(code, 0, out + err)
        *parts, ranked = prompts
        self.assertGreater(len(parts), 1)
        self.assertTrue(all(len(p) <= self.budget for p in parts), [len(p) for p in parts])
        self.assertEqual(sorted(s for p in parts for s in self.held(p, sids)), sorted(sids), "each session in one part")
        named = [s for p in parts for s in self.held(p, sids)[:2]]
        self.assertCountEqual(self.held(ranked, sids), named, "the ranking reads those the parts named, no other")
        self.assertEqual(out.count("why: fits"), min(len(named), sminos.FIND_MATCHES_MAX))

    def test_one_part_alone_naming_a_session_is_the_answer_and_none_is_no_match(self):
        def answer(prompt):
            if not self.sid or "[%s]" % self.sid[:8] not in prompt:
                return NONE
            return json.dumps({"matches": [{"short": self.sid[:8], "why": "fits"}], "note": ""})
        self.sid = ""
        sids, (code, _, err, prompts) = self.in_parts(answer)
        self.assertEqual(code, 4, err)
        asked = len(prompts)
        self.sid = sids[-1]
        with mock.patch.object(sminos, "FIND_PROMPT_MAX", max(map(len, prompts))):
            code, out, err, prompts = self.answered(answer, "q")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(len(prompts), asked, "nothing to rank")
        self.assertIn(sids[-1][:8], out)

    def test_a_part_that_fails_fails_the_whole(self):
        def answer(prompt):
            return "no JSON here" if "worker-0 " in prompt else NONE
        _, (code, out, err, _) = self.in_parts(answer)
        self.assertEqual((code, out), (1, ""))
        self.assertIn("the model's answer holds no JSON object; " + sminos.FIND_KEYWORDS, err)

    def test_a_directory_past_every_call_starts_nothing(self):
        with mock.patch.object(sminos, "FIND_PARTS_MAX", 2):
            _, (code, out, err, prompts) = self.in_parts(NONE, calls=4)
        self.assertEqual((code, out, prompts), (1, "", []), "no call")
        self.assertRegex(err, r"^sminos: find: the directory is \d+ characters, over find's budget of 2 calls of \d+; narrow "
                              r"it with --project / --machine / --here / --channel, or list --org <words>\n$")

    def test_the_question_is_capped_at_a_thousand_characters(self):
        self.remote(alias="someone")
        _, _, _, prompts = self.answered(NONE, "w" * 1500)
        self.assertTrue(prompts[0].endswith("Question: " + "w" * 1000), prompts[0][-50:])


# ---------------------------------------------------------------- acceptance 6: the answer


class Answer(Finding):
    def test_matches_print_in_the_model_order_an_unknown_and_a_repeat_dropped(self):
        live = self.remote(alias="ci-owner", summary=SUMMARY)
        stopped = self.remote(alias="sleeper", state="stopped", wake="woken")
        text = json.dumps({"matches": [{"short": stopped[:8], "why": "made the runner image\nlast week"},
                                       {"short": "deadbeef", "why": "made up"},
                                       {"short": live[:8], "why": "owns the CI"},
                                       {"short": stopped[:8], "why": "again"}], "note": ""})
        code, out, err, _ = self.answered("```json\n%s\n```" % text, "who runs CI")
        self.assertEqual(code, 0, out + err)
        lines = out.splitlines()
        first = next(i for i, x in enumerate(lines) if x.startswith("sleeper [%s]" % stopped[:8]))
        second = next(i for i, x in enumerate(lines) if x.startswith("ci-owner [%s]" % live[:8]))
        self.assertLess(first, second, "the model's order")
        self.assertIn("@beta", lines[first])
        self.assertIn(self.p.name, lines[first], "the row names its project")
        self.assertEqual(lines[first + 1], "  why: made the runner image last week")
        self.assertIn('  or message it, which wakes it: sminos say "@%s ..."' % stopped[:8], lines[first:second])
        self.assertEqual(lines[second + 1], "  why: owns the CI")
        self.assertRegex(lines[second + 2], r"^  doing \([^)]+\): %s$" % SUMMARY["doing"])
        self.assertEqual(lines[second + 3:second + 5], ["  made: %s" % SUMMARY["made"], "  next: %s" % SUMMARY["next"]])
        self.assertEqual(lines[second + 5], '  reach: sminos say "@%s ..."' % live[:8])
        self.assertEqual(out.count("sleeper ["), 1, "a repeat is dropped")
        self.assertNotIn("again", out)
        self.assertEqual(lines[-1], "(the model named 1 session that is not in the directory; left out)")

        code, out, err, _ = self.answered(text, "who runs CI", "--json")
        self.assertEqual(code, 0, err)
        d = json.loads(out)
        self.assertEqual(set(d), {"question", "corpus", "matches", "note", "dropped"})
        self.assertEqual(d["question"], "who runs CI")
        self.assertEqual([m["session"] for m in d["matches"]], [stopped, live])
        self.assertEqual(d["matches"][1]["why"], "owns the CI")
        self.assertEqual(d["matches"][1]["summary"], SUMMARY)
        self.assertEqual(d["matches"][1]["project"], self.p.name)
        self.assertNotIn("ownersProof", d["matches"][1])
        self.assertEqual(d["dropped"], 1)
        self.assertTrue(any(e.startswith("[%s] ci-owner" % live[:8]) for e in d["corpus"]))

    def test_a_retired_machines_member_under_all_says_it_cannot_be_reached(self):
        sid = self.remote(machine="gamma", alias="on-gamma")
        os.makedirs(os.path.join(os.environ["SMINOS_HOME"], "daemon"), exist_ok=True)
        sminos.write_json(os.path.join(os.environ["SMINOS_HOME"], "daemon", "org.json"), {
            "projects": [], "machines": [{"name": "gamma", "retired": True}], "at": sminos.now()})
        sminos.forget_caches()
        code, out, err, _ = self.answered(json.dumps({"matches": [{"short": sid[:8], "why": "w"}]}), "q", "--all")
        self.assertEqual(code, 0, out + err)
        m = next(m for p, m in sminos.find_corpus("", True) if m.session == sid)
        self.assertIn("  " + sminos.retired_machine_words(m), out.splitlines())
        self.assertIn("gamma was retired", out)

    def test_the_note_is_one_clean_line_and_why_is_always_said(self):
        sid = self.remote(alias="someone")
        code, out, err, _ = self.answered(json.dumps({"matches": [{"short": sid[:8]}], "note": "a\x07b\n\tc"}), "q")
        self.assertEqual(code, 0, out + err)
        lines = out.splitlines()
        at = next(i for i, x in enumerate(lines) if x.startswith("someone [%s]" % sid[:8]))
        self.assertEqual(lines[at + 1], "  why:", "the why line, empty")
        self.assertIn("note: ab c", lines)

    def test_a_timeout_that_is_no_number_of_seconds_is_refused_before_any_call(self):
        self.remote(alias="someone")
        for value in ("abc", "0", "-3", "inf", "nan"):
            with self.subTest(value=value), mock.patch.dict(os.environ, {"SMINOS_FIND_TIMEOUT": value}):
                code, out, err = self.run_cli("find", "q")
                self.assertEqual(code, 1, out + err)
                self.assertEqual(err, "sminos: find: SMINOS_FIND_TIMEOUT is %r, not a number of seconds above 0\n"
                                 % value)
        self.assertEqual(self.calls(), [])

    def test_a_short_another_member_holds_as_its_alias_is_reached_by_the_whole_id(self):
        """say reads a short as an alias of the caller's project first: the reach line tags what reaches it."""
        far = self.remote(alias="far")
        near, proc = self.session(name=far[:8])
        self.peer_set(proc, nameSource="user")
        self.reconcile()
        self.assertEqual(next(m for m in sminos.members(self.p) if m.session == near).alias, far[:8])
        here = os.getcwd()
        os.chdir(self.root)   # the caller's project, as say reads it
        self.addCleanup(os.chdir, here)
        tags, _ = sminos._leading_run("@" + far[:8])
        self.assertEqual(sminos._resolve_tag(sminos.caller_scope(), tags[0])[1].session, near, "the collision")
        tags, _ = sminos._leading_run("@" + far)
        self.assertEqual(sminos._resolve_tag(sminos.caller_scope(), tags[0])[1].session, far, "the whole id reaches it")
        os.chdir(here)
        code, out, err, _ = self.answered(json.dumps({"matches": [{"short": far[:8], "why": "w"}]}), "q")
        self.assertEqual(code, 0, out + err)
        self.assertIn('  reach: sminos say "@%s ..."' % far, out.splitlines())
        code, out, err = self.run_cli("who", "@%s/far" % self.p.name)
        self.assertEqual(code, 0, out + err)
        self.assertIn('  reach: sminos say "@%s ..."' % far, out.splitlines())
        other = self.remote(alias="plain")
        code, out, err = self.run_cli("who", "@" + other[:8])
        self.assertIn('  reach: sminos say "@%s ..."' % other[:8], out.splitlines(), "a short that reaches it alone")

    def test_a_project_name_in_a_command_is_quoted(self):
        sid = self.remote(alias="asleep", state="stopped")
        with mock.patch.object(sminos, "tag_project", return_value="my work"):   # a name as a tag would give it
            code, out, err = self.run_cli("who", "@" + sid[:8])
        self.assertEqual(code, 0, out + err)
        self.assertIn("  or leave it a note it reads when resumed: sminos say --in 'my work' \"...\"", out.splitlines())

    def test_seven_valid_shorts_print_five(self):
        sids = [self.remote(alias="m%d" % i) for i in range(7)]
        code, out, err, _ = self.answered(json.dumps({"matches": [{"short": s[:8], "why": "w"} for s in sids]}), "q")
        self.assertEqual(code, 0, out + err)
        shown = [s for s in sids if "[%s]" % s[:8] in out]
        self.assertEqual(shown, sids[:5])

    def test_no_match_prints_the_note_and_exits_4(self):
        self.remote(alias="someone")
        code, out, err, _ = self.answered(json.dumps({"matches": [], "note": "nobody translates dictionaries"}), "q")
        self.assertEqual((code, out), (4, "no session matches: nobody translates dictionaries\n"), err)
        code, out, _, _ = self.answered(NONE, "q")
        self.assertEqual((code, out), (4, "no session matches\n"))
        code, out, _, _ = self.answered(json.dumps({"matches": [], "note": "none"}), "q", "--json")
        self.assertEqual(code, 4)
        d = json.loads(out)
        self.assertEqual((d["matches"], d["note"], d["dropped"]), ([], "none", 0))

    def test_only_unknown_shorts_is_no_match_and_says_so(self):
        self.remote(alias="someone")
        code, out, _, _ = self.answered(json.dumps({"matches": [{"short": "deadbeef"}, {"short": "feedface"}]}), "q")
        self.assertEqual(code, 4, out)
        self.assertIn("(the model named 2 sessions that are not in the directory; left out)", out)
        self.assertIn("no session matches", out)

    def test_a_malformed_answer_exits_1_with_its_reason(self):
        self.remote(alias="someone")
        for label, text in (("no matches list", "{}"), ("null matches", '{"matches": null}'),
                            ("no valid item", json.dumps({"matches": [1, {"why": "x"}]})),
                            ("no JSON object", "I could not find anyone.")):
            for json_flag in ((), ("--json",)):
                with self.subTest(label=label, json=bool(json_flag)):
                    code, out, err, _ = self.answered(text, "q", *json_flag)
                    self.assertEqual(code, 1, out + err)
                    self.assertEqual(out, "", "no match")
                    self.assertRegex(err, r"^sminos: find: .+; list --org <words> lists the sessions some words "
                                          r"match\n$")

    def test_a_crash_an_error_and_a_timeout_exit_1_with_the_reason(self):
        self.remote(alias="someone")
        for mode, said in (("crash", "the model call failed (exit 3): fake: the engine crashed"),
                           ("error", "the model call failed (exit 1)"),
                           ("sleep:5", "the model call timed out after 1s")):
            for json_flag in ((), ("--json",)):
                with self.subTest(mode=mode, json=bool(json_flag)):
                    with mock.patch.dict(os.environ, {"FAKE_CLAUDE_FIND_MODE": mode, "SMINOS_FIND_TIMEOUT": "1",
                                                      "FAKE_CLAUDE_FIND_RESULT": NONE}):
                        code, out, err = self.run_cli("find", "q", *json_flag)
                    self.assertEqual(code, 1, out + err)
                    self.assertEqual(out, "")
                    self.assertIn("sminos: find: " + said, err)
                    self.assertIn("; list --org <words> lists the sessions some words match", err)
        self.assertEqual(os.listdir(os.path.join(os.environ["SMINOS_HOME"], "internal")), [], "no marker is left")

    def test_parse_find_reads_the_first_object_and_checks_it(self):
        self.assertEqual(sminos.parse_find('noise {"matches": [{"short": "a1b2c3d4", "why": "w"}], "note": 3} {"x":1}'),
                         ([{"short": "a1b2c3d4", "why": "w"}], ""))
        self.assertEqual(sminos.parse_find('{"matches": [{"short": "a1b2c3d4", "why": 7}, "x"], "note": "n"}'),
                         ([{"short": "a1b2c3d4", "why": ""}], "n"))
        self.assertEqual(sminos.parse_find('{"matches": [{"short": "s", "why": "%s"}]}' % ("y" * 300))[0][0]["why"],
                         "y" * 200)
        for bad in ("", "[]", "{}", '{"matches": {}}', '{"matches": [{"short": 5}]}'):
            with self.subTest(bad=bad), self.assertRaises(sminos.FindFailed):
                sminos.parse_find(bad)


# ---------------------------------------------------------------- acceptance 6a: the gate


class Gate(Finding):
    def test_a_gate_closed_without_its_release_starts_nothing(self):
        r, w = os.pipe()
        proc = subprocess.Popen(["/bin/sh", "-c", FORK.GATE % (r, r), "sh", FAKE, "-p"], pass_fds=(r,),
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        os.close(r)
        os.close(w)   # end of file: the parent went before the release
        proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(self.calls(), [], "the engine never started")

    def test_a_marker_that_cannot_be_written_kills_and_reaps_the_child(self):
        with open(os.path.join(os.environ["SMINOS_HOME"], "internal"), "w"):
            pass   # a file where the markers' directory goes
        started = []
        real = subprocess.Popen

        def popen(*a, **kw):
            started.append(real(*a, **kw))
            return started[-1]
        with mock.patch.object(FORK.subprocess, "Popen", popen):
            with self.assertRaises(FORK.ForkFailed) as e:
                FORK.ask_model("a question", timeout=30)
        self.assertIn("could not be marked internal", e.exception.reason)
        self.assertEqual(len(started), 1)
        self.assertIsNotNone(started[0].returncode, "reaped")
        time.sleep(0.2)
        self.assertEqual(self.calls(), [], "the engine never started")

    def test_the_headless_fork_runs_through_the_same_helper(self):
        sid, _ = self.session()
        self.reconcile()
        m = next(x for x in sminos.members(self.p) if x.session == sid)
        with mock.patch.dict(os.environ, {"FAKE_CLAUDE_FIND_RESULT": "From the fork."}):
            with mock.patch.object(FORK, "run_internal", wraps=FORK.run_internal) as helper:
                got = FORK.headless_fork(self.p, m, "the question", tools=False, cache=False, timeout=30)
        self.assertEqual((got.text, got.via), ("From the fork.", "headless fork"))
        self.assertEqual(helper.call_count, 1)
        c = self.calls()[0]
        self.assertTrue(c["marker"])
        self.assertEqual(c["env"]["internal"], "1")
        self.assertEqual(c["argv"][:4], ["-p", "--resume", sid, "--fork-session"])
        self.assertEqual(c["argv"][-1], "the question")


    def test_only_the_minted_transcript_is_removed_under_the_childs_config_dir(self):
        config = os.path.join(self.home, "other-config")
        unrelated = str(uuidlib.uuid4())
        kept = os.path.join(os.environ["HOME"], ".claude", "projects", "-elsewhere", unrelated + ".jsonl")
        os.makedirs(os.path.dirname(kept))
        with open(kept, "w") as f:
            f.write("{}\n")
        sminos.forget_caches()
        sminos.transcripts_now()
        self.assertEqual(sminos.transcript_now(unrelated), kept, "a transcript this machine knows")
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": config, "FAKE_CLAUDE_FIND_TRANSCRIPT": "1",
                                          "FAKE_CLAUDE_FIND_SESSION": unrelated, "FAKE_CLAUDE_FIND_RESULT": NONE}):
            FORK.ask_model("a question", timeout=30)
        minted = self.calls()[0]["argv"][self.calls()[0]["argv"].index("--session-id") + 1]
        self.assertEqual(self.calls()[0]["env"]["config"], config)
        self.assertEqual([os.path.basename(x) for x in sorted(
            os.path.join(r, n) for r, _, ns in os.walk(os.path.join(config, "projects")) for n in ns)], [],
            "the minted transcript (%s) is removed from the child's config dir" % minted)
        self.assertTrue(os.path.exists(kept), "the transcript of an id the result named is not find's to remove")

    def test_an_interrupt_mid_wait_stops_and_reaps_the_engine_before_it_is_unmarked(self):
        # A shell's background command, as the runner starts this file, ignores the interrupt.
        self.addCleanup(signal.signal, signal.SIGINT, signal.signal(signal.SIGINT, signal.default_int_handler))
        started, seen = [], []
        real = subprocess.Popen

        def popen(*a, **kw):
            started.append(real(*a, **kw))
            return started[-1]

        def cleanup(obj):
            seen.append((started[0].poll(), os.listdir(os.path.join(os.environ["SMINOS_HOME"], "internal"))))

        def interrupt():
            for _ in range(600):
                if self.calls():
                    break
                time.sleep(0.05)
            os.kill(os.getpid(), signal.SIGINT)   # a real signal: it interrupts the wait in select
        threading.Thread(target=interrupt, daemon=True).start()
        with mock.patch.dict(os.environ, {"FAKE_CLAUDE_FIND_MODE": "sleep:60"}), \
                mock.patch.object(FORK.subprocess, "Popen", popen), self.assertRaises(KeyboardInterrupt):
            FORK.run_internal([FAKE, "-p"], cwd=self.home, env=dict(os.environ, SMNS_INTERNAL="1"), timeout=120,
                              stdin_text="q", cleanup=cleanup)
        self.assertTrue(self.calls()[0]["marker"], "it ran marked")
        self.assertIsNotNone(seen[0][0], "the engine was gone before the cleanup ran")
        self.assertEqual(len(seen[0][1]), 1, "and still marked then")
        self.assertIsNotNone(started[0].returncode, "reaped")
        self.assertEqual(os.listdir(os.path.join(os.environ["SMINOS_HOME"], "internal")), [], "unmarked after")

    def test_a_cleanup_that_fails_still_removes_the_marker(self):
        def cleanup(obj):
            raise OSError("cannot remove")
        with mock.patch.dict(os.environ, {"FAKE_CLAUDE_FIND_RESULT": NONE}), self.assertRaises(OSError):
            FORK.run_internal([FAKE, "-p"], cwd=self.home, env=dict(os.environ, SMNS_INTERNAL="1"), timeout=30,
                              stdin_text="q", cleanup=cleanup)
        self.assertTrue(self.calls()[0]["marker"], "it ran marked")
        self.assertEqual(os.listdir(os.path.join(os.environ["SMINOS_HOME"], "internal")), [], "and was unmarked")




class ScopeFilters(Finding):
    """C5: `sminos find` accepts list's scope filters and applies them before FIND_PROMPT_MAX."""

    def test_project_machine_here_union_state_and_budget_narrowing(self):
        other = self.repo("other")
        q = self.project_of(other)
        local_sid, _ = self.session(name="local-idle")
        caller_sid, _ = self.session(name="me")
        beta_sid = self.remote(machine="beta", alias="beta-idle", state="idle")
        gamma_sid = self.remote(machine="gamma", alias="gamma-busy", state="busy")
        other_sid = self.remote(p=q, machine="beta", alias="other-proj", state="idle")
        retired_sid = self.remote(machine="beta", alias="retired-one", state="idle")
        sminos.log_append(self.p, "beta/%s" % retired_sid, "retired", session=retired_sid, reason="retire")
        self.reconcile(self.p)
        self.reconcile(q)
        sminos.forget_caches()
        os.environ["CLAUDE_CODE_SESSION_ID"] = caller_sid

        # --project narrows to q alone
        code, _, err, prompts = self.answered(NONE, "q?", "--project", q.name)
        self.assertEqual(code, 4, err)
        self.assertIn("[%s] other-proj" % other_sid[:8], prompts[0])
        for absent in (local_sid, beta_sid, gamma_sid, caller_sid):
            self.assertNotIn("[%s]" % absent[:8], prompts[0])

        # --here narrows to this machine only, still excluding caller
        code, _, err, prompts = self.answered(NONE, "q?", "--here")
        self.assertEqual(code, 4, err)
        self.assertIn("[%s] local-idle" % local_sid[:8], prompts[0])
        for absent in (beta_sid, gamma_sid, other_sid, caller_sid):
            self.assertNotIn("[%s]" % absent[:8], prompts[0])

        # --here --machine gam UNIONS local machine with gamma prefix (matching row_matches)
        code, _, err, prompts = self.answered(NONE, "q?", "--here", "--machine", "gam")
        self.assertEqual(code, 4, err)
        self.assertIn("[%s] local-idle" % local_sid[:8], prompts[0])
        self.assertIn("[%s] gamma-busy" % gamma_sid[:8], prompts[0])
        self.assertNotIn("[%s]" % beta_sid[:8], prompts[0])
        self.assertNotIn("[%s]" % caller_sid[:8], prompts[0])

        # Cross-dimension intersection: --project self.p --machine beta --state idle
        code, _, err, prompts = self.answered(NONE, "q?", "--project", self.p.name, "--machine", "beta", "--state", "idle")
        self.assertEqual(code, 4, err)
        self.assertIn("[%s] beta-idle" % beta_sid[:8], prompts[0])
        for absent in (local_sid, gamma_sid, other_sid, retired_sid, caller_sid):
            self.assertNotIn("[%s]" % absent[:8], prompts[0])

        # --state retired reveals retired rows without needing --all
        code, _, err, prompts = self.answered(NONE, "q?", "--state", "retired")
        self.assertEqual(code, 4, err)
        self.assertIn("[%s] retired-one" % retired_sid[:8], prompts[0])
        self.assertNotIn("[%s]" % beta_sid[:8], prompts[0])

        # Narrowing runs BEFORE FIND_PROMPT_MAX: unfiltered is over what one call holds, --project q within it
        _, _, _, full_prompts = self.answered(NONE, "q?")
        _, _, _, narrow_prompts = self.answered(NONE, "q?", "--project", q.name)
        self.assertLess(len(narrow_prompts[0]), len(full_prompts[0]))
        mid_budget = (len(narrow_prompts[0]) + len(full_prompts[0])) // 2
        with mock.patch.object(sminos, "FIND_PROMPT_MAX", mid_budget), mock.patch.object(sminos, "FIND_PARTS_MAX", 1):
            c_full, _, _, p_full = self.answered(NONE, "q?")
            self.assertEqual((c_full, p_full), (1, []), "unfiltered exceeds budget and calls nothing")
            c_narrow, _, err_n, p_narrow = self.answered(NONE, "q?", "--project", q.name)
            self.assertEqual(c_narrow, 4, err_n)
            self.assertEqual(len(p_narrow), 1, "filtered corpus fits under budget and runs")

    def test_channel_filter_narrows_to_channel_members(self):
        in_ch = self.remote(machine="beta", alias="in-chan", state="idle")
        out_ch = self.remote(machine="beta", alias="not-in-chan", state="idle")
        ch = sminos.make_project("ch-team-01", "team-alpha", "", "")
        with mock.patch.object(sminos.channels_module(), "find_channel", return_value=ch),                 mock.patch.object(sminos.channels_module(), "roster",
                                  return_value=[(self.p, next(m for m in sminos.members(self.p) if m.session == in_ch))]):
            code, _, err, prompts = self.answered(NONE, "q?", "--channel", "team-alpha")
        self.assertEqual(code, 4, err)
        self.assertIn("[%s] in-chan" % in_ch[:8], prompts[0])
        self.assertNotIn("[%s]" % out_ch[:8], prompts[0])

    def test_find_state_gone_includes_retired_machine_members(self):
        gone_sid = self.remote(machine="old-box", alias="from-old-box", state="idle")
        live_sid = self.remote(machine="beta", alias="from-beta", state="idle")
        orig_retired = sminos.machine_retired
        with mock.patch.object(sminos, "machine_retired",
                               side_effect=lambda name: True if name == "old-box" else orig_retired(name)):
            # Default unfiltered find excludes retired-machine gone members
            code_def, _, err_def, p_def = self.answered(NONE, "q?")
            self.assertEqual(code_def, 4, err_def)
            self.assertIn("[%s] from-beta" % live_sid[:8], p_def[0])
            self.assertNotIn("[%s]" % gone_sid[:8], p_def[0])
            # Explicit --state gone includes retired-machine gone members, matching `list --state gone`
            code_g, _, err_g, p_g = self.answered(NONE, "q?", "--state", "gone")
            self.assertEqual(code_g, 4, err_g)
            self.assertIn("[%s] from-old-box" % gone_sid[:8], p_g[0])
            self.assertNotIn("[%s]" % live_sid[:8], p_g[0])


if __name__ == "__main__":
    try:
        unittest.main(verbosity=2)
    finally:
        shutil.rmtree(BASE, ignore_errors=True)   # the fixtures' scratch, the stand-in's logs among it
